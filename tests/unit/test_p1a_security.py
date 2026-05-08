"""P1a security hardening regression tests.

每个测试对应一处 P1 安全评审里发现的真实漏洞。RED → GREEN 验证修复。

bug S-1 — workflow 条件求值器沙箱可绕过 → AST 白名单求值
bug S-2 — production/connection_pool.py PRAGMA 注入 → key 白名单 + 值校验
bug S-5 — edge/config.py 默认 cors=*  / require_auth=False → 安全默认值
bug S-6 — multimodal/web_extractor.py SSRF → URL scheme + 私网 IP 校验
bug S-7 — connectors/auto_discover.py 把 .env 真实值写进 recommended_config
"""
from __future__ import annotations

import json
import os
import socket
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# bug S-1: workflow 条件求值不得允许任意 Python 代码执行
# ---------------------------------------------------------------------------
class TestWorkflowSafeConditionEvaluator:
    def test_classic_subclasses_payload_does_not_execute(self):
        """().__class__.__bases__[0].__subclasses__() 风格的 payload 必须被拒绝并返回 False。"""
        from neuralmem.workflow.engine import WorkflowEngine

        engine = WorkflowEngine()
        payload = "().__class__.__bases__[0].__subclasses__()"
        ctx = {"__node_n1_output": "anything"}
        assert engine._evaluate_condition(payload, ctx) is False

    def test_attribute_access_rejected(self):
        from neuralmem.workflow.engine import WorkflowEngine

        engine = WorkflowEngine()
        ctx = {"__node_n1_output": "x"}
        # 任意属性访问应被拒
        assert engine._evaluate_condition("__node_n1_output.__class__", ctx) is False

    def test_function_call_rejected(self):
        from neuralmem.workflow.engine import WorkflowEngine

        engine = WorkflowEngine()
        # 不应允许调用任何函数 —— 这是 RCE 的入口
        assert engine._evaluate_condition("print('owned')", {}) is False

    def test_simple_comparison_still_works(self):
        """正常的 'name == literal' 必须仍然能用 —— 不破坏现有 workflow 语义。"""
        from neuralmem.workflow.engine import WorkflowEngine

        engine = WorkflowEngine()
        ctx = {"__node_n1_output": "success"}
        assert engine._evaluate_condition('__node_n1_output == "success"', ctx) is True
        assert engine._evaluate_condition('__node_n1_output == "fail"', ctx) is False

    def test_executor_module_uses_same_safe_evaluator(self):
        """workflow.executor 模块的同名函数也必须用 AST 白名单。"""
        from neuralmem.workflow.executor import _evaluate_condition

        ctx = {"__node_n1_output": "ok"}
        assert _evaluate_condition(
            "().__class__.__bases__[0].__subclasses__()", ctx,
        ) is False
        assert _evaluate_condition('__node_n1_output == "ok"', ctx) is True


# ---------------------------------------------------------------------------
# bug S-2: PRAGMA 注入封堵
# ---------------------------------------------------------------------------
class TestSqlitePoolPragmaInjection:
    def test_disallowed_pragma_key_raises(self, tmp_path: Path):
        from neuralmem.production.connection_pool import SQLiteConnectionPool

        # 不在白名单的 key 必须 raise, 不能进入字符串拼接
        with pytest.raises(ValueError, match="PRAGMA"):
            SQLiteConnectionPool(
                database=str(tmp_path / "p1a.db"),
                pragmas={"x": "0; ATTACH DATABASE '/tmp/evil.db' AS evil"},
            )

    def test_disallowed_pragma_value_raises(self, tmp_path: Path):
        from neuralmem.production.connection_pool import SQLiteConnectionPool

        # 即使是白名单 key, 非数字/非枚举值必须被拒
        with pytest.raises(ValueError, match="PRAGMA"):
            SQLiteConnectionPool(
                database=str(tmp_path / "p1a.db"),
                pragmas={"cache_size": "0; DROP TABLE memories"},
            )

    def test_safe_pragma_passes(self, tmp_path: Path):
        from neuralmem.production.connection_pool import SQLiteConnectionPool

        pool = SQLiteConnectionPool(
            database=str(tmp_path / "p1a.db"),
            pragmas={"cache_size": "10000"},
        )
        assert pool is not None


# ---------------------------------------------------------------------------
# bug S-5: Edge 默认值不应是开放
# ---------------------------------------------------------------------------
class TestEdgeConfigSafeDefaults:
    def test_default_require_auth_is_true(self):
        from neuralmem.edge.config import EdgeConfig

        cfg = EdgeConfig()
        assert cfg.require_auth is True, (
            "EdgeConfig 默认应要求认证, 否则部署到 Cloudflare Workers 后裸奔"
        )

    def test_default_cors_origins_is_empty(self):
        from neuralmem.edge.config import EdgeConfig

        cfg = EdgeConfig()
        assert cfg.cors_origins == (), (
            "EdgeConfig 默认 cors_origins 不应是 ('*',) —— "
            "通配符 + 默认无认证 = 跨站可读写所有 memory"
        )


# ---------------------------------------------------------------------------
# bug S-6: SSRF 防护
# ---------------------------------------------------------------------------
class TestWebExtractorSSRFGuard:
    @staticmethod
    def _addr_info(ip: str):
        return [(socket.AF_INET, socket.SOCK_STREAM, 0, "", (ip, 0))]

    @staticmethod
    def _empty_resp():
        r = MagicMock()
        r.text = ""
        r.raise_for_status = MagicMock()
        return r

    def test_link_local_aws_metadata_blocked(self):
        from neuralmem.multimodal.web_extractor import WebExtractor

        extractor = WebExtractor()
        with patch("socket.getaddrinfo", return_value=self._addr_info("169.254.169.254")), \
             patch("neuralmem.multimodal.web_extractor.requests") as mock_req:
            mock_req.get = MagicMock(return_value=self._empty_resp())
            extractor.extract("http://attacker-controlled-host.example/")
        mock_req.get.assert_not_called()

    def test_private_ip_blocked(self):
        from neuralmem.multimodal.web_extractor import WebExtractor

        extractor = WebExtractor()
        with patch("socket.getaddrinfo", return_value=self._addr_info("10.0.0.5")), \
             patch("neuralmem.multimodal.web_extractor.requests") as mock_req:
            mock_req.get = MagicMock(return_value=self._empty_resp())
            extractor.extract("http://internal.example/")
        mock_req.get.assert_not_called()

    def test_loopback_blocked(self):
        from neuralmem.multimodal.web_extractor import WebExtractor

        extractor = WebExtractor()
        with patch("socket.getaddrinfo", return_value=self._addr_info("127.0.0.1")), \
             patch("neuralmem.multimodal.web_extractor.requests") as mock_req:
            mock_req.get = MagicMock(return_value=self._empty_resp())
            extractor.extract("http://localhost/admin")
        mock_req.get.assert_not_called()

    def test_public_ip_allowed(self):
        from neuralmem.multimodal.web_extractor import WebExtractor

        extractor = WebExtractor()
        fake_resp = MagicMock()
        fake_resp.text = "<html><body>ok</body></html>"
        fake_resp.raise_for_status = MagicMock()
        with patch("socket.getaddrinfo", return_value=self._addr_info("1.1.1.1")), \
             patch("neuralmem.multimodal.web_extractor.requests") as mock_req:
            mock_req.get = MagicMock(return_value=fake_resp)
            extractor.extract("http://1.1.1.1/")
        mock_req.get.assert_called_once()


# ---------------------------------------------------------------------------
# bug S-7: auto_discover 不得把真实密钥值写进 recommended_config
# ---------------------------------------------------------------------------
class TestAutoDiscoverDoesNotLeakSecrets:
    def test_json_config_value_is_redacted(self, tmp_path: Path):
        from neuralmem.connectors.auto_discover import AutoDiscoveryEngine

        cfg = tmp_path / "neuralmem.json"
        cfg.write_text(json.dumps({"notion_token": "real-secret-token-123"}))
        engine = AutoDiscoveryEngine(config_files=[str(cfg)], max_depth=0)

        with patch.dict(os.environ, {}, clear=True), \
             patch.object(engine, "_walk_files", return_value=[]):
            results = engine.scan()

        notion = next((r for r in results if r.connector_name == "notion"), None)
        assert notion is not None, "应检测到 notion 连接器"

        leaked = [
            v for v in notion.recommended_config.values()
            if isinstance(v, str) and "real-secret-token-123" in v
        ]
        assert not leaked, (
            f"真实密钥值泄漏到 recommended_config: {notion.recommended_config}"
        )

    def test_dotenv_secret_is_redacted(self, tmp_path: Path):
        from neuralmem.connectors.auto_discover import AutoDiscoveryEngine

        env_file = tmp_path / ".env"
        env_file.write_text(
            "GITHUB_TOKEN=ghp_real_secret_xyz\n"
            "AWS_ACCESS_KEY_ID=AKIA_REAL_SECRET\n",
        )
        engine = AutoDiscoveryEngine(config_files=[str(env_file)], max_depth=0)

        with patch.dict(os.environ, {}, clear=True), \
             patch.object(engine, "_walk_files", return_value=[]):
            results = engine.scan()

        for r in results:
            for v in r.recommended_config.values():
                if isinstance(v, str):
                    assert "ghp_real_secret_xyz" not in v
                    assert "AKIA_REAL_SECRET" not in v
