"""Compare verified signatures and event fields through the public SDK."""

from pathlib import Path

import ecourier as sdk

from ._fixture import Mismatch, Record, compare, keys, snake


def _field(event: sdk.WebhookEvent, wire: str) -> object:
    if wire == "payload":
        if isinstance(event, sdk.DocumentWebhook):
            return {"document": event.document}
        if isinstance(event, sdk.UnknownWebhook):
            return event.payload
        raise Mismatch("expect.parse.class")
    if wire == "event" and isinstance(event, sdk.UnknownWebhook):
        return event.event_name
    return getattr(event, snake(wire), None)


def run_webhook(fixture: Record, files: Path) -> None:
    """Verify the original bytes and compare every requested field of the event."""
    keys(fixture, "description outside_spec event webhook expect", "")
    hook = fixture["webhook"]
    keys(hook, "body signature secret", "webhook")
    keys(hook["body"], "file", "webhook.body")
    body = (files / hook["body"]["file"]).read_bytes()
    expect = fixture["expect"]
    keys(expect, "verify parse", "expect")
    verified = sdk.WebhookSignature.verify(body, hook["signature"], hook["secret"])
    compare(expect["verify"], verified, "expect.verify")
    if "parse" not in expect:
        return
    parsed = expect["parse"]
    keys(parsed, "error class event fields", "expect.parse")
    try:
        event = sdk.WebhookEventFactory.from_request_body(body)
    except Exception as exc:
        for secret in ("test-api-key", hook["secret"]):
            if secret and (secret in repr(exc) or secret in str(exc)):
                raise Mismatch("expect.parse.error", "credential exposed") from exc
        if not isinstance(exc, ValueError) or parsed.get("error") != "invalid_argument":
            raise Mismatch("expect.parse.error") from exc
        return
    if "error" in parsed:
        raise Mismatch("expect.parse.error", "parsing succeeded")
    compare(parsed["class"], type(event).__name__, "expect.parse.class")
    compare(snake(parsed["event"]).upper(), event.event.name, "expect.parse.event")
    actual = {wire: _field(event, wire) for wire in parsed["fields"]}
    compare(parsed["fields"], actual, "expect.parse.fields")
