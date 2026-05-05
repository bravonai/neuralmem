"""Tests for workflow triggers."""
from __future__ import annotations

import pytest

from neuralmem.workflow.triggers import (
    TriggerRegistry,
    memory_created_trigger,
    memory_updated_trigger,
    query_trigger,
    scheduled_trigger,
    webhook_trigger,
)
from neuralmem.workflow.types import Trigger, TriggerType


class TestTriggerRegistry:
    def test_register_and_evaluate(self):
        reg = TriggerRegistry()
        t = Trigger(id="t1", type=TriggerType.MEMORY_CREATED, workflow_id="wf1")
        reg.register(t)
        fired = reg.evaluate(TriggerType.MEMORY_CREATED, {"content": "hello"})
        assert len(fired) == 1
        assert fired[0][0] == "wf1"

    def test_unregister(self):
        reg = TriggerRegistry()
        t = Trigger(id="t1", type=TriggerType.MEMORY_CREATED, workflow_id="wf1")
        reg.register(t)
        assert reg.unregister("t1") is True
        assert reg.unregister("t1") is False

    def test_evaluate_no_match(self):
        reg = TriggerRegistry()
        reg.register(Trigger(id="t1", type=TriggerType.MEMORY_CREATED, workflow_id="wf1"))
        fired = reg.evaluate(TriggerType.WEBHOOK, {"payload": "x"})
        assert len(fired) == 0

    def test_list_for_workflow(self):
        reg = TriggerRegistry()
        reg.register(Trigger(id="t1", type=TriggerType.MEMORY_CREATED, workflow_id="wf1"))
        reg.register(Trigger(id="t2", type=TriggerType.QUERY_EXECUTED, workflow_id="wf1"))
        reg.register(Trigger(id="t3", type=TriggerType.MEMORY_CREATED, workflow_id="wf2"))
        assert len(reg.list_for_workflow("wf1")) == 2
        assert len(reg.list_for_workflow("wf2")) == 1

    def test_clear(self):
        reg = TriggerRegistry()
        reg.register(Trigger(id="t1", type=TriggerType.MEMORY_CREATED, workflow_id="wf1"))
        reg.clear()
        assert len(reg._triggers) == 0


class TestConvenienceTriggers:
    def test_memory_created_trigger(self):
        t = memory_created_trigger("wf1", content_pattern="test")
        assert t.type == TriggerType.MEMORY_CREATED
        assert t.workflow_id == "wf1"
        assert t.match(TriggerType.MEMORY_CREATED, {"content": "this is a test"}) is True
        assert t.match(TriggerType.MEMORY_CREATED, {"content": "no match"}) is False

    def test_memory_updated_trigger(self):
        t = memory_updated_trigger("wf1")
        assert t.type == TriggerType.MEMORY_UPDATED
        assert t.match(TriggerType.MEMORY_UPDATED, {}) is True
        assert t.match(TriggerType.MEMORY_CREATED, {}) is False

    def test_query_trigger(self):
        t = query_trigger("wf1", query_pattern="summarize")
        assert t.type == TriggerType.QUERY_EXECUTED
        assert t.match(TriggerType.QUERY_EXECUTED, {"query": "summarize my day"}) is True
        assert t.match(TriggerType.QUERY_EXECUTED, {"query": "find something"}) is False

    def test_scheduled_trigger(self):
        t = scheduled_trigger("wf1", interval_seconds=3600)
        assert t.type == TriggerType.SCHEDULED
        assert t.config["interval_seconds"] == 3600

    def test_webhook_trigger(self):
        t = webhook_trigger("wf1", payload_key="event", expected_value="push")
        assert t.type == TriggerType.WEBHOOK
        assert t.match(TriggerType.WEBHOOK, {"event": "push"}) is True
        assert t.match(TriggerType.WEBHOOK, {"event": "pull"}) is False

    def test_disabled_trigger(self):
        t = Trigger(id="t1", type=TriggerType.MEMORY_CREATED, workflow_id="wf1", enabled=False)
        assert t.match(TriggerType.MEMORY_CREATED, {"content": "hello"}) is False
