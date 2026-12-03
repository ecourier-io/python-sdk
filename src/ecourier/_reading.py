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
from .errors import InvalidResponseError, MissingResponseFieldError

_Model = TypeVar("_Model")
_TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T(?:[01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]"
    r"(?:\.[0-9]{1,9})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)


def _timestamp(value: str) -> datetime | None:
    # The pattern comes first: the standard parser also takes forms the API does not send.
    if not _TIMESTAMP.fullmatch(value):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _instance(hint: type[object], value: object, field: str, older: bool) -> object:
    if issubclass(hint, StrEnum) and isinstance(value, str):
        try:
            return hint(value)
        except ValueError:
            # A value this version does not know stays the string that was sent.
            return value
    if is_dataclass(hint) and isinstance(value, dict):
        return decode(hint, value, older=older)
    if hint is datetime and isinstance(value, str):
        timestamp = _timestamp(value)
        if timestamp is not None:
            return timestamp
    if type(value) is hint:
        return value
    raise ValueError(f"Invalid value for {field}.")


def _value(hint: object, value: object, field: str, older: bool) -> object:
    members = [member for member in get_args(hint) if member is not NoneType]
    if get_origin(hint) is list:
        if isinstance(value, list):
            return [_value(members[0], item, field, older) for item in value]
    elif members:
        # A union names the type to read first. `Mode | str` reads a Mode, and `str | None` a str.
        return _value(members[0], value, field, older)
    elif isinstance(hint, type):
        return _instance(hint, value, field, older)
    raise ValueError(f"Invalid value for {field}.")


def decode(model: type[_Model], data: object, *, older: bool = False) -> _Model:
    """Read declared fields, allowing absent values in historical events."""
    if not isinstance(data, dict) or not is_dataclass(model):
        raise ValueError(f"Expected an object for {model.__name__}.")
    hints = field_types(model)
    values: dict[str, object] = {}
    for member in fields(model):
        wire = wire_name(member)
        value = data.get(wire)
        hint = hints[member.name]
        if value is not None:
            values[member.name] = _value(hint, value, f"{model.__name__}.{wire}", older)
        # `older` is a parameter, and there is no second reader for a webhook: every field is
        # read the same way for both, and this branch alone differs.
        elif older or type(None) in get_args(hint):
            values[member.name] = [] if older and get_origin(hint) is list else None
        else:
            raise MissingResponseFieldError(model.__name__, wire)
    # Runtime inspection above establishes the keyword arguments of the dataclass.
    return cast(_Model, model(**values))


def read_json(response: httpx.Response) -> JsonValue:
    """Parse a response body, retaining the response when it is not JSON."""
    try:
        return loads(response.content)
    except ValueError as exc:
        raise InvalidResponseError("Response contains invalid JSON.", response=response) from exc


def read_model(model: type[_Model], data: object, response: httpx.Response) -> _Model:
    """Read parsed JSON as a model, retaining the response when a value does not fit."""
    try:
        return decode(model, data)
    except ValueError as exc:
        raise InvalidResponseError(str(exc), response=response) from exc


def read(model: type[_Model], response: httpx.Response) -> _Model:
    """Read a response body as a model."""
    return read_model(model, read_json(response), response)
