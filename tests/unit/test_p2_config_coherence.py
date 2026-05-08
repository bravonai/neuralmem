"""P2 config / version coherence regression tests.

修复 3 类一致性问题:
1. 版本号 5 处冲突 → pyproject.toml 单一来源
2. from_env() 与字段默认值不一致(embedding_model 已确认不一致)
3. embedding_dim 不与 provider 同步(切到 OpenAI 后 vec0 表维度错)
"""
from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import patch

import pytest

import neuralmem
from neuralmem.core.config import NeuralMemConfig
from neuralmem.core.memory import NeuralMem


# ---------------------------------------------------------------------------
# 1. 版本号唯一来源
# ---------------------------------------------------------------------------
class TestVersionSingleSourceOfTruth:
    @staticmethod
    def _read_pyproject_version() -> str:
        proj_root = Path(__file__).resolve().parents[2]
        pyproj = proj_root / "pyproject.toml"
        for line in pyproj.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped.startswith("version"):
                # 形如: version = "0.9.0"
                _, _, val = stripped.partition("=")
                return val.strip().strip('"').strip("'")
        raise AssertionError("pyproject.toml 缺少 version 字段")

    def test_runtime_version_matches_pyproject(self):
        assert neuralmem.__version__ == self._read_pyproject_version(), (
            f"neuralmem.__version__={neuralmem.__version__!r} 与 "
            f"pyproject.toml version={self._read_pyproject_version()!r} 不一致"
        )

    def test_init_uses_importlib_metadata_for_version(self):
        """__init__.py 必须用 importlib.metadata 作为版本号主要来源。

        允许 except PackageNotFoundError 块里有 fallback 字面量
        (源码未安装时的兜底), 但主路径不得写死 X.Y.Z 字面量。
        """
        init_src = (Path(neuralmem.__file__)).read_text(encoding="utf-8")
        assert "importlib.metadata" in init_src, (
            "__init__.py 应 import importlib.metadata 读取版本号"
        )
        # 主路径必须调用 version("neuralmem")
        assert 'version("neuralmem")' in init_src or \
               "_pkg_version(" in init_src, (
            "__init__.py 应通过 importlib.metadata.version 读取"
        )


# ---------------------------------------------------------------------------
# 2. from_env() 与字段默认值一致
# ---------------------------------------------------------------------------
class TestFromEnvConsistencyWithFieldDefaults:
    def test_from_env_with_empty_env_matches_constructor_default(self):
        """无 env 时,from_env() 与 NeuralMemConfig() 应字段一致。"""
        with patch.dict(os.environ, {}, clear=True):
            from_env_cfg = NeuralMemConfig.from_env()
        ctor_cfg = NeuralMemConfig()

        # 全部 embedding 相关字段都应一致
        assert from_env_cfg.embedding_model == ctor_cfg.embedding_model, (
            f"embedding_model 不一致: from_env={from_env_cfg.embedding_model!r} "
            f"vs ctor={ctor_cfg.embedding_model!r}"
        )
        assert from_env_cfg.embedding_provider == ctor_cfg.embedding_provider
        assert from_env_cfg.embedding_dim == ctor_cfg.embedding_dim

    def test_from_env_picks_up_embedding_dim(self):
        """NEURALMEM_EMBEDDING_DIM 必须被 from_env() 识别。"""
        with patch.dict(os.environ, {"NEURALMEM_EMBEDDING_DIM": "1536"}, clear=True):
            cfg = NeuralMemConfig.from_env()
        assert cfg.embedding_dim == 1536, (
            "NEURALMEM_EMBEDDING_DIM env 被 from_env() 忽略 —— "
            "用户切到 OpenAI 后 vec0 表维度错位"
        )

    def test_from_env_picks_up_search_limit(self):
        with patch.dict(
            os.environ, {"NEURALMEM_DEFAULT_SEARCH_LIMIT": "25"}, clear=True,
        ):
            cfg = NeuralMemConfig.from_env()
        assert cfg.default_search_limit == 25

    def test_from_env_picks_up_min_score(self):
        with patch.dict(
            os.environ, {"NEURALMEM_MIN_SCORE": "0.7"}, clear=True,
        ):
            cfg = NeuralMemConfig.from_env()
        assert cfg.min_score == pytest.approx(0.7)

    def test_from_env_picks_up_enable_metrics(self):
        with patch.dict(
            os.environ, {"NEURALMEM_ENABLE_METRICS": "true"}, clear=True,
        ):
            cfg = NeuralMemConfig.from_env()
        assert cfg.enable_metrics is True


# ---------------------------------------------------------------------------
# 3. NeuralMem 同步 embedding_dim 与实际 embedder 维度
# ---------------------------------------------------------------------------
class TestNeuralMemSyncsEmbeddingDim:
    def test_embedding_dim_synced_from_embedder(self, tmp_path):
        """注入一个 dimension=8 的 mock embedder, config 应被更新。"""
        class FakeEmbedder:
            dimension = 8

            def encode(self, texts):
                return [[0.0] * 8 for _ in texts]

            def encode_one(self, text):
                return [0.0] * 8

        cfg = NeuralMemConfig(
            db_path=str(tmp_path / "p2.db"),
            embedding_dim=4,  # 故意与 embedder 不一致
        )
        mem = NeuralMem(config=cfg, embedder=FakeEmbedder())

        assert mem.config.embedding_dim == 8, (
            f"embedding_dim 未同步: 仍为 {mem.config.embedding_dim} "
            f"而 embedder.dimension=8 —— vec0 表会用错维度"
        )

    def test_embedding_dim_unchanged_when_embedder_dim_matches(self, tmp_path):
        """embedder.dimension 与 config 一致时不应改动。"""
        class MatchingEmbedder:
            dimension = 4

            def encode(self, texts):
                return [[0.0] * 4 for _ in texts]

            def encode_one(self, text):
                return [0.0] * 4

        cfg = NeuralMemConfig(
            db_path=str(tmp_path / "p2.db"),
            embedding_dim=4,
        )
        mem = NeuralMem(config=cfg, embedder=MatchingEmbedder())
        assert mem.config.embedding_dim == 4
