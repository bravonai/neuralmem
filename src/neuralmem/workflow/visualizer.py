"""Workflow visualizer — DAG export to dict, Mermaid, JSON."""
from __future__ import annotations

import json
from typing import Any

from neuralmem.workflow.types import ExecutionResult, ExecutionStatus, NodeType, Workflow


class WorkflowVisualizer:
    """Visualizes workflows as DAGs with execution status overlay."""

    # ------------------------------------------------------------------ #
    # Dict / JSON
    # ------------------------------------------------------------------ #
    @staticmethod
    def to_dict(workflow: Workflow) -> dict[str, Any]:
        """Export workflow as adjacency list with node metadata."""
        return {
            "id": workflow.id,
            "name": workflow.name,
            "nodes": [
                {
                    "id": n.id,
                    "type": n.type.name,
                    "name": n.name,
                    "config": n.config,
                }
                for n in workflow.nodes
            ],
            "edges": [
                {
                    "from": e.from_id,
                    "to": e.to_id,
                    "condition": e.condition,
                }
                for e in workflow.edges
            ],
            "adjacency": workflow.adjacency(),
            "metadata": workflow.metadata,
        }

    @staticmethod
    def to_json(workflow: Workflow, indent: int = 2) -> str:
        """Serialize workflow to JSON string."""
        return json.dumps(WorkflowVisualizer.to_dict(workflow), indent=indent, default=str)

    # ------------------------------------------------------------------ #
    # Mermaid
    # ------------------------------------------------------------------ #
    MERMAID_SHAPES: dict[NodeType, tuple[str, str]] = {
        NodeType.ACTION: ("[", "]"),
        NodeType.CONDITION: ("{", "}"),
        NodeType.LOOP: (("((", "))")),
        NodeType.MCP_CALL: ("[/", "/]"),
        NodeType.WAIT: ("(", ")"),
        NodeType.PARALLEL: ("[[", "]]"),
    }

    @classmethod
    def to_mermaid(cls, workflow: Workflow) -> str:
        """Generate Mermaid flowchart syntax for the workflow."""
        lines = ["flowchart TD"]
        node_map = workflow.node_map()

        for n in workflow.nodes:
            left, right = cls.MERMAID_SHAPES.get(n.type, ("[", "]"))
            safe_name = n.name.replace("[", "(").replace("]", ")") or n.id
            lines.append(f"    {n.id}{left}{safe_name}{right}")

        for e in workflow.edges:
            label = f"|{e.condition}|" if e.condition else ""
            lines.append(f"    {e.from_id} -->{label} {e.to_id}")

        return "\n".join(lines)

    # ------------------------------------------------------------------ #
    # Execution status overlay
    # ------------------------------------------------------------------ #
    @classmethod
    def execution_status(
        cls,
        workflow: Workflow,
        results: list[ExecutionResult],
    ) -> dict[str, Any]:
        """Return color-coded status per node from execution results."""
        if not results:
            return {
                "workflow_id": workflow.id,
                "nodes": [
                    {"id": n.id, "status": "UNKNOWN", "color": "grey"}
                    for n in workflow.nodes
                ],
            }

        latest = results[-1]
        status_colors = {
            ExecutionStatus.SUCCESS: "green",
            ExecutionStatus.FAILED: "red",
            ExecutionStatus.RUNNING: "blue",
            ExecutionStatus.PENDING: "yellow",
            ExecutionStatus.CANCELLED: "grey",
        }

        return {
            "workflow_id": workflow.id,
            "execution_id": latest.execution_id,
            "overall_status": latest.status.name,
            "duration_ms": latest.duration_ms,
            "nodes": [
                {
                    "id": n.id,
                    "status": latest.node_status.get(n.id, ExecutionStatus.PENDING).name,
                    "color": status_colors.get(
                        latest.node_status.get(n.id, ExecutionStatus.PENDING),
                        "grey",
                    ),
                }
                for n in workflow.nodes
            ],
        }
