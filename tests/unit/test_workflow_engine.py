"""Tests for NeuralMem workflow engine."""
from __future__ import annotations

import pytest

from neuralmem.workflow.engine import WorkflowEngine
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


class TestWorkflowEngine:
    def test_create_workflow(self):
        engine = WorkflowEngine()
        wf = engine.create_workflow(
            name="test",
            nodes=[Node(id="a", type=NodeType.ACTION, name="start")],
            edges=[],
        )
        assert wf.name == "test"
        assert len(wf.nodes) == 1
        assert wf.id in engine._workflows

    def test_get_workflow(self):
        engine = WorkflowEngine()
        wf = engine.create_workflow("test", [Node(id="a", type=NodeType.ACTION)], [])
        assert engine.get_workflow(wf.id) == wf
        assert engine.get_workflow("missing") is None

    def test_list_workflows(self):
        engine = WorkflowEngine()
        engine.create_workflow("a", [Node(id="a", type=NodeType.ACTION)], [])
        engine.create_workflow("b", [Node(id="b", type=NodeType.ACTION)], [])
        assert len(engine.list_workflows()) == 2

    def test_delete_workflow(self):
        engine = WorkflowEngine()
        wf = engine.create_workflow("test", [Node(id="a", type=NodeType.ACTION)], [])
        assert engine.delete_workflow(wf.id) is True
        assert engine.get_workflow(wf.id) is None
        assert engine.delete_workflow("missing") is False

    def test_execute_linear_workflow(self):
        engine = WorkflowEngine()
        wf = engine.create_workflow(
            name="linear",
            nodes=[
                Node(id="a", type=NodeType.ACTION, name="step1"),
                Node(id="b", type=NodeType.ACTION, name="step2"),
            ],
            edges=[Edge(from_id="a", to_id="b")],
        )
        result = engine.execute(wf.id)
        assert result.status == ExecutionStatus.SUCCESS
        assert "a" in result.outputs
        assert "b" in result.outputs
        assert result.duration_ms >= 0

    def test_execute_with_condition_true(self):
        engine = WorkflowEngine()
        wf = engine.create_workflow(
            name="branch",
            nodes=[
                Node(id="a", type=NodeType.ACTION, name="start"),
                Node(id="b", type=NodeType.ACTION, name="branch_true"),
            ],
            edges=[Edge(from_id="a", to_id="b", condition="true")],
        )
        result = engine.execute(wf.id)
        assert result.status == ExecutionStatus.SUCCESS
        assert "b" in result.outputs

    def test_execute_with_condition_false(self):
        engine = WorkflowEngine()
        wf = engine.create_workflow(
            name="branch",
            nodes=[
                Node(id="a", type=NodeType.ACTION, name="start"),
                Node(id="b", type=NodeType.ACTION, name="branch_false"),
            ],
            edges=[Edge(from_id="a", to_id="b", condition="false")],
        )
        result = engine.execute(wf.id)
        assert result.status == ExecutionStatus.SUCCESS
        assert "b" not in result.outputs
        assert result.node_status["b"] == ExecutionStatus.CANCELLED

    def test_execute_missing_workflow(self):
        engine = WorkflowEngine()
        result = engine.execute("missing")
        assert result.status == ExecutionStatus.FAILED
        assert any("not found" in e for e in result.errors)

    def test_execute_node_failure(self):
        def bad_handler(_ctx, _cfg):
            raise RuntimeError("boom")

        engine = WorkflowEngine()
        wf = engine.create_workflow(
            name="fail",
            nodes=[Node(id="a", type=NodeType.ACTION, name="bad", handler=bad_handler)],
            edges=[],
        )
        result = engine.execute(wf.id)
        assert result.status == ExecutionStatus.FAILED
        assert any("boom" in e for e in result.errors)
        assert result.node_status["a"] == ExecutionStatus.FAILED

    def test_register_trigger(self):
        engine = WorkflowEngine()
        t = Trigger(id="t1", type=TriggerType.MEMORY_CREATED, workflow_id="wf1")
        engine.register_trigger(t)
        assert len(engine._triggers) == 1

    def test_evaluate_triggers(self):
        engine = WorkflowEngine()
        engine.register_trigger(
            Trigger(id="t1", type=TriggerType.MEMORY_CREATED, workflow_id="wf1")
        )
        fired = engine.evaluate_triggers(TriggerType.MEMORY_CREATED, {"content": "hello"})
        assert len(fired) == 1
        assert fired[0][0] == "wf1"

    def test_evaluate_triggers_no_match(self):
        engine = WorkflowEngine()
        engine.register_trigger(
            Trigger(id="t1", type=TriggerType.MEMORY_CREATED, workflow_id="wf1")
        )
        fired = engine.evaluate_triggers(TriggerType.QUERY_EXECUTED, {"query": "hello"})
        assert len(fired) == 0

    def test_execution_history(self):
        engine = WorkflowEngine()
        wf = engine.create_workflow(
            name="hist",
            nodes=[Node(id="a", type=NodeType.ACTION)],
            edges=[],
        )
        engine.execute(wf.id)
        engine.execute(wf.id)
        hist = engine.get_execution_history(wf.id)
        assert len(hist) == 2
        assert engine.get_last_execution(wf.id) == hist[-1]

    def test_to_dict(self):
        result = ExecutionResult(
            execution_id="e1",
            workflow_id="w1",
            status=ExecutionStatus.SUCCESS,
        )
        d = result.to_dict()
        assert d["execution_id"] == "e1"
        assert d["status"] == "SUCCESS"
