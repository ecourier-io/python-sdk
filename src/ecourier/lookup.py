"""Look up electronic addresses in a network registry."""

import httpx

from ._reading import read
from ._transport import Transport, segment
from .enums import Channel, IdentifierScheme
from .lookup_models import ParticipantLookupData


def _path(channel: str, scheme: str, participant_id: str) -> str:
    return (
        f"lookup/participants/{segment(channel, 'channel')}/{segment(scheme, 'scheme')}"
        f"/{segment(participant_id, 'participant_id')}"
    )


class LookupResource:
    """Look up a participant in the registry of a network."""

    def __init__(self, transport: Transport) -> None:
        """Bind this resource to the client connection pool.

        Args:
            transport: Connection pool owned by the eCourier client.
        """
        self._transport = transport

    def find_participant(
        self, channel: Channel | str, scheme: IdentifierScheme | str, participant_id: str
    ) -> ParticipantLookupData:
        """Lookup a participant by channel, scheme, and ID.

        The result has its business card from the network's directory, and the document types and
        profiles it can receive. A participant can be registered on the network without a business
        card, in which case the business card fields are None.

        Args:
            channel: The channel to look the participant up on.
            scheme: The participant identifier scheme.
            participant_id: The participant identifier in the given scheme, without scheme prefix.

        Returns:
            What the network's registry has on the participant, as ParticipantLookupData.
        """
        return read(
            ParticipantLookupData,
            self._transport.send("GET", _path(channel, scheme, participant_id)),
        )

    def get(
        self, channel: Channel | str, scheme: IdentifierScheme | str, participant_id: str
    ) -> httpx.Response:
        """Return the HTTP response of find_participant, for a caller who reads it itself.

        It makes the request that find_participant makes, and raises the same errors for a status.
        The body of the response has not been read: read it or close the response, which holds a
        connection until then.

        Args:
            channel: The channel to look the participant up on.
            scheme: The participant identifier scheme.
            participant_id: The participant identifier in the given scheme, without scheme prefix.

        Returns:
            The httpx.Response with what the network's registry has on the participant.
        """
        return self._transport.send("GET", _path(channel, scheme, participant_id), raw=True)
