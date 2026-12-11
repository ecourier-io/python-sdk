"""Lazy traversal of numbered eCourier result pages."""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Generic, TypeVar

import httpx

from ._reading import decode, read_json
from ._transport import Transport
from ._writing import JsonValue
from .errors import (
    InvalidResponseFieldError,
    MissingResponseFieldError,
    UnexpectedResponseError,
)

_Item = TypeVar("_Item")
_Part = TypeVar("_Part")


def _part(
    holder: dict[str, JsonValue], key: str, kind: type[_Part], field: str, response: httpx.Response
) -> _Part:
    """Read a part of a page that the page has to have, as the type it has to be.

    Args:
        holder: The page, or its meta.
        key: The name of the part in the holder.
        kind: The type of the part.
        field: The place of the part in the response, which an error names.
        response: The HTTP response the page is from, which an error keeps.
    """
    value = holder.get(key)
    if value is None:
        raise MissingResponseFieldError("Page", field, response=response)
    # A boolean is an int to Python, and no count.
    if isinstance(value, bool) or not isinstance(value, kind):
        raise InvalidResponseFieldError("Page", field, response=response)
    return value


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
        page = read_json(response)
        if not isinstance(page, dict):
            raise UnexpectedResponseError("The response is not a JSON object.", response=response)
        data = _part(page, "data", list, "data", response)
        meta = _part(page, "meta", dict, "meta", response)
        numbers = {key: _part(meta, key, int, f"meta.{key}", response) for key in counts}
        return [self._item(item, response) for item in data], numbers

    def _item(self, item: JsonValue, response: httpx.Response) -> _Item:
        if not isinstance(item, dict):
            # An item of the wrong type is the list's, as in any other list of a response.
            raise InvalidResponseFieldError("Page", "data", response=response)
        return decode(self._model, item, response)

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
