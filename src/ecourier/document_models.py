"""Delivery status, participants and document metadata."""

from dataclasses import dataclass
from datetime import datetime

from .enums import (
    Channel,
    Direction,
    DocumentAttemptStatus,
    DocumentStatus,
    DocumentType,
    IdentifierScheme,
    Mode,
    SubmissionFormat,
)


@dataclass(frozen=True, kw_only=True)
class DocumentParticipantData:
    """A sending or receiving party of a document, as routed on the network."""

    full_identifier: str
    """The scheme and identifier combined into a single ICD-prefixed identifier, such as
    0088:5790000435944.
    """
    scheme: IdentifierScheme | str
    """Participant identifier scheme code (for example GLN, DK:CVR)."""
    scheme_icd: str
    """The ICD code for the scheme, used in Peppol-style actor identifiers, such as 0088."""
    identifier: str
    """Participant identifier in the given scheme (without scheme prefix)."""


@dataclass(frozen=True, kw_only=True)
class DocumentCompanyData:
    """The company associated with a document."""

    id: str
    """ID of the company in eCourier."""
    name: str
    """Name of the company."""


@dataclass(frozen=True, kw_only=True)
class DocumentAttemptData:
    """A delivery attempt for a document."""

    status: DocumentAttemptStatus | str
    """Outcome of the delivery attempt."""
    error_message: str | None
    """Human-readable description of why the attempt failed, when available."""
    e2e_message_uuid: str
    """End-to-end message UUID used for this attempt."""
    e2e_transmission_id: str | None
    """Transmission identifier assigned by the network, when the attempt succeeded."""
    created_at: datetime
    """When the attempt was started, in UTC with whole seconds."""


@dataclass(frozen=True, kw_only=True)
class DocumentUblData:
    """UBL identifiers and profile metadata extracted from a document."""

    id: str | None
    """UBL document identifier (often the business document number), when extracted."""
    uuid: str | None
    """UBL UUID for the document instance, when extracted."""
    profile_id: str | None
    """UBL ProfileID value when extracted from the document."""
    customization_id: str | None
    """UBL CustomizationID value when extracted from the document."""


@dataclass(frozen=True, kw_only=True)
class DocumentValidationIssueData:
    """An issue found when a document was validated."""

    code: str | None
    """Machine-readable code for the failed rule, when available."""
    message: str
    """Human-readable description of the validation issue."""
    location: str | None
    """Location of the issue within the document, when available.

    Either an XPath (for schematron rule violations) or a line number, for example "Line 3" (for
    XML schema/XSD errors).
    """


@dataclass(frozen=True, kw_only=True)
class DocumentValidationData:
    """Validation errors and warnings found for a document."""

    errors: list[DocumentValidationIssueData]
    """Critical issues that caused the document to fail validation."""
    warnings: list[DocumentValidationIssueData]
    """Non-critical issues found during validation."""


@dataclass(frozen=True, kw_only=True)
class DocumentData:
    """A document, including its participants, delivery status, and UBL metadata.

    A webhook event holds the document as it was when the event happened. Read from an event that
    is older than a field, the field is None, or a list with no items, whatever its type says.
    """

    id: str
    """eCourier document identifier (ULID)."""
    status: DocumentStatus | str
    """The latest delivery status for the document."""
    channel: Channel | str
    """Transport channel for the document (for example Peppol)."""
    mode: Mode | str
    """Whether this document is on the Live network or the Test network."""
    direction: Direction | str
    """Whether this document was sent or received."""
    type: DocumentType | str
    """Document type, for example Invoice or CreditNote."""
    submission_format: SubmissionFormat | str
    """The format the document was originally submitted in: XML or JSON."""
    sender: DocumentParticipantData
    """Sending party (participant) as routed on the network."""
    recipient: DocumentParticipantData
    """Receiving party (participant) as routed on the network."""
    latest_e2e_message_uuid: str | None
    """End-to-end message UUID of the latest successful delivery, when available."""
    latest_e2e_transmission_id: str | None
    """Transmission identifier from the latest successful delivery, when available."""
    company: DocumentCompanyData | None
    """The company associated with the document - either as a sender or recipient."""
    web_url: str
    """URL to open this document in the eCourier web portal."""
    created_at: datetime
    """When the document was created, in UTC with whole seconds."""
    transmitted_at: datetime | None
    """When the document was transmitted between the two access points, in UTC with whole
    seconds.
    """
    ubl: DocumentUblData
    """UBL identifiers and profile metadata extracted from the document, when present."""
    validation: DocumentValidationData
    """Validation errors and warnings found for this document, if any."""
    attempts: list[DocumentAttemptData]
    """Delivery attempts for the document, oldest first. Empty for received documents."""


@dataclass(frozen=True, kw_only=True)
class DocumentListUblData:
    """Identifiers extracted from a listed document."""

    id: str | None
    """Business document number, if present."""
    uuid: str | None
    """Business document UUID, if present."""


@dataclass(frozen=True, kw_only=True)
class DocumentListItemData:
    """A document as a list of documents has it."""

    id: str
    """eCourier document identifier (ULID)."""
    status: DocumentStatus | str
    """The latest delivery status for the document."""
    channel: Channel | str
    """Transport channel for the document (for example Peppol)."""
    direction: Direction | str
    """Whether this document was sent or received."""
    type: DocumentType | str
    """Document type, for example Invoice or CreditNote."""
    created_at: datetime
    """When the document was created, in UTC with whole seconds."""
    company: DocumentCompanyData | None
    """The company associated with the document - either as a sender or recipient."""
    ubl: DocumentListUblData
    """Identifiers in the business document."""
    web_url: str
    """URL to open this document in the eCourier web portal."""


@dataclass(frozen=True, kw_only=True)
class SendDocumentData:
    """The document that a send created."""

    id: str
    """The unique identifier of the document."""
