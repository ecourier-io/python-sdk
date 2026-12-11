"""Exceptions raised by the client."""

import re
from datetime import UTC, datetime, timedelta
from typing import TypeVar

import httpx

_Error = TypeVar("_Error", bound=Exception)
_DIGITS = re.compile(r"[0-9]+")
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def _restore(kind: type[_Error], args: tuple[object, ...], members: dict[str, object]) -> _Error:
    error = kind.__new__(kind, *args)
    vars(error).update(members)
    return error


def _whole_number(response: httpx.Response, header: str) -> int | None:
    """Read a header that holds a whole number, written in digits alone."""
    value = response.headers.get(header)
    if value is None or not _DIGITS.fullmatch(value):
        return None
    try:
        return int(value)
    except ValueError:
        # Python refuses to read a number of several thousand digits.
        return None


def _instant(seconds: int | None) -> datetime | None:
    """Read whole seconds since 1970 as a point in time."""
    if seconds is None:
        return None
    try:
        return _EPOCH + timedelta(seconds=seconds)
    except OverflowError:
        # A time after the year 9999, which a datetime does not hold.
        return None


class _MessageError(Exception):
    """An exception with a readable message."""

    message: str
    """Message shown by str and by ordinary Python exception logging."""

    def __init__(self, message: str) -> None:
        """Create an exception with its message as the sole positional argument.

        Args:
            message: Text shown by str() and exception logging.
        """
        super().__init__(message)
        self.message = message

    def __reduce__(self) -> tuple[object, ...]:
        # Pickle and copy otherwise rebuild an exception by calling its class with the message
        # alone, which a constructor with further parameters refuses. An error has to cross to
        # another process whole, as from a worker of a task queue.
        return _restore, (type(self), self.args, vars(self))


class EcourierError(_MessageError):
    """The API returned an unsuccessful HTTP status."""

    status: int
    """HTTP status returned by the API."""
    response: httpx.Response
    """Complete response including the original body."""
    error_code: str | None
    """The API's error code, such as Billing.InsufficientBalance.

    None when the response has none.
    """

    def __init__(
        self, message: str, *, response: httpx.Response, error_code: str | None = None
    ) -> None:
        """Keep the API response and its error details.

        Args:
            message: Text shown by str() and exception logging.
            response: HTTP response from which the status is read.
            error_code: Optional machine-readable API code.
        """
        super().__init__(message)
        self.response = response
        self.status = response.status_code
        self.error_code = error_code


class BadRequestError(EcourierError):
    """The request could not be understood (400)."""


class AuthenticationError(EcourierError):
    """The API key was rejected (401)."""


class PaymentRequiredError(EcourierError):
    """Payment is required to complete the operation (402).

    A send answers it for insufficient balance: top up your balance to send documents.
    """


class ForbiddenError(EcourierError):
    """The key cannot perform this action (403)."""


class NotFoundError(EcourierError):
    """The requested resource could not be found (404)."""


class GoneError(EcourierError):
    """The resource is no longer available (410).

    The content of a document answers it when the document has expired, and its content has been
    deleted for privacy reasons.
    """


class ValidationError(EcourierError):
    """The API rejected one or more request fields (422)."""

    errors: dict[str, list[str]]
    """A detailed description of each field that failed validation.

    The messages for a field are keyed by its name as the API has it, such as company_no. Empty
    when the request was rejected for another reason, such as a body that is not valid JSON.
    """

    def __init__(
        self,
        message: str,
        *,
        response: httpx.Response,
        error_code: str | None = None,
        errors: dict[str, list[str]] | None = None,
    ) -> None:
        """Keep the response and the messages for invalid fields.

        Args:
            message: Text shown by str() and exception logging.
            response: HTTP response from which the status is read.
            error_code: Optional machine-readable API code.
            errors: Validation messages keyed by the original field names.
        """
        super().__init__(message, response=response, error_code=error_code)
        self.errors = {} if errors is None else errors


class FailedDependencyError(EcourierError):
    """An upstream dependency could not complete the request (424).

    A lookup answers it when the network's lookup service could not be reached, or gave an invalid
    answer. Try again later.
    """


class RateLimitExceededError(EcourierError):
    """The team sent more requests in a minute than its rate limit allows (429).

    Slow down, or use webhooks instead of polling. The client does not send the request again:
    wait retry_after seconds before you do.

    Each member is read from a header of the response. It is None when the response has no such
    header, or one whose value is not a whole number written in digits.
    """

    retry_after: int | None
    """Seconds until a request is accepted again, from the Retry-After header.

    None also where the header holds a date, which the API does not send: read it from response.
    """
    limit: int | None
    """Requests allowed per minute, from the X-RateLimit-Limit header."""
    remaining: int | None
    """Requests left in the current minute, from the X-RateLimit-Remaining header."""
    resets_at: datetime | None
    """When the limit resets, in UTC, from the X-RateLimit-Reset header."""

    def __init__(
        self, message: str, *, response: httpx.Response, error_code: str | None = None
    ) -> None:
        """Keep the API response, and read what its rate limit headers say.

        Args:
            message: Text shown by str() and exception logging.
            response: HTTP response from which the status and the four members are read.
            error_code: Optional machine-readable API code.
        """
        super().__init__(message, response=response, error_code=error_code)
        self.retry_after = _whole_number(response, "Retry-After")
        self.limit = _whole_number(response, "X-RateLimit-Limit")
        self.remaining = _whole_number(response, "X-RateLimit-Remaining")
        self.resets_at = _instant(_whole_number(response, "X-RateLimit-Reset"))


class NetworkError(_MessageError):
    """Sending the request or receiving its response failed, or a timeout passed.

    No response arrived, so it has none. The underlying error is its __cause__.
    """


class UnexpectedResponseError(_MessageError):
    """A successful response could not be read as the type its method returns.

    Its body is not JSON, or not a JSON object. MissingResponseFieldError and
    InvalidResponseFieldError extend it, so catching it catches every response the client could
    not read. The request succeeded, so it is not an EcourierError. The error of the JSON parser
    is its __cause__, where there is one.
    """

    response: httpx.Response
    """Response with its original body available for inspection."""

    def __init__(self, message: str, *, response: httpx.Response) -> None:
        """Keep the response that could not be read.

        Args:
            message: Text shown by str() and exception logging.
            response: Original successful HTTP response.
        """
        super().__init__(message)
        self.response = response


class MissingResponseFieldError(UnexpectedResponseError):
    """A required field was absent from a successful response, or was null."""

    data_class: str
    """Name of the model whose required field was missing. Page, for a page of a list."""
    field: str
    """Name of the missing field as the API has it. For a page, its place in the response, such as
    meta.last_page.
    """

    def __init__(self, data_class: str, field: str, *, response: httpx.Response) -> None:
        """Identify the model and missing wire field, and keep the response.

        Args:
            data_class: Public model or page name.
            field: Wire name of the missing field.
            response: Original successful HTTP response.
        """
        super().__init__(f"Missing {data_class} field {field}.", response=response)
        self.data_class = data_class
        self.field = field


class InvalidResponseFieldError(UnexpectedResponseError):
    """A field of a successful response had a value that its type cannot hold.

    A number where the API has a string, or a timestamp that cannot be read. The message names the
    model and the field, and does not have the value in it.
    """

    data_class: str
    """Name of the model whose field had the value. Page, for a page of a list."""
    field: str
    """Name of the field as the API has it. For a page, its place in the response, such as
    meta.last_page. For an item of the wrong type in a list, the name of the list.
    """

    def __init__(self, data_class: str, field: str, *, response: httpx.Response) -> None:
        """Identify the model and wire field, and keep the response.

        Args:
            data_class: Public model or page name.
            field: Wire name of the field with the value.
            response: Original successful HTTP response.
        """
        super().__init__(f"Invalid value in {data_class} field {field}.", response=response)
        self.data_class = data_class
        self.field = field
