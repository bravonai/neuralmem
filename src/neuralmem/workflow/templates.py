"""Workflow templates — preset workflows for common automation patterns."""
from __future__ import annotations

from typing import Any

from neuralmem.workflow.types import Edge, Node, NodeType, Workflow


class WorkflowTemplateManager:
    """Manages built-in and custom workflow templates."""

    def __init__(self) -> None:
        self._custom: dict[str, Workflow] = {}

    # ------------------------------------------------------------------ #
    # Built-in presets
    # ------------------------------------------------------------------ #
    BUILTIN_TEMPLATES: dict[str, dict[str, Any]] = {
        "auto_summarize": {
            "name": "Auto Summarize",
            "description": "On memory created -> summarize -> save summary",
            "nodes": [
                {"id": "trigger", "type": NodeType.ACTION, "name": "On Memory Created", "config": {"action": "trigger"}},
                {"id": "summarize", "type": NodeType.ACTION, "name": "Summarize Content", "config": {"action": "summarize"}},
                {"id": "save", "type": NodeType.ACTION, "name": "Save Summary", "config": {"action": "save_memory"}},
            ],
            "edges": [
                {"from_id": "trigger", "to_id": "summarize"},
                {"from_id": "summarize", "to_id": "save"},
            ],
        },
        "daily_digest": {
            "name": "Daily Digest",
            "description": "Scheduled daily -> query recent -> format -> send",
            "nodes": [
                {"id": "sched", "type": NodeType.ACTION, "name": "Daily Schedule", "config": {"action": "schedule"}},
                {"id": "query", "type": NodeType.ACTION, "name": "Query Recent", "config": {"action": "query_recent"}},
                {"id": "format", "type": NodeType.ACTION, "name": "Format Digest", "config": {"action": "format"}},
                {"id": "send", "type": NodeType.ACTION, "name": "Send Digest", "config": {"action": "send"}},
            ],
            "edges": [
                {"from_id": "sched", "to_id": "query"},
                {"from_id": "query", "to_id": "format"},
                {"from_id": "format", "to_id": "send"},
            ],
        },
        "smart_tag": {
            "name": "Smart Tag",
            "description": "On memory created -> extract tags -> update memory",
            "nodes": [
                {"id": "trigger", "type": NodeType.ACTION, "name": "On Memory Created", "config": {"action": "trigger"}},
                {"id": "extract", "type": NodeType.ACTION, "name": "Extract Tags", "config": {"action": "extract_tags"}},
                {"id": "update", "type": NodeType.ACTION, "name": "Update Memory", "config": {"action": "update_memory"}},
            ],
            "edges": [
                {"from_id": "trigger", "to_id": "extract"},
                {"from_id": "extract", "to_id": "update"},
            ],
        },
        "backup_sync": {
            "name": "Backup Sync",
            "description": "Scheduled hourly -> export memories -> upload to S3",
            "nodes": [
                {"id": "sched", "type": NodeType.ACTION, "name": "Hourly Schedule", "config": {"action": "schedule"}},
                {"id": "export", "type": NodeType.ACTION, "name": "Export Memories", "config": {"action": "export"}},
                {"id": "upload", "type": NodeType.MCP_CALL, "name": "Upload to S3", "config": {"tool": "s3_upload"}},
            ],
            "edges": [
                {"from_id": "sched", "to_id": "export"},
                {"from_id": "export", "to_id": "upload"},
            ],
        },
        "mcp_notify": {
            "name": "MCP Notify",
            "description": "On memory created -> route to MCP tool -> execute",
            "nodes": [
                {"id": "trigger", "type": NodeType.ACTION, "name": "On Memory Created", "config": {"action": "trigger"}},
                {"id": "route", "type": NodeType.MCP_CALL, "name": "Route to MCP", "config": {"tool": "notify"}},
                {"id": "confirm", "type": NodeType.ACTION, "name": "Confirm", "config": {"action": "confirm"}},
            ],
            "edges": [
                {"from_id": "trigger", "to_id": "route"},
                {"from_id": "route", "to_id": "confirm"},
            ],
        },
    }

    def load_template(self, template_id: str, params: dict[str, Any] | None = None) -> Workflow:
        """Instantiate a built-in or custom template."""
        if template_id in self._custom:
            return self._custom[template_id]

        spec = self.BUILTIN_TEMPLATES.get(template_id)
        if not spec:
            raise ValueError(f"Template {template_id} not found")

        nodes = [
            Node(
                id=n["id"],
                type=n["type"],
                name=n["name"],
                config=self._fill(n["config"], params),
            )
            for n in spec["nodes"]
        ]
        edges = [Edge(from_id=e["from_id"], to_id=e["to_id"]) for e in spec["edges"]]

        return Workflow(
            id=template_id,
            name=spec["name"],
            nodes=nodes,
            edges=edges,
            metadata={"description": spec["description"], "params": params or {}},
        )

    def register_custom(self, template_id: str, workflow: Workflow) -> None:
        """Register a user-defined template."""
        self._custom[template_id] = workflow

    def list_templates(self) -> list[dict[str, Any]]:
        """List all available templates with metadata."""
        built_ins = [
            {
                "id": tid,
                "name": spec["name"],
                "description": spec["description"],
                "builtin": True,
            }
            for tid, spec in self.BUILTIN_TEMPLATES.items()
        ]
        customs = [
            {
                "id": tid,
                "name": wf.name,
                "description": wf.metadata.get("description", ""),
                "builtin": False,
            }
            for tid, wf in self._custom.items()
        ]
        return built_ins + customs

    # ------------------------------------------------------------------ #
    # Helpers
    # ------------------------------------------------------------------ #
    @staticmethod
    def _fill(config: dict[str, Any], params: dict[str, Any] | None) -> dict[str, Any]:
        """Replace {key} placeholders in config values."""
        if not params:
            return config
        filled: dict[str, Any] = {}
        for k, v in config.items():
            if isinstance(v, str):
                for pk, pv in params.items():
                    v = v.replace(f"{{{pk}}}", str(pv))
            filled[k] = v
        return filled
