"""Lazy traversal of numbered eCourier result pages."""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Generic, TypeVar

from ._reading import read_json, read_model
from ._transport import Transport
from .errors import InvalidResponseError, MissingResponseFieldError

_Item = TypeVar("_Item")


@dataclass(frozen=True, kw_only=True)
class Page(Generic[_Item]):
    """One page of a list: its items, and where the list stands."""

    items: list[_Item]
    """Items returned on this page."""
    current_page: int
    """One-based page number."""
    last_page: int
    """Number of the last available page."""
    per_page: int
    """Maximum number of items on each page."""
    total: int
    """Number of matching items across all pages."""


class EcourierPaginator(Generic[_Item]):
    """A list of items that is fetched one page at a time.

    A list method returns it, and it makes no request until it is used. Iterating over it, or over
    items(), fetches each page when it is reached. page(number) fetches one page, with one request.
    """

    def __init__(
        self, transport: Transport, path: str, query: dict[str, str | list[str]], model: type[_Item]
    ) -> None:
        """Remember the search without sending its first request.

        Args:
            transport: Connection pool owned by the eCourier client.
            path: Endpoint that serves the collection.
            query: Fixed filters and page size.
            model: Public type of each returned item.
        """
        self._transport = transport
        self._path = path
        self._query = query
        self._model = model

    def _fetch(self, number: int, counts: tuple[str, ...]) -> tuple[list[_Item], dict[str, int]]:
        """Fetch a page, and read from its meta the counts that the caller goes on to use."""
        response = self._transport.send(
            "GET", self._path, query={**self._query, "page": str(number)}
        )
        data = read_json(response)
        if not isinstance(data, dict):
            raise InvalidResponseError("Expected a page object.", response=response)
        for key in ("data", "meta"):
            if data.get(key) is None:
                raise MissingResponseFieldError("Page", key)
        if not isinstance(data["data"], list) or not isinstance(data["meta"], dict):
            raise InvalidResponseError("Invalid page data or meta.", response=response)
        meta: dict[str, int] = {}
        for key in counts:
            count = data["meta"].get(key)
            if count is None:
                raise MissingResponseFieldError("Page", f"meta.{key}")
            if type(count) is not int:
                raise InvalidResponseError(f"Invalid meta.{key}.", response=response)
            meta[key] = count
        return [read_model(self._model, item, response) for item in data["data"]], meta

    def items(self) -> Iterator[_Item]:
        """Return an iterator over every item of every page, fetching each page when it is reached.

        No request is made before the first item is asked for.
        """
        number = 1
        while True:
            items, meta = self._fetch(number, ("last_page",))
            yield from items
            if number >= meta["last_page"]:
                return
            number += 1

    def __iter__(self) -> Iterator[_Item]:
        """Iterate through the same results as items()."""
        return self.items()

    def page(self, number: int) -> Page[_Item]:
        """Fetch one page, with one request.

        Args:
            number: The page to return, starting at 1.

        Returns:
            The Page with its items, and with current_page, last_page, per_page and total.
        """
        items, meta = self._fetch(number, ("current_page", "last_page", "per_page", "total"))
        return Page(
            items=items,
            current_page=meta["current_page"],
            last_page=meta["last_page"],
            per_page=meta["per_page"],
            total=meta["total"],
        )
