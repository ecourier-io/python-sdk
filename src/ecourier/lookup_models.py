"""Participant information returned by a network registry."""

from dataclasses import dataclass, field

from .enums import Channel, Mode


@dataclass(frozen=True, kw_only=True)
class ParticipantLookupData:
    """Result of looking up an electronic address on a network."""

    channel: Channel | str
    """Network on which the participant was looked up."""
    mode: Mode | str
    """Test or live environment."""
    entity_name: str = field(metadata={"wire": "entityName"})
    """Registered name returned by the network."""
    country: str | None
    """Country of registration when available."""
    registration_date: str = field(metadata={"wire": "registrationDate"})
    """Registration date supplied by the registry."""
    org_no: str = field(metadata={"wire": "orgNo"})
    """Organisation registration number."""
    registry_url: str = field(metadata={"wire": "registryUrl"})
    """Link to the network registry entry."""
