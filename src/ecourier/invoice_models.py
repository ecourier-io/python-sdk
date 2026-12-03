"""Inputs for invoices and credit notes submitted as JSON."""

from dataclasses import dataclass
from datetime import date
from types import EllipsisType

from ._writing import UNDEFINED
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
    """Reference to an earlier invoice."""

    id: str
    """Referenced invoice number, up to 100 characters."""
    issue_date: date | None | EllipsisType = UNDEFINED
    """Date on the referenced invoice."""


@dataclass(frozen=True, kw_only=True)
class ParticipantIdentifier:
    """Electronic address of a supplier or customer."""

    scheme: IdentifierScheme | str
    """Scheme used by the network to identify the party."""
    id: str
    """Identifier within the scheme, up to 50 characters."""


@dataclass(frozen=True, kw_only=True)
class SimplifiedAddressData:
    """Postal address for an invoicing party."""

    street_name: str
    """Street address, up to 200 characters."""
    city: str
    """City name, up to 100 characters."""
    postal_code: str
    """Postal code, up to 20 characters."""
    country: str
    """Two-letter country code."""


@dataclass(frozen=True, kw_only=True)
class InvoiceContactData:
    """Contact details for questions about an invoice."""

    name: str | None | EllipsisType = UNDEFINED
    """Contact person's name, up to 200 characters."""
    email: str | None | EllipsisType = UNDEFINED
    """Email address, up to 200 characters."""
    phone: str | None | EllipsisType = UNDEFINED
    """Telephone number, up to 50 characters."""


@dataclass(frozen=True, kw_only=True)
class InvoicePartyData:
    """Supplier or customer identified in an invoice."""

    participant: ParticipantIdentifier
    """Network address used to send or receive the document."""
    name: str
    """Registered legal name, up to 200 characters."""
    simplified_address: SimplifiedAddressData
    """Postal address used on the document."""
    registration_number: str | None | EllipsisType = UNDEFINED
    """Company registration number, up to 50 characters."""
    vat_id: str | None | EllipsisType = UNDEFINED
    """VAT identifier, up to 50 characters."""
    contact: InvoiceContactData | None | EllipsisType = UNDEFINED
    """Contact person for this party."""


@dataclass(frozen=True, kw_only=True)
class InvoiceTaxCategoryData:
    """VAT treatment for an individual invoice line."""

    code: TaxCategoryCode | str
    """VAT category for the supplied goods or services."""
    percent: str | None | EllipsisType = UNDEFINED
    """Decimal VAT rate from 0 to 100."""
    exemption_reason: str | None | EllipsisType = UNDEFINED
    """Reason for exemption, up to 500 characters."""
    tax_amount: str | None | EllipsisType = UNDEFINED
    """Signed decimal tax amount, up to 50 characters. Supply on every line or none."""


@dataclass(frozen=True, kw_only=True)
class InvoiceLineData:
    """Line item billed on an invoice or credit note."""

    id: str
    """Line identifier, up to 100 characters."""
    name: str
    """Item name, up to 200 characters."""
    description: str | None | EllipsisType = UNDEFINED
    """Item description, up to 1000 characters."""
    quantity: str | None | EllipsisType = UNDEFINED
    """Signed decimal quantity, up to 50 characters."""
    unit_code: str | None = None
    """UN/ECE unit code, up to 10 characters."""
    unit_price: str | None | EllipsisType = UNDEFINED
    """Signed decimal unit price excluding tax, up to 50 characters."""
    line_total: str | None | EllipsisType = UNDEFINED
    """Signed decimal line amount excluding tax, up to 50 characters."""
    tax_category: InvoiceTaxCategoryData | None | EllipsisType = UNDEFINED
    """VAT category, rate and line tax."""
    item_id: str | None | EllipsisType = UNDEFINED
    """GTIN of 8, 12, 13 or 14 digits."""
    sellers_item_id: str | None | EllipsisType = UNDEFINED
    """Seller's item code, up to 100 characters."""
    buyers_item_id: str | None | EllipsisType = UNDEFINED
    """Buyer's item code, up to 100 characters."""


@dataclass(frozen=True, kw_only=True)
class InvoicePaymentAccountData:
    """Bank account to credit with payment."""

    id: str
    """Account number, up to 100 characters."""
    scheme: AccountSchemeId | str
    """Scheme used for the account number."""
    bank_id: str | None | EllipsisType = UNDEFINED
    """BIC or Danish registration number, up to 100 characters."""
    bank_name: str | None | EllipsisType = UNDEFINED
    """Name of the bank, up to 200 characters."""


@dataclass(frozen=True, kw_only=True)
class InvoicePaymentMeansData:
    """Payment method and the account that receives the funds."""

    id: int | None | EllipsisType = UNDEFINED
    """Sequence number, up to 100. Used for multiple means on NemHandel."""
    code: PaymentMeansCode | str
    """Payment instrument code."""
    account: InvoicePaymentAccountData
    """Bank account to receive the payment."""
    remittance_text: str | None | EllipsisType = UNDEFINED
    """Payment reference, up to 200 characters (20 for DK:BBAN on NemHandel)."""


@dataclass(frozen=True, kw_only=True)
class InvoicePaymentData:
    """Payment instructions appearing on a document."""

    payment_means: list[InvoicePaymentMeansData] | None | EllipsisType = UNDEFINED
    """Payment methods and accounts."""
    payment_terms_note: str | None | EllipsisType = UNDEFINED
    """Free-text payment terms, up to 1000 characters."""


@dataclass(frozen=True, kw_only=True)
class InvoiceTotalsData:
    """Control totals expressed in the document currency."""

    subtotal_amount: str
    """Signed decimal line extension total, up to 50 characters."""
    tax_amount: str
    """Signed decimal total VAT, up to 50 characters."""
    total_amount: str
    """Signed decimal tax-inclusive amount, up to 50 characters."""


@dataclass(frozen=True, kw_only=True)
class InvoiceDocumentData:
    """Invoice or credit note to send through a network."""

    type: InvoiceDocumentType | str
    """Invoice or credit note."""
    id: str
    """Document number, up to 30 characters."""
    uuid: str | None | EllipsisType = UNDEFINED
    """NemHandel document UUID. Reusing the UUID can still deliver a second document."""
    issue_date: date
    """Calendar date of issue."""
    due_date: date | None | EllipsisType = UNDEFINED
    """Calendar date on which payment is due."""
    invoice_document_references: list[InvoiceDocumentReferenceData] | None | EllipsisType = (
        UNDEFINED
    )
    """Earlier invoices referenced by the document."""
    order_reference: str | None | EllipsisType = UNDEFINED
    """Buyer's order reference, up to 100 characters."""
    currency: Currency | str
    """Document currency."""
    supplier: InvoicePartyData
    """Seller supplying the goods or services."""
    customer: InvoicePartyData
    """Buyer receiving the document."""
    lines: list[InvoiceLineData]
    """One or more invoice lines."""
    payment: InvoicePaymentData | None = None
    """Optional payment instructions."""
    totals: InvoiceTotalsData
    """Totals used to validate the invoice."""
