"""Participant information returned by a network registry."""

from dataclasses import dataclass, field

from .enums import Channel, DocumentType, Mode


@dataclass(frozen=True, kw_only=True)
class ParticipantLookupContactData:
    """A contact from a participant's business card. Every field is free text."""

    type: str | None
    """The kind of contact, when given."""
    name: str | None
    """The name of the contact, when given."""
    phone_number: str | None = field(metadata={"wire": "phoneNumber"})
    """The phone number of the contact, when given."""
    email: str | None
    """The email address of the contact, when given."""


@dataclass(frozen=True, kw_only=True)
class ParticipantLookupProfileData:
    """A profile (process) a participant accepts a document type with."""

    id: str
    """The process identifier the participant has registered, e.g.
    "urn:fdc:peppol.eu:2017:poacc:billing:01:1.0".
    """
    name: str | None
    """The profile's name, when eCourier recognises it."""
    supported: bool
    """Whether eCourier can send and receive documents with this profile."""


@dataclass(frozen=True, kw_only=True)
class ParticipantLookupDocumentTypeData:
    """A document type a participant has registered on the network."""

    id: str
    """The document type identifier the participant has registered, e.g.
    "busdox-docid-qns::urn:oasis:names:specification:ubl:schema:xsd:Invoice-2::Invoice##...::2.1".
    """
    type: DocumentType | str
    """The kind of document, or Other when eCourier doesn't know it."""
    name: str | None
    """A readable name for the document type, e.g. "Peppol BIS 3.0", when one can be worked out."""
    profiles: list[ParticipantLookupProfileData]
    """The profiles (processes) the participant accepts this document type with."""


@dataclass(frozen=True, kw_only=True)
class ParticipantLookupData:
    """A participant as found on a network.

    Its business card, when it has one in the network's directory, and the document types and
    profiles it has registered.
    """

    channel: Channel | str
    """The channel the participant was looked up on."""
    mode: Mode | str
    """Whether the lookup was performed against the live or test network."""
    entity_name: str | None = field(metadata={"wire": "entityName"})
    """The registered legal name of the participant.

    None when it has no business card in the network's directory.
    """
    country: str | None
    """The country the participant is registered in, when known, as an ISO 3166-1 alpha-2 code."""
    registration_date: str | None = field(metadata={"wire": "registrationDate"})
    """The date the participant was registered, in YYYY-MM-DD format.

    None when it has no business card in the network's directory.
    """
    org_no: str | None = field(metadata={"wire": "orgNo"})
    """The participant's organisation registration number.

    None when its business card has none - Peppol business cards usually don't - or when it has no
    business card in the network's directory.
    """
    registry_url: str = field(metadata={"wire": "registryUrl"})
    """Link to details of the participant: the network's directory or registry, or, for a Peppol
    participant with no business card, its SML and SMP registration.
    """
    geo_info: str | None = field(metadata={"wire": "geoInfo"})
    """Free-text geographic information, when given."""
    additional_info: str | None = field(metadata={"wire": "additionalInfo"})
    """Free-text additional information, when given."""
    websites: list[str]
    """The websites on the participant's business card."""
    contacts: list[ParticipantLookupContactData]
    """The contacts on the participant's business card."""
    document_types: list[ParticipantLookupDocumentTypeData] = field(
        metadata={"wire": "documentTypes"}
    )
    """The document types the participant has registered, each with the profiles it accepts them
    with.
    """
