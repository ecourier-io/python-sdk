"""Document submission, rendering and delivery operations."""

import builtins

import httpx

from ._reading import read
from ._transport import EcourierStream, Transport, segment
from ._writing import filters, model_value
from .document_models import DocumentData, DocumentListItemData, SendDocumentData
from .enums import Channel, Direction, DocumentStatus, IdentifierScheme, Locale
from .invoice_models import InvoiceDocumentData
from .pagination import EcourierPaginator


class DocumentsResource:
    """Send, receive and inspect business documents."""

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
    ) -> EcourierPaginator[DocumentListItemData]:
        """Return a document paginator. Fetches nothing until iterated or paged.

        Args:
            status: Filter by processing status.
            channel: Filter by network.
            company_id: Limit the results to the given companies.
            direction: Select sent or received documents.
            per_page: Number of results per page, from 1 to 100.
        """
        query = filters(
            per_page, status=status, channel=channel, company_id=company_id, direction=direction
        )
        return EcourierPaginator(self._transport, "documents", query, DocumentListItemData)

    def find(self, document: str) -> DocumentData:
        """Return DocumentData with its validation results and transmission history.

        Args:
            document: The eCourier document identifier.
        """
        return read(DocumentData, self._transport.send("GET", f"documents/{segment(document)}"))

    def get(self, document: str) -> httpx.Response:
        """Return the raw document details response. Read or close the response.

        Args:
            document: The eCourier document identifier.
        """
        return self._transport.send("GET", f"documents/{segment(document)}", raw=True)

    def send_json(self, channel: Channel | str, document: InvoiceDocumentData) -> SendDocumentData:
        """Submit an invoice or credit note and return its SendDocumentData receipt.

        Args:
            channel: Network used for delivery.
            document: Invoice or credit note with its parties, lines and totals.
        """
        body = {
            "channel": channel,
            "document": model_value(document, InvoiceDocumentData, "document"),
        }
        return read(SendDocumentData, self._transport.send_json("POST", "documents/json", body))

    def send_xml(
        self,
        xml: bytes,
        channel: Channel | str,
        sender_scheme: IdentifierScheme | str,
        sender_id: str,
        recipient_scheme: IdentifierScheme | str,
        recipient_id: str,
    ) -> SendDocumentData:
        """Submit XML unchanged and return its SendDocumentData receipt.

        Args:
            xml: Original business document bytes.
            channel: Network used for delivery.
            sender_scheme: Scheme of the sender's network address.
            sender_id: Identifier within the sender's scheme.
            recipient_scheme: Scheme of the recipient's network address.
            recipient_id: Identifier within the recipient's scheme.
        """
        headers = {
            "Content-Type": "application/xml",
            "Ecourier-Channel": channel,
            "Ecourier-Sender-Scheme": sender_scheme,
            "Ecourier-Sender-Id": sender_id,
            "Ecourier-Recipient-Scheme": recipient_scheme,
            "Ecourier-Recipient-Id": recipient_id,
        }
        return read(
            SendDocumentData,
            self._transport.send("POST", "documents/xml", headers=headers, body=xml),
        )

    def content_as_xml(self, document: str) -> EcourierStream:
        """Return XML as an EcourierStream of bytes. Close the stream after reading.

        Args:
            document: The eCourier document identifier.
        """
        return EcourierStream(
            self._transport.send("GET", f"documents/{segment(document)}/xml", raw=True)
        )

    def render_as_html(
        self, document: str, *, locale: Locale | str | None = None
    ) -> EcourierStream:
        """Return HTML as an EcourierStream of bytes. Close the stream after reading.

        Args:
            document: The eCourier document identifier.
            locale: Language of the rendered document.
        """
        return EcourierStream(
            self._transport.send(
                "GET",
                f"documents/{segment(document)}/html",
                raw=True,
                query={"locale": locale} if locale is not None else None,
            )
        )

    def render_as_pdf(self, document: str, *, locale: Locale | str | None = None) -> EcourierStream:
        """Return PDF as an EcourierStream of bytes. Close the stream after reading.

        Args:
            document: The eCourier document identifier.
            locale: Language of the rendered document.
        """
        return EcourierStream(
            self._transport.send(
                "GET",
                f"documents/{segment(document)}/pdf",
                raw=True,
                query={"locale": locale} if locale is not None else None,
            )
        )

    def mark_delivered(self, document: str, *, delivered: bool = True) -> DocumentData:
        """Set the delivery acknowledgement and return the updated DocumentData.

        Args:
            document: The eCourier document identifier.
            delivered: True to acknowledge delivery, False to clear it.
        """
        return read(
            DocumentData,
            self._transport.send_json(
                "PATCH", f"documents/{segment(document)}/delivered", {"delivered": delivered}
            ),
        )
