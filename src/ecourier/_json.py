"""Read standards-compliant JSON from REST and webhook bodies."""

import json
from typing import Never

from ._writing import JsonValue


def _invalid_constant(token: str) -> Never:
    raise ValueError("Non-finite numbers are not valid JSON.")


def loads(body: bytes) -> JsonValue:
    """Reject the non-finite numeric literals Python otherwise accepts."""
    try:
        result: JsonValue = json.loads(body, parse_constant=_invalid_constant)
    except RecursionError as exc:
        # The parser gives up on deep nesting with an error that is not its own.
        raise ValueError("JSON exceeds nesting limits.") from exc
    except UnicodeDecodeError as exc:
        # The codec's error holds the whole body, and its message quotes the byte it could not
        # read. This one is the same error with the position alone.
        raise UnicodeDecodeError(exc.encoding, b"", exc.start, exc.end, exc.reason) from None
    return result
