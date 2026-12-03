"""Verify webhook signatures and read document lifecycle events."""

import hmac
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from ._json import loads
from ._reading import decode
from ._writing import JsonValue
from .document_models import DocumentData
from .enums import Mode


class WebhookEventType(StrEnum):
    """Document lifecycle event carried by a webhook."""

    DOCUMENT_SEND_CREATED = "Document.Send.Created"
    """Outgoing document created."""
    DOCUMENT_SEND_DELIVERED = "Document.Send.Delivered"
    """Outgoing document delivered."""
    DOCUMENT_SEND_FAILED = "Document.Send.Failed"
    """Outgoing transmission failed."""
    DOCUMENT_RECEIVE_CREATED = "Document.Receive.Created"
    """Incoming document created."""
    DOCUMENT_RECEIVE_READY = "Document.Receive.Ready"
    """Incoming document ready for collection."""
    DOCUMENT_RECEIVE_DELIVERED = "Document.Receive.Delivered"
    """Incoming delivery acknowledged."""
    UNKNOWN = "Unknown"
    """Event type unknown to this client."""


@dataclass(frozen=True, kw_only=True)
class WebhookEvent:
    """Envelope shared by every webhook delivery."""

    event_id: str
    """Stable event identifier for deduplicating repeated deliveries."""
    event: WebhookEventType
    """Recognised event kind, or UNKNOWN."""
    occurred_at: datetime
    """Instant at which the event was recorded."""
    version: int
    """Version of the event schema."""
    team_id: str
    """Team to which the delivery belongs."""
    mode: Mode | str
    """Environment in which the event occurred."""
    company_id: str | None
    """Associated company, when available."""


@dataclass(frozen=True, kw_only=True)
class DocumentWebhook(WebhookEvent):
    """Document snapshot. Fields added after an older event can be None or an empty list."""

    document: DocumentData
    """Document as it was when the event occurred."""


@dataclass(frozen=True, kw_only=True)
class UnknownWebhook(WebhookEvent):
    """Delivery of an event introduced after this version of the client."""

    event_name: str
    """Original event type sent by eCourier."""
    payload: JsonValue
    """Original JSON payload, including any fields unknown to the client."""


class WebhookSignature:
    """Authenticate webhook deliveries over the unmodified request bytes."""

    @staticmethod
    def verify(body: bytes, signature: str | None, secret: str) -> bool:
        """Return whether the supplied signature authenticates the exact request body.

        Args:
            body: Original request bytes, before parsing or re-encoding.
            signature: Signature header, or None when absent.
            secret: Signing secret configured for the webhook.
        """
        if not secret or not isinstance(signature, str) or not signature.isascii():
            return False
        digest = hmac.new(secret.encode(), body, "sha256").hexdigest()
        return hmac.compare_digest(digest, signature)


class WebhookEventFactory:
    """Read verified webhook bodies as typed events."""

    @staticmethod
    def from_request_body(body: bytes) -> WebhookEvent:
        """Return a DocumentWebhook or UnknownWebhook from a verified request.

        Args:
            body: Original JSON request bytes.
        """
        data = loads(body)
        if not isinstance(data, dict):
            raise ValueError("Expected a webhook object.")
        event_name = data.get("event")
        if not isinstance(event_name, str) or not isinstance(data.get("event_id"), str):
            raise ValueError("Expected a webhook event type and event ID.")
        try:
            event = WebhookEventType(event_name)
        except ValueError:
            event = WebhookEventType.UNKNOWN
        envelope = decode(WebhookEvent, {**data, "event": event.value}, older=True)
        payload = data.get("payload")
        if event is WebhookEventType.UNKNOWN:
            return UnknownWebhook(**vars(envelope), event_name=event_name, payload=payload)
        if not isinstance(payload, dict) or not isinstance(payload.get("document"), dict):
            raise ValueError("Expected a document in the webhook payload.")
        document = decode(DocumentData, payload["document"], older=True)
        return DocumentWebhook(**vars(envelope), document=document)
