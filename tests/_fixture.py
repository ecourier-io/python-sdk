"""Shared assertion and comparison routines for local scenarios."""

import re
from dataclasses import is_dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

# A fixture is external, heterogeneous YAML. Validate keys at each format boundary.
Record = dict[str, Any]


class Mismatch(AssertionError):
    """Report the precise location of a mismatch."""

    def __init__(self, path: str, detail: str = "") -> None:
        super().__init__(f"{path}: {detail}")
        self.path = path


def keys(data: Record, allowed: str, path: str) -> None:
    """Reject unrecognised fixture fields."""
    for name in data:
        if name not in allowed.split():
            raise Mismatch(f"{path}.{name}" if path else name, "unrecognised field")


def snake(name: str) -> str:
    """Map a wire field to the Python spelling."""
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name).lower()


def _instant(value: str) -> datetime | None:
    if not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T(?:[01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]"
        r"(?:\.[0-9]{1,9})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])",
        value,
    ):
        return None
    try:
        time = datetime.fromisoformat(value).astimezone(UTC)
        return time.replace(microsecond=time.microsecond // 1000 * 1000)
    except ValueError:
        return None


def compare(expected: object, actual: object, path: str) -> None:
    """Compare fields on the returned object and report the first differing value."""
    if isinstance(expected, dict) and (isinstance(actual, dict) or is_dataclass(actual)):
        for key, value in expected.items():
            field = (
                actual.get(key) if isinstance(actual, dict) else getattr(actual, snake(key), None)
            )
            compare(value, field, f"{path}.{key}")
        return
    if isinstance(expected, list) and isinstance(actual, list) and len(expected) == len(actual):
        for index, (wanted, received) in enumerate(zip(expected, actual, strict=True)):
            compare(wanted, received, f"{path}[{index}]")
        return
    if isinstance(actual, StrEnum):
        actual = actual.value
    if isinstance(actual, datetime):
        actual = actual.isoformat()
    if isinstance(expected, str) and isinstance(actual, str):
        time = _instant(expected)
        if time is not None and time == _instant(actual):
            return
    if type(expected) is not type(actual) or expected != actual:
        raise Mismatch(path, f"expected {expected!r}, received {actual!r}")
