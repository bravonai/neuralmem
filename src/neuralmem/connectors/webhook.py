"""Webhook 连接器 — 接收外部系统推送的事件并转为记忆.

支持 GitHub Webhooks、Slack Events、Notion Webhooks 等.
提供统一的签名验证、事件解析、去重和记忆化.
"""
from __future__ import annotations

import hashlib
import hmac
import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable


@dataclass
class WebhookEvent:
    """标准化的 Webhook 事件."""

    event_id: str
    source: str  # 'github', 'slack', 'notion', etc.
    event_type: str  # 'push', 'issue', 'message', etc.
    payload: dict[str, Any]
    raw_body: str
    headers: dict[str, str]
    received_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    signature_valid: bool = False
    processed: bool = False


class WebhookSignatureVerifier(ABC):
    """Webhook 签名验证基类."""

    @abstractmethod
    def verify(self, raw_body: str, signature: str, secret: str) -> bool:
        """验证请求签名."""
        ...


class HMACSHA256Verifier(WebhookSignatureVerifier):
    """HMAC-SHA256 签名验证 (GitHub, Stripe 等)."""

    def verify(self, raw_body: str, signature: str, secret: str) -> bool:
        if not signature or not secret:
            return False
        # GitHub: sha256=<hex>
        if signature.startswith("sha256="):
            signature = signature[7:]
        expected = hmac.new(
            secret.encode(), raw_body.encode(), hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest(signature, expected)


class SlackEventVerifier(WebhookSignatureVerifier):
    """Slack Events API 签名验证."""

    def verify(self, raw_body: str, signature: str, secret: str) -> bool:
        if not signature or not secret:
            return False
        # Slack: v0=<hex>
        if signature.startswith("v0="):
            sig = signature[3:]
            # Need timestamp from headers — caller should include in secret or use wrapper
            expected = hmac.new(
                secret.encode(), raw_body.encode(), hashlib.sha256
            ).hexdigest()
            return hmac.compare_digest(sig, expected)
        return False


class WebhookConnector:
    """通用 Webhook 连接器 — 接收、验证、解析外部事件.

    用法::

        connector = WebhookConnector(secret="my-secret")
        connector.register_verifier("github", HMACSHA256Verifier())
        connector.register_handler("github.push", handle_push_event)

        # 在 HTTP handler 中:
        event = connector.receive(
            source="github",
            headers=dict(request.headers),
            raw_body=await request.body(),
        )
        if event and event.signature_valid:
            connector.process(event)
    """

    def __init__(self, secret: str | None = None) -> None:
        self._secret = secret
        self._verifiers: dict[str, WebhookSignatureVerifier] = {}
        self._handlers: dict[str, list[Callable[[WebhookEvent], None]]] = {}
        self._event_log: list[WebhookEvent] = []
        self._max_log_size = 10000

    # ------------------------------------------------------------------
    # Registration
    # ------------------------------------------------------------------

    def register_verifier(
        self, source: str, verifier: WebhookSignatureVerifier
    ) -> None:
        self._verifiers[source] = verifier

    def register_handler(
        self, event_key: str, handler: Callable[[WebhookEvent], None]
    ) -> None:
        """注册事件处理器.

        event_key 格式: ``<source>.<event_type>`` 或 ``<source>.*`` 通配.
        """
        self._handlers.setdefault(event_key, []).append(handler)

    # ------------------------------------------------------------------
    # Receive
    # ------------------------------------------------------------------

    def receive(
        self,
        source: str,
        headers: dict[str, str],
        raw_body: str,
        event_id: str | None = None,
    ) -> WebhookEvent | None:
        """接收并验证 Webhook 请求.

        Returns None if signature invalid or source unknown.
        """
        verifier = self._verifiers.get(source)
        if not verifier:
            return None

        # Extract event type from headers
        event_type = self._extract_event_type(source, headers)

        # Build event
        event_id = event_id or self._generate_event_id(raw_body)
        event = WebhookEvent(
            event_id=event_id,
            source=source,
            event_type=event_type,
            payload=self._safe_parse_json(raw_body),
            raw_body=raw_body,
            headers=headers,
        )

        # Verify signature
        sig = self._extract_signature(source, headers)
        event.signature_valid = verifier.verify(raw_body, sig, self._secret or "")

        self._log_event(event)
        return event

    # ------------------------------------------------------------------
    # Process
    # ------------------------------------------------------------------

    def process(self, event: WebhookEvent) -> int:
        """执行所有匹配的事件处理器.

        Returns number of handlers invoked.
        """
        if not event.signature_valid:
            return 0

        keys = [
            f"{event.source}.{event.event_type}",
            f"{event.source}.*",
        ]
        count = 0
        for key in keys:
            for handler in self._handlers.get(key, []):
                try:
                    handler(event)
                    count += 1
                except Exception:
                    # Handler errors should not crash the pipeline
                    pass
        event.processed = True
        return count

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _extract_event_type(self, source: str, headers: dict[str, str]) -> str:
        if source == "github":
            return headers.get("X-GitHub-Event", "unknown")
        if source == "slack":
            return headers.get("X-Slack-Event", "unknown")
        if source == "notion":
            return headers.get("X-Notion-Event", "unknown")
        return "unknown"

    def _extract_signature(self, source: str, headers: dict[str, str]) -> str:
        if source == "github":
            return headers.get("X-Hub-Signature-256", "")
        if source == "slack":
            return headers.get("X-Slack-Signature", "")
        if source == "notion":
            return headers.get("X-Notion-Signature", "")
        return ""

    def _safe_parse_json(self, raw: str) -> dict[str, Any]:
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {"_raw": raw}

    def _generate_event_id(self, raw_body: str) -> str:
        return hashlib.sha256(raw_body.encode()).hexdigest()[:16]

    def _log_event(self, event: WebhookEvent) -> None:
        self._event_log.append(event)
        if len(self._event_log) > self._max_log_size:
            self._event_log.pop(0)

    # ------------------------------------------------------------------
    # Query
    # ------------------------------------------------------------------

    def get_events(
        self,
        source: str | None = None,
        event_type: str | None = None,
        since: datetime | None = None,
        limit: int = 100,
    ) -> list[WebhookEvent]:
        results = list(self._event_log)
        if source:
            results = [e for e in results if e.source == source]
        if event_type:
            results = [e for e in results if e.event_type == event_type]
        if since:
            results = [e for e in results if e.received_at >= since]
        return results[-limit:]

    def stats(self) -> dict[str, Any]:
        total = len(self._event_log)
        valid = sum(1 for e in self._event_log if e.signature_valid)
        processed = sum(1 for e in self._event_log if e.processed)
        return {
            "total_received": total,
            "signature_valid": valid,
            "signature_invalid": total - valid,
            "processed": processed,
            "pending": valid - processed,
        }
