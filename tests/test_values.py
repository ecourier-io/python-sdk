"""Python-specific contracts that are visible without inspecting HTTP exchanges."""

import copy
import hmac
import json
import pickle
from datetime import date, datetime
from decimal import Decimal
from http.server import BaseHTTPRequestHandler
from typing import cast
from unittest.mock import patch

import httpx
import pytest

import ecourier as sdk

from ._http import answer, local_server


def _invoice(line: sdk.InvoiceLineData) -> sdk.InvoiceDocumentData:
    party = sdk.InvoicePartyData(
        participant=sdk.ParticipantIdentifier(scheme=sdk.IdentifierScheme.GLN, id="5790000000001"),
        name="Acme A/S",
        simplified_address=sdk.SimplifiedAddressData(
            street_name="Street 1", city="Aarhus", postal_code="8000", country="DK"
        ),
    )
    return sdk.InvoiceDocumentData(
        type=sdk.InvoiceDocumentType.INVOICE,
        id="INV-1",
        issue_date=date(2026, 4, 16),
        currency=sdk.Currency.DKK,
        supplier=party,
        customer=party,
        lines=[line],
        totals=sdk.InvoiceTotalsData(subtotal_amount="1", tax_amount="0", total_amount="1"),
    )


def test_caller_can_construct_errors() -> None:
    """Every error exposes the arguments supplied by the caller."""
    for status, cls in [
        (400, sdk.BadRequestError),
        (401, sdk.AuthenticationError),
        (402, sdk.PaymentRequiredError),
        (403, sdk.ForbiddenError),
        (404, sdk.NotFoundError),
        (410, sdk.GoneError),
        (422, sdk.ValidationError),
        (424, sdk.FailedDependencyError),
        (500, sdk.EcourierError),
    ]:
        response = httpx.Response(status)
        error = cls("rejected", response=response, error_code="code")
        assert isinstance(error, sdk.EcourierError)
        assert error.response is response and error.status == status
        assert error.error_code == "code" and str(error) == error.message == "rejected"
    validation = sdk.ValidationError(
        "bad", response=httpx.Response(422), errors={"name": ["blank"]}
    )
    assert validation.errors == {"name": ["blank"]} and validation.error_code is None
    invalid = sdk.InvalidResponseError("invalid", response=response)
    assert invalid.response is response and str(invalid) == invalid.message == "invalid"
    missing = sdk.MissingResponseFieldError("CompanyData", "name")
    assert missing.data_class == "CompanyData" and missing.field == "name"
    network = sdk.NetworkError("unavailable")
    assert network.message == str(network) == "unavailable"


def _members(error: Exception) -> dict[str, object]:
    members = dict(vars(error))
    response = members.get("response")
    if isinstance(response, httpx.Response):
        # A response has no equality of its own, so its status and body stand for it.
        members["response"] = (response.status_code, response.content)
    return members


def test_errors_survive_pickling_and_copying() -> None:
    """An error rebuilt by pickle or copy has its type, its message and its members."""
    with (
        local_server(answer(404, b'{"message":"No such company."}')) as url,
        sdk.EcourierClient("key", base_url=url) as client,
        pytest.raises(sdk.NotFoundError) as raised,
    ):
        client.companies.find("company")
    response = httpx.Response(422, content=b"{}")
    errors: list[Exception] = [
        raised.value,
        sdk.EcourierError("rejected", response=httpx.Response(500), error_code="code"),
        sdk.ValidationError("invalid", response=response, errors={"name": ["blank"]}),
        sdk.InvalidResponseError("unreadable", response=response),
        sdk.MissingResponseFieldError("CompanyData", "name"),
        sdk.NetworkError("unavailable"),
    ]
    for error in errors:
        for rebuilt in (pickle.loads(pickle.dumps(error)), copy.copy(error)):
            assert type(rebuilt) is type(error)
            assert str(rebuilt) == str(error)
            assert _members(rebuilt) == _members(error)


@pytest.mark.parametrize("key", [None, b"key", ""])
def test_key_that_is_empty_or_not_a_string_is_refused(key: object) -> None:
    """A key that is empty or of another type raises ValueError where the client is made."""
    # A caller can pass the None or the empty string of a setting that was never set.
    with pytest.raises(ValueError, match="API key"):
        sdk.EcourierClient(cast(str, key))


@pytest.mark.parametrize("seconds", [0, -1, float("nan"), float("inf"), None, "10", True])
def test_timeout_that_cannot_be_waited_is_refused(seconds: object) -> None:
    """A timeout that is not a positive and finite number raises ValueError naming its option."""
    with pytest.raises(ValueError, match="connect_timeout"):
        sdk.EcourierClient("key", connect_timeout=cast(float, seconds))
    with pytest.raises(ValueError, match="request_timeout"):
        sdk.EcourierClient("key", request_timeout=cast(float, seconds))


def test_json_nested_beyond_the_parser_is_an_unreadable_body() -> None:
    """Nesting the parser gives up on raises the error for a body that cannot be read."""
    content = b"[" * 200_000 + b"]" * 200_000
    with pytest.raises(ValueError):
        sdk.WebhookEventFactory.from_request_body(content)
    with (
        local_server(answer(200, content)) as url,
        sdk.EcourierClient("key", base_url=url) as client,
        pytest.raises(sdk.InvalidResponseError),
    ):
        client.companies.find("company")
    with (
        local_server(answer(404, content)) as url,
        sdk.EcourierClient("key", base_url=url) as client,
        pytest.raises(sdk.NotFoundError) as caught,
    ):
        client.companies.find("company")
    assert caught.value.message == "Request failed with status 404."


def test_number_that_is_not_finite_is_not_json() -> None:
    """NaN and Infinity, which Python's parser takes, make a body one that cannot be read."""
    with pytest.raises(ValueError):
        sdk.WebhookEventFactory.from_request_body(b'{"event":"Unknown","version":Infinity}')
    with (
        local_server(answer(200, b'{"id":NaN}')) as url,
        sdk.EcourierClient("key", base_url=url) as client,
        pytest.raises(sdk.InvalidResponseError),
    ):
        client.companies.find("company")


def test_request_body_nested_beyond_the_encoder_is_refused() -> None:
    """A JSON value too deep to encode raises ValueError, and nothing is sent."""
    nested: sdk.JsonValue = []
    for _ in range(200_000):
        nested = [nested]
    with (
        sdk.EcourierClient("key", base_url="http://127.0.0.1:1/v1") as client,
        patch.object(httpx.Client, "send", side_effect=AssertionError("sent")) as send,
    ):
        with pytest.raises(ValueError):
            client.request("POST", "report", json=nested)
        send.assert_not_called()


@pytest.mark.parametrize(
    "content",
    [
        b"[]",
        b'{"data":{},"meta":{"last_page":1}}',
        b'{"data":[],"meta":[]}',
        b'{"data":[],"meta":{"last_page":"1"}}',
        b'{"data":[],"meta":{"last_page":true}}',
    ],
)
def test_page_of_another_shape_is_an_unreadable_body(content: bytes) -> None:
    """A page that is no object, or holds a value of the wrong type, cannot be read."""
    with (
        local_server(answer(200, content)) as url,
        sdk.EcourierClient("key", base_url=url) as client,
        pytest.raises(sdk.InvalidResponseError),
    ):
        list(client.companies.list())


def test_paginator_iterates_as_its_items() -> None:
    """A paginator used directly in a loop gives the items that items() gives."""
    content = (
        b'{"data":[{"id":"company","name":"Acme A/S","country":"DK","company_no":"12345678",'
        b'"web_url":"https://example.org/company"}],"meta":{"last_page":1}}'
    )
    with local_server(answer(200, content)) as url, sdk.EcourierClient("key", base_url=url) as c:
        companies = c.companies.list()
        assert list(companies) == list(companies.items())
        assert [company.name for company in companies] == ["Acme A/S"]


def test_undefined_is_one_named_value() -> None:
    """UNDEFINED has a type of its own, shows by its name, and stays itself when copied."""
    contact = sdk.InvoiceContactData(name="Ada Jensen")
    assert isinstance(sdk.UNDEFINED, sdk.Undefined) and contact.phone is sdk.UNDEFINED
    assert (
        repr(contact) == "InvoiceContactData(name='Ada Jensen', email=UNDEFINED, phone=UNDEFINED)"
    )
    for rebuilt in (copy.deepcopy(contact), pickle.loads(pickle.dumps(contact))):
        assert rebuilt == contact and rebuilt.phone is sdk.UNDEFINED


def test_upload_is_left_out_of_repr() -> None:
    """The string form of an upload's data object shows the signer and not the document."""
    signer = sdk.CompanyAuthorisationSignerData(first_name="Ada", last_name="Jensen", title="CEO")
    data = sdk.SubmitAuthorisationPdfData(pdf=b"%PDF-1.7 agreement", signer=signer)
    assert "agreement" not in repr(data) and "Jensen" in repr(data)


@pytest.mark.parametrize("content", [b"{}", b'{"errors":"invalid"}'])
def test_validation_without_field_errors(content: bytes) -> None:
    """Absent and malformed error maps both give callers an empty dictionary."""

    def reply(handler: BaseHTTPRequestHandler) -> None:
        handler.send_response(422)
        handler.send_header("Content-Length", str(len(content)))
        handler.end_headers()
        handler.wfile.write(content)

    with local_server(reply) as url, sdk.EcourierClient("key", base_url=url) as client:
        with pytest.raises(sdk.ValidationError) as raised:
            client.companies.find("company")
        assert raised.value.errors == {}


def test_json_parser_error_is_chained_without_body_in_message() -> None:
    """An invalid successful body is inspectable without quoting it in the error message."""

    def reply(handler: BaseHTTPRequestHandler) -> None:
        handler.send_response(200)
        handler.send_header("Content-Length", "8")
        handler.end_headers()
        handler.wfile.write(b"sensitive"[:8])

    with local_server(reply) as url, sdk.EcourierClient("key", base_url=url) as client:
        with pytest.raises(sdk.InvalidResponseError) as raised:
            client.companies.find("company")
        assert isinstance(raised.value.__cause__, json.JSONDecodeError)
        assert "sensitiv" not in raised.value.message


def test_client_strings_omit_the_api_key() -> None:
    """Neither string form of a client shows its credential."""
    key = "test-api-key"
    with sdk.EcourierClient(key, base_url="http://127.0.0.1:1/v1") as client:
        assert key not in str(client) and key not in repr(client)


def test_unsendable_header_is_refused_before_a_request() -> None:
    """A header value the HTTP library cannot encode raises ValueError, and nothing is sent."""
    with (
        sdk.EcourierClient("key", base_url="http://127.0.0.1:1/v1") as client,
        patch.object(httpx.Client, "send", side_effect=AssertionError("sent")) as send,
    ):
        with pytest.raises(ValueError):
            client.request("GET", "report", headers={"X-Name": "snowman \u2603"})
        send.assert_not_called()


def test_value_that_is_not_json_is_refused_by_field_name() -> None:
    """A value JSON cannot hold raises ValueError naming its field, and nothing is sent."""
    with (
        sdk.EcourierClient("key", base_url="http://127.0.0.1:1/v1") as client,
        patch.object(httpx.Client, "send", side_effect=AssertionError("sent")) as send,
    ):
        # A dynamically typed caller can put a datetime in a string field.
        data = sdk.UpdateCompanyData(name=cast(str, datetime(2026, 1, 1)))
        with pytest.raises(ValueError, match="^name holds a datetime"):
            client.companies.update("company", data)
        # A Decimal is the likely mistake for an amount, which is a decimal string.
        line = sdk.InvoiceLineData(id="1", name="Hours", quantity=cast(str, Decimal("1")))
        with pytest.raises(ValueError, match=r"^document\.lines\[0\]\.quantity holds a Decimal"):
            client.documents.send_json(sdk.Channel.PEPPOL, _invoice(line))
        send.assert_not_called()


def test_signature_uses_constant_time_comparison() -> None:
    """Compare the supplied signature with the standard library's constant-time function."""
    with patch.object(hmac, "compare_digest", wraps=hmac.compare_digest) as compare:
        assert not sdk.WebhookSignature.verify(b"message", "0" * 64, "signing-key")
        compare.assert_called_once()


def test_older_event_keeps_document_type_and_empty_fields() -> None:
    """An older snapshot still has the REST model type, with None and empty lists."""
    event = sdk.WebhookEventFactory.from_request_body(
        b'{"event":"Document.Send.Created","event_id":"id","payload":{"document":{"id":"doc"}}}'
    )
    assert isinstance(event, sdk.DocumentWebhook)
    assert isinstance(event.document, sdk.DocumentData)
    assert event.document.web_url is None and event.document.attempts == []
    assert event.occurred_at is None
