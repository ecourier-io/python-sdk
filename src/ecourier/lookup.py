"""Look up electronic addresses in a network registry."""

import httpx

from ._reading import read
from ._transport import Transport, segment
from .enums import Channel, IdentifierScheme
from .lookup_models import ParticipantLookupData


def _path(channel: str, scheme: str, identifier: str) -> str:
    return f"lookup/participants/{segment(channel)}/{segment(scheme)}/{segment(identifier)}"


class LookupResource:
    """Inspect a network participant independently of the team's registrations."""

    def __init__(self, transport: Transport) -> None:
        """Bind this resource to the client connection pool.

        Args:
            transport: Connection pool owned by the eCourier client.
        """
        self._transport = transport

    def find_participant(
        self, channel: Channel | str, scheme: IdentifierScheme | str, participant_id: str
    ) -> ParticipantLookupData:
        """Return ParticipantLookupData for the specified network address.

        Args:
            channel: Network on which to look up the address.
            scheme: Scheme of the participant identifier.
            participant_id: Address within that scheme.
        """
        return read(
            ParticipantLookupData,
            self._transport.send("GET", _path(channel, scheme, participant_id)),
        )

    def get(
        self, channel: Channel | str, scheme: IdentifierScheme | str, participant_id: str
    ) -> httpx.Response:
        """Return the raw participant lookup response. Read or close the response.

        Args:
            channel: Network on which to look up the address.
            scheme: Scheme of the participant identifier.
            participant_id: Address within that scheme.
        """
        return self._transport.send("GET", _path(channel, scheme, participant_id), raw=True)
