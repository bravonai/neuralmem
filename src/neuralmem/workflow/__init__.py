"""Workflow automation for NeuralMem V2.6 — AI-native agent orchestration."""
from neuralmem.workflow.engine import WorkflowEngine
from neuralmem.workflow.executor import AsyncExecutor
from neuralmem.workflow.mcp_router import MCPActionRouter
from neuralmem.workflow.templates import WorkflowTemplateManager
from neuralmem.workflow.triggers import (
    TriggerRegistry,
    memory_created_trigger,
    memory_updated_trigger,
    query_trigger,
    scheduled_trigger,
    webhook_trigger,
)
from neuralmem.workflow.types import (
    Edge,
    ExecutionResult,
    ExecutionStatus,
    Node,
    NodeType,
    Trigger,
    TriggerType,
    Workflow,
)
from neuralmem.workflow.visualizer import WorkflowVisualizer

__all__ = [
    "AsyncExecutor",
    "Edge",
    "ExecutionResult",
    "ExecutionStatus",
    "MCPActionRouter",
    "Node",
    "NodeType",
    "Trigger",
    "TriggerRegistry",
    "TriggerType",
    "Workflow",
    "WorkflowEngine",
    "WorkflowTemplateManager",
    "WorkflowVisualizer",
    "memory_created_trigger",
    "memory_updated_trigger",
    "query_trigger",
    "scheduled_trigger",
    "webhook_trigger",
]
