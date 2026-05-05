"""Workflow engine — DAG execution, node orchestration, state management."""
from __future__ import annotations

import logging
import time
import uuid
from typing import Any

from neuralmem.workflow.types import (
    Edge,
    ExecutionResult,
    ExecutionStatus,
    Node,
    NodeType,
    Trigger,
    Workflow,
)

_logger = logging.getLogger(__name__)


class WorkflowEngine:
    """Orchestrates workflow DAG execution with branching and loops."""

    def __init__(self, storage: Any | None = None) -> None:
        self._workflows: dict[str, Workflow] = {}
        self._triggers: list[Trigger] = []
        self._history: dict[str, list[ExecutionResult]] = {}
        self._storage = storage

    # ------------------------------------------------------------------ #
    # CRUD
    # ------------------------------------------------------------------ #
    def create_workflow(
        self,
        name: str,
        nodes: list[Node],
        edges: list[Edge],
        workflow_id: str | None = None,
    ) -> Workflow:
        """Create and register a new workflow."""
        wf = Workflow(
            id=workflow_id or str(uuid.uuid4())[:8],
            name=name,
            nodes=nodes,
            edges=edges,
        )
        self._workflows[wf.id] = wf
        _logger.info("Created workflow %s (%s) with %d nodes", wf.id, name, len(nodes))
        return wf

    def get_workflow(self, workflow_id: str) -> Workflow | None:
        return self._workflows.get(workflow_id)

    def list_workflows(self) -> list[Workflow]:
        return list(self._workflows.values())

    def delete_workflow(self, workflow_id: str) -> bool:
        if workflow_id in self._workflows:
            del self._workflows[workflow_id]
            self._history.pop(workflow_id, None)
            return True
        return False

    # ------------------------------------------------------------------ #
    # Triggers
    # ------------------------------------------------------------------ #
    def register_trigger(self, trigger: Trigger) -> None:
        """Register a trigger that can start a workflow."""
        self._triggers.append(trigger)
        _logger.info(
            "Registered trigger %s (%s) -> workflow %s",
            trigger.id,
            trigger.type.name,
            trigger.workflow_id,
        )

    def evaluate_triggers(
        self,
        event_type: Any,
        payload: dict[str, Any],
    ) -> list[tuple[str, dict[str, Any]]]:
        """Evaluate all triggers and return (workflow_id, context) pairs."""
        fired: list[tuple[str, dict[str, Any]]] = []
        for t in self._triggers:
            if t.match(event_type, payload):
                fired.append((t.workflow_id, payload))
        return fired

    # ------------------------------------------------------------------ #
    # Execution
    # ------------------------------------------------------------------ #
    def execute(
        self,
        workflow_id: str,
        context: dict[str, Any] | None = None,
    ) -> ExecutionResult:
        """Execute a workflow synchronously."""
        wf = self._workflows.get(workflow_id)
        if wf is None:
            return ExecutionResult(
                execution_id=str(uuid.uuid4())[:8],
                workflow_id=workflow_id,
                status=ExecutionStatus.FAILED,
                errors=[f"Workflow {workflow_id} not found"],
            )

        ctx = dict(context) if context else {}
        exec_id = str(uuid.uuid4())[:8]
        started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        t0 = time.perf_counter()

        result = ExecutionResult(
            execution_id=exec_id,
            workflow_id=workflow_id,
            status=ExecutionStatus.RUNNING,
            started_at=started,
        )

        node_map = wf.node_map()
        adj = wf.adjacency()
        visited: set[str] = set()
        outputs: dict[str, Any] = {}
        node_status: dict[str, ExecutionStatus] = {}
        errors: list[str] = []

        # Topological-ish execution: BFS from root nodes (no incoming edges)
        incoming = {n.id: 0 for n in wf.nodes}
        for e in wf.edges:
            incoming[e.to_id] = incoming.get(e.to_id, 0) + 1

        queue = [n_id for n_id, cnt in incoming.items() if cnt == 0]
        queue.sort()  # deterministic

        while queue:
            current_id = queue.pop(0)
            if current_id in visited:
                continue
            visited.add(current_id)

            node = node_map.get(current_id)
            if node is None:
                errors.append(f"Node {current_id} missing")
                node_status[current_id] = ExecutionStatus.FAILED
                continue

            # Execute node
            node_status[current_id] = ExecutionStatus.RUNNING
            try:
                out = self._execute_node(node, ctx)
                outputs[current_id] = out
                node_status[current_id] = ExecutionStatus.SUCCESS
                ctx[f"__node_{current_id}_output"] = out
            except Exception as exc:
                errors.append(f"Node {current_id} ({node.name}): {exc}")
                node_status[current_id] = ExecutionStatus.FAILED
                result.status = ExecutionStatus.FAILED

            # Determine next nodes
            next_ids = adj.get(current_id, [])
            for nxt in next_ids:
                # Check edge condition
                edge = next(
                    (e for e in wf.edges if e.from_id == current_id and e.to_id == nxt),
                    None,
                )
                if edge and edge.condition:
                    if not self._evaluate_condition(edge.condition, ctx):
                        continue
                if nxt not in visited:
                    queue.append(nxt)

        # Any unvisited nodes = orphaned / unreachable
        for n in wf.nodes:
            if n.id not in visited:
                node_status[n.id] = ExecutionStatus.CANCELLED

        if result.status != ExecutionStatus.FAILED:
            result.status = ExecutionStatus.SUCCESS

        result.outputs = outputs
        result.errors = errors
        result.node_status = node_status
        result.duration_ms = round((time.perf_counter() - t0) * 1000, 2)
        result.finished_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

        self._history.setdefault(workflow_id, []).append(result)
        return result

    # ------------------------------------------------------------------ #
    # Node execution
    # ------------------------------------------------------------------ #
    def _execute_node(self, node: Node, context: dict[str, Any]) -> Any:
        """Execute a single node."""
        if node.handler:
            return node.handler(context, node.config)

        # Built-in handlers by type
        if node.type == NodeType.ACTION:
            return self._default_action(context, node.config)
        if node.type == NodeType.CONDITION:
            return self._evaluate_condition(node.config.get("expression", "true"), context)
        if node.type == NodeType.MCP_CALL:
            return {"mcp_tool": node.config.get("tool"), "params": node.config.get("params", {})}
        if node.type == NodeType.WAIT:
            delay = node.config.get("seconds", 0)
            if delay:
                time.sleep(min(delay, 5))  # cap at 5s for safety
            return {"waited_seconds": delay}
        if node.type == NodeType.PARALLEL:
            # Return config for parallel branches; actual parallel handled by executor
            return {"parallel_branches": node.config.get("branches", [])}
        if node.type == NodeType.LOOP:
            iterations = node.config.get("iterations", 1)
            return {"loop_iterations": iterations}

        return None

    @staticmethod
    def _default_action(context: dict[str, Any], config: dict[str, Any]) -> Any:
        """Default action: return config as output."""
        return {"action": config.get("action", "noop"), "context_keys": list(context.keys())}

    @staticmethod
    def _evaluate_condition(expression: str, context: dict[str, Any]) -> bool:
        """Evaluate a simple condition expression against context."""
        if expression.lower() in ("true", "1", "yes"):
            return True
        if expression.lower() in ("false", "0", "no"):
            return False
        # Simple key existence check: "has:foo"
        if expression.startswith("has:"):
            return expression[4:] in context
        # Simple comparison: "__node_n1_output == success"
        try:
            # Very limited eval — only allow context key lookup
            safe = {k: v for k, v in context.items() if k.startswith("__node_")}
            return bool(eval(expression, {"__builtins__": {}}, safe))  # noqa: S307
        except Exception:
            return False

    # ------------------------------------------------------------------ #
    # History
    # ------------------------------------------------------------------ #
    def get_execution_history(self, workflow_id: str) -> list[ExecutionResult]:
        return list(self._history.get(workflow_id, []))

    def get_last_execution(self, workflow_id: str) -> ExecutionResult | None:
        hist = self._history.get(workflow_id, [])
        return hist[-1] if hist else None
