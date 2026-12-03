"""Participant registrations and capabilities."""

from dataclasses import dataclass
from datetime import datetime

from ._writing import UNDEFINED, Undefined
from .enums import Channel, IdentifierScheme, Mode


@dataclass(frozen=True, kw_only=True)
class CreateParticipantData:
    """The participant to create for a company, and the channels to register it on."""

    company_id: str
    """The company this participant is registered for."""
    scheme: IdentifierScheme | str
    """Participant identifier scheme."""
    identifier: str | None | Undefined = UNDEFINED
    """The identifier the participant is addressed by on the network, such as a GLN or a VAT
    number. Not an eCourier ID: eCourier gives the participant its own id once it's created.

    Required unless scheme is GLN. For GLN, this is optional: supply your own GLN to use it
    directly (bring-your-own), or leave it out or None to have one assigned automatically. It must
    have the identifier format given for the scheme. At most 50 characters.
    """
    channels: list[Channel | str]
    """Channels to register the participant on. At least 1 item."""
    capability_set_id: str | None | Undefined = UNDEFINED
    """The capability set to register the participant with.

    Leave it out or None to use the default.
    """


@dataclass(frozen=True, kw_only=True)
class UpdateParticipantData:
    """The channels and the capability set to change on a participant.

    Fields left out are unchanged.
    """

    channels: list[Channel | str] | None = None
    """Channels the participant should be registered on. Channels not listed are removed.

    Leave it out to keep the current channels. At least 1 item.
    """
    capability_set_id: str | None | Undefined = UNDEFINED
    """The capability set to register the participant with, or None for the default.

    Leave it out to keep the current set.
    """


@dataclass(frozen=True, kw_only=True)
class ParticipantCompanyData:
    """The company a participant is registered for."""

    id: str
    """Unique identifier of the company."""
    name: str
    """Legal name of the company."""


@dataclass(frozen=True, kw_only=True)
class ParticipantCapabilitySetData:
    """The capability set a participant is registered with."""

    id: str
    """Unique identifier of the capability set."""
    name: str
    """Name of the capability set, such as Invoices only."""


@dataclass(frozen=True, kw_only=True)
class ParticipantData:
    """All details of a participant, with its company, its channels and its capability set."""

    id: str
    """Unique identifier of the participant."""
    company: ParticipantCompanyData
    """The company this participant is registered for."""
    capability_set: ParticipantCapabilitySetData | None
    """The capability set the participant is registered with, or None when it uses the default."""
    mode: Mode | str
    """Whether this is a live or test-mode participant."""
    scheme: IdentifierScheme | str
    """The participant identifier scheme."""
    scheme_icd: str
    """The ICD code for the scheme, used in Peppol-style actor identifiers, such as 0088."""
    identifier: str
    """The participant identifier."""
    full_identifier: str
    """The scheme and identifier combined into a single ICD-prefixed identifier, such as
    0088:5790000435944.
    """
    channels: list[Channel | str]
    """Configured channels for this participant.

    Network registration is asynchronous; inclusion here does not confirm activation. Check channel
    status in the portal.
    """
    created_at: datetime
    """When the participant was created, in UTC with whole seconds."""
    updated_at: datetime
    """When the participant was last updated, in UTC with whole seconds."""
    web_url: str
    """URL to manage this participant in the eCourier web portal (its company's participants
    tab).
    """
