"""Tests for WebhookConnector — signature verification, event processing, dedup."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from neuralmem.connectors.webhook import (
    HMACSHA256Verifier,
    SlackEventVerifier,
    WebhookConnector,
    WebhookEvent,
)


# ------------------------------------------------------------------
# Signature verifiers
# ------------------------------------------------------------------

class TestHMACSHA256Verifier:
    def test_valid_github_signature(self):
        verifier = HMACSHA256Verifier()
        secret = "my-secret"
        body = '{"action":"opened"}'
        import hashlib, hmac

        expected = hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()
        assert verifier.verify(body, f"sha256={expected}", secret) is True

    def test_invalid_signature(self):
        verifier = HMACSHA256Verifier()
        assert verifier.verify('{"x":1}', "sha256=bad", "secret") is False

    def test_missing_secret(self):
        verifier = HMACSHA256Verifier()
        assert verifier.verify('{"x":1}', "sha256=abc", "") is False

    def test_missing_signature(self):
        verifier = HMACSHA256Verifier()
        assert verifier.verify('{"x":1}', "", "secret") is False


class TestSlackEventVerifier:
    def test_valid_slack_signature(self):
        verifier = SlackEventVerifier()
        secret = "slack-secret"
        body = '{"type":"event_callback"}'
        import hashlib, hmac

        expected = hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()
        assert verifier.verify(body, f"v0={expected}", secret) is True

    def test_invalid_slack_signature(self):
        verifier = SlackEventVerifier()
        assert verifier.verify('{"x":1}', "v0=bad", "secret") is False


# ------------------------------------------------------------------
# WebhookConnector receive
# ------------------------------------------------------------------

class TestWebhookConnectorReceive:
    def test_github_push_event(self):
        connector = WebhookConnector(secret="gh-secret")
        connector.register_verifier("github", HMACSHA256Verifier())

        body = json.dumps({"ref": "refs/heads/main", "commits": [{"id": "abc123"}]})
        import hashlib, hmac

        sig = hmac.new("gh-secret".encode(), body.encode(), hashlib.sha256).hexdigest()
        headers = {
            "X-GitHub-Event": "push",
            "X-Hub-Signature-256": f"sha256={sig}",
        }

        event = connector.receive("github", headers, body)
        assert event is not None
        assert event.source == "github"
        assert event.event_type == "push"
        assert event.signature_valid is True
        assert event.payload["ref"] == "refs/heads/main"

    def test_unknown_source_returns_none(self):
        connector = WebhookConnector()
        event = connector.receive("unknown", {}, "{}")
        assert event is None

    def test_invalid_signature(self):
        connector = WebhookConnector(secret="gh-secret")
        connector.register_verifier("github", HMACSHA256Verifier())

        body = json.dumps({"ref": "main"})
        headers = {
            "X-GitHub-Event": "push",
            "X-Hub-Signature-256": "sha256=invalid",
        }

        event = connector.receive("github", headers, body)
        assert event is not None
        assert event.signature_valid is False

    def test_event_id_generation(self):
        connector = WebhookConnector(secret="s")
        connector.register_verifier("github", HMACSHA256Verifier())

        body = json.dumps({"x": 1})
        import hashlib, hmac

        sig = hmac.new("s".encode(), body.encode(), hashlib.sha256).hexdigest()
        headers = {"X-GitHub-Event": "test", "X-Hub-Signature-256": f"sha256={sig}"}

        event = connector.receive("github", headers, body)
        assert event is not None
        assert len(event.event_id) == 16

    def test_slack_event(self):
        connector = WebhookConnector(secret="slack-secret")
        connector.register_verifier("slack", SlackEventVerifier())

        body = json.dumps({"type": "event_callback", "event": {"type": "message"}})
        import hashlib, hmac

        sig = hmac.new("slack-secret".encode(), body.encode(), hashlib.sha256).hexdigest()
        headers = {
            "X-Slack-Event": "event_callback",
            "X-Slack-Signature": f"v0={sig}",
        }

        event = connector.receive("slack", headers, body)
        assert event is not None
        assert event.source == "slack"
        assert event.signature_valid is True


# ------------------------------------------------------------------
# WebhookConnector process
# ------------------------------------------------------------------

class TestWebhookConnectorProcess:
    def test_handler_invoked(self):
        connector = WebhookConnector(secret="s")
        connector.register_verifier("github", HMACSHA256Verifier())

        calls: list[str] = []

        def handler(event: WebhookEvent) -> None:
            calls.append(event.event_type)

        connector.register_handler("github.push", handler)

        body = json.dumps({"ref": "main"})
        import hashlib, hmac

        sig = hmac.new("s".encode(), body.encode(), hashlib.sha256).hexdigest()
        headers = {"X-GitHub-Event": "push", "X-Hub-Signature-256": f"sha256={sig}"}

        event = connector.receive("github", headers, body)
        count = connector.process(event)
        assert count == 1
        assert calls == ["push"]
        assert event.processed is True

    def test_handler_not_called_for_invalid_signature(self):
        connector = WebhookConnector(secret="s")
        connector.register_verifier("github", HMACSHA256Verifier())

        calls: list[str] = []

        def handler(event: WebhookEvent) -> None:
            calls.append(event.event_type)

        connector.register_handler("github.push", handler)

        body = json.dumps({"ref": "main"})
        headers = {"X-GitHub-Event": "push", "X-Hub-Signature-256": "sha256=bad"}

        event = connector.receive("github", headers, body)
        count = connector.process(event)
        assert count == 0
        assert calls == []

    def test_wildcard_handler(self):
        connector = WebhookConnector(secret="s")
        connector.register_verifier("github", HMACSHA256Verifier())

        calls: list[str] = []

        def handler(event: WebhookEvent) -> None:
            calls.append(event.event_type)

        connector.register_handler("github.*", handler)

        body = json.dumps({"ref": "main"})
        import hashlib, hmac

        sig = hmac.new("s".encode(), body.encode(), hashlib.sha256).hexdigest()
        headers = {"X-GitHub-Event": "pull_request", "X-Hub-Signature-256": f"sha256={sig}"}

        event = connector.receive("github", headers, body)
        connector.process(event)
        assert "pull_request" in calls

    def test_handler_error_does_not_crash(self):
        connector = WebhookConnector(secret="s")
        connector.register_verifier("github", HMACSHA256Verifier())

        def bad_handler(event: WebhookEvent) -> None:
            raise RuntimeError("boom")

        connector.register_handler("github.push", bad_handler)

        body = json.dumps({"ref": "main"})
        import hashlib, hmac

        sig = hmac.new("s".encode(), body.encode(), hashlib.sha256).hexdigest()
        headers = {"X-GitHub-Event": "push", "X-Hub-Signature-256": f"sha256={sig}"}

        event = connector.receive("github", headers, body)
        count = connector.process(event)
        assert count == 0  # handler raised, so not counted as success


# ------------------------------------------------------------------
# Event log and stats
# ------------------------------------------------------------------

class TestWebhookConnectorQuery:
    def test_get_events_filter_by_source(self):
        connector = WebhookConnector(secret="s")
        connector.register_verifier("github", HMACSHA256Verifier())
        connector.register_verifier("slack", SlackEventVerifier())

        # GitHub event
        body1 = json.dumps({"x": 1})
        import hashlib, hmac

        sig1 = hmac.new("s".encode(), body1.encode(), hashlib.sha256).hexdigest()
        connector.receive("github", {"X-GitHub-Event": "push", "X-Hub-Signature-256": f"sha256={sig1}"}, body1)

        # Slack event
        body2 = json.dumps({"x": 2})
        sig2 = hmac.new("s".encode(), body2.encode(), hashlib.sha256).hexdigest()
        connector.receive("slack", {"X-Slack-Event": "message", "X-Slack-Signature": f"v0={sig2}"}, body2)

        github_events = connector.get_events(source="github")
        assert len(github_events) == 1
        assert github_events[0].source == "github"

    def test_get_events_filter_by_type(self):
        connector = WebhookConnector(secret="s")
        connector.register_verifier("github", HMACSHA256Verifier())

        body = json.dumps({"x": 1})
        import hashlib, hmac

        sig = hmac.new("s".encode(), body.encode(), hashlib.sha256).hexdigest()
        connector.receive("github", {"X-GitHub-Event": "push", "X-Hub-Signature-256": f"sha256={sig}"}, body)

        push_events = connector.get_events(event_type="push")
        assert len(push_events) == 1

    def test_get_events_filter_by_since(self):
        connector = WebhookConnector(secret="s")
        connector.register_verifier("github", HMACSHA256Verifier())

        body = json.dumps({"x": 1})
        import hashlib, hmac

        sig = hmac.new("s".encode(), body.encode(), hashlib.sha256).hexdigest()
        connector.receive("github", {"X-GitHub-Event": "push", "X-Hub-Signature-256": f"sha256={sig}"}, body)

        since = datetime.now(timezone.utc) + timedelta(seconds=1)
        future_events = connector.get_events(since=since)
        assert len(future_events) == 0

    def test_stats(self):
        connector = WebhookConnector(secret="s")
        connector.register_verifier("github", HMACSHA256Verifier())

        # Valid event
        body1 = json.dumps({"x": 1})
        import hashlib, hmac

        sig1 = hmac.new("s".encode(), body1.encode(), hashlib.sha256).hexdigest()
        e1 = connector.receive("github", {"X-GitHub-Event": "push", "X-Hub-Signature-256": f"sha256={sig1}"}, body1)
        connector.process(e1)

        # Invalid event
        body2 = json.dumps({"x": 2})
        connector.receive("github", {"X-GitHub-Event": "push", "X-Hub-Signature-256": "sha256=bad"}, body2)

        stats = connector.stats()
        assert stats["total_received"] == 2
        assert stats["signature_valid"] == 1
        assert stats["signature_invalid"] == 1
        assert stats["processed"] == 1
        assert stats["pending"] == 0

    def test_log_rotation(self):
        connector = WebhookConnector(secret="s")
        connector.register_verifier("github", HMACSHA256Verifier())
        connector._max_log_size = 3

        import hashlib, hmac

        for i in range(5):
            body = json.dumps({"i": i})
            sig = hmac.new("s".encode(), body.encode(), hashlib.sha256).hexdigest()
            connector.receive(
                "github",
                {"X-GitHub-Event": "push", "X-Hub-Signature-256": f"sha256={sig}"},
                body,
            )

        assert len(connector._event_log) == 3


# ------------------------------------------------------------------
# Edge cases
# ------------------------------------------------------------------

class TestWebhookEdgeCases:
    def test_invalid_json_body(self):
        connector = WebhookConnector(secret="s")
        connector.register_verifier("github", HMACSHA256Verifier())

        body = "not-json"
        import hashlib, hmac

        sig = hmac.new("s".encode(), body.encode(), hashlib.sha256).hexdigest()
        headers = {"X-GitHub-Event": "push", "X-Hub-Signature-256": f"sha256={sig}"}

        event = connector.receive("github", headers, body)
        assert event is not None
        assert "_raw" in event.payload

    def test_no_secret_configured(self):
        connector = WebhookConnector()  # no secret
        connector.register_verifier("github", HMACSHA256Verifier())

        body = json.dumps({"x": 1})
        headers = {"X-GitHub-Event": "push", "X-Hub-Signature-256": "sha256=abc"}

        event = connector.receive("github", headers, body)
        assert event is not None
        assert event.signature_valid is False
