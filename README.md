# eCourier Python SDK

Send invoices and credit notes over Peppol and NemHandel, manage participant registrations, receive documents, and process delivery events from Python. The client makes synchronous requests and works with Python 3.11 and later. [eCourier API reference](https://docs.ecourier.io/api-reference/v1)

## Installation and client

```sh
python -m pip install ecourier
```

The API key selects the team and its test or live environment. Keep the key on your backend. An empty key raises `ValueError` when the client is made. Reuse a client for multiple calls and close it with a context manager or `client.close()`. The default endpoint is `https://api.ecourier.io/v1`. Set `base_url` to override it, including the version path.

Both timeout options take seconds. `connect_timeout` limits the time to establish a connection. `request_timeout` limits every single wait for the server, and ends a response the client is still reading after that many seconds. A server that goes quiet just before then is given one more wait, so a call can outlast `request_timeout`. A client can be shared between threads. A download stream is read by one thread at a time.

A client keeps up to 100 connections. A raw response or a download stream holds one until it is read to its end or closed. A call that finds none free waits `connect_timeout` for one, and then raises `NetworkError`.

```python
import os
from datetime import date
from pathlib import Path

import httpx

import ecourier as ec


def connect() -> ec.EcourierClient:
    """Open the client with an environment-supplied key and timeouts in seconds."""
    return ec.EcourierClient(
        os.environ["ECOURIER_API_KEY"], connect_timeout=10, request_timeout=100
    )
```

```python
with connect() as client:
    for company in client.companies.list(per_page=25):
        print(company.name)
```

## Companies

Register a company before adding its participants. In the standard signing flow, direct the signer to the returned authorisation's `sign_url`. Teams using the custom signing flow can upload an agreement signed elsewhere.

```python
def register_company(client: ec.EcourierClient) -> ec.CompanyData:
    """Register a company and its authorised signer."""
    return client.companies.create(
        ec.CreateCompanyData(
            name="Acme Danmark A/S",
            country="DK",
            company_no="12345678",
            signer=ec.CompanyAuthorisationSignerData(
                first_name="Ada", last_name="Jensen", title="CEO"
            ),
        )
    )


def inspect_companies(client: ec.EcourierClient, company_id: str) -> None:
    """Iterate through matches, fetch a single page and inspect a company."""
    matches = client.companies.list(country="DK", signed=True, per_page=50)
    for company in matches.items():
        print(company.name)
    page = matches.page(2)
    print(page.total, page.current_page)
    company_details = client.companies.find(company_id)
    print(company_details.authorisation)
    response: httpx.Response = client.companies.get(company_id)
    try:
        response.read()
        print(response.json())
    finally:
        response.close()


def update_company(client: ec.EcourierClient, company_id: str, agreement: Path) -> None:
    """Update registration and submit a signed agreement in the custom flow."""
    client.companies.update(company_id, ec.UpdateCompanyData(name="Acme A/S"))
    client.companies.submit_authorisation_pdf(
        company_id,
        ec.SubmitAuthorisationPdfData(
            pdf=agreement.read_bytes(),
            signer=ec.CompanyAuthorisationSignerData(
                first_name="Ada", last_name="Jensen", title="CEO"
            ),
        ),
    )


def remove_company(client: ec.EcourierClient, company_id: str) -> None:
    """Delete the specified company."""
    client.companies.delete(company_id)
```

List methods return a lazy paginator. Iteration and `items()` request each page as needed. Use `page(number)` for a single page and its totals. Raw `get` methods return an `httpx.Response`. Call `read()` to buffer its body, or close it if you finish early.

## Participants and lookup

A participant is a company's electronic address on a network. Registration uses the company ID, identifier scheme and channels. Lookup queries the network registry for an address.

A lookup returns the participant's business card from the network's directory, and the document types it has registered, each with the profiles it accepts them with. `supported` on a profile says whether eCourier can send and receive documents with it. A participant can be registered without a business card. Its `entity_name`, `registration_date` and `org_no` are then `None`, and `websites` and `contacts` have no items, while `document_types` still lists what it can receive. `org_no` is also `None` when the business card has none, which is usual on Peppol. A participant that is not registered on the network raises `NotFoundError`.

```python
def register_participant(client: ec.EcourierClient, company_id: str) -> ec.ParticipantData:
    """Register an electronic address for a company."""
    return client.participants.create(
        ec.CreateParticipantData(
            company_id=company_id,
            scheme=ec.IdentifierScheme.GLN,
            identifier="5790000000001",
            channels=[ec.Channel.PEPPOL],
        )
    )


def inspect_participants(client: ec.EcourierClient, participant_id: str) -> None:
    """Inspect registrations and restore the default capability set."""
    for summary in client.participants.list(channel=ec.Channel.PEPPOL):
        print(summary.full_identifier)
    participant = client.participants.find(participant_id)
    print(participant.company.name)
    response = client.participants.get(participant_id)
    try:
        print(response.read())
    finally:
        response.close()
    client.participants.update(participant_id, ec.UpdateParticipantData(capability_set_id=None))


def remove_participant(client: ec.EcourierClient, participant_id: str) -> None:
    """Remove a participant registration."""
    client.participants.delete(participant_id)


def lookup(client: ec.EcourierClient, address: str) -> None:
    """Read typed details or inspect the registry's original response."""
    entry = client.lookup.find_participant(ec.Channel.PEPPOL, ec.IdentifierScheme.GLN, address)
    print(entry.entity_name, entry.org_no, entry.websites)
    for contact in entry.contacts:
        print(contact.type, contact.name, contact.phone_number, contact.email)
    for document_type in entry.document_types:
        print(document_type.type, document_type.name)
        for profile in document_type.profiles:
            print(profile.name, profile.supported)
    response = client.lookup.get(ec.Channel.PEPPOL, ec.IdentifierScheme.GLN, address)
    try:
        print(response.read())
    finally:
        response.close()
```

## Sending documents

Filter the list by `type`, `ubl_id` or `ubl_uuid`. Each accepts multiple values.
Spaces, commas and leading zeroes are part of an identifier. Each list item exposes
`ubl.id` and `ubl.uuid` when available. The creation window includes `created_from`
and excludes `created_to`. Use `datetime` values with a time zone for both bounds.
The SDK converts the bounds to UTC. The API accepts up to six fractional digits.

For JSON and XML sends, set `idempotency_key` to identify one submission.
If the outcome is uncertain, repeat the same request with the same key in the same team
and mode before expiry to get the original document ID. A different request with that
key returns HTTP 422 (`Api.IdempotencyConflict`). Quote keys containing commas.
The default lifetime is 24 hours. Set `idempotency_key_ttl` in seconds (86400 to 2592000).
The SDK does not retry automatically. A send without a key or after expiry can create a duplicate.

Pass a typed invoice or credit note to `send_json`, or supply the original bytes and network addresses to `send_xml`. Each call returns an eCourier document ID. Sending the same document twice can create two deliveries.

```python
def send_invoice(
    client: ec.EcourierClient, supplier: ec.InvoicePartyData, customer: ec.InvoicePartyData
) -> str:
    """Send an invoice and return the identifier for tracking its progress."""
    document = ec.InvoiceDocumentData(
        type=ec.InvoiceDocumentType.INVOICE,
        id="INV-1001",
        issue_date=date(2026, 4, 16),
        currency=ec.Currency.DKK,
        supplier=supplier,
        customer=customer,
        lines=[
            ec.InvoiceLineData(
                id="1",
                name="Consulting",
                quantity="1",
                unit_code="HUR",
                unit_price="100.00",
                line_total="100.00",
                tax_category=ec.InvoiceTaxCategoryData(
                    code=ec.TaxCategoryCode.S, percent="25", tax_amount="25.00"
                ),
            )
        ],
        totals=ec.InvoiceTotalsData(
            subtotal_amount="100.00", tax_amount="25.00", total_amount="125.00"
        ),
    )
    return client.documents.send_json(ec.Channel.PEPPOL, document).id


def send_xml(client: ec.EcourierClient, xml: Path, sender: str, recipient: str) -> str:
    """Send an existing XML document with explicit network addressing."""
    return client.documents.send_xml(
        xml.read_bytes(),
        ec.Channel.PEPPOL,
        ec.IdentifierScheme.GLN,
        sender,
        ec.IdentifierScheme.GLN,
        recipient,
    ).id
```

Write quantities and monetary amounts as decimal strings. For a Python `Decimal`, use `format(amount, "f")`. Calendar dates take `datetime.date`. Timestamps returned by the API are timezone-aware `datetime` values with microsecond precision.

## Receiving and rendering

Read and store the original XML before acknowledging the document. The XML, HTML and PDF methods return an `EcourierStream`, an iterator of bytes. Use `with` or call `close()` on the stream. The caller can continue reading a progressing download after the request timeout has passed.

```python
def receive(client: ec.EcourierClient, document_id: str, destination: Path) -> None:
    """Read incoming documents and acknowledge delivery after saving the original XML."""
    for summary in client.documents.list(direction=ec.Direction.RECEIVE):
        print(summary.id, summary.status)
    details = client.documents.find(document_id)
    print(details.validation.warnings)
    response = client.documents.get(document_id)
    try:
        print(response.read())
    finally:
        response.close()
    with client.documents.content_as_xml(document_id) as chunks, destination.open("wb") as output:
        for chunk in chunks:
            output.write(chunk)
    client.documents.mark_delivered(document_id)


def render_document(client: ec.EcourierClient, document_id: str) -> None:
    """Render a document as HTML or PDF and close each stream."""
    with client.documents.render_as_html(document_id, locale=ec.Locale.EN) as html:
        print(b"".join(html).decode())
    pdf: ec.EcourierStream = client.documents.render_as_pdf(document_id)
    with pdf, open("invoice.pdf", "wb") as output:
        for chunk in pdf:
            output.write(chunk)
```

## Data and optional fields

Models are frozen dataclasses with keyword-only fields. Use `dataclasses.replace` for a changed copy. Collection fields hold ordinary lists. A known enum value is a `StrEnum` member, and an unfamiliar value arrives as its original string. An omitted optional input stays out of the request. For a nullable input, passing `None` sends JSON `null`, while `ec.UNDEFINED` explicitly requests omission. Its type is `ec.Undefined`, for a value of your own that can be any of the three.

```python
def contact(phone: str | None | ec.Undefined = ec.UNDEFINED) -> ec.InvoiceContactData:
    """Leave the phone number out by default, send it when given, or send null for None."""
    return ec.InvoiceContactData(name="Ada Jensen", phone=phone)
```

## Additional endpoints

Supply a path under the configured endpoint to use the client's authentication, timeouts and error handling. Use `json=` for a JSON value, including `None`, or `body=` for raw bytes. Parameters in `query=` are sent after those of a query in the path. `headers=` adds headers, and does not replace the client's `Authorization`, `User-Agent` or `Host`.

```python
def custom_request(client: ec.EcourierClient, path: str) -> bytes:
    """Call an additional endpoint under the configured base URL."""
    response: httpx.Response = client.request("GET", path, query={"year": "2026"})
    try:
        return response.read()
    finally:
        response.close()
```

## Errors

An API error carries `message`, `status`, `error_code` and the HTTP `response`. Its body remains available through `response.content`, `response.text` or `response.json()`. A validation error also carries `errors`, a dictionary from field names to lists of messages.

| HTTP status | Exception |
| --- | --- |
| 400 | `BadRequestError` |
| 401 | `AuthenticationError` |
| 402 | `PaymentRequiredError` |
| 403 | `ForbiddenError` |
| 404 | `NotFoundError` |
| 410 | `GoneError` |
| 422 | `ValidationError` |
| 424 | `FailedDependencyError` |
| 429 | `RateLimitExceededError` |
| Other unsuccessful status | `EcourierError` |

Catch `EcourierError` to handle all API errors. Transport failures raise `NetworkError` with the underlying exception in `__cause__`, and the class of that exception at the end of the message, such as `ConnectError` or `ReadTimeout`. A call on a client that is closed raises `RuntimeError`.

The API limits how many requests a team can make in a minute, and answers 429 above the limit. The client does not send the request again. It raises `RateLimitExceededError`, whose `error_code` is `Api.RateLimitExceeded`: wait `retry_after` seconds before trying again. The error also has `limit`, the requests allowed in a minute, `remaining`, the requests left in the current minute, and `resets_at`, the time the limit resets as a `datetime` in UTC. Each is read from a header of the response, and is `None` when the response has no such header, or one that is not a whole number.

A successful response that the client cannot read raises `UnexpectedResponseError`, which has the HTTP `response`: its body is not JSON, or not a JSON object. Two errors extend it, so catching it catches all three. `MissingResponseFieldError` is for a required field that is missing, and `InvalidResponseFieldError` for a value that a field cannot hold, such as a number where the API has a string. Each names the model and the field as `data_class` and `field`. None of the three is an `EcourierError`, since the request succeeded.

An argument the client cannot send raises `ValueError`, and so does a key or a timeout it cannot use. Its message says which argument, and never what it held. For a value in a model that is not JSON, it names the field by its path, such as `document.lines[0].quantity`, and so it does for text that is not well-formed Unicode: a string with half of a surrogate pair. `None` for a parameter that needs a value raises `TypeError`.

A download stream and the response of a raw `get` method or of `request` are returned before their bodies are read. A connection that fails while you read one raises HTTPX's own exception, such as `httpx.RemoteProtocolError`, and not `NetworkError`. Every error can be pickled and copied, so it can cross to another process.

```python
def find_or_report(client: ec.EcourierClient, company_id: str) -> ec.CompanyData | None:
    """Handle a missing company while preserving other API failures."""
    try:
        return client.companies.find(company_id)
    except ec.NotFoundError:
        return None
    except ec.ValidationError as exc:
        print(exc.status, exc.error_code, exc.errors)
        raise
    except ec.RateLimitExceededError as exc:
        print(exc.retry_after, exc.limit, exc.remaining, exc.resets_at)
        raise
    except ec.UnexpectedResponseError as exc:
        print(exc.message, exc.response.status_code)
        raise
```

## Webhooks

Verify the signature over the exact request bytes **before parsing**. Deduplicate deliveries by `event.event_id` because eCourier retries delivery. Record the event durably, respond with a 2xx promptly, and perform slower work separately. [Webhook reference](https://docs.ecourier.io/api-reference/webhooks)

```python
def verified_event(body: bytes, headers: dict[str, str], secret: str) -> ec.WebhookEvent:
    """Authenticate the original bytes before constructing a typed event."""
    if not ec.WebhookSignature.verify(body, headers.get("Signature"), secret):
        raise ValueError("Invalid webhook signature")
    return ec.WebhookEventFactory.from_request_body(body)
```

Use `isinstance(event, ec.DocumentWebhook)` to read the document snapshot. A field introduced after an older event can hold `None`, or an empty list for a collection, even when the REST type requires a value. An `UnknownWebhook` retains the event name and original JSON payload.

## Licence

MIT. [Licence](LICENSE)
