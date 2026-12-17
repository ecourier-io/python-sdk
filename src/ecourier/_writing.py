"""Represent omission and encode public request values."""

import json
import re
from collections.abc import Sequence
from dataclasses import Field, fields, is_dataclass
from datetime import date
from enum import Enum
from functools import cache
from math import isfinite
from typing import (
    TYPE_CHECKING,
    Final,
    TypeAlias,
    TypeVar,
    get_args,
    get_origin,
    get_type_hints,
)

if TYPE_CHECKING:
    from _typeshed import DataclassInstance

JsonValue: TypeAlias = None | bool | int | float | str | list["JsonValue"] | dict[str, "JsonValue"]
"""A JSON scalar, array, or object."""

_Given = TypeVar("_Given")
# Half of a surrogate pair. A Python string holds a character beyond the first 65,536 as one code
# point, so a surrogate in one stands alone, and no encoding of Unicode can carry it.
_SURROGATE = re.compile("[\ud800-\udfff]")


class Undefined(Enum):
    """The type of UNDEFINED, for annotating a value that a request can leave out."""

    UNDEFINED = "UNDEFINED"
    """The one value of the type. A caller writes it as UNDEFINED."""

    def __repr__(self) -> str:
        """Return the name a caller writes, as it shows in the string form of a model."""
        return "UNDEFINED"


UNDEFINED: Final = Undefined.UNDEFINED
"""Leave an optional value out of a request, including a nullable field."""


@cache
def field_types(model: type[object]) -> dict[str, object]:
    """Return the declared type of each field of a model."""
    return get_type_hints(model)


def wire_name(member: Field[object]) -> str:
    """Return the name a field of a model has in JSON.

    It is the field's own name. A field whose JSON name is another says so where it is declared,
    as `field(metadata={"wire": "entityName"})`. Reading and writing both ask here.
    """
    name: str = member.metadata.get("wire", member.name)
    return name


def required(value: _Given, parameter: str) -> _Given:
    """Return the value of a parameter that needs one, refusing None.

    Type hints are not enforced, so None can arrive for any parameter. It would be sent as the
    path None or as the body null, or fail somewhere inside the client.

    Args:
        value: What the caller supplied.
        parameter: Name of the caller's parameter, for the message of a refusal.
    """
    if value is None:
        raise TypeError(f"Expected {parameter}, and not None.")
    return value


def text(value: str, where: str) -> str:
    """Return text that a request carries unchanged, refusing text that no request can.

    Args:
        value: What the caller supplied.
        where: Path of the value from the caller's argument, for the message of a refusal.
    """
    if _SURROGATE.search(value):
        # The message names the field. The text itself can be a secret.
        raise ValueError(f"{where} holds text with half of a surrogate pair, which cannot be sent.")
    return value


def filters(
    per_page: int, **values: str | Sequence[str] | bool | None
) -> dict[str, str | list[str]]:
    """Encode list filters with their query names."""
    query: dict[str, str | list[str]] = {"per_page": str(per_page)}
    for name, value in values.items():
        if isinstance(value, bool):
            query[f"filter[{name}]"] = str(value).lower()
        elif value is not None:
            query[f"filter[{name}][]"] = value if isinstance(value, str) else list(value)
    return query


def _refusal(where: str, held: str) -> ValueError:
    # The message names the field and the kind of value. The value itself can be a secret.
    return ValueError(f"{where} holds {held}, which cannot be sent as JSON.")


def _item_type(declared: tuple[object, ...]) -> object:
    for candidate in declared:
        if get_origin(candidate) is list:
            return get_args(candidate)[0]
    return None


def _model_fields(model: "DataclassInstance", where: str) -> dict[str, JsonValue]:
    types = field_types(type(model))
    result: dict[str, JsonValue] = {}
    for member in fields(model):
        value = getattr(model, member.name)
        # A field that can be sent as null takes UNDEFINED too, and only there is None a value.
        nullable = Undefined in get_args(types[member.name])
        if value is UNDEFINED or (value is None and not nullable):
            continue
        # The path has the name the caller wrote, and the body the name on the wire.
        name = f"{where}.{member.name}" if where else member.name
        result[wire_name(member)] = model_value(value, types[member.name], name)
    return result


def _members(value: dict[object, object], where: str) -> dict[str, JsonValue]:
    result: dict[str, JsonValue] = {}
    for key, each in value.items():
        if not isinstance(key, str):
            raise _refusal(where, "a dict with a key that is not a string")
        result[text(key, f"A key in {where}")] = model_value(
            each, None, f"{where}.{key}" if where else key
        )
    return result


def model_value(value: object, annotation: object = None, where: str = "") -> JsonValue:
    """Convert a request value to JSON, reading models and dates where they are declared.

    Args:
        value: What the caller supplied.
        annotation: Declared type of the value. Without one, only plain JSON is accepted.
        where: Path of the value from the caller's argument, for the message of a refusal.
    """
    # A union such as `date | None` is declared as each of its members.
    declared = (annotation, *get_args(annotation))
    if type(value) is date and date in declared:
        return value.isoformat()
    if isinstance(value, str):
        return text(value, where)
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        # The encoder refuses NaN and the infinities too, but no longer knows where they were.
        if not isfinite(value):
            raise _refusal(where, "a number that is not finite")
        return value
    if isinstance(value, list):
        item = _item_type(declared)
        return [model_value(each, item, f"{where}[{index}]") for index, each in enumerate(value)]
    if isinstance(value, dict):
        return _members(value, where)
    if is_dataclass(value) and not isinstance(value, type) and type(value) in declared:
        return _model_fields(value, where)
    raise _refusal(where, f"a value of type {type(value).__name__}")


def encode_json(value: object, annotation: object = None, where: str = "") -> bytes:
    """Encode a JSON value, reading it as the declared model where one is given.

    Args:
        value: What the caller supplied, or a body with one member for each argument.
        annotation: Declared type of the value. Without one, only plain JSON is accepted.
        where: Name of the caller's argument that the value is. Empty for a body of arguments,
            whose members are named by their keys or their fields.
    """
    try:
        return json.dumps(
            model_value(value, annotation, where), allow_nan=False, separators=(",", ":")
        ).encode()
    except RecursionError as exc:
        raise ValueError("Request body exceeds JSON nesting limits.") from exc
