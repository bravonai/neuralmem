"""Tests for workflow async executor."""
from __future__ import annotations

import asyncio

import pytest

from neuralmem.workflow.executor import AsyncExecutor
from neuralmem.workflow.types import ExecutionResult, ExecutionStatus, Node, NodeType, Workflow, Edge


class TestAsyncExecutor:
    @pytest.mark.asyncio
    async def test_submit_coroutine(self):
        async def task():
            return 42

        executor = AsyncExecutor()
        result = await executor.submit(task)
        assert result == 42

    @pytest.mark.asyncio
    async def test_submit_sync_function(self):
        def task():
            return 42

        executor = AsyncExecutor()
        result = await executor.submit(task)
        assert result == 42

    @pytest.mark.asyncio
    async def test_execute_dag_linear(self):
        wf = Workflow(
            id="test",
            name="linear",
            nodes=[
                Node(id="a", type=NodeType.ACTION, name="step1"),
                Node(id="b", type=NodeType.ACTION, name="step2"),
            ],
            edges=[Edge(from_id="a", to_id="b")],
        )
        executor = AsyncExecutor()
        result = await executor.execute_dag(wf)
        assert result.status == ExecutionStatus.SUCCESS
        assert "a" in result.outputs
        assert "b" in result.outputs

    @pytest.mark.asyncio
    async def test_execute_dag_with_handler(self):
        def handler(ctx, cfg):
            return {"handled": True}

        wf = Workflow(
            id="test",
            name="with_handler",
            nodes=[Node(id="a", type=NodeType.ACTION, name="h", handler=handler)],
            edges=[],
        )
        executor = AsyncExecutor()
        result = await executor.execute_dag(wf)
        assert result.status == ExecutionStatus.SUCCESS
        assert result.outputs["a"]["handled"] is True

    @pytest.mark.asyncio
    async def test_execute_dag_failure(self):
        def bad_handler(_ctx, _cfg):
            raise RuntimeError("boom")

        wf = Workflow(
            id="test",
            name="fail",
            nodes=[Node(id="a", type=NodeType.ACTION, name="bad", handler=bad_handler)],
            edges=[],
        )
        executor = AsyncExecutor()
        result = await executor.execute_dag(wf)
        assert result.status == ExecutionStatus.FAILED
        assert any("boom" in e for e in result.errors)

    @pytest.mark.asyncio
    async def test_execute_dag_missing_workflow(self):
        wf = Workflow(id="empty", name="empty", nodes=[], edges=[])
        executor = AsyncExecutor()
        result = await executor.execute_dag(wf)
        assert result.status == ExecutionStatus.SUCCESS

    @pytest.mark.asyncio
    async def test_retry_policy(self):
        call_count = 0

        def flaky_handler(_ctx, _cfg):
            nonlocal call_count
            call_count += 1
            if call_count < 3:
                raise RuntimeError("flaky")
            return {"ok": True}

        wf = Workflow(
            id="test",
            name="retry",
            nodes=[Node(id="a", type=NodeType.ACTION, name="flaky", handler=flaky_handler)],
            edges=[],
        )
        executor = AsyncExecutor(retry_policy={"max_retries": 3, "backoff": 0.01})
        result = await executor.execute_dag(wf)
        assert result.status == ExecutionStatus.SUCCESS
        assert call_count == 3

    @pytest.mark.asyncio
    async def test_cancel_execution(self):
        executor = AsyncExecutor()
        # No running tasks, should return False
        assert executor.cancel_execution("nonexistent") is False
