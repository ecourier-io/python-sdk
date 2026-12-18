"""The one place that sends a request, and the error for each unsuccessful status."""

import ipaddress
import platform
import re
from collections.abc import Iterator
from math import isfinite
from time import monotonic
from types import TracebackType
from typing import Self, TypeGuard
from urllib.parse import parse_qsl, quote, unquote, urlsplit

import httpx

from ._json import loads
from ._writing import UNDEFINED, JsonValue, Undefined, encode_json, required, text
from .errors import (
    AuthenticationError,
    BadRequestError,
    EcourierError,
    FailedDependencyError,
    ForbiddenError,
    GoneError,
    NetworkError,
    NotFoundError,
    PaymentRequiredError,
    RateLimitExceededError,
    ValidationError,
)

_STATUS = {
    400: BadRequestError,
    401: AuthenticationError,
    402: PaymentRequiredError,
    403: ForbiddenError,
    404: NotFoundError,
    410: GoneError,
    424: FailedDependencyError,
    429: RateLimitExceededError,
}
_TOKEN = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+")
_UNSENDABLE = re.compile(rb"[\x00-\x08\x0a-\x1f\x7f]")
# The query of a request: a caller's own, or the pairs of a query in the path and the caller's.
_Query = dict[str, str | list[str]] | tuple[tuple[str, str], ...] | None
# A general request is sent with the client's own credentials, product identity and authority.
_CLIENT_HEADERS = frozenset({"authorization", "user-agent", "host"})
# The version of the release, for the User-Agent. It is in the source, and not read from the
# installed package's metadata, which an application bundled into one file often lacks. A test
# holds it equal to the version in pyproject.toml.
_VERSION = "0.0.0"


def segment(value: str, parameter: str) -> str:
    """Encode an identifier as a single path segment.

    Args:
        value: Identifier the caller supplied.
        parameter: Name of the caller's parameter, for the message of a refusal.
    """
    if required(value, parameter) in ("", ".", ".."):
        raise ValueError(f"Expected {parameter} as an identifier that is not empty, '.' or '..'.")
    return quote(text(value, parameter), safe="")


def _loopback(host: str) -> bool:
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        address = ipaddress.ip_address(host)
        if isinstance(address, ipaddress.IPv6Address):
            return address == ipaddress.IPv6Address("::1")
        # Loopback hosts are 127.0.0.1 to 127.255.255.255. Python counts 127.0.0.0 too, which is
        # the address of the network and of no host.
        return address.is_loopback and int(address) > int(ipaddress.IPv4Address("127.0.0.0"))
    except ValueError:
        return False


def _base_url(value: str) -> httpx.URL:
    refusal = "Expected base_url as an absolute HTTP URL without credentials, query or fragment."
    try:
        url = httpx.URL(value)
    except httpx.InvalidURL as exc:
        # The message of HTTPX quotes the part of the URL it could not read.
        raise ValueError(refusal) from exc
    if (
        not url.host
        or url.scheme not in ("http", "https")
        or url.userinfo
        or url.query
        or url.fragment
    ):
        raise ValueError(refusal)
    if url.scheme == "http" and not _loopback(url.host):
        raise ValueError("Plain HTTP requires a loopback host.")
    return url


def _user_agent() -> str:
    system = platform.system()
    family = {"SunOS": "Solaris", "Windows": "Windows", "Darwin": "Darwin", "Linux": "Linux"}.get(
        system, "BSD" if "BSD" in system else "Unknown"
    )
    return (
        f"ecourier-python-sdk/{_VERSION} (Python {platform.python_version()}; {family}) "
        f"python-httpx/{httpx.__version__}"
    )


def _seconds(value: float, option: str) -> float:
    # Type hints are not enforced, so the value of an unset setting can arrive here as None.
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Expected {option} as a number of seconds.")
    # A wait cannot last no time, a negative time, or a time that is not finite. Such a timeout
    # fails every request as if the network had, or never ends a wait.
    if not isfinite(value) or value <= 0:
        raise ValueError(f"Expected {option} as a positive, finite number of seconds.")
    return value


def _sendable(value: str) -> bool:
    """Say whether HTTPX can send a string as the value of a header, as it is."""
    try:
        sent = httpx.Headers({"Name": value}).raw[0][1]
    except UnicodeError:
        return False
    return not _UNSENDABLE.search(sent) and sent == sent.strip(b" \t")


def _check_headers(headers: dict[str, str]) -> None:
    for name, value in headers.items():
        if not _TOKEN.fullmatch(name):
            # The name is what is refused here, so the message does not have it.
            raise ValueError("Expected the name of every header as an HTTP token.")
        if not _sendable(value):
            raise ValueError(f"The header {name} has a value that cannot be sent.")


def _caller_headers(headers: dict[str, str]) -> dict[str, str]:
    """Return the headers of a general request without the ones the client sends itself."""
    replaced = {name: value for name, value in headers.items() if name.lower() in _CLIENT_HEADERS}
    # A header that is dropped is still checked, so that a mistake in it shows.
    _check_headers(replaced)
    return {name: value for name, value in headers.items() if name not in replaced}


def _joined_query(path: str, query: dict[str, str | list[str]] | None) -> tuple[str, _Query]:
    """Return a path without its query, and the parameters of that query before the caller's."""
    in_path = urlsplit(path).query
    if not (query and in_path):
        return path, query
    # HTTPX would send the query argument alone, and drop the one in the path unsaid.
    # Both are the caller's: the path's parameters go first, and the argument's after.
    pairs = parse_qsl(in_path, keep_blank_values=True)
    for name, values in query.items():
        listed = [values] if isinstance(values, str) else values
        pairs.extend((name, value) for value in listed)
    return path.partition("?")[0], tuple(pairs)


def _relative_path(path: str) -> str:
    """Return a caller's path as one relative to the base URL, refusing a path that leaves it."""
    parts = urlsplit(path)
    if parts.scheme or parts.netloc or path.startswith("//") or "\\" in path:
        raise ValueError("Expected a path under the configured base URL.")
    depth = 0
    # Dot segments are counted after decoding, since servers read %2E as a dot.
    for part in unquote(parts.path).split("/"):
        if part == "..":
            depth -= 1
        elif part not in ("", "."):
            depth += 1
        if depth < 0:
            raise ValueError("Path leaves the configured base URL.")
    # With a leading ./ HTTPX reads the first segment as a path, also where it holds a colon.
    return "./" + path.lstrip("/")


def _read_within(response: httpx.Response, deadline: float) -> httpx.Response:
    """Read the whole body and return the response with it, giving up after the deadline."""
    # HTTPX times each wait for bytes and not the request as a whole, so a server that keeps
    # sending could hold a call open for ever. Checking between chunks ends the call at the
    # deadline, or one wait later where the server has gone quiet.
    chunks: list[bytes] = []
    try:
        for chunk in response.iter_raw():
            if monotonic() > deadline:
                raise TimeoutError("The response took longer than the request timeout.")
            chunks.append(chunk)
    finally:
        response.close()
    # The bytes are as they arrived, so the headers still say how to decode them.
    whole = httpx.Response(
        response.status_code,
        headers=response.headers,
        stream=httpx.ByteStream(b"".join(chunks)),
        request=response.request,
        extensions=response.extensions,
    )
    whole.read()
    whole.elapsed = response.elapsed
    return whole


def _messages(value: object) -> TypeGuard[list[str]]:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


class EcourierStream(Iterator[bytes]):
    """The body of a download, as chunks of bytes read from the connection as they arrive.

    Iterate over it once. Close it when done, or use it in a with statement, which closes it.
    A connection that fails while the stream is read raises the exception of HTTPX.
    """

    def __init__(self, response: httpx.Response) -> None:
        """Take over a response whose body has not been read.

        Args:
            response: HTTP response that the stream reads from, and closes.
        """
        self._response = response
        self._chunks = response.iter_bytes()

    def __next__(self) -> bytes:
        """Return the next chunk of bytes, waiting for it where it has not arrived."""
        return next(self._chunks)

    def close(self) -> None:
        """Release the stream's connection. Closing it again does nothing."""
        self._response.close()

    def __enter__(self) -> Self:
        """Return this open stream."""
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Close the stream on leaving the context."""
        self.close()


class Transport:
    """Own the connection pool and limit every request to the configured endpoint."""

    def __init__(
        self, api_key: str, base_url: str, connect_timeout: float, request_timeout: float
    ) -> None:
        """Check the endpoint and open the connection pool.

        Args:
            api_key: Credential sent with every request.
            base_url: Endpoint that every request stays under.
            connect_timeout: Seconds allowed to establish a connection.
            request_timeout: Seconds allowed for a request, and for each wait for its response.
        """
        # Type hints are not enforced, and a setting that was never set is often None or an empty
        # string. It would be sent as the key "None" or as no key, and come back as a 401.
        if not isinstance(api_key, str) or not api_key:
            raise ValueError("Expected the API key as a string that is not empty.")
        # A key read from a file often ends in a line break.
        if not _sendable(api_key):
            raise ValueError("Expected the API key as a string that can be sent in a header.")
        self._key = api_key
        self._timeout = _seconds(request_timeout, "request_timeout")
        # A request does not last longer than its timeout, so neither does connecting for it.
        connect = min(_seconds(connect_timeout, "connect_timeout"), self._timeout)
        self._http = httpx.Client(
            base_url=_base_url(base_url),
            headers={"Authorization": f"Bearer {api_key}", "User-Agent": _user_agent()},
            # A call waits for a free connection as long as for a new one, and not the whole
            # request timeout. None is free where a hundred calls run at once, or where a hundred
            # responses were neither read nor closed.
            timeout=httpx.Timeout(self._timeout, connect=connect, pool=connect),
        )

    def close(self) -> None:
        """Release pooled connections, including one whose response is still unread."""
        self._http.close()

    def request(
        self,
        method: str,
        path: str,
        query: dict[str, str | list[str]] | None,
        headers: dict[str, str] | None,
        json: JsonValue | Undefined,
        body: bytes | None,
    ) -> httpx.Response:
        """Send a caller-defined request within the configured base path."""
        if not _TOKEN.fullmatch(required(method, "method")):
            raise ValueError("Expected method as an HTTP token.")
        required(path, "path")
        if json is not UNDEFINED and body is not None:
            raise ValueError("Expected json or body, and not both.")
        bare, params = _joined_query(path, query)
        kept = _caller_headers(headers or {})
        content = body
        if json is not UNDEFINED:
            content = encode_json(json, None, "json")
            if not any(name.lower() == "content-type" for name in kept):
                kept["Content-Type"] = "application/json"
        return self.send(
            method, _relative_path(bare), raw=True, query=params, headers=kept, body=content
        )

    def send_json(
        self,
        method: str,
        path: str,
        value: object,
        model: object = None,
        argument: str = "",
        *,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        """Send a value as a JSON body, reading it as the given model where one is named.

        Args:
            method: HTTP method token.
            path: Endpoint relative to the configured base URL.
            value: A model, or a JSON object with one member for each argument of the caller's.
            model: Declared type of the value, where it is a model.
            argument: Name of the caller's argument that the model is, so that a refusal of a
                value in it has its path from there. Empty where the arguments are the body's
                members, which then start the path.
            headers: Additional submission headers.
        """
        # A model that is None would be sent as the body null.
        given = required(value, argument) if argument else value
        return self.send(
            method,
            path,
            headers={**(headers or {}), "Content-Type": "application/json"},
            body=encode_json(given, model, argument),
        )

    def send(
        self,
        method: str,
        path: str,
        *,
        raw: bool = False,
        query: _Query = None,
        headers: dict[str, str] | None = None,
        body: bytes | None = None,
        files: dict[str, tuple[str | None, bytes | str]] | None = None,
    ) -> httpx.Response:
        """Send one request. A raw success is returned unread, and any other response whole."""
        # HTTPX says the same, but from inside the call that every failure of the network is in.
        if self._http.is_closed:
            raise RuntimeError("The client is closed.")
        _check_headers(headers or {})
        try:
            request = self._http.build_request(
                method, path, params=query, headers=headers, content=body, files=files
            )
        except (UnicodeError, httpx.InvalidURL) as exc:
            raise ValueError("The path or the query cannot be sent in a URL.") from exc
        # HTTPX normalises the final URL, including relative path segments.
        base = self._http.base_url
        if request.url.netloc != base.netloc or not request.url.raw_path.startswith(base.raw_path):
            raise ValueError("Request leaves the configured base URL.")
        deadline = monotonic() + self._timeout
        try:
            response = self._http.send(request, stream=True)
            # `raw` is a parameter, and there is no second method for a raw response: a request
            # is built, checked and sent the same way for both, and this line alone differs.
            if not (raw and response.is_success):
                response = _read_within(response, deadline)
        except Exception as exc:
            # The class of the cause says what failed. Its text can hold the name of a host.
            kind = type(exc).__name__
            raise NetworkError(f"Could not complete the HTTP request: {kind}.") from exc
        if not response.is_success:
            raise self._error(response)
        return response

    def _error(self, response: httpx.Response) -> EcourierError:
        try:
            body = loads(response.content)
        except ValueError:
            body = None
        data = body if isinstance(body, dict) else {}

        def redact(text: str) -> str:
            return text.replace(self._key, "[redacted]")

        status = response.status_code
        sent_message = data.get("message")
        sent_code = data.get("code")
        message = (
            redact(sent_message)
            if isinstance(sent_message, str)
            else f"Request failed with status {status}."
        )
        code = redact(sent_code) if isinstance(sent_code, str) else None
        if status == 422:
            errors = data.get("errors")
            fields = {
                name: [redact(item) for item in items]
                for name, items in (errors.items() if isinstance(errors, dict) else ())
                if _messages(items)
            }
            return ValidationError(message, response=response, error_code=code, errors=fields)
        return _STATUS.get(status, EcourierError)(message, response=response, error_code=code)
