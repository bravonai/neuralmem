"""Tests for workflow visualizer."""
from __future__ import annotations

import json

import pytest

from neuralmem.workflow.types import ExecutionResult, ExecutionStatus, Node, NodeType, Workflow, Edge
from neuralmem.workflow.visualizer import WorkflowVisualizer


class TestWorkflowVisualizer:
    def test_to_dict(self):
        wf = Workflow(
            id="test",
            name="Test",
            nodes=[Node(id="a", type=NodeType.ACTION, name="Start")],
            edges=[],
        )
        d = WorkflowVisualizer.to_dict(wf)
        assert d["id"] == "test"
        assert d["name"] == "Test"
        assert len(d["nodes"]) == 1
        assert d["nodes"][0]["id"] == "a"

    def test_to_json(self):
        wf = Workflow(
            id="test",
            name="Test",
            nodes=[Node(id="a", type=NodeType.ACTION)],
            edges=[],
        )
        j = WorkflowVisualizer.to_json(wf)
        parsed = json.loads(j)
        assert parsed["id"] == "test"

    def test_to_mermaid(self):
        wf = Workflow(
            id="test",
            name="Test",
            nodes=[
                Node(id="a", type=NodeType.ACTION, name="Start"),
                Node(id="b", type=NodeType.CONDITION, name="Check"),
                Node(id="c", type=NodeType.LOOP, name="Loop"),
                Node(id="d", type=NodeType.MCP_CALL, name="Call"),
            ],
            edges=[
                Edge(from_id="a", to_id="b"),
                Edge(from_id="b", to_id="c", condition="yes"),
                Edge(from_id="c", to_id="d"),
            ],
        )
        mermaid = WorkflowVisualizer.to_mermaid(wf)
        assert "flowchart TD" in mermaid
        assert "a[Start]" in mermaid
        assert "b{Check}" in mermaid
        assert "c((Loop))" in mermaid
        assert "d[/Call/]" in mermaid
        assert "a --> b" in mermaid
        assert "b -->|yes| c" in mermaid

    def test_execution_status_no_results(self):
        wf = Workflow(
            id="test",
            name="Test",
            nodes=[Node(id="a", type=NodeType.ACTION)],
            edges=[],
        )
        status = WorkflowVisualizer.execution_status(wf, [])
        assert status["workflow_id"] == "test"
        assert status["nodes"][0]["status"] == "UNKNOWN"

    def test_execution_status_with_results(self):
        wf = Workflow(
            id="test",
            name="Test",
            nodes=[
                Node(id="a", type=NodeType.ACTION),
                Node(id="b", type=NodeType.ACTION),
            ],
            edges=[{"from_id": "a", "to_id": "b"}],
        )
        result = ExecutionResult(
            execution_id="e1",
            workflow_id="test",
            status=ExecutionStatus.SUCCESS,
            node_status={"a": ExecutionStatus.SUCCESS, "b": ExecutionStatus.FAILED},
        )
        status = WorkflowVisualizer.execution_status(wf, [result])
        assert status["overall_status"] == "SUCCESS"
        assert status["nodes"][0]["color"] == "green"
        assert status["nodes"][1]["color"] == "red"
