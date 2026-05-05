"""Async executor with retry, timeout, and concurrency control."""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

from neuralmem.workflow.types import ExecutionResult, ExecutionStatus, Workflow

_logger = logging.getLogger(__name__)


class AsyncExecutor:
    """Executes workflows asynchronously with retry and concurrency limits."""

    def __init__(
        self,
        max_concurrent: int = 10,
        retry_policy: dict[str, Any] | None = None,
    ) -> None:
        self._max_concurrent = max_concurrent
        self._retry_policy = retry_policy or {"max_retries": 3, "backoff": 1.0}
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._running: dict[str, asyncio.Task] = {}

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #
    async def submit(
        self,
        task: Callable,
        *args: Any,
        **kwargs: Any,
    ) -> Any:
        """Submit a single callable under concurrency control."""
        async with self._semaphore:
            if asyncio.iscoroutinefunction(task):
                return await task(*args, **kwargs)
            loop = asyncio.get_running_loop()
            return await loop.run_in_executor(None, task, *args, **kwargs)

    async def execute_dag(
        self,
        workflow: Workflow,
        context: dict[str, Any] | None = None,
    ) -> ExecutionResult:
        """Execute a workflow DAG asynchronously."""
        ctx = dict(context) if context else {}
        exec_id = str(uuid.uuid4())[:8]
        started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        t0 = time.perf_counter()

        result = ExecutionResult(
            execution_id=exec_id,
            workflow_id=workflow.id,
            status=ExecutionStatus.RUNNING,
            started_at=started,
        )

        node_map = workflow.node_map()
        adj = workflow.adjacency()
        visited: set[str] = set()
        outputs: dict[str, Any] = {}
        node_status: dict[str, ExecutionStatus] = {}
        errors: list[str] = []

        # Build in-degree map
        incoming = {n.id: 0 for n in workflow.nodes}
        for e in workflow.edges:
            incoming[e.to_id] = incoming.get(e.to_id, 0) + 1

        # Start with root nodes
        ready = [n_id for n_id, cnt in incoming.items() if cnt == 0]
        ready.sort()

        while ready:
            current_id = ready.pop(0)
            if current_id in visited:
                continue
            visited.add(current_id)

            node = node_map.get(current_id)
            if node is None:
                errors.append(f"Node {current_id} missing")
                node_status[current_id] = ExecutionStatus.FAILED
                continue

            node_status[current_id] = ExecutionStatus.RUNNING
            try:
                out = await self._execute_node_async(node, ctx)
                outputs[current_id] = out
                node_status[current_id] = ExecutionStatus.SUCCESS
                ctx[f"__node_{current_id}_output"] = out
            except Exception as exc:
                errors.append(f"Node {current_id} ({node.name}): {exc}")
                node_status[current_id] = ExecutionStatus.FAILED
                result.status = ExecutionStatus.FAILED

            # Schedule next nodes
            for nxt in adj.get(current_id, []):
                edge = next(
                    (e for e in workflow.edges if e.from_id == current_id and e.to_id == nxt),
                    None,
                )
                if edge and edge.condition:
                    if not _evaluate_condition(edge.condition, ctx):
                        continue
                if nxt not in visited and nxt not in ready:
                    ready.append(nxt)

        # Mark orphaned nodes
        for n in workflow.nodes:
            if n.id not in visited:
                node_status[n.id] = ExecutionStatus.CANCELLED

        if result.status != ExecutionStatus.FAILED:
            result.status = ExecutionStatus.SUCCESS

        result.outputs = outputs
        result.errors = errors
        result.node_status = node_status
        result.duration_ms = round((time.perf_counter() - t0) * 1000, 2)
        result.finished_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        return result

    async def _execute_node_async(
        self,
        node: Any,
        context: dict[str, Any],
    ) -> Any:
        """Execute a node with retry support."""
        handler = node.handler
        if handler is None:
            # Fall back to simple config return for unknown types
            return {"node_type": node.type.name, "config": node.config}

        retries = self._retry_policy.get("max_retries", 3)
        backoff = self._retry_policy.get("backoff", 1.0)

        for attempt in range(retries + 1):
            try:
                if asyncio.iscoroutinefunction(handler):
                    return await handler(context, node.config)
                loop = asyncio.get_running_loop()
                return await loop.run_in_executor(None, handler, context, node.config)
            except Exception as exc:
                if attempt == retries:
                    raise
                wait = backoff * (2 ** attempt)
                _logger.warning("Node %s failed (attempt %d), retrying in %.1fs: %s", node.id, attempt + 1, wait, exc)
                await asyncio.sleep(wait)

        return None

    def cancel_execution(self, execution_id: str) -> bool:
        """Cancel a running execution by ID."""
        task = self._running.pop(execution_id, None)
        if task and not task.done():
            task.cancel()
            return True
        return False


# ------------------------------------------------------------------ #
# Helpers
# ------------------------------------------------------------------ #
def _evaluate_condition(expression: str, context: dict[str, Any]) -> bool:
    """Evaluate a simple condition expression."""
    if expression.lower() in ("true", "1", "yes"):
        return True
    if expression.lower() in ("false", "0", "no"):
        return False
    if expression.startswith("has:"):
        return expression[4:] in context
    try:
        safe = {k: v for k, v in context.items() if k.startswith("__node_")}
        return bool(eval(expression, {"__builtins__": {}}, safe))  # noqa: S307
    except Exception:
        return False
