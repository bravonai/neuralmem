"""NeuralMem — Memory as Infrastructure. Local-first, MCP-native agent memory."""
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _pkg_version

from neuralmem.core.config import NeuralMemConfig
from neuralmem.core.memory import NeuralMem
from neuralmem.core.types import (
    Entity,
    Memory,
    MemoryScope,
    MemoryType,
    Relation,
    SearchResult,
    SessionLayer,
)
from neuralmem.export.mif import MIFExporter

# 版本号唯一来源: pyproject.toml. 不再硬编码字面量。
try:
    __version__ = _pkg_version("neuralmem")
except PackageNotFoundError:
    # 源码模式 (未 pip install) fallback
    __version__ = "0.0.0+dev"

__all__ = [
    "NeuralMem",
    "Memory",
    "MemoryType",
    "MemoryScope",
    "SessionLayer",
    "Entity",
    "Relation",
    "SearchResult",
    "MIFExporter",
    "NeuralMemConfig",
    "__version__",
]
