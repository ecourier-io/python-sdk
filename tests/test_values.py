"""Python-specific contracts that are visible without inspecting HTTP exchanges."""

import copy
import hmac
import json
import pickle
import traceback
from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal
from http.server import BaseHTTPRequestHandler
from typing import cast
from unittest.mock import patch

import httpx
import pytest

import ecourier as sdk
from ecourier import _writing

from ._http import answer, client_that_sends_nothing, local_server

# Deeper than the JSON parser of any supported Python reads.
_NESTED = b"[" * 200_000 + b"]" * 200_000
# A value that no message of the SDK's holds for another reason.
_REFUSED = "zq-refused-value"
_UNWAITABLE = [0, -1, float("nan"), float("inf"), None, "10", True]


def _pickled(value: object) -> object:
    return pickle.loads(pickle.dumps(value))


def _raised_by_the_api() -> Exception:
    with (
        local_server(answer(404, b'{"message":"No such company."}')) as url,
        sdk.EcourierClient("key", base_url=url) as client,
        pytest.raises(sdk.NotFoundError) as raised,
    ):
        client.companies.find("company")
    return raised.value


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


@pytest.mark.parametrize(
    ("status", "cls"),
    [
        (400, sdk.BadRequestError),
        (401, sdk.AuthenticationError),
        (402, sdk.PaymentRequiredError),
        (403, sdk.ForbiddenError),
        (404, sdk.NotFoundError),
        (410, sdk.GoneError),
        (422, sdk.ValidationError),
        (424, sdk.FailedDependencyError),
        (429, sdk.RateLimitExceededError),
        (500, sdk.EcourierError),
    ],
)
def test_caller_can_construct_an_api_error(status: int, cls: type[sdk.EcourierError]) -> None:
    """An API error made by a caller has the message, response, status and code it was given."""
    response = httpx.Response(status)
    error = cls("rejected", response=response, error_code="code")
    assert isinstance(error, sdk.EcourierError)
    assert error.response is response and error.status == status
    assert error.error_code == "code" and str(error) == error.message == "rejected"


def test_caller_can_construct_a_validation_error() -> None:
    """A ValidationError made by a caller has the field errors it was given, and no code."""
    error = sdk.ValidationError("bad", response=httpx.Response(422), errors={"name": ["blank"]})
    assert error.errors == {"name": ["blank"]} and error.error_code is None


def test_caller_can_construct_a_rate_limit_error() -> None:
    """A RateLimitExceededError made by a caller has what the headers of its response say."""
    headers = {
        "Retry-After": "42",
        "X-RateLimit-Limit": "300",
        "X-RateLimit-Remaining": "0",
        "X-RateLimit-Reset": "1796979642",
    }
    error = sdk.RateLimitExceededError("slow down", response=httpx.Response(429, headers=headers))
    assert (error.retry_after, error.limit, error.remaining) == (42, 300, 0)
    assert error.resets_at == datetime(2026, 12, 11, 9, 0, 42, tzinfo=UTC)


@pytest.mark.parametrize("seconds", ["1" * 5000, "99999999999999999"])
def test_reset_time_a_datetime_cannot_hold_is_empty(seconds: str) -> None:
    """A reset time in digits that Python cannot read as a time leaves resets_at None."""
    response = httpx.Response(429, headers={"X-RateLimit-Reset": seconds})
    assert sdk.RateLimitExceededError("slow down", response=response).resets_at is None


@pytest.mark.parametrize("seconds", ["253402300799", "253402300800"])
def test_rate_limit_reset_boundary(seconds: str) -> None:
    """Only the out-of-range reset time is omitted."""
    response = httpx.Response(429, headers={"X-RateLimit-Reset": seconds, "Retry-After": "2"})
    error = sdk.RateLimitExceededError("slow down", response=response)
    expected = datetime(9999, 12, 31, 23, 59, 59, tzinfo=UTC) if seconds == "253402300799" else None
    assert error.resets_at == expected
    assert error.retry_after == 2
    assert error.response.headers["X-RateLimit-Reset"] == seconds


def test_caller_can_construct_an_unexpected_response_error() -> None:
    """An UnexpectedResponseError made by a caller has the message and response it was given."""
    response = httpx.Response(200)
    error = sdk.UnexpectedResponseError("unreadable", response=response)
    assert error.response is response and str(error) == error.message == "unreadable"


def test_caller_can_construct_a_missing_response_field_error() -> None:
    """A MissingResponseFieldError made by a caller has the names and response it was given."""
    response = httpx.Response(200)
    error = sdk.MissingResponseFieldError("CompanyData", "name", response=response)
    assert isinstance(error, sdk.UnexpectedResponseError)
    assert (error.data_class, error.field) == ("CompanyData", "name")
    assert error.response is response and "CompanyData" in error.message


def test_caller_can_construct_an_invalid_response_field_error() -> None:
    """An InvalidResponseFieldError made by a caller has the names and response it was given."""
    response = httpx.Response(200)
    error = sdk.InvalidResponseFieldError("CompanyData", "name", response=response)
    assert isinstance(error, sdk.UnexpectedResponseError)
    assert (error.data_class, error.field) == ("CompanyData", "name")
    assert error.response is response and "CompanyData" in error.message


def test_caller_can_construct_a_network_error() -> None:
    """A NetworkError made by a caller has the message it was given."""
    error = sdk.NetworkError("unavailable")
    assert error.message == str(error) == "unavailable"


def _members(error: Exception) -> dict[str, object]:
    members = dict(vars(error))
    response = members.get("response")
    if isinstance(response, httpx.Response):
        # A response has no equality of its own, so its status and body stand for it.
        members["response"] = (response.status_code, response.content)
    return members


@pytest.mark.parametrize("rebuild", [_pickled, copy.copy], ids=["pickle", "copy"])
@pytest.mark.parametrize(
    "make",
    [
        _raised_by_the_api,
        lambda: sdk.EcourierError("rejected", response=httpx.Response(500), error_code="code"),
        lambda: sdk.ValidationError(
            "invalid", response=httpx.Response(422, content=b"{}"), errors={"name": ["blank"]}
        ),
        lambda: sdk.RateLimitExceededError(
            "slow down", response=httpx.Response(429, headers={"Retry-After": "42"})
        ),
        lambda: sdk.UnexpectedResponseError(
            "unreadable", response=httpx.Response(200, content=b"{")
        ),
        lambda: sdk.MissingResponseFieldError(
            "CompanyData", "name", response=httpx.Response(200, content=b"{}")
        ),
        lambda: sdk.InvalidResponseFieldError(
            "CompanyData", "name", response=httpx.Response(200, content=b'{"name":7}')
        ),
        lambda: sdk.NetworkError("unavailable"),
    ],
    ids=[
        "an error the API raised",
        "EcourierError",
        "ValidationError",
        "RateLimitExceededError",
        "UnexpectedResponseError",
        "MissingResponseFieldError",
        "InvalidResponseFieldError",
        "NetworkError",
    ],
)
def test_error_rebuilt_by_pickle_or_copy_is_whole(
    make: Callable[[], Exception], rebuild: Callable[[Exception], Exception]
) -> None:
    """An error rebuilt by pickle or copy has its type, its message and its members."""
    error = make()
    rebuilt = rebuild(error)
    assert type(rebuilt) is type(error)
    assert str(rebuilt) == str(error)
    assert _members(rebuilt) == _members(error)


@pytest.mark.parametrize("key", [None, b"key", "", "key\n", "key \u2603"])
def test_key_the_client_cannot_use_is_refused(key: object) -> None:
    """A key that is empty, not a string, or not sendable raises ValueError with the client."""
    # A caller can pass the None or the empty string of a setting that was never set, and the
    # line break at the end of a key that was read from a file.
    with pytest.raises(ValueError, match="API key"):
        sdk.EcourierClient(cast(str, key))


@pytest.mark.parametrize("seconds", _UNWAITABLE)
def test_connect_timeout_that_cannot_be_waited_is_refused(seconds: object) -> None:
    """A connect timeout that is not a positive and finite number raises ValueError naming it."""
    with pytest.raises(ValueError, match="connect_timeout"):
        sdk.EcourierClient("key", connect_timeout=cast(float, seconds))


@pytest.mark.parametrize("seconds", _UNWAITABLE)
def test_request_timeout_that_cannot_be_waited_is_refused(seconds: object) -> None:
    """A request timeout that is not a positive and finite number raises ValueError naming it."""
    with pytest.raises(ValueError, match="request_timeout"):
        sdk.EcourierClient("key", request_timeout=cast(float, seconds))


def test_webhook_nested_beyond_the_parser_is_not_json() -> None:
    """A webhook body the parser gives up on for its depth raises the error for one not JSON."""
    with pytest.raises(ValueError):
        sdk.WebhookEventFactory.from_request_body(_NESTED)


def test_response_nested_beyond_the_parser_is_an_unreadable_body() -> None:
    """A response the parser gives up on for its depth raises the error for one not JSON."""
    with (
        local_server(answer(200, _NESTED)) as url,
        sdk.EcourierClient("key", base_url=url) as client,
        pytest.raises(sdk.UnexpectedResponseError),
    ):
        client.companies.find("company")


def test_error_response_nested_beyond_the_parser_has_the_message_for_its_status() -> None:
    """An error body the parser gives up on for its depth is read as one that is not JSON."""
    with (
        local_server(answer(404, _NESTED)) as url,
        sdk.EcourierClient("key", base_url=url) as client,
        pytest.raises(sdk.NotFoundError) as caught,
    ):
        client.companies.find("company")
    assert caught.value.message == "Request failed with status 404."


def test_webhook_with_a_number_that_is_not_finite_is_not_json() -> None:
    """Infinity, which Python's parser takes, makes a webhook body one that is not JSON."""
    with pytest.raises(ValueError):
        sdk.WebhookEventFactory.from_request_body(b'{"event":"Unknown","version":Infinity}')


def test_response_with_a_number_that_is_not_finite_is_an_unreadable_body() -> None:
    """NaN, which Python's parser takes, makes a response one that cannot be read."""
    with (
        local_server(answer(200, b'{"id":NaN}')) as url,
        sdk.EcourierClient("key", base_url=url) as client,
        pytest.raises(sdk.UnexpectedResponseError),
    ):
        client.companies.find("company")


def test_request_body_nested_beyond_the_encoder_is_refused() -> None:
    """A JSON value too deep to encode raises ValueError, and nothing is sent."""
    nested: sdk.JsonValue = []
    for _ in range(200_000):
        nested = [nested]
    with client_that_sends_nothing() as client, pytest.raises(ValueError):
        client.request("POST", "report", json=nested)


def test_page_that_is_no_object_is_an_unreadable_body() -> None:
    """A page whose body is JSON, and not an object, cannot be read as a page."""
    with (
        local_server(answer(200, b"[]")) as url,
        sdk.EcourierClient("key", base_url=url) as client,
        pytest.raises(sdk.UnexpectedResponseError) as caught,
    ):
        list(client.companies.list())
    assert type(caught.value) is sdk.UnexpectedResponseError


@pytest.mark.parametrize(
    ("content", "field"),
    [
        (b'{"data":{},"meta":{"last_page":1}}', "data"),
        (b'{"data":[7],"meta":{"last_page":1}}', "data"),
        (b'{"data":[],"meta":[]}', "meta"),
        (b'{"data":[],"meta":{"last_page":"1"}}', "meta.last_page"),
        (b'{"data":[],"meta":{"last_page":true}}', "meta.last_page"),
    ],
)
def test_part_of_a_page_of_the_wrong_type_is_named_by_its_place(content: bytes, field: str) -> None:
    """A part of a page that is not of its type raises the error for a field, naming the part."""
    with (
        local_server(answer(200, content)) as url,
        sdk.EcourierClient("key", base_url=url) as client,
        pytest.raises(sdk.InvalidResponseFieldError) as caught,
    ):
        list(client.companies.list())
    assert (caught.value.data_class, caught.value.field) == ("Page", field)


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


def test_undefined_has_a_type_of_its_own() -> None:
    """UNDEFINED is the one value of Undefined, and the default of a field that can be null."""
    contact = sdk.InvoiceContactData(name="Ada Jensen")
    assert isinstance(sdk.UNDEFINED, sdk.Undefined) and contact.phone is sdk.UNDEFINED


def test_undefined_shows_by_its_name_in_a_model() -> None:
    """The string form of a model shows a field that is left out as UNDEFINED."""
    contact = sdk.InvoiceContactData(name="Ada Jensen")
    assert (
        repr(contact) == "InvoiceContactData(name='Ada Jensen', email=UNDEFINED, phone=UNDEFINED)"
    )


@pytest.mark.parametrize("rebuild", [_pickled, copy.deepcopy], ids=["pickle", "deepcopy"])
def test_undefined_stays_itself_when_copied(
    rebuild: Callable[[sdk.InvoiceContactData], sdk.InvoiceContactData],
) -> None:
    """A model rebuilt by pickle or a deep copy still has the one UNDEFINED."""
    contact = sdk.InvoiceContactData(name="Ada Jensen")
    rebuilt = rebuild(contact)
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


def _unreadable(content: bytes) -> sdk.UnexpectedResponseError:
    with (
        local_server(answer(200, content)) as url,
        sdk.EcourierClient("key", base_url=url) as client,
        pytest.raises(sdk.UnexpectedResponseError) as raised,
    ):
        client.companies.find("company")
    return raised.value


def test_malformed_json_has_the_parser_error_with_its_position_as_cause() -> None:
    """A body that is not JSON keeps the parser's error, with the line and the place it gives."""
    content = b'{\n  "name": "zq-sensitive", stops here\n}'
    error = _unreadable(content)
    cause = error.__cause__
    assert isinstance(cause, json.JSONDecodeError)
    # The parser stops at the word that is no JSON, on the second line.
    assert (cause.lineno, cause.pos) == (2, content.index(b"stops"))
    # What a log prints for the error, with its cause, has nothing of the body.
    assert "zq-sensitive" not in "".join(traceback.format_exception(error))
    assert error.response.content == content


def test_bytes_that_are_not_text_have_a_cause_with_the_position_and_not_the_byte() -> None:
    """A body that is not UTF-8 has the codec's error as cause, without the byte it would quote."""
    # Python's codec names the byte it could not read in its message, and keeps the whole body.
    content = b'{"name": "zq-sensitive \xfe"}'
    error = _unreadable(content)
    cause = error.__cause__
    assert isinstance(cause, UnicodeDecodeError)
    assert (cause.start, cause.object) == (content.index(b"\xfe"), b"")
    formatted = "".join(traceback.format_exception(error))
    assert "zq-sensitive" not in formatted and "0xfe" not in formatted
    assert error.response.content == content


@pytest.mark.parametrize("form", [str, repr])
def test_client_string_form_omits_the_api_key(form: Callable[[object], str]) -> None:
    """A string form of a client does not show its credential."""
    key = "test-api-key"
    with sdk.EcourierClient(key, base_url="http://127.0.0.1:1/v1") as client:
        assert key not in form(client)


def test_unsendable_header_is_refused_before_a_request() -> None:
    """A header value the HTTP library cannot encode raises ValueError, and nothing is sent."""
    with client_that_sends_nothing() as client, pytest.raises(ValueError):
        client.request("GET", "report", headers={"X-Name": "snowman \u2603"})


def test_refused_header_value_is_named_by_its_header() -> None:
    """The message for a header value that cannot be sent has the name of the header."""
    with client_that_sends_nothing() as client, pytest.raises(ValueError, match="X-Name"):
        client.request("GET", "report", headers={"X-Other": "fine", "X-Name": "line\nbreak"})


def test_refused_path_parameter_is_named() -> None:
    """The message for an identifier that cannot be a path segment has the name of its parameter."""
    with client_that_sends_nothing() as client, pytest.raises(ValueError, match="participant_id"):
        client.lookup.find_participant(sdk.Channel.PEPPOL, sdk.IdentifierScheme.GLN, "..")


def test_response_value_of_the_wrong_type_is_named_and_not_quoted() -> None:
    """The message for a value a response cannot hold has the model and the field, and no value."""
    content = b'{"data":[{"id":"company","name":73190255}],"meta":{"last_page":1}}'
    with (
        local_server(answer(200, content)) as url,
        sdk.EcourierClient("key", base_url=url) as client,
        pytest.raises(sdk.InvalidResponseFieldError) as caught,
    ):
        list(client.companies.list())
    assert caught.value.message == "Invalid value in CompanyListItemData field name."


def test_value_that_is_not_json_is_refused_before_a_request() -> None:
    """A value JSON cannot hold in a data object raises ValueError, and nothing is sent."""
    # A dynamically typed caller can put a datetime in a string field.
    data = sdk.UpdateCompanyData(name=cast(str, datetime(2026, 1, 1)))
    with client_that_sends_nothing() as client, pytest.raises(ValueError):
        client.companies.update("company", data)


@pytest.mark.parametrize(
    ("quantity", "held", "quoted"),
    [
        # A Decimal is the likely mistake for an amount, which is a decimal string.
        (Decimal("7319.25"), "a value of type Decimal", "7319.25"),
        # Python's encoder refuses NaN itself, with a message that has no path.
        (float("nan"), "a number that is not finite", "nan"),
    ],
)
def test_refusal_of_a_value_that_is_not_json_has_its_path_and_not_the_value(
    quantity: object, held: str, quoted: str
) -> None:
    """The message names a refused value by its path from the argument, and does not quote it."""
    line = sdk.InvoiceLineData(id="1", name="Hours", quantity=cast(str, quantity))
    with client_that_sends_nothing() as client, pytest.raises(ValueError) as refused:
        client.documents.send_json(sdk.Channel.PEPPOL, _invoice(line))
    message = str(refused.value)
    assert message == f"document.lines[0].quantity holds {held}, which cannot be sent as JSON."
    assert quoted not in message


def test_key_that_is_not_a_string_is_refused_by_the_path_of_its_dict() -> None:
    """A dict with a key JSON cannot have raises ValueError, and the message says it is the key."""
    with client_that_sends_nothing() as client, pytest.raises(ValueError) as refused:
        client.request("POST", "report", json=cast(sdk.JsonValue, {"rows": {5: "five"}}))
    assert str(refused.value).startswith("json.rows holds a dict with a key that is not a string")


def test_field_is_written_under_its_name_on_the_wire() -> None:
    """A field whose JSON name is not its Python name is written under the JSON name."""
    # No request has such a field today, so nothing public shows this. A response has some, and
    # the writer is asked for one of those here, as it would be for a request model.
    entry = sdk.ParticipantLookupData(
        channel=sdk.Channel.PEPPOL,
        mode=sdk.Mode.TEST,
        entity_name="Acme A/S",
        country="DK",
        registration_date="2026-01-01",
        org_no="12345678",
        registry_url="https://example.org/registry",
        geo_info=None,
        additional_info=None,
        websites=[],
        contacts=[],
        document_types=[],
    )
    written = _writing.model_value(entry, sdk.ParticipantLookupData, "entry")
    assert isinstance(written, dict) and written["entityName"] == "Acme A/S"


@pytest.mark.parametrize(
    "refuse",
    [
        lambda client: sdk.EcourierClient(cast(str, _REFUSED.encode())),
        lambda client: sdk.EcourierClient("key", base_url=f"http://{_REFUSED}.example/v1"),
        lambda client: sdk.EcourierClient("key", base_url=f"https://example.org:{_REFUSED}/v1"),
        lambda client: client.request("GET", f"../{_REFUSED}"),
        lambda client: client.request("GET", "ping", headers={"X-Name": f"{_REFUSED} \u2603"}),
    ],
    ids=[
        "an API key",
        "a base URL over plain HTTP",
        "a base URL that cannot be read",
        "a path",
        "the value of a header",
    ],
)
def test_argument_error_does_not_quote_the_value_it_refuses(
    refuse: Callable[[sdk.EcourierClient], object],
) -> None:
    """The message of a refusal does not have in it the value that was refused."""
    with (
        sdk.EcourierClient("key", base_url="http://127.0.0.1:1/v1") as client,
        pytest.raises(ValueError) as refused,
    ):
        refuse(client)
    assert _REFUSED not in str(refused.value)


def test_signature_uses_constant_time_comparison() -> None:
    """Compare the supplied signature with the standard library's constant-time function."""
    with patch.object(hmac, "compare_digest", wraps=hmac.compare_digest) as compare:
        assert not sdk.WebhookSignature.verify(b"message", "0" * 64, "signing-key")
        compare.assert_called_once()


def test_fields_an_older_webhook_lacks_are_empty() -> None:
    """A field an older event lacks is None, and a list it lacks has no items."""
    event = sdk.WebhookEventFactory.from_request_body(
        b'{"event":"Document.Send.Created","event_id":"id","payload":{"document":{"id":"doc"}}}'
    )
    assert isinstance(event, sdk.DocumentWebhook)
    assert event.document.web_url is None and event.document.attempts == []
    assert event.occurred_at is None
