"""Trigger registry — memory events, queries, schedules, webhooks."""
from __future__ import annotations

import logging
import re
from typing import Any

from neuralmem.workflow.types import Trigger, TriggerType

_logger = logging.getLogger(__name__)


class TriggerRegistry:
    """Registers and evaluates workflow triggers."""

    def __init__(self) -> None:
        self._triggers: list[Trigger] = []

    def register(self, trigger: Trigger) -> None:
        """Register a trigger."""
        self._triggers.append(trigger)
        _logger.info("Registered trigger %s -> workflow %s", trigger.id, trigger.workflow_id)

    def unregister(self, trigger_id: str) -> bool:
        """Remove a trigger by ID."""
        before = len(self._triggers)
        self._triggers = [t for t in self._triggers if t.id != trigger_id]
        return len(self._triggers) < before

    def evaluate(
        self,
        event_type: TriggerType,
        payload: dict[str, Any],
    ) -> list[tuple[str, dict[str, Any]]]:
        """Evaluate all triggers for an event. Returns (workflow_id, context) pairs."""
        fired: list[tuple[str, dict[str, Any]]] = []
        for t in self._triggers:
            if t.match(event_type, payload):
                fired.append((t.workflow_id, payload))
        return fired

    def list_for_workflow(self, workflow_id: str) -> list[Trigger]:
        return [t for t in self._triggers if t.workflow_id == workflow_id]

    def clear(self) -> None:
        self._triggers.clear()


# ------------------------------------------------------------------ #
# Convenience constructors
# ------------------------------------------------------------------ #
def memory_created_trigger(
    workflow_id: str,
    content_pattern: str | None = None,
    trigger_id: str | None = None,
) -> Trigger:
    """Create a trigger that fires when a memory is created."""
    config: dict[str, Any] = {}
    if content_pattern:
        config["filter_content"] = lambda c: bool(re.search(content_pattern, str(c)))
    return Trigger(
        id=trigger_id or f"mem-create-{workflow_id[:4]}",
        type=TriggerType.MEMORY_CREATED,
        workflow_id=workflow_id,
        config=config,
    )


def memory_updated_trigger(
    workflow_id: str,
    trigger_id: str | None = None,
) -> Trigger:
    return Trigger(
        id=trigger_id or f"mem-update-{workflow_id[:4]}",
        type=TriggerType.MEMORY_UPDATED,
        workflow_id=workflow_id,
    )


def query_trigger(
    workflow_id: str,
    query_pattern: str | None = None,
    trigger_id: str | None = None,
) -> Trigger:
    """Create a trigger that fires on recall() queries matching a pattern."""
    config: dict[str, Any] = {}
    if query_pattern:
        config["filter_query"] = lambda q: bool(re.search(query_pattern, str(q)))
    return Trigger(
        id=trigger_id or f"query-{workflow_id[:4]}",
        type=TriggerType.QUERY_EXECUTED,
        workflow_id=workflow_id,
        config=config,
    )


def scheduled_trigger(
    workflow_id: str,
    interval_seconds: int = 3600,
    trigger_id: str | None = None,
) -> Trigger:
    """Create a simple interval-based scheduled trigger."""
    return Trigger(
        id=trigger_id or f"sched-{workflow_id[:4]}",
        type=TriggerType.SCHEDULED,
        workflow_id=workflow_id,
        config={"interval_seconds": interval_seconds},
    )


def webhook_trigger(
    workflow_id: str,
    payload_key: str | None = None,
    expected_value: Any = None,
    trigger_id: str | None = None,
) -> Trigger:
    """Create a trigger that fires on webhook payload match."""
    config: dict[str, Any] = {}
    if payload_key is not None:
        config[f"filter_{payload_key}"] = expected_value
    return Trigger(
        id=trigger_id or f"hook-{workflow_id[:4]}",
        type=TriggerType.WEBHOOK,
        workflow_id=workflow_id,
        config=config,
    )
