"""Exceptions raised by the client."""

from typing import TypeVar

import httpx

_Error = TypeVar("_Error", bound=Exception)


def _restore(kind: type[_Error], args: tuple[object, ...], members: dict[str, object]) -> _Error:
    error = kind.__new__(kind, *args)
    vars(error).update(members)
    return error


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

    A lookup answers it when the lookup service of the network could not be reached, or gave an
    invalid answer. Try again later.
    """


class NetworkError(_MessageError):
    """Sending the request or receiving its response failed, or a timeout passed.

    No response arrived, so it has none. The underlying error is its __cause__.
    """


class InvalidResponseError(_MessageError):
    """The successful HTTP response could not be decoded."""

    response: httpx.Response
    """Response with its original body available for inspection."""

    def __init__(self, message: str, *, response: httpx.Response) -> None:
        """Keep the response that could not be decoded.

        Args:
            message: Text shown by str() and exception logging.
            response: Original successful HTTP response.
        """
        super().__init__(message)
        self.response = response


class MissingResponseFieldError(_MessageError):
    """A required field was absent from a successful response."""

    data_class: str
    """Name of the model whose required field was missing. Page, for a page of a list."""
    field: str
    """Name of the missing field as the API has it. For a page, its place in the response, such as
    meta.last_page.
    """

    def __init__(self, data_class: str, field: str) -> None:
        """Identify the model and missing wire field.

        Args:
            data_class: Public model or page name.
            field: Wire name of the missing field.
        """
        super().__init__(f"Missing {data_class} field {field}.")
        self.data_class = data_class
        self.field = field
