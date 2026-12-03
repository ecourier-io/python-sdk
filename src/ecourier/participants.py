"""Create, inspect and update participant registrations."""

import builtins

import httpx

from ._reading import read
from ._transport import Transport, segment
from ._writing import filters
from .enums import Channel, IdentifierScheme
from .pagination import EcourierPaginator
from .participant_models import CreateParticipantData, ParticipantData, UpdateParticipantData


class ParticipantsResource:
    """The participants of the authenticated team.

    A participant is an address on a network, registered for a company, that documents are sent
    from and received on.
    """

    def __init__(self, transport: Transport) -> None:
        """Bind this resource to the client connection pool.

        Args:
            transport: Connection pool owned by the eCourier client.
        """
        self._transport = transport

    def list(
        self,
        *,
        company_id: str | builtins.list[str] | None = None,
        scheme: IdentifierScheme | str | builtins.list[IdentifierScheme | str] | None = None,
        channel: Channel | str | builtins.list[Channel | str] | None = None,
        per_page: int = 25,
    ) -> EcourierPaginator[ParticipantData]:
        """List participants. No request is made until the returned paginator is used.

        Get a paginated list of participants for the authenticated team and mode.

        Args:
            company_id: Exact match on the owning company id.
            scheme: Match any of the given participant identifier schemes.
            channel: Match participants registered on any of the given channels.
            per_page: How many results to return per page, from 1 to 100.

        Returns:
            An EcourierPaginator of ParticipantData. Iterate over it for every participant, or
            call its page(number) for one page.
        """
        query = filters(per_page, company_id=company_id, scheme=scheme, channel=channel)
        return EcourierPaginator(self._transport, "participants", query, ParticipantData)

    def find(self, participant: str) -> ParticipantData:
        """Get all details about a given participant.

        Args:
            participant: The participant ID: its eCourier id, and not its identifier on the
                network.

        Returns:
            The participant, as ParticipantData.
        """
        return read(
            ParticipantData,
            self._transport.send("GET", f"participants/{segment(participant, 'participant')}"),
        )

    def get(self, participant: str) -> httpx.Response:
        """Return the HTTP response of find, for a caller who reads the response itself.

        It makes the request that find makes, and raises the same errors for a status. The body of
        the response has not been read: read it or close the response, which holds a connection
        until then.

        Args:
            participant: The participant ID: its eCourier id, and not its identifier on the
                network.

        Returns:
            The httpx.Response with all details about the participant.
        """
        return self._transport.send(
            "GET", f"participants/{segment(participant, 'participant')}", raw=True
        )

    def create(self, participant: CreateParticipantData) -> ParticipantData:
        """Create a participant for a company and queue registration on one or more channels.

        The company's authorisation must be marked signed; otherwise the API answers 422, which
        raises ValidationError. A participant that is returned confirms creation in eCourier, not
        activation on the network. Check channel status in the portal.

        See Onboarding customers, https://docs.ecourier.io/documentation/customer-authorisation.

        Args:
            participant: The participant to create, with its company and its channels.

        Returns:
            The created participant, as ParticipantData.
        """
        return read(
            ParticipantData,
            self._transport.send_json(
                "POST", "participants", participant, CreateParticipantData, "participant"
            ),
        )

    def update(self, participant: str, data: UpdateParticipantData) -> ParticipantData:
        """Update the channels and capability set a participant is registered with.

        Fields left out are unchanged.

        Args:
            participant: The participant's eCourier id, as returned when it was created. Not its
                identifier on the network.
            data: The channels and the capability set to change.

        Returns:
            The updated participant, as ParticipantData.
        """
        return read(
            ParticipantData,
            self._transport.send_json(
                "PATCH",
                f"participants/{segment(participant, 'participant')}",
                data,
                UpdateParticipantData,
                "data",
            ),
        )

    def delete(self, participant: str) -> None:
        """Remove a participant.

        Args:
            participant: The participant ID: its eCourier id, and not its identifier on the
                network.

        Returns:
            None. The API answers with no content.
        """
        self._transport.send("DELETE", f"participants/{segment(participant, 'participant')}")
