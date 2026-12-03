"""Participant registrations and capabilities."""

from dataclasses import dataclass
from datetime import datetime
from types import EllipsisType

from ._writing import UNDEFINED
from .enums import Channel, IdentifierScheme, Mode


@dataclass(frozen=True, kw_only=True)
class CreateParticipantData:
    """Register a company's electronic address."""

    company_id: str
    """Company to which the participant belongs."""
    scheme: IdentifierScheme | str
    """Scheme used to identify the participant."""
    identifier: str | None | EllipsisType = UNDEFINED
    """Address within the scheme, up to 50 characters."""
    channels: list[Channel | str]
    """One or more networks on which to register."""
    capability_set_id: str | None | EllipsisType = UNDEFINED
    """Capability set to register, or None for the default."""


@dataclass(frozen=True, kw_only=True)
class UpdateParticipantData:
    """Change a participant's networks or capabilities."""

    channels: list[Channel | str] | None = None
    """Replacement networks, at least one. Omit to keep existing registrations."""
    capability_set_id: str | None | EllipsisType = UNDEFINED
    """Set None to restore the default, or omit to keep the current set."""


@dataclass(frozen=True, kw_only=True)
class ParticipantCompanyData:
    """Company owning the participant registration."""

    id: str
    """eCourier company identifier."""
    name: str
    """Legal name of the company."""


@dataclass(frozen=True, kw_only=True)
class ParticipantCapabilitySetData:
    """Document capabilities associated with a participant."""

    id: str
    """Unique identifier of the capability set."""
    name: str
    """Display name of the capability set."""


@dataclass(frozen=True, kw_only=True)
class ParticipantData:
    """Registered participant and its company, networks and capabilities."""

    id: str
    """Unique participant identifier within eCourier."""
    company: ParticipantCompanyData
    """Owner of the electronic address."""
    capability_set: ParticipantCapabilitySetData | None
    """Capability set assigned to the participant."""
    mode: Mode | str
    """Test or live environment."""
    scheme: IdentifierScheme | str
    """Electronic address scheme."""
    scheme_icd: str
    """International code designator."""
    identifier: str
    """Identifier within the scheme."""
    full_identifier: str
    """Qualified network address."""
    channels: list[Channel | str]
    """Registered networks."""
    created_at: datetime
    """Time of registration."""
    updated_at: datetime
    """Time of the last update."""
    web_url: str
    """Link to this participant in the portal."""
