"""P0 runtime fix regression tests.

每个测试对应一处 CRITICAL 级别的运行时缺陷。这些测试在未修复代码上必须 RED,
修复后必须 GREEN。它们是后续防止回归的最小保护网。

bug 1 — storage/sqlite.py:750  batch_record_access 绕过 self._lock
bug 2 — mcp/server.py:240      len(int) on import_memories return
bug 3 — mcp/server.py:73       reflect(limit=...) 不被 facade 接受
bug 4 — core/memory.py:995     self.entity_resolver 拼写错误,被 except 吞掉
"""
from __future__ import annotations

import json
import threading

from neuralmem.core.config import NeuralMemConfig
from neuralmem.core.memory import NeuralMem
from neuralmem.core.types import Memory, MemoryType


# ---------------------------------------------------------------------------
# bug 1: batch_record_access 必须在 self._lock 内
# ---------------------------------------------------------------------------
class _LockSpy:
    """包装真实 RLock,记录 __enter__ 调用次数。"""

    def __init__(self, real_lock):
        self._real = real_lock
        self.enter_count = 0

    def __enter__(self):
        self.enter_count += 1
        return self._real.__enter__()

    def __exit__(self, exc_type, exc, tb):
        return self._real.__exit__(exc_type, exc, tb)

    def acquire(self, *args, **kwargs):
        return self._real.acquire(*args, **kwargs)

    def release(self):
        return self._real.release()


class TestBatchRecordAccessLocking:
    def test_batch_record_access_acquires_lock(self, storage, sample_memory):
        """batch_record_access 必须进入 self._lock 至少一次。"""
        storage.save_memory(sample_memory)

        # 替换为 spy 后,新调用都会被记录
        spy = _LockSpy(storage._lock)
        storage._lock = spy

        storage.batch_record_access([sample_memory.id])

        assert spy.enter_count >= 1, (
            "batch_record_access 没有获取 self._lock —— "
            "并发场景下会与其他写操作竞争 SQLite 连接"
        )

    def test_batch_record_access_concurrent_with_writes(self, storage, sample_memories):
        """4 个读线程 × 1 个写线程并发,不应抛 sqlite3 错误。"""
        for m in sample_memories:
            storage.save_memory(m)
        ids = [m.id for m in sample_memories]

        errors: list[Exception] = []

        def reader():
            try:
                for _ in range(20):
                    storage.batch_record_access(ids)
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        def writer():
            try:
                for i in range(10):
                    new_mem = Memory(
                        content=f"concurrent write {i}",
                        memory_type=MemoryType.SEMANTIC,
                        user_id="test-user",
                        embedding=[0.1, 0.2, 0.3, 0.4],
                    )
                    storage.save_memory(new_mem)
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=reader) for _ in range(4)]
        threads.append(threading.Thread(target=writer))
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert not errors, f"并发场景下 batch_record_access 抛错: {errors}"


# ---------------------------------------------------------------------------
# bug 2: import_memories MCP 工具不可对 int 调用 len()
# ---------------------------------------------------------------------------
class TestMcpImportMemoriesReturnsString:
    def test_import_memories_tool_returns_count_string(
        self, tmp_path, monkeypatch, mock_embedder,
    ):
        import neuralmem.mcp.server as srv

        config = NeuralMemConfig(db_path=str(tmp_path / "p0.db"), embedding_dim=4)
        mem = NeuralMem(config=config, embedder=mock_embedder)
        monkeypatch.setattr(srv, "_mem", mem)

        export_data = json.dumps([
            {"content": "foo", "user_id": "u1"},
            {"content": "bar", "user_id": "u1"},
        ])

        # bug 状态下: len(int) → TypeError
        # 修复状态下: 返回字符串
        result = srv.import_memories(export_data, format="json")
        assert isinstance(result, str)
        assert "Imported" in result


# ---------------------------------------------------------------------------
# bug 3: MCP reflect(limit=...) 不应导致 facade TypeError
# ---------------------------------------------------------------------------
class TestMcpReflectAcceptsLimit:
    def test_reflect_with_limit_does_not_raise(
        self, tmp_path, monkeypatch, mock_embedder,
    ):
        import neuralmem.mcp.server as srv

        config = NeuralMemConfig(db_path=str(tmp_path / "p0.db"), embedding_dim=4)
        mem = NeuralMem(config=config, embedder=mock_embedder)
        monkeypatch.setattr(srv, "_mem", mem)

        result = srv.reflect("anything", limit=3)
        assert isinstance(result, str)


# ---------------------------------------------------------------------------
# bug 4: update() 内容变更后必须真正触达图谱更新路径
# ---------------------------------------------------------------------------
class TestUpdateReachesGraphAfterContentChange:
    def test_update_invokes_resolver_when_content_changes(
        self, tmp_path, mock_embedder,
    ):
        config = NeuralMemConfig(db_path=str(tmp_path / "p0.db"), embedding_dim=4)
        mem = NeuralMem(config=config, embedder=mock_embedder)

        memories = mem.remember("Alice loves Python", user_id="u1")
        assert memories, "remember() 返回空 —— 测试前置失败"
        mid = memories[0].id

        # 包装 resolver.resolve 来检测调用
        called = {"resolve": False}
        original = mem.resolver.resolve

        def tracking(*args, **kwargs):
            called["resolve"] = True
            return original(*args, **kwargs)

        mem.resolver.resolve = tracking  # type: ignore[method-assign]
        try:
            mem.update(mid, content="Bob loves Rust")
        finally:
            mem.resolver.resolve = original  # type: ignore[method-assign]

        assert called["resolve"], (
            "update() 内容变更后,图谱更新路径未被触达 —— "
            "self.entity_resolver 拼写错误造成的 AttributeError 被 except 吞掉了"
        )
