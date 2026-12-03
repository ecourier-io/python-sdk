"""Participant information returned by a network registry."""

from dataclasses import dataclass, field

from .enums import Channel, Mode


@dataclass(frozen=True, kw_only=True)
class ParticipantLookupData:
    """What a network's registry has on a participant."""

    channel: Channel | str
    """The channel the participant was looked up on."""
    mode: Mode | str
    """Whether the lookup was performed against the live or test network."""
    entity_name: str = field(metadata={"wire": "entityName"})
    """The registered legal name of the participant."""
    country: str | None
    """The country the participant is registered in, when known, as an ISO 3166-1 alpha-2 code."""
    registration_date: str = field(metadata={"wire": "registrationDate"})
    """The date the participant was registered, in YYYY-MM-DD format."""
    org_no: str = field(metadata={"wire": "orgNo"})
    """The participant's organisation registration number."""
    registry_url: str = field(metadata={"wire": "registryUrl"})
    """Link to the network's registry with details of the participant."""
