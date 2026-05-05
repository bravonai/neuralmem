"""Workflow automation types for NeuralMem V2.6 — AI-native agent orchestration."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any, Callable


class NodeType(Enum):
    """Types of workflow nodes."""
    ACTION = auto()
    CONDITION = auto()
    LOOP = auto()
    MCP_CALL = auto()
    WAIT = auto()
    PARALLEL = auto()


class TriggerType(Enum):
    """Types of workflow triggers."""
    MEMORY_CREATED = auto()
    MEMORY_UPDATED = auto()
    QUERY_EXECUTED = auto()
    SCHEDULED = auto()
    WEBHOOK = auto()


class ExecutionStatus(Enum):
    """Execution status for workflow runs."""
    PENDING = auto()
    RUNNING = auto()
    SUCCESS = auto()
    FAILED = auto()
    CANCELLED = auto()


@dataclass(frozen=True)
class Node:
    """A single node in a workflow DAG."""
    id: str
    type: NodeType
    name: str = ""
    config: dict[str, Any] = field(default_factory=dict)
    handler: Callable | None = None


@dataclass(frozen=True)
class Edge:
    """Directed edge between two nodes."""
    from_id: str
    to_id: str
    condition: str | None = None  # optional condition label for branching


@dataclass
class Workflow:
    """A workflow is a DAG of nodes and edges."""
    id: str
    name: str
    nodes: list[Node]
    edges: list[Edge]
    triggers: list[Trigger] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def node_map(self) -> dict[str, Node]:
        return {n.id: n for n in self.nodes}

    def adjacency(self) -> dict[str, list[str]]:
        graph: dict[str, list[str]] = {n.id: [] for n in self.nodes}
        for e in self.edges:
            graph.setdefault(e.from_id, []).append(e.to_id)
        return graph


@dataclass
class Trigger:
    """Trigger that can start a workflow."""
    id: str
    type: TriggerType
    workflow_id: str
    config: dict[str, Any] = field(default_factory=dict)
    enabled: bool = True

    def match(self, event_type: TriggerType, payload: dict[str, Any]) -> bool:
        """Evaluate whether this trigger fires for the given event."""
        if not self.enabled or self.type != event_type:
            return False
        # Simple config-based filtering
        for key, expected in self.config.items():
            if key.startswith("filter_"):
                actual = payload.get(key[7:])
                if callable(expected):
                    if not expected(actual):
                        return False
                elif actual != expected:
                    return False
        return True


@dataclass
class ExecutionResult:
    """Result of a single workflow execution."""
    execution_id: str
    workflow_id: str
    status: ExecutionStatus
    outputs: dict[str, Any] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    node_status: dict[str, ExecutionStatus] = field(default_factory=dict)
    duration_ms: float = 0.0
    started_at: str = ""
    finished_at: str = ""

    @property
    def success(self) -> bool:
        return self.status == ExecutionStatus.SUCCESS

    def to_dict(self) -> dict[str, Any]:
        return {
            "execution_id": self.execution_id,
            "workflow_id": self.workflow_id,
            "status": self.status.name,
            "outputs": self.outputs,
            "errors": self.errors,
            "node_status": {k: v.name for k, v in self.node_status.items()},
            "duration_ms": self.duration_ms,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
        }
