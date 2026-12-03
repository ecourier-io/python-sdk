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
    """Electronic address involved in a transmission."""

    full_identifier: str
    """Qualified network address."""
    scheme: IdentifierScheme | str
    """Identifier scheme."""
    scheme_icd: str
    """International code designator."""
    identifier: str
    """Identifier within the scheme."""


@dataclass(frozen=True, kw_only=True)
class DocumentCompanyData:
    """Company associated with a document."""

    id: str
    """Unique eCourier company identifier."""
    name: str
    """Legal name of the company."""


@dataclass(frozen=True, kw_only=True)
class DocumentAttemptData:
    """One attempt to transmit a document."""

    status: DocumentAttemptStatus | str
    """Result of the attempt."""
    error_message: str | None
    """Diagnostic returned for a failed attempt."""
    e2e_message_uuid: str
    """End-to-end message identifier."""
    e2e_transmission_id: str | None
    """End-to-end transmission identifier when available."""
    created_at: datetime
    """Time the transmission attempt was recorded."""


@dataclass(frozen=True, kw_only=True)
class DocumentUblData:
    """Metadata extracted from the business document."""

    id: str | None
    """Business document number."""
    uuid: str | None
    """UUID supplied in the UBL document."""
    profile_id: str | None
    """UBL business process profile identifier."""
    customization_id: str | None
    """UBL specification identifier."""


@dataclass(frozen=True, kw_only=True)
class DocumentValidationIssueData:
    """Location and explanation of a validation finding."""

    code: str | None
    """Validation rule identifier."""
    message: str
    """Explanation of the finding."""
    location: str | None
    """Location in the submitted document."""


@dataclass(frozen=True, kw_only=True)
class DocumentValidationData:
    """Validation results for a document."""

    errors: list[DocumentValidationIssueData]
    """Findings that prevent successful validation."""
    warnings: list[DocumentValidationIssueData]
    """Non-fatal findings."""


@dataclass(frozen=True, kw_only=True)
class DocumentData:
    """Document details including its delivery and validation history."""

    id: str
    """eCourier document identifier."""
    status: DocumentStatus | str
    """Current processing status."""
    channel: Channel | str
    """Network used for transmission."""
    mode: Mode | str
    """Test or live environment."""
    direction: Direction | str
    """Whether this team sent or received the document."""
    type: DocumentType | str
    """Business document classification."""
    submission_format: SubmissionFormat | str
    """Representation originally submitted."""
    sender: DocumentParticipantData
    """Sending network participant."""
    recipient: DocumentParticipantData
    """Receiving network participant."""
    latest_e2e_message_uuid: str | None
    """Message identifier from the latest transmission."""
    latest_e2e_transmission_id: str | None
    """Transmission identifier from the latest attempt."""
    company: DocumentCompanyData | None
    """Company associated with the document."""
    web_url: str
    """Link to this document in the portal."""
    created_at: datetime
    """Time of document creation."""
    transmitted_at: datetime | None
    """Time at which transmission took place."""
    ubl: DocumentUblData
    """Identifiers extracted from the UBL content."""
    validation: DocumentValidationData
    """Validation findings."""
    attempts: list[DocumentAttemptData]
    """Recorded transmission attempts."""


@dataclass(frozen=True, kw_only=True)
class DocumentListItemData:
    """Document summary returned by a search."""

    id: str
    """eCourier document identifier."""
    status: DocumentStatus | str
    """Current processing status."""
    channel: Channel | str
    """Network used for transmission."""
    direction: Direction | str
    """Whether the document was sent or received."""
    type: DocumentType | str
    """Business document classification."""
    created_at: datetime
    """Time of document creation."""
    company: DocumentCompanyData | None
    """Company associated with this document."""
    web_url: str
    """Link to the document in the portal."""


@dataclass(frozen=True, kw_only=True)
class SendDocumentData:
    """Receipt returned when eCourier accepts a document."""

    id: str
    """eCourier identifier for inspecting delivery status."""
