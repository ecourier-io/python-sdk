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
    """Manage a team's registered electronic addresses."""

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
        """Return a participant paginator. Fetches nothing until iterated or paged.

        Args:
            company_id: Filter by the owning companies.
            scheme: Filter by electronic address scheme.
            channel: Filter by registered networks.
            per_page: Number of participants per page, from 1 to 100.
        """
        query = filters(per_page, company_id=company_id, scheme=scheme, channel=channel)
        return EcourierPaginator(self._transport, "participants", query, ParticipantData)

    def find(self, participant: str) -> ParticipantData:
        """Return ParticipantData for a registered electronic address.

        Args:
            participant: The eCourier participant identifier.
        """
        return read(
            ParticipantData, self._transport.send("GET", f"participants/{segment(participant)}")
        )

    def get(self, participant: str) -> httpx.Response:
        """Return the raw participant details response. Read or close the response.

        Args:
            participant: The eCourier participant identifier.
        """
        return self._transport.send("GET", f"participants/{segment(participant)}", raw=True)

    def create(self, participant: CreateParticipantData) -> ParticipantData:
        """Register an electronic address and return its ParticipantData.

        Args:
            participant: Address, company, networks and optional capability set.
        """
        return read(
            ParticipantData,
            self._transport.send_json("POST", "participants", participant, CreateParticipantData),
        )

    def update(self, participant: str, data: UpdateParticipantData) -> ParticipantData:
        """Change a registration and return the updated ParticipantData.

        Args:
            participant: The eCourier participant identifier.
            data: Networks or capability set to change.
        """
        return read(
            ParticipantData,
            self._transport.send_json(
                "PATCH", f"participants/{segment(participant)}", data, UpdateParticipantData
            ),
        )

    def delete(self, participant: str) -> None:
        """Delete a participant registration and return None.

        Args:
            participant: The eCourier participant identifier.
        """
        self._transport.send("DELETE", f"participants/{segment(participant)}")
