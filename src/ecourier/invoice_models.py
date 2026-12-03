"""Inputs for invoices and credit notes submitted as JSON."""

from dataclasses import dataclass
from datetime import date

from ._writing import UNDEFINED, Undefined
from .enums import (
    AccountSchemeId,
    Currency,
    IdentifierScheme,
    InvoiceDocumentType,
    PaymentMeansCode,
    TaxCategoryCode,
)


@dataclass(frozen=True, kw_only=True)
class InvoiceDocumentReferenceData:
    """A reference to an earlier invoice."""

    id: str
    """Number of the earlier invoice. At most 100 characters."""
    issue_date: date | None | Undefined = UNDEFINED
    """Issue date of the earlier invoice."""


@dataclass(frozen=True, kw_only=True)
class ParticipantIdentifier:
    """A participant identifier with its scheme."""

    scheme: IdentifierScheme | str
    """The scheme of the identifier."""
    id: str
    """The identifier itself. At most 50 characters."""


@dataclass(frozen=True, kw_only=True)
class SimplifiedAddressData:
    """The simplified address of a party."""

    street_name: str
    """Street + number, or a single address line. At most 200 characters."""
    city: str
    """City. At most 100 characters."""
    postal_code: str
    """Postal code. At most 20 characters."""
    country: str
    """Country (ISO 3166-1 alpha-2)."""


@dataclass(frozen=True, kw_only=True)
class InvoiceContactData:
    """The contact person of a party."""

    name: str | None | Undefined = UNDEFINED
    """Contact name. At most 200 characters."""
    email: str | None | Undefined = UNDEFINED
    """Contact email. At most 200 characters."""
    phone: str | None | Undefined = UNDEFINED
    """Contact phone. At most 50 characters."""


@dataclass(frozen=True, kw_only=True)
class InvoicePartyData:
    """The supplier or the customer of a document."""

    participant: ParticipantIdentifier
    """Participant identifier used for network addressing (sender/recipient)."""
    name: str
    """Legal name. At most 200 characters."""
    simplified_address: SimplifiedAddressData
    """Simplified address."""
    registration_number: str | None | Undefined = UNDEFINED
    """Company registration number. At most 50 characters."""
    vat_id: str | None | Undefined = UNDEFINED
    """VAT identifier. At most 50 characters."""
    contact: InvoiceContactData | None | Undefined = UNDEFINED
    """Contact person."""


@dataclass(frozen=True, kw_only=True)
class InvoiceTaxCategoryData:
    """The tax category of a line."""

    code: TaxCategoryCode | str
    """Tax category code (UNCL 5305)."""
    percent: str | None | Undefined = UNDEFINED
    """VAT rate percentage (decimal as string), from 0 to 100.

    Must be above 0 for S, AA, L and M, and 0 for the other categories.
    """
    exemption_reason: str | None | Undefined = UNDEFINED
    """Exemption reason. At most 500 characters."""
    tax_amount: str | None | Undefined = UNDEFINED
    r"""Tax amount for this line in document currency (decimal as string).

    Not yet required, but new integrations should start sending it. Give it on every line or on
    none: once one line has it, the API answers 422 unless every line does.

    At most 50 characters. Digits with an optional sign and an optional decimal point, matching
    ^[+-]?(\d+(\.\d*)?|\.\d+)$.
    """


@dataclass(frozen=True, kw_only=True)
class InvoiceLineData:
    """A line of an invoice or a credit note."""

    id: str
    """Line identifier. At most 100 characters."""
    name: str
    """Line item name. At most 200 characters."""
    description: str | None | Undefined = UNDEFINED
    """Line item description. At most 1000 characters."""
    quantity: str | None | Undefined = UNDEFINED
    r"""Quantity (decimal as string).

    At most 50 characters. Digits with an optional sign and an optional decimal point, matching
    ^[+-]?(\d+(\.\d*)?|\.\d+)$.
    """
    unit_code: str | None = None
    """UN/ECE unit code. At most 10 characters.

    The API uses C62 when it is left out.
    """
    unit_price: str | None | Undefined = UNDEFINED
    r"""Unit price (excl. tax) in document currency (decimal as string).

    At most 50 characters. Digits with an optional sign and an optional decimal point, matching
    ^[+-]?(\d+(\.\d*)?|\.\d+)$.
    """
    line_total: str | None | Undefined = UNDEFINED
    r"""Line total (excl. tax) in document currency (decimal as string).

    At most 50 characters. Digits with an optional sign and an optional decimal point, matching
    ^[+-]?(\d+(\.\d*)?|\.\d+)$.
    """
    tax_category: InvoiceTaxCategoryData | None | Undefined = UNDEFINED
    """Tax category."""
    item_id: str | None | Undefined = UNDEFINED
    """Standard item identifier (GTIN, 8, 12, 13 or 14 digits)."""
    sellers_item_id: str | None | Undefined = UNDEFINED
    """Seller's item identifier. At most 100 characters."""
    buyers_item_id: str | None | Undefined = UNDEFINED
    """Buyer's item identifier. At most 100 characters."""


@dataclass(frozen=True, kw_only=True)
class InvoicePaymentAccountData:
    """The account of the payee."""

    id: str
    """Account identifier (e.g. IBAN, BBAN). At most 100 characters."""
    scheme: AccountSchemeId | str
    """Account scheme identifier."""
    bank_id: str | None | Undefined = UNDEFINED
    """The BIC for IBAN accounts, or the 4-digit registration number for DK:BBAN.

    At most 100 characters.
    """
    bank_name: str | None | Undefined = UNDEFINED
    """Bank name. At most 200 characters."""


@dataclass(frozen=True, kw_only=True)
class InvoicePaymentMeansData:
    """A payment means entry: how a document is paid, and to which account."""

    id: int | None | Undefined = UNDEFINED
    """Payment means identifier (sequence number). At most 100.

    Peppol discourages it, so leave it out on Peppol unless your recipient needs it. On NemHandel,
    set it when there is more than one payment means.
    """
    code: PaymentMeansCode | str
    """Payment means code (UNCL 4461).

    Some networks and countries only accept certain codes. If the code isn't accepted for this
    supplier, customer and channel, the API rejects it and suggests one that is.
    """
    account: InvoicePaymentAccountData
    """Payee account details."""
    remittance_text: str | None | Undefined = UNDEFINED
    """Remittance information / payment reference text.

    At most 200 characters, and at most 20 characters for DK:BBAN accounts on NemHandel.
    """


@dataclass(frozen=True, kw_only=True)
class InvoicePaymentData:
    """Payment information of a document."""

    payment_means: list[InvoicePaymentMeansData] | None | Undefined = UNDEFINED
    """Payment means entries (bank transfer, FIK/Giro, etc.)."""
    payment_terms_note: str | None | Undefined = UNDEFINED
    """Payment terms note. At most 1000 characters."""


@dataclass(frozen=True, kw_only=True)
class InvoiceTotalsData:
    """The totals of a document, for control and validation."""

    subtotal_amount: str
    r"""Subtotal amount (line extension total) in document currency.

    At most 50 characters. Digits with an optional sign and an optional decimal point, matching
    ^[+-]?(\d+(\.\d*)?|\.\d+)$.
    """
    tax_amount: str
    r"""Total tax amount in document currency.

    At most 50 characters. Digits with an optional sign and an optional decimal point, matching
    ^[+-]?(\d+(\.\d*)?|\.\d+)$.
    """
    total_amount: str
    r"""Grand total amount (tax inclusive) in document currency.

    At most 50 characters. Digits with an optional sign and an optional decimal point, matching
    ^[+-]?(\d+(\.\d*)?|\.\d+)$.
    """


@dataclass(frozen=True, kw_only=True)
class InvoiceDocumentData:
    """Canonical invoice/credit note document.

    eCourier converts it to the appropriate XML schema for the channel it is sent on.
    """

    type: InvoiceDocumentType | str
    """Document type."""
    id: str
    """Invoice or credit note number. At most 30 characters."""
    uuid: str | None | Undefined = UNDEFINED
    """UUID of the document.

    On NemHandel it is written to the document XML and returned as ubl.uuid of the document, and
    one is generated when omitted. Ignored for Peppol. It does not prevent duplicates: sending the
    same UUID twice delivers two documents.
    """
    issue_date: date
    """Issue date."""
    due_date: date | None | Undefined = UNDEFINED
    """Due date."""
    invoice_document_references: list[InvoiceDocumentReferenceData] | None | Undefined = UNDEFINED
    """References to earlier invoices. On a credit note: the invoices it credits.

    Each one is written to the document XML as a BillingReference.
    """
    order_reference: str | None | Undefined = UNDEFINED
    """Order reference (typically the buyer's purchase order number). At most 100 characters."""
    currency: Currency | str
    """Document currency."""
    supplier: InvoicePartyData
    """Seller/supplier party."""
    customer: InvoicePartyData
    """Buyer/customer party."""
    lines: list[InvoiceLineData]
    """Invoice lines. At least 1 item."""
    payment: InvoicePaymentData | None = None
    """Payment information."""
    totals: InvoiceTotalsData
    """Totals for control/validation."""
