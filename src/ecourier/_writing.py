"""Represent omission and encode public request values."""

import json
from collections.abc import Sequence
from dataclasses import fields, is_dataclass
from datetime import date
from enum import Enum
from functools import cache
from typing import TYPE_CHECKING, Final, TypeAlias, get_args, get_origin, get_type_hints

if TYPE_CHECKING:
    from _typeshed import DataclassInstance

JsonValue: TypeAlias = None | bool | int | float | str | list["JsonValue"] | dict[str, "JsonValue"]
"""A JSON scalar, array, or object."""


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
        name = f"{where}.{member.name}" if where else member.name
        result[member.name] = model_value(value, types[member.name], name)
    return result


def model_value(value: object, annotation: object = None, where: str = "") -> JsonValue:
    """Convert a request value to JSON, reading models and dates where they are declared.

    Args:
        value: What the caller supplied.
        annotation: Declared type of the value. Without one, only plain JSON is accepted.
        where: Field path of the value, for the message of a refusal.
    """
    # A union such as `date | None` is declared as each of its members.
    declared = (annotation, *get_args(annotation))
    if type(value) is date and date in declared:
        return value.isoformat()
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    if isinstance(value, list):
        item = _item_type(declared)
        return [model_value(each, item, f"{where}[{index}]") for index, each in enumerate(value)]
    if isinstance(value, dict) and all(isinstance(key, str) for key in value):
        return {
            key: model_value(each, None, f"{where}.{key}" if where else key)
            for key, each in value.items()
        }
    if is_dataclass(value) and not isinstance(value, type) and type(value) in declared:
        return _model_fields(value, where)
    kind = type(value).__name__
    raise ValueError(f"{where or 'Request body'} holds a {kind}, which cannot be sent as JSON.")


def encode_json(value: object, annotation: object = None) -> bytes:
    """Encode a JSON value, reading it as the declared model where one is given."""
    try:
        return json.dumps(
            model_value(value, annotation), allow_nan=False, separators=(",", ":")
        ).encode()
    except RecursionError as exc:
        raise ValueError("Request body exceeds JSON nesting limits.") from exc
