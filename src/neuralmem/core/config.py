"""NeuralMem 配置管理"""
from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel, Field, field_validator, model_validator


class NeuralMemConfig(BaseModel):
    """NeuralMem 主配置类。所有字段均可通过环境变量覆盖。"""

    # 存储配置
    db_path: str = Field(
        default="~/.neuralmem/memory.db",
        description="SQLite 数据库路径",
    )
    pg_dsn: str = Field(
        default="postgresql://localhost:5432/neuralmem",
        description="PostgreSQL DSN（用于 PgVectorStorage 后端）",
    )

    # Embedding 配置
    embedding_model: str = Field(
        default="BAAI/bge-small-en-v1.5",
        description="FastEmbed 模型名称 (all-MiniLM-L6-v2 已不兼容 fastembed>=0.8)",
    )
    embedding_provider: str = Field(
        default="local",
        description="Embedding 提供商：local | openai | ollama",
    )
    embedding_dim: int = Field(default=384, description="向量维度")

    # 冲突解决配置
    conflict_threshold_low: float = Field(
        default=0.75, ge=0.0, le=1.0,
        description="冲突检测下界：低于此值视为无关记忆",
    )
    conflict_threshold_high: float = Field(
        default=0.95, ge=0.0, le=1.0,
        description="冲突检测上界：高于此值视为完全重复",
    )

    # 重要性强化配置
    enable_importance_reinforcement: bool = Field(
        default=True, description="recall()命中的记忆自动提升 importance",
    )
    reinforcement_boost: float = Field(
        default=0.05, ge=0.0, le=0.5,
        description="每次 recall 命中的 importance 增量",
    )

    # 检索配置
    enable_reranker: bool = Field(default=False, description="是否启用 Cross-Encoder 重排序")
    recency_weight: float = Field(
        default=0.3, ge=0.0, le=1.0, description="时序检索中近期权重"
    )
    default_search_limit: int = Field(default=10, ge=1, le=100)
    min_score: float = Field(default=0.3, ge=0.0, le=1.0)
    query_embedding_cache_size: int = Field(
        default=128, ge=0, description="LRU cache size for query embeddings (0 disables)"
    )

    # LLM 提取配置（Ollama 可选）
    ollama_url: str = Field(
        default="http://localhost:11434",
        description="Ollama 服务地址",
    )
    ollama_model: str = Field(
        default="llama3.2:3b",
        description="Ollama 提取模型",
    )
    enable_llm_extraction: bool = Field(
        default=False,
        description="是否启用 LLM 辅助提取（需要 Ollama 运行中）",
    )

    # Ollama Embedding
    ollama_embedding_model: str = Field(
        default="nomic-embed-text",
        description="Ollama embedding model",
    )

    # OpenAI（可选）
    openai_api_key: str | None = Field(default=None, repr=False)
    openai_embedding_model: str = Field(default="text-embedding-3-small")

    # Cohere
    cohere_api_key: str | None = Field(default=None, repr=False)
    cohere_embedding_model: str = Field(default="embed-multilingual-v3.0")

    # Gemini
    gemini_api_key: str | None = Field(default=None, repr=False)
    gemini_embedding_model: str = Field(default="text-embedding-004")

    # HuggingFace Inference API
    hf_api_key: str | None = Field(default=None, repr=False)
    hf_model: str = Field(default="BAAI/bge-m3")
    hf_inference_url: str = Field(default="https://api-inference.huggingface.co")

    # Azure OpenAI
    azure_endpoint: str | None = Field(default=None)
    azure_api_key: str | None = Field(default=None, repr=False)
    azure_deployment: str = Field(default="text-embedding-3-small")
    azure_api_version: str = Field(default="2024-02-01")

    # Metrics / Observability
    enable_metrics: bool = Field(
        default=False,
        description="是否启用结构化指标收集（MetricsCollector）",
    )

    # LLM extractor selection (replaces enable_llm_extraction bool)
    llm_extractor: str = Field(
        default="none",
        description="LLM 提取器：none | ollama | openai | anthropic",
    )
    openai_extractor_model: str = Field(default="gpt-4o-mini")
    anthropic_api_key: str | None = Field(default=None, repr=False)
    anthropic_model: str = Field(default="claude-haiku-4-5-20251001")

    # Custom extraction prompt
    custom_extraction_prompt: str | None = Field(
        default=None,
        description="自定义提取提示词（覆盖内置提示）",
    )

    # LLM-driven conflict resolution (opt-in)
    enable_llm_conflict_resolution: bool = Field(
        default=False,
        description="是否启用 LLM 驱动的冲突解决",
    )

    @model_validator(mode="after")
    def _backcompat_llm_extraction(self) -> NeuralMemConfig:
        if self.enable_llm_extraction and self.llm_extractor == "none":
            self.llm_extractor = "ollama"
        return self

    @field_validator("db_path")
    @classmethod
    def expand_db_path(cls, v: str) -> str:
        return str(Path(v).expanduser())

    @classmethod
    def from_env(cls) -> NeuralMemConfig:
        """从环境变量构建配置(NEURALMEM_ 前缀)。

        设计原则: 字段默认值的唯一来源是字段声明。本方法只在 env var 实际
        存在时才覆盖, 不维护并行的默认值表 —— 之前的实现因为 env 路径用了
        与字段不同的默认 (e.g. embedding_model 旧默认 'all-MiniLM-L6-v2'
        与字段默认 'BAAI/bge-small-en-v1.5' 不一致), 调用 from_env() vs
        cls() 会产生不同行为且不易察觉。
        """
        overrides: dict[str, object] = {}

        def _str(field_name: str, env_key: str) -> None:
            v = os.getenv(env_key)
            if v is not None:
                overrides[field_name] = v

        def _bool(field_name: str, env_key: str) -> None:
            v = os.getenv(env_key)
            if v is not None:
                overrides[field_name] = v.strip().lower() in ("1", "true", "yes", "on")

        def _int(field_name: str, env_key: str) -> None:
            v = os.getenv(env_key)
            if v is not None:
                try:
                    overrides[field_name] = int(v)
                except ValueError:
                    pass  # 解析失败则用字段默认值

        def _float(field_name: str, env_key: str) -> None:
            v = os.getenv(env_key)
            if v is not None:
                try:
                    overrides[field_name] = float(v)
                except ValueError:
                    pass

        # Storage
        _str("db_path", "NEURALMEM_DB_PATH")
        _str("pg_dsn", "NEURALMEM_PG_DSN")
        # Embedding
        _str("embedding_model", "NEURALMEM_EMBEDDING_MODEL")
        _str("embedding_provider", "NEURALMEM_EMBEDDING_PROVIDER")
        _int("embedding_dim", "NEURALMEM_EMBEDDING_DIM")
        # Conflict / reinforcement
        _float("conflict_threshold_low", "NEURALMEM_CONFLICT_LOW")
        _float("conflict_threshold_high", "NEURALMEM_CONFLICT_HIGH")
        _bool("enable_importance_reinforcement", "NEURALMEM_REINFORCE")
        _float("reinforcement_boost", "NEURALMEM_REINFORCE_BOOST")
        # Retrieval
        _bool("enable_reranker", "NEURALMEM_ENABLE_RERANKER")
        _float("recency_weight", "NEURALMEM_RECENCY_WEIGHT")
        _int("default_search_limit", "NEURALMEM_DEFAULT_SEARCH_LIMIT")
        _float("min_score", "NEURALMEM_MIN_SCORE")
        _int("query_embedding_cache_size", "NEURALMEM_QUERY_EMBEDDING_CACHE_SIZE")
        # Ollama
        _str("ollama_url", "NEURALMEM_OLLAMA_URL")
        _str("ollama_model", "NEURALMEM_OLLAMA_MODEL")
        _str("ollama_embedding_model", "NEURALMEM_OLLAMA_EMBEDDING_MODEL")
        _bool("enable_llm_extraction", "NEURALMEM_LLM_EXTRACTION")
        # OpenAI (与上游 OPENAI_API_KEY 兼容)
        oa_key = (
            os.getenv("NEURALMEM_OPENAI_API_KEY") or os.getenv("OPENAI_API_KEY")
        )
        if oa_key:
            overrides["openai_api_key"] = oa_key
        _str("openai_embedding_model", "NEURALMEM_OPENAI_EMBEDDING_MODEL")
        # Cohere / Gemini / HF / Azure
        _str("cohere_api_key", "NEURALMEM_COHERE_API_KEY")
        _str("cohere_embedding_model", "NEURALMEM_COHERE_EMBEDDING_MODEL")
        _str("gemini_api_key", "NEURALMEM_GEMINI_API_KEY")
        _str("gemini_embedding_model", "NEURALMEM_GEMINI_EMBEDDING_MODEL")
        _str("hf_api_key", "NEURALMEM_HF_API_KEY")
        _str("hf_model", "NEURALMEM_HF_MODEL")
        _str("hf_inference_url", "NEURALMEM_HF_INFERENCE_URL")
        _str("azure_endpoint", "NEURALMEM_AZURE_ENDPOINT")
        _str("azure_api_key", "NEURALMEM_AZURE_API_KEY")
        _str("azure_deployment", "NEURALMEM_AZURE_DEPLOYMENT")
        _str("azure_api_version", "NEURALMEM_AZURE_API_VERSION")
        # Metrics
        _bool("enable_metrics", "NEURALMEM_ENABLE_METRICS")
        # Extraction
        _str("llm_extractor", "NEURALMEM_LLM_EXTRACTOR")
        _str("openai_extractor_model", "NEURALMEM_OPENAI_EXTRACTOR_MODEL")
        _str("anthropic_api_key", "NEURALMEM_ANTHROPIC_API_KEY")
        _str("anthropic_model", "NEURALMEM_ANTHROPIC_MODEL")
        _str("custom_extraction_prompt", "NEURALMEM_CUSTOM_EXTRACTION_PROMPT")
        _bool(
            "enable_llm_conflict_resolution",
            "NEURALMEM_LLM_CONFLICT_RESOLUTION",
        )

        return cls(**overrides)

    def get_db_path(self) -> Path:
        p = Path(self.db_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        return p
