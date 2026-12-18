"""Document submission, rendering and delivery operations."""

import builtins
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx

from ._reading import read
from ._transport import EcourierStream, Transport, segment
from ._writing import filters, required
from .document_models import DocumentData, DocumentListItemData, SendDocumentData
from .enums import Channel, Direction, DocumentStatus, DocumentType, IdentifierScheme, Locale
from .invoice_models import InvoiceDocumentData
from .pagination import EcourierPaginator


@dataclass(frozen=True, kw_only=True)
class _SendJsonBody:
    """The body of a document sent as JSON: the two arguments of send_json."""

    channel: Channel | str
    document: InvoiceDocumentData


def _submission_headers(key: str | None, ttl: int | None) -> dict[str, str]:
    headers = {}
    if key is not None:
        headers["Idempotency-Key"] = key
    if ttl is not None:
        headers["Idempotency-Key-TTL"] = str(ttl)
    return headers


def _utc(value: datetime) -> str:
    if value.utcoffset() is None:
        raise ValueError("A creation timestamp needs a time zone.")
    stamp = value.astimezone(UTC).isoformat(timespec="microseconds")
    return stamp.removesuffix("+00:00").rstrip("0").rstrip(".") + "Z"


class DocumentsResource:
    """The documents the authenticated team has sent and received.

    A document is sent as JSON or as XML, and is read back with its delivery status, its content
    and its rendering.
    """

    def __init__(self, transport: Transport) -> None:
        """Bind this resource to the client connection pool.

        Args:
            transport: Connection pool owned by the eCourier client.
        """
        self._transport = transport

    def list(
        self,
        *,
        status: DocumentStatus | str | builtins.list[DocumentStatus | str] | None = None,
        channel: Channel | str | builtins.list[Channel | str] | None = None,
        company_id: str | builtins.list[str] | None = None,
        direction: Direction | str | builtins.list[Direction | str] | None = None,
        per_page: int = 25,
        type: DocumentType | str | builtins.list[DocumentType | str] | None = None,
        ubl_id: str | builtins.list[str] | None = None,
        ubl_uuid: str | builtins.list[str] | None = None,
        created_from: datetime | None = None,
        created_to: datetime | None = None,
    ) -> EcourierPaginator[DocumentListItemData]:
        """List documents. No request is made until the returned paginator is used.

        Get a paginated list of documents for the authenticated team and mode. This includes both
        sent and received documents. Results are ordered by creation time (newest first).

        Args:
            status: Match any of the given document statuses.
            channel: Match any of the given channels.
            company_id: Exact match on company ID.
            direction: Match any of the given directions.
            per_page: How many results to return per page, from 1 to 100.
            type: Business document types to include.
            ubl_id: Exact business document numbers.
            ubl_uuid: Exact business document UUIDs.
            created_from: Inclusive creation time with time zone.
            created_to: Exclusive creation time with time zone.

        Returns:
            An EcourierPaginator of DocumentListItemData. Iterate over it for every document, or
            call its page(number) for one page.
        """
        query = filters(
            per_page,
            status=status,
            channel=channel,
            company_id=company_id,
            direction=direction,
            type=type,
            ubl_id=ubl_id,
            ubl_uuid=ubl_uuid,
        )
        if created_from is not None:
            query["filter[created_from]"] = _utc(created_from)
        if created_to is not None:
            query["filter[created_to]"] = _utc(created_to)
        return EcourierPaginator(self._transport, "documents", query, DocumentListItemData)

    def find(self, document: str) -> DocumentData:
        """Get all details about a given document.

        Args:
            document: The document ID.

        Returns:
            The document, as DocumentData.
        """
        return read(
            DocumentData, self._transport.send("GET", f"documents/{segment(document, 'document')}")
        )

    def get(self, document: str) -> httpx.Response:
        """Return the HTTP response of find, for a caller who reads the response itself.

        It makes the request that find makes, and raises the same errors for a status. The body of
        the response has not been read: read it or close the response, which holds a connection
        until then.

        Args:
            document: The document ID.

        Returns:
            The httpx.Response with all details about the document.
        """
        return self._transport.send("GET", f"documents/{segment(document, 'document')}", raw=True)

    def send_json(
        self,
        channel: Channel | str,
        document: InvoiceDocumentData,
        *,
        idempotency_key: str | None = None,
        idempotency_key_ttl: int | None = None,
    ) -> SendDocumentData:
        """Send your invoices and credit notes as simplified JSON.

        eCourier converts it to the appropriate XML schema for the selected channel, so you only
        need to maintain one schema on your end.

        Args:
            channel: The channel to send the document via.
            document: The invoice or credit note document to send.
            idempotency_key: Key for repeating the same submission.
            idempotency_key_ttl: Key lifetime in seconds.

        Returns:
            SendDocumentData, with the id of the document that was created.
        """
        body = _SendJsonBody(
            channel=required(channel, "channel"), document=required(document, "document")
        )
        return read(
            SendDocumentData,
            self._transport.send_json(
                "POST",
                "documents/json",
                body,
                _SendJsonBody,
                headers=_submission_headers(idempotency_key, idempotency_key_ttl),
            ),
        )

    def send_xml(
        self,
        xml: bytes,
        channel: Channel | str,
        sender_scheme: IdentifierScheme | str,
        sender_id: str,
        recipient_scheme: IdentifierScheme | str,
        recipient_id: str,
        *,
        idempotency_key: str | None = None,
        idempotency_key_ttl: int | None = None,
    ) -> SendDocumentData:
        """Send your document as raw XML and maintain full control over the XML.

        The document is accepted immediately; schema and rule validation run asynchronously in a
        queue. Use find or webhooks to see validation or delivery outcomes. You must use the
        appropriate XML schema for the given channel. More information:
        https://docs.ecourier.io/documentation/sending#sending-as-xml.

        Args:
            xml: The document, as the bytes of its XML. They are sent as they are.
            channel: The channel to send the document to.
            sender_scheme: The identifier scheme for the sender.
            sender_id: The sender identifier within the given scheme.
            recipient_scheme: The identifier scheme for the recipient.
            recipient_id: The recipient identifier within the given scheme.
            idempotency_key: Key for repeating the same submission.
            idempotency_key_ttl: Key lifetime in seconds.

        Returns:
            SendDocumentData, with the id of the document that was created.
        """
        headers = {
            **_submission_headers(idempotency_key, idempotency_key_ttl),
            "Content-Type": "application/xml",
            "Ecourier-Channel": required(channel, "channel"),
            "Ecourier-Sender-Scheme": required(sender_scheme, "sender_scheme"),
            "Ecourier-Sender-Id": required(sender_id, "sender_id"),
            "Ecourier-Recipient-Scheme": required(recipient_scheme, "recipient_scheme"),
            "Ecourier-Recipient-Id": required(recipient_id, "recipient_id"),
        }
        return read(
            SendDocumentData,
            self._transport.send(
                "POST", "documents/xml", headers=headers, body=required(xml, "xml")
            ),
        )

    def content_as_xml(self, document: str) -> EcourierStream:
        """Get the content of a document as XML.

        Args:
            document: The document ID.

        Returns:
            An EcourierStream of the bytes of the XML, read from the connection as they arrive.
            Close it when done, or use it in a with statement, which closes it.
        """
        return EcourierStream(
            self._transport.send("GET", f"documents/{segment(document, 'document')}/xml", raw=True)
        )

    def render_as_html(
        self, document: str, *, locale: Locale | str | None = None
    ) -> EcourierStream:
        """Render the document's XML content as a human-readable HTML page (experimental).

        This endpoint is experimental. HTML rendering is still work in progress and may change.

        Args:
            document: The document ID.
            locale: The language used for labels in the rendered document. Left out, the API uses
                en.

        Returns:
            An EcourierStream of the bytes of the HTML, read from the connection as they arrive.
            Close it when done, or use it in a with statement, which closes it.

        Raises:
            GoneError: The document's XML is no longer stored (410).
            ValidationError: The document type has no rendering (only invoices and credit notes
                do, except XRechnung Extension documents), or the document cannot be rendered
                (422).
        """
        return EcourierStream(
            self._transport.send(
                "GET",
                f"documents/{segment(document, 'document')}/html",
                raw=True,
                query={"locale": locale} if locale is not None else None,
            )
        )

    def render_as_pdf(self, document: str, *, locale: Locale | str | None = None) -> EcourierStream:
        """Render the document's XML content as a human-readable PDF (experimental).

        This endpoint is experimental. PDF rendering is still work in progress and may change.

        Args:
            document: The document ID.
            locale: The language used for labels in the rendered document. Left out, the API uses
                en.

        Returns:
            An EcourierStream of the bytes of the PDF, read from the connection as they arrive.
            Close it when done, or use it in a with statement, which closes it.

        Raises:
            GoneError: The document's XML is no longer stored (410).
            ValidationError: The document type has no rendering (only invoices and credit notes
                do, except XRechnung Extension documents), or the document cannot be rendered
                (422).
        """
        return EcourierStream(
            self._transport.send(
                "GET",
                f"documents/{segment(document, 'document')}/pdf",
                raw=True,
                query={"locale": locale} if locale is not None else None,
            )
        )

    def mark_delivered(self, document: str, *, delivered: bool = True) -> DocumentData:
        """Change the delivery status of a received document.

        Set delivered to True to mark it as Delivered, or to False to move it back to Ready. Only
        documents with direction Receive and status Ready or Delivered can be updated.

        Args:
            document: The document ID.
            delivered: Whether the document has been delivered. Set to False to move it back to
                Ready.

        Returns:
            The document with its new status, as DocumentData.
        """
        return read(
            DocumentData,
            self._transport.send_json(
                "PATCH",
                f"documents/{segment(document, 'document')}/delivered",
                {"delivered": delivered},
            ),
        )
