"""Decode successful responses using the declared dataclass fields."""

import re
from dataclasses import fields, is_dataclass
from datetime import datetime
from enum import StrEnum
from types import NoneType
from typing import TypeVar, cast, get_args, get_origin

import httpx

from ._json import loads
from ._writing import JsonValue, field_types, wire_name
from .errors import (
    InvalidResponseFieldError,
    MissingResponseFieldError,
    UnexpectedResponseError,
)

_Model = TypeVar("_Model")
_TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T(?:[01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]"
    r"(?:\.[0-9]{1,9})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)


class _Unfit(Exception):
    """A value that the type of its field cannot hold. The reader of the field says which."""


def _timestamp(value: str) -> datetime | None:
    # The pattern comes first: the standard parser also takes forms the API does not send.
    if not _TIMESTAMP.fullmatch(value):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _instance(hint: type[object], value: object, response: httpx.Response | None) -> object:
    if issubclass(hint, StrEnum) and isinstance(value, str):
        try:
            return hint(value)
        except ValueError:
            # A value this version does not know stays the string that was sent.
            return value
    if is_dataclass(hint) and isinstance(value, dict):
        return decode(hint, value, response)
    if hint is datetime and isinstance(value, str):
        timestamp = _timestamp(value)
        if timestamp is not None:
            return timestamp
    if type(value) is hint:
        return value
    raise _Unfit


def _value(hint: object, value: object, response: httpx.Response | None) -> object:
    members = [member for member in get_args(hint) if member is not NoneType]
    if get_origin(hint) is list:
        if isinstance(value, list):
            # An item of the wrong type is the list's: the field that is named is the list.
            return [_value(members[0], item, response) for item in value]
    elif members:
        # A union names the type to read first. `Mode | str` reads a Mode, and `str | None` a str.
        return _value(members[0], value, response)
    elif isinstance(hint, type):
        return _instance(hint, value, response)
    raise _Unfit


def _refusal(data_class: str, field: str, response: httpx.Response | None) -> Exception:
    """Make the error for a value that a field cannot hold. It names the field, never the value."""
    if response is None:
        # The body of a webhook is a value the caller passed, and there is no response to keep.
        return ValueError(f"Invalid value in {data_class} field {field}.")
    return InvalidResponseFieldError(data_class, field, response=response)


def decode(
    model: type[_Model], data: dict[str, JsonValue], response: httpx.Response | None = None
) -> _Model:
    """Read a JSON object as a model, one declared field at a time.

    Args:
        model: The dataclass to read the object as.
        data: The object, as the JSON parser gave it.
        response: The HTTP response the object is from, which an error for one of its fields
            keeps. None for the body of a webhook, which can be older than a field: a field it
            lacks is then left empty, and a value a field cannot hold raises ValueError.
    """
    if not is_dataclass(model):
        # Every caller passes a dataclass. The check says so to the type checker.
        raise TypeError(f"{model.__name__} is not a model.")
    hints = field_types(model)
    values: dict[str, object] = {}
    for member in fields(model):
        wire = wire_name(member)
        value = data.get(wire)
        hint = hints[member.name]
        if value is not None:
            try:
                values[member.name] = _value(hint, value, response)
            except _Unfit:
                raise _refusal(model.__name__, wire, response) from None
        # `response` is a parameter, and there is no second reader for a webhook: every field is
        # read the same way for both, and what a field is without a value alone differs.
        elif response is None:
            values[member.name] = [] if get_origin(hint) is list else None
        elif NoneType in get_args(hint):
            values[member.name] = None
        else:
            raise MissingResponseFieldError(model.__name__, wire, response=response)
    # Runtime inspection above establishes the keyword arguments of the dataclass.
    return cast(_Model, model(**values))


def read_json(response: httpx.Response) -> JsonValue:
    """Parse the body of a response, keeping the response where the body is not JSON."""
    try:
        return loads(response.content)
    except ValueError as exc:
        raise UnexpectedResponseError("The response is not JSON.", response=response) from exc


def read(model: type[_Model], response: httpx.Response) -> _Model:
    """Read the body of a response as a model."""
    data = read_json(response)
    if not isinstance(data, dict):
        raise UnexpectedResponseError("The response is not a JSON object.", response=response)
    return decode(model, data, response)
