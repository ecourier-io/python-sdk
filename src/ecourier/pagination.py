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
    """Items and counts for one page of search results."""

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
    """Iterate over matching items or fetch an individual page."""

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

    def _fetch(self, number: int, *, full: bool) -> tuple[list[_Item], dict[str, int]]:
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
        for key in ("current_page", "last_page", "per_page", "total") if full else ("last_page",):
            count = data["meta"].get(key)
            if count is None:
                raise MissingResponseFieldError("Page", f"meta.{key}")
            if type(count) is not int:
                raise InvalidResponseError(f"Invalid meta.{key}.", response=response)
            meta[key] = count
        return [read_model(self._model, item, response) for item in data["data"]], meta

    def items(self) -> Iterator[_Item]:
        """Yield matching items, fetching the next page only when reached."""
        number = 1
        while True:
            items, meta = self._fetch(number, full=False)
            yield from items
            if number >= meta["last_page"]:
                return
            number += 1

    def __iter__(self) -> Iterator[_Item]:
        """Iterate through the same results as items()."""
        return self.items()

    def page(self, number: int) -> Page[_Item]:
        """Fetch one Page with its pagination metadata.

        Args:
            number: One-based page number, at least 1.
        """
        items, meta = self._fetch(number, full=True)
        return Page(
            items=items,
            current_page=meta["current_page"],
            last_page=meta["last_page"],
            per_page=meta["per_page"],
            total=meta["total"],
        )
