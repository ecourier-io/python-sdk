"""What the body of a request carries of the values a caller gave."""

import json
from collections.abc import Callable
from dataclasses import fields, is_dataclass, replace
from datetime import date
from email import policy
from email.parser import BytesParser
from enum import StrEnum
from types import NoneType
from typing import TypeVar, cast, get_args, get_origin, get_type_hints

import pytest

import ecourier as sdk

from ._http import client_that_sends_nothing, sent

_Model = TypeVar("_Model")
# A value of each type a field of a request can have, and the JSON it is written as.
_SCALARS: dict[object, tuple[object, object]] = {
    date: (date(2026, 4, 16), "2026-04-16"),
    bool: (True, True),
    int: (7, 7),
}
# A character beyond the first 65,536, which UTF-16 writes as a pair, and one that stands for
# text that was lost, which a caller can hold and mean.
_TEXT = "Zo\u00eb \U0001f600 \ufffd"
# Half of a surrogate pair. Python holds it in a string, and no encoding of Unicode carries it.
_ILL_FORMED = "zq-refused \ud83d"


def _sample(hint: object, name: str) -> tuple[object, object]:
    """Return a value of a field's type, and the JSON it is written as.

    Text is the path of its field, so that no two fields of a body hold the same.
    """
    options = [option for option in get_args(hint) if option not in (NoneType, sdk.Undefined)]
    if get_origin(hint) is list:
        value, written = _sample(options[0], name)
        return [value], [written]
    if options:
        # A union names the type to write first: `Channel | str` a Channel, `str | None` a str.
        return _sample(options[0], name)
    if isinstance(hint, type) and is_dataclass(hint):
        return _filled(hint, name)
    if isinstance(hint, type) and issubclass(hint, StrEnum):
        member = next(iter(hint))
        return member, member.value
    return (name, name) if hint is str else _SCALARS[hint]


def _filled(model: type[_Model], name: str = "") -> tuple[_Model, dict[str, object]]:
    """Return a model with every field set, and the JSON object it is written as."""
    assert is_dataclass(model)
    hints = get_type_hints(model)
    values: dict[str, object] = {}
    written: dict[str, object] = {}
    for member in fields(model):
        path = f"{name}.{member.name}" if name else member.name
        values[member.name], written[member.name] = _sample(hints[member.name], path)
    # The fields above are the dataclass's own, so they are its keyword arguments.
    return cast(_Model, model(**values)), written


def _parts(content_type: str, body: bytes) -> dict[str, bytes]:
    """Return the fields of a multipart body, by name."""
    message = BytesParser(policy=policy.default).parsebytes(
        f"Content-Type: {content_type}\r\n\r\n".encode() + body
    )
    parts: dict[str, bytes] = {}
    for part in message.iter_parts():
        payload = part.get_payload(decode=True)
        assert isinstance(payload, bytes)
        parts[str(part.get_param("name", header="content-disposition"))] = payload
    return parts


def _first_name_in_json(signer: sdk.CompanyAuthorisationSignerData) -> str:
    company = replace(_filled(sdk.CreateCompanyData)[0], signer=signer)
    _, body = sent(lambda client: client.companies.create(company))
    name: str = json.loads(body)["signer"]["first_name"]
    return name


def _first_name_in_multipart(signer: sdk.CompanyAuthorisationSignerData) -> str:
    data = sdk.SubmitAuthorisationPdfData(pdf=b"%PDF-1.7", signer=signer)
    parts = _parts(*sent(lambda client: client.companies.submit_authorisation_pdf("id", data)))
    return parts["signer[first_name]"].decode()


@pytest.mark.parametrize(
    ("model", "call", "member"),
    [
        (sdk.CreateCompanyData, lambda client, data: client.companies.create(data), None),
        (sdk.UpdateCompanyData, lambda client, data: client.companies.update("id", data), None),
        (sdk.CreateParticipantData, lambda client, data: client.participants.create(data), None),
        (
            sdk.UpdateParticipantData,
            lambda client, data: client.participants.update("id", data),
            None,
        ),
        (
            sdk.InvoiceDocumentData,
            lambda client, data: client.documents.send_json(sdk.Channel.PEPPOL, data),
            "document",
        ),
    ],
    ids=[
        "CreateCompanyData",
        "UpdateCompanyData",
        "CreateParticipantData",
        "UpdateParticipantData",
        "InvoiceDocumentData",
    ],
)
def test_every_field_of_a_request_model_reaches_the_server(
    model: type[object], call: Callable[[sdk.EcourierClient, object], object], member: str | None
) -> None:
    """A model with every field set, also in the models inside it, is sent with all of them."""
    data, written = _filled(model)
    _, body = sent(lambda client: call(client, data))
    received = json.loads(body)
    assert (received[member] if member else received) == written


def test_every_field_of_an_upload_reaches_the_server() -> None:
    """An upload with its signer is sent as a form with the file and each field of the signer."""
    signer, written = _filled(sdk.CompanyAuthorisationSignerData, "signer")
    data = sdk.SubmitAuthorisationPdfData(pdf=b"%PDF-1.7 signed", signer=signer)
    assert {member.name for member in fields(data)} == {"pdf", "signer"}
    parts = _parts(*sent(lambda client: client.companies.submit_authorisation_pdf("id", data)))
    expected = {f"signer[{name}]": str(value).encode() for name, value in written.items()}
    assert parts == {"pdf": b"%PDF-1.7 signed", **expected}


@pytest.mark.parametrize(
    "first_name_in", [_first_name_in_json, _first_name_in_multipart], ids=["JSON", "multipart"]
)
def test_text_reaches_the_server_unchanged(
    first_name_in: Callable[[sdk.CompanyAuthorisationSignerData], str],
) -> None:
    """A character outside the first plane, and a replacement character, arrive as written."""
    signer = sdk.CompanyAuthorisationSignerData(first_name=_TEXT, last_name="Jensen", title="CEO")
    assert first_name_in(signer) == _TEXT


@pytest.mark.parametrize(
    ("call", "path"),
    [
        (
            lambda client, signer: client.companies.create(
                replace(_filled(sdk.CreateCompanyData)[0], signer=signer)
            ),
            "company.signer.first_name",
        ),
        (
            lambda client, signer: client.companies.submit_authorisation_pdf(
                "id", sdk.SubmitAuthorisationPdfData(pdf=b"%PDF-1.7", signer=signer)
            ),
            "data.signer.first_name",
        ),
        (lambda client, signer: client.companies.find(signer.first_name), "company"),
    ],
    ids=["JSON", "multipart", "a path parameter"],
)
def test_text_that_is_not_well_formed_is_refused_by_its_path(
    call: Callable[[sdk.EcourierClient, sdk.CompanyAuthorisationSignerData], object], path: str
) -> None:
    """Text that no encoding carries raises ValueError naming its field, and nothing is sent."""
    signer = sdk.CompanyAuthorisationSignerData(
        first_name=_ILL_FORMED, last_name="Jensen", title="CEO"
    )
    with client_that_sends_nothing() as client, pytest.raises(ValueError) as refused:
        call(client, signer)
    message = str(refused.value)
    assert message.startswith(path + " ") and "zq-refused" not in message


@pytest.mark.parametrize("scheme", ["", "Future:Scheme"])
def test_enum_field_sends_a_string_the_sdk_does_not_know(scheme: str) -> None:
    """A field of an enum type takes any string, and an empty or unknown one is sent as it is."""
    participant = replace(_filled(sdk.CreateParticipantData)[0], scheme=scheme)
    _, body = sent(lambda client: client.participants.create(participant))
    assert json.loads(body)["scheme"] == scheme


@pytest.mark.parametrize(
    "call",
    [
        lambda client: client.companies.find(None),
        lambda client: client.companies.create(None),
        lambda client: client.companies.update("id", None),
        lambda client: client.companies.submit_authorisation_pdf("id", None),
        lambda client: client.documents.send_json(None, _filled(sdk.InvoiceDocumentData)[0]),
        lambda client: client.documents.send_json(sdk.Channel.PEPPOL, None),
        lambda client: client.documents.send_xml(None, "Peppol", "GLN", "1", "GLN", "2"),
        lambda client: client.documents.send_xml(b"<Invoice/>", "Peppol", "GLN", None, "GLN", "2"),
        lambda client: client.participants.create(None),
        lambda client: client.participants.update("id", None),
        lambda client: client.lookup.find_participant("Peppol", None, "1"),
        lambda client: client.request(None, "report"),
        lambda client: client.request("GET", None),
    ],
    ids=[
        "a path parameter",
        "a company to create",
        "a company's changes",
        "an upload",
        "the channel of a document",
        "a document",
        "the XML of a document",
        "a header of a document",
        "a participant to create",
        "a participant's changes",
        "a path parameter of a lookup",
        "the method of a general request",
        "the path of a general request",
    ],
)
def test_none_for_a_parameter_that_needs_a_value_is_refused(
    call: Callable[[sdk.EcourierClient], object],
) -> None:
    """None for a parameter that needs a value raises TypeError naming it, and nothing is sent."""
    with client_that_sends_nothing() as client, pytest.raises(TypeError, match="and not None"):
        call(client)


def test_custom_json_unicode() -> None:
    """Reject malformed text before sending and preserve valid keys and values."""
    with client_that_sends_nothing() as client:
        for value, path in [
            (_ILL_FORMED, "json"),
            ({"rows": [_ILL_FORMED]}, "json.rows[0]"),
            ({"rows": [{_ILL_FORMED: 1}]}, "A key in json.rows[0]"),
        ]:
            with pytest.raises(ValueError) as error:
                client.request("POST", "/x", json=cast(sdk.JsonValue, value))
            assert str(error.value).startswith(path + " holds")
            assert "zq-refused" not in str(error.value)
    _, body = sent(lambda client: client.request("POST", "/x", json={_TEXT: _TEXT}))
    assert json.loads(body) == {_TEXT: _TEXT}


def test_invalid_idempotency_key_is_rejected_before_sending() -> None:
    """An idempotency key cannot inject a header."""
    with client_that_sends_nothing() as client, pytest.raises(ValueError, match="Idempotency-Key"):
        client.documents.send_xml(b"xml", "Peppol", "GLN", "1", "GLN", "2", idempotency_key="a\nb")
