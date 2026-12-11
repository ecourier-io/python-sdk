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
    """Event type of a webhook: the value of the event field in its JSON body."""

    DOCUMENT_SEND_CREATED = "Document.Send.Created"
    """Document created for sending."""
    DOCUMENT_SEND_DELIVERED = "Document.Send.Delivered"
    """Document successfully delivered."""
    DOCUMENT_SEND_FAILED = "Document.Send.Failed"
    """Document failed to deliver."""
    DOCUMENT_RECEIVE_CREATED = "Document.Receive.Created"
    """Document received."""
    DOCUMENT_RECEIVE_READY = "Document.Receive.Ready"
    """Document ready for processing."""
    DOCUMENT_RECEIVE_DELIVERED = "Document.Receive.Delivered"
    """Document delivered."""
    UNKNOWN = "Unknown"
    """An event type this version of the SDK does not know.

    The event is then an UnknownWebhook, whose event_name has the type as it was sent.
    """


@dataclass(frozen=True, kw_only=True)
class WebhookEvent:
    """A webhook event, with the fields every event has.

    Delivery is retried on failure (non-2xx response or timeout) up to 4 times, with increasing
    delays between attempts: 30 seconds, 5 minutes, then 30 minutes. If all attempts fail, the
    event is marked as failed and no further retries occur.

    While deliveries to a webhook keep failing, with no successful delivery in between, the team
    owners are emailed at most every 6 hours with the number of failed deliveries since the last
    successful one. If the webhook is still failing after 10 of these emails, it is paused and the
    owners are notified. A successful delivery resets this. A paused webhook receives no new
    events until it is resumed in the eCourier portal.
    """

    event_id: str
    """Unique identifier for the webhook event.

    Can be used for deduplication: a delivery that is retried has the same identifier.
    """
    event: WebhookEventType
    """Event type for this delivery. UNKNOWN for a type this version of the SDK does not know."""
    occurred_at: datetime
    """When the event was recorded (same moment as the webhook dispatch), in UTC with whole
    seconds.
    """
    version: int
    """Version of the webhook event schema."""
    team_id: str
    """The ID of the team that the webhook event belongs to."""
    mode: Mode | str
    """The mode where the webhook event was triggered."""
    company_id: str | None
    """The ID of the company that the webhook event belongs to.

    None if the company has since been deleted, or if the event isn't tied to a specific company.
    """


@dataclass(frozen=True, kw_only=True)
class DocumentWebhook(WebhookEvent):
    """An event about a document, with the document as it was when the event happened.

    An event can be delivered long after it happened, and then lacks a field that the API has
    added since. Such a field is None, or a list with no items, also where its type says otherwise:
    a field of the event, of its document, and of a type inside the document.
    """

    document: DocumentData
    """Snapshot of the document this webhook refers to, including participants and UBL metadata."""


@dataclass(frozen=True, kw_only=True)
class UnknownWebhook(WebhookEvent):
    """An event of a type this version of the SDK does not know, with its payload as it came."""

    event_name: str
    """The event type as the API sent it, such as Document.Send.Created."""
    payload: JsonValue
    """Event-specific payload, as it came. It can be any JSON value."""


class WebhookSignature:
    """Verify that a webhook request is from eCourier, by its Signature header."""

    @staticmethod
    def verify(body: bytes, signature: str | None, secret: str) -> bool:
        """Verify the Signature header of a webhook request against its raw body.

        The signature is the HMAC-SHA256 hex digest of the raw JSON request body, using your
        webhook secret as the key. Verify a request before parsing its body.

        Args:
            body: The raw request body: the bytes as they arrived, before any parsing.
            signature: The value of the Signature header, or None for a request without it.
            secret: Your webhook secret.

        Returns:
            True when the signature is the digest of the body. False for a missing, malformed or
            wrong signature, and for an empty secret. It raises no error for any of them.
        """
        if not secret or not isinstance(signature, str) or not signature.isascii():
            return False
        digest = hmac.new(secret.encode(), body, "sha256").hexdigest()
        return hmac.compare_digest(digest, signature)


class WebhookEventFactory:
    """Read the body of a webhook request as an event."""

    @staticmethod
    def from_request_body(body: bytes) -> WebhookEvent:
        """Read the JSON body of a webhook request as an event.

        Verify the request with WebhookSignature.verify first. Your endpoint should return 2xx to
        acknowledge receipt, and quickly, since a delivery that times out is retried.

        Args:
            body: The raw request body.

        Returns:
            A DocumentWebhook for an event about a document, and an UnknownWebhook for an event
            type this version of the SDK does not know.

        Raises:
            ValueError: The body is not JSON, or not a JSON object, or it has a value that a field
                cannot hold, or it lacks its event, its event_id, or the document of a document
                event.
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
        envelope = decode(WebhookEvent, {**data, "event": event.value})
        payload = data.get("payload")
        if event is WebhookEventType.UNKNOWN:
            return UnknownWebhook(**vars(envelope), event_name=event_name, payload=payload)
        document = payload.get("document") if isinstance(payload, dict) else None
        if not isinstance(document, dict):
            raise ValueError("Expected a document in the webhook payload.")
        return DocumentWebhook(**vars(envelope), document=decode(DocumentData, document))
