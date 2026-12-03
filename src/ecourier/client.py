"""Entry point for synchronous eCourier integrations."""

from types import TracebackType
from typing import Self

import httpx

from ._transport import Transport
from ._writing import UNDEFINED, JsonValue, Undefined
from .companies import CompaniesResource
from .documents import DocumentsResource
from .lookup import LookupResource
from .participants import ParticipantsResource


class EcourierClient:
    """Connect to eCourier using the environment selected by the API key.

    Args:
        api_key: Credential for the team and its test or live mode.
        base_url: Full API endpoint including the version path.
        connect_timeout: Maximum seconds to establish a connection.
        request_timeout: Seconds allowed for a request, through receipt of its response. No
            single wait for the server lasts longer.

    Raises:
        ValueError: The key is empty or is not a string, a timeout is not a positive and finite
            number, or the endpoint uses plain HTTP for a host that is not loopback.
    """

    companies: CompaniesResource
    """Manage companies belonging to the team."""

    documents: DocumentsResource
    """Send and receive documents for the team."""

    participants: ParticipantsResource
    """Manage the team's registered participants."""

    lookup: LookupResource
    """Look up addresses in network registries."""

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = "https://api.ecourier.io/v1",
        connect_timeout: float = 10,
        request_timeout: float = 100,
    ) -> None:
        """Open a client using the supplied credential and timeout settings."""
        self._transport = Transport(api_key, base_url, connect_timeout, request_timeout)
        self.companies = CompaniesResource(self._transport)
        self.documents = DocumentsResource(self._transport)
        self.lookup = LookupResource(self._transport)
        self.participants = ParticipantsResource(self._transport)

    def request(
        self,
        method: str,
        path: str,
        *,
        query: dict[str, str | list[str]] | None = None,
        headers: dict[str, str] | None = None,
        json: JsonValue | Undefined = UNDEFINED,
        body: bytes | None = None,
    ) -> httpx.Response:
        """Send an authenticated request and return its HTTP response. Read or close the response.

        Args:
            method: HTTP method token.
            path: Endpoint relative to the configured base URL.
            query: Query parameters. A list repeats the parameter. They are sent after the
                parameters of a query in the path.
            headers: Additional headers. Host, Authorization and User-Agent belong to the client.
            json: JSON body. None sends JSON null. Omit to send no JSON.
            body: Raw bytes, mutually exclusive with json.
        """
        return self._transport.request(method, path, query, headers, json, body)

    def close(self) -> None:
        """Release the client's connections."""
        self._transport.close()

    def __enter__(self) -> Self:
        """Return this open client."""
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Close the client on leaving the context."""
        self.close()
