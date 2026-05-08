"""P1b dashboard auth wiring regression tests.

P1a 修了 5 处局部安全问题, 但 Dashboard 仍然零认证 —— 这是 P1 拆出来的
架构部分: 把已实现的 auth/rbac.AuthManager 和 auth/ratelimit.RateLimiter
真正接到 Dashboard FastAPI 中间件链路上。

向后兼容: DashboardServer(mem) 默认仍无认证, 保留现有 test_dashboard.py
所有测试不变。只有显式传入 auth_manager 时才启用认证。
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from neuralmem.auth import AuthManager, RateLimitConfig, RateLimiter, Role
from neuralmem.dashboard.server import DashboardServer


@pytest.fixture
def mock_mem():
    """Mock NeuralMem with safe defaults so endpoints don't 500 in tests."""
    mem = MagicMock()
    mem.metrics.get_metrics.return_value = {"test": 1}
    mem.storage.list_memories.return_value = []
    mem.recall.return_value = []
    mem.graph.get_stats.return_value = {"nodes": 0, "edges": 0}
    mem.config.db_path = "/tmp/test.db"
    mem.config.embedding_model = "test"
    mem.config.embedding_provider = "local"
    mem.config.embedding_dim = 4
    mem.config.conflict_threshold_low = 0.7
    mem.config.conflict_threshold_high = 0.9
    mem.config.enable_importance_reinforcement = False
    mem.config.reinforcement_boost = 0.1
    mem.config.enable_reranker = False
    mem.config.default_search_limit = 10
    mem.config.min_score = 0.0
    mem.config.enable_metrics = False
    mem.config.llm_extractor = "none"
    return mem


# ---------------------------------------------------------------------------
# 向后兼容: 默认无认证,既存测试不变
# ---------------------------------------------------------------------------
class TestNoAuthByDefault:
    def test_no_auth_manager_means_no_auth_check(self, mock_mem):
        server = DashboardServer(mock_mem)
        client = TestClient(server.app)
        resp = client.get("/api/metrics")
        # 不应是 401 —— 没配 auth_manager 就不应启用认证
        assert resp.status_code != 401, (
            "未配置 auth_manager 时不应强制认证, 否则破坏向后兼容"
        )


# ---------------------------------------------------------------------------
# 启用认证后的强制行为
# ---------------------------------------------------------------------------
class TestAuthEnforcement:
    def test_missing_bearer_returns_401(self, mock_mem):
        auth = AuthManager()
        server = DashboardServer(mock_mem, auth_manager=auth)
        client = TestClient(server.app)
        resp = client.get("/api/metrics")
        assert resp.status_code == 401

    def test_malformed_authorization_header_returns_401(self, mock_mem):
        auth = AuthManager()
        server = DashboardServer(mock_mem, auth_manager=auth)
        client = TestClient(server.app)
        resp = client.get("/api/metrics", headers={"Authorization": "Basic foo"})
        assert resp.status_code == 401

    def test_invalid_bearer_token_returns_401(self, mock_mem):
        auth = AuthManager()
        server = DashboardServer(mock_mem, auth_manager=auth)
        client = TestClient(server.app)
        resp = client.get(
            "/api/metrics",
            headers={"Authorization": "Bearer not-a-real-key"},
        )
        assert resp.status_code == 401

    def test_revoked_key_returns_401(self, mock_mem):
        auth = AuthManager()
        key = auth.create_key(Role.READER)
        auth.revoke_key(key.key)
        server = DashboardServer(mock_mem, auth_manager=auth)
        client = TestClient(server.app)
        resp = client.get(
            "/api/metrics",
            headers={"Authorization": f"Bearer {key.key}"},
        )
        assert resp.status_code == 401

    def test_valid_reader_can_get(self, mock_mem):
        auth = AuthManager()
        key = auth.create_key(Role.READER)
        server = DashboardServer(mock_mem, auth_manager=auth)
        client = TestClient(server.app)
        resp = client.get(
            "/api/metrics",
            headers={"Authorization": f"Bearer {key.key}"},
        )
        assert resp.status_code == 200

    def test_reader_cannot_post(self, mock_mem):
        """READER role 不应能调用 POST 端点(需要 WRITER)。"""
        auth = AuthManager()
        key = auth.create_key(Role.READER)
        server = DashboardServer(mock_mem, auth_manager=auth)
        client = TestClient(server.app)
        resp = client.post(
            "/api/recall",
            headers={"Authorization": f"Bearer {key.key}"},
            json={"query": "test"},
        )
        assert resp.status_code == 403

    def test_writer_can_post(self, mock_mem):
        auth = AuthManager()
        key = auth.create_key(Role.WRITER)
        server = DashboardServer(mock_mem, auth_manager=auth)
        client = TestClient(server.app)
        resp = client.post(
            "/api/recall",
            headers={"Authorization": f"Bearer {key.key}"},
            json={"query": "test"},
        )
        assert resp.status_code == 200

    def test_admin_can_post(self, mock_mem):
        auth = AuthManager()
        key = auth.create_key(Role.ADMIN)
        server = DashboardServer(mock_mem, auth_manager=auth)
        client = TestClient(server.app)
        resp = client.post(
            "/api/recall",
            headers={"Authorization": f"Bearer {key.key}"},
            json={"query": "test"},
        )
        assert resp.status_code == 200

    def test_static_path_does_not_require_auth(self, mock_mem):
        """SPA 静态资源不应被认证拦 —— 否则浏览器无法加载首页。"""
        auth = AuthManager()
        server = DashboardServer(mock_mem, auth_manager=auth)
        client = TestClient(server.app)
        resp = client.get("/static/anything.css")
        # 404 (无文件) 可接受, 但不应是 401
        assert resp.status_code != 401


# ---------------------------------------------------------------------------
# 限流: 配 RateLimiter 时, 超出 burst 返回 429
# ---------------------------------------------------------------------------
class TestRateLimiting:
    def test_burst_exhaustion_returns_429(self, mock_mem):
        auth = AuthManager()
        key = auth.create_key(Role.READER)
        # burst=2, refill 极慢, 用于确定性测试
        rl = RateLimiter(RateLimitConfig(requests_per_minute=0, burst_size=2))
        server = DashboardServer(
            mock_mem, auth_manager=auth, rate_limiter=rl,
        )
        client = TestClient(server.app)
        h = {"Authorization": f"Bearer {key.key}"}

        assert client.get("/api/metrics", headers=h).status_code == 200
        assert client.get("/api/metrics", headers=h).status_code == 200
        # 第 3 次超出 burst, 应被限流
        resp = client.get("/api/metrics", headers=h)
        assert resp.status_code == 429
        assert "retry_after" in resp.json() or "rate" in str(resp.json()).lower()

    def test_no_rate_limiter_means_unlimited(self, mock_mem):
        auth = AuthManager()
        key = auth.create_key(Role.READER)
        # 不配 RateLimiter
        server = DashboardServer(mock_mem, auth_manager=auth)
        client = TestClient(server.app)
        h = {"Authorization": f"Bearer {key.key}"}

        # 100 次不应触发 429
        for _ in range(100):
            assert client.get("/api/metrics", headers=h).status_code == 200
