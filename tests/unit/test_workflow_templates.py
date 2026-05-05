"""Tests for workflow templates."""
from __future__ import annotations

import pytest

from neuralmem.workflow.templates import WorkflowTemplateManager
from neuralmem.workflow.types import NodeType


class TestWorkflowTemplateManager:
    def test_load_builtin_auto_summarize(self):
        mgr = WorkflowTemplateManager()
        wf = mgr.load_template("auto_summarize")
        assert wf.name == "Auto Summarize"
        assert len(wf.nodes) == 3
        assert wf.nodes[0].type == NodeType.ACTION

    def test_load_builtin_daily_digest(self):
        mgr = WorkflowTemplateManager()
        wf = mgr.load_template("daily_digest")
        assert wf.name == "Daily Digest"
        assert len(wf.nodes) == 4

    def test_load_builtin_smart_tag(self):
        mgr = WorkflowTemplateManager()
        wf = mgr.load_template("smart_tag")
        assert wf.name == "Smart Tag"

    def test_load_builtin_backup_sync(self):
        mgr = WorkflowTemplateManager()
        wf = mgr.load_template("backup_sync")
        assert wf.name == "Backup Sync"
        assert any(n.type == NodeType.MCP_CALL for n in wf.nodes)

    def test_load_builtin_mcp_notify(self):
        mgr = WorkflowTemplateManager()
        wf = mgr.load_template("mcp_notify")
        assert wf.name == "MCP Notify"

    def test_load_missing_template(self):
        mgr = WorkflowTemplateManager()
        with pytest.raises(ValueError, match="not found"):
            mgr.load_template("missing")

    def test_register_custom(self):
        mgr = WorkflowTemplateManager()
        wf = mgr.load_template("auto_summarize")
        mgr.register_custom("my_custom", wf)
        loaded = mgr.load_template("my_custom")
        assert loaded.name == "Auto Summarize"

    def test_list_templates(self):
        mgr = WorkflowTemplateManager()
        templates = mgr.list_templates()
        assert len(templates) >= 5
        assert all("id" in t and "name" in t for t in templates)

    def test_fill_placeholders(self):
        mgr = WorkflowTemplateManager()
        config = {"action": "send_to_{channel}"}
        filled = mgr._fill(config, {"channel": "slack"})
        assert filled["action"] == "send_to_slack"

    def test_fill_no_params(self):
        mgr = WorkflowTemplateManager()
        config = {"action": "noop"}
        filled = mgr._fill(config, None)
        assert filled["action"] == "noop"
