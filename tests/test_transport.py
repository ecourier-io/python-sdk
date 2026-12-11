"""Transport, configuration and error handling visible to Python callers."""

import inspect
import io
import json
import logging
import platform
import threading
import time
import tomllib
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler
from importlib.metadata import version
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

import httpx
import pytest

import ecourier as sdk
from ecourier import _transport

from ._http import answer, client_that_sends_nothing, local_server


def _expected_user_agent() -> str:
    system = platform.system()
    if system in {"Linux", "Darwin", "Windows"}:
        family = system
    elif system == "SunOS":
        family = "Solaris"
    else:
        family = "BSD" if "BSD" in system else "Unknown"
    return (
        f"ecourier-python-sdk/{version('ecourier')} "
        f"(Python {platform.python_version()}; {family}) python-httpx/{version('httpx')}"
    )


def test_base_url_defaults_to_the_public_endpoint() -> None:
    """A client made without a base URL sends to the public API."""
    options = inspect.signature(sdk.EcourierClient).parameters
    assert options["base_url"].default == "https://api.ecourier.io/v1"


def test_timeouts_default_to_ten_and_a_hundred_seconds() -> None:
    """A client made without timeouts waits ten seconds to connect and a hundred for a request."""
    options = inspect.signature(sdk.EcourierClient).parameters
    assert options["connect_timeout"].default == 10
    assert options["request_timeout"].default == 100


@pytest.mark.parametrize(
    "host", ["127.0.0.1:1", "127.255.255.255", "localhost", "app.localhost:8000", "[::1]:8000"]
)
def test_plain_http_is_accepted_for_loopback(host: str) -> None:
    """An unencrypted endpoint is accepted for every form of a loopback host."""
    sdk.EcourierClient("key", base_url=f"http://{host}/v1").close()


@pytest.mark.parametrize(
    "host",
    [
        "example.org",
        "localhost.example.org",
        "127.0.0.1.example.org",
        "127.0.0.0",
        "128.0.0.1",
        "0.0.0.0",
        "[::2]",
    ],
)
def test_plain_http_is_refused_outside_loopback(host: str) -> None:
    """An unencrypted endpoint is refused for a host that is not loopback."""
    with pytest.raises(ValueError):
        sdk.EcourierClient("key", base_url=f"http://{host}/v1")


@pytest.mark.parametrize(
    "url",
    [
        "api.ecourier.io/v1",
        "ftp://api.ecourier.io/v1",
        "https://user:password@api.ecourier.io/v1",
        "https://api.ecourier.io/v1?mode=test",
        "https://api.ecourier.io/v1#top",
    ],
)
def test_base_url_that_is_not_a_plain_endpoint_is_refused(url: str) -> None:
    """A base URL is absolute, over HTTP or HTTPS, and has no credentials, query or fragment."""
    with pytest.raises(ValueError):
        sdk.EcourierClient("key", base_url=url)


@pytest.mark.parametrize(
    "path", ["https://example.org/v1/ping", "//example.org/v1/ping", "\\\\example.org\\ping"]
)
def test_general_request_to_another_host_is_refused(path: str) -> None:
    """A path that names a host of its own raises ValueError, and the key is sent nowhere."""
    with client_that_sends_nothing() as client, pytest.raises(ValueError):
        client.request("GET", path)


def test_timeouts_reach_the_http_library() -> None:
    """Both timeouts given to the constructor configure the connection pool."""
    # A timeout shows from outside only by waiting it out, so this reads what HTTPX was given.
    with (
        patch.object(httpx, "Client", wraps=httpx.Client) as library,
        sdk.EcourierClient("key", connect_timeout=2, request_timeout=7),
    ):
        timeout = library.call_args.kwargs["timeout"]
        assert timeout.connect == 2 and timeout.read == 7


def test_user_agent_names_sdk_runtime_system_and_library() -> None:
    """Each request identifies the installed SDK, Python, system family and HTTP library."""
    agents: list[str] = []

    def reply(handler: BaseHTTPRequestHandler) -> None:
        agents.append(handler.headers["User-Agent"])
        handler.send_response(204)
        handler.end_headers()

    with local_server(reply) as url, sdk.EcourierClient("key", base_url=url) as client:
        client.request("GET", "ping").read()
    assert agents == [_expected_user_agent()]


def test_version_in_the_source_is_the_one_in_pyproject() -> None:
    """The version the User-Agent sends is the one the package is published with."""
    # A caller sees the version in the User-Agent alone. The metadata of an installed package can
    # be older than pyproject.toml, so this reads the two places that hold the version.
    project = Path(__file__).resolve().parents[1] / "pyproject.toml"
    assert tomllib.loads(project.read_text())["project"]["version"] == _transport._VERSION


def test_sequential_requests_reuse_connections() -> None:
    """Five requests, one after the other, arrive over fewer than five connections."""
    ports: set[int] = set()

    def reply(handler: BaseHTTPRequestHandler) -> None:
        ports.add(handler.client_address[1])
        handler.send_response(204)
        handler.end_headers()

    with local_server(reply) as url, sdk.EcourierClient("key", base_url=url) as client:
        for _ in range(5):
            client.request("GET", "ping").read()
    assert 0 < len(ports) < 5


def test_client_is_shared_between_threads() -> None:
    """Calls made through one client from several threads each get their own answer."""

    def reply(handler: BaseHTTPRequestHandler) -> None:
        content = json.dumps({"message": handler.path}).encode()
        handler.send_response(404)
        handler.send_header("Content-Length", str(len(content)))
        handler.end_headers()
        handler.wfile.write(content)

    with local_server(reply) as url, sdk.EcourierClient("key", base_url=url) as client:

        def message(company: str) -> str:
            with pytest.raises(sdk.NotFoundError) as caught:
                client.companies.find(company)
            return caught.value.message

        companies = [f"company-{number}" for number in range(200)]
        with ThreadPoolExecutor(max_workers=8) as threads:
            messages = list(threads.map(message, companies))
    assert messages == [f"/v1/companies/{company}" for company in companies]


@pytest.mark.parametrize("name", ["Host", "host", "HOST"])
def test_general_request_keeps_the_host_of_the_base_url(name: str) -> None:
    """A caller's Host header, in any case of its name, does not replace the client's own."""
    hosts: list[str] = []

    def reply(handler: BaseHTTPRequestHandler) -> None:
        hosts.append(handler.headers["Host"])
        handler.send_response(204)
        handler.end_headers()

    with local_server(reply) as url, sdk.EcourierClient("key", base_url=url) as client:
        client.request("GET", "ping", headers={name: "example.org"}).read()
    assert hosts == [urlsplit(url).netloc]


def test_client_runs_no_background_thread() -> None:
    """Requests run on the calling thread, so a client is safe to use after a fork."""
    before = threading.active_count()
    # Nothing listens on port 1, so the request ends without a local server's threads.
    with sdk.EcourierClient("key", base_url="http://127.0.0.1:1/v1") as client:
        with pytest.raises(sdk.NetworkError):
            client.companies.find("company")
        assert threading.active_count() == before


@pytest.mark.parametrize(
    "call",
    [
        lambda client: client.companies.find("company"),
        lambda client: client.companies.get("company"),
        lambda client: client.request("GET", "ping"),
        lambda client: client.documents.content_as_xml("document"),
        lambda client: list(client.companies.list()),
    ],
    ids=["a typed method", "a raw method", "a general request", "a stream", "a list"],
)
def test_call_on_a_closed_client_raises_runtime_error(
    call: Callable[[sdk.EcourierClient], object],
) -> None:
    """A call on a closed client raises RuntimeError at once, and not a failure of the network."""
    client = sdk.EcourierClient("key", base_url="http://127.0.0.1:1/v1")
    client.close()
    with pytest.raises(RuntimeError, match="closed"):
        call(client)


def test_network_error_names_the_kind_of_failure() -> None:
    """The message of a NetworkError has the class of its cause, which says what failed."""
    # Nothing listens on port 1, so the connection is refused.
    with (
        sdk.EcourierClient("key", base_url="http://127.0.0.1:1/v1") as client,
        pytest.raises(sdk.NetworkError) as caught,
    ):
        client.companies.find("company")
    assert isinstance(caught.value.__cause__, httpx.ConnectError)
    assert "ConnectError" in caught.value.message


def test_network_error_for_a_timeout_reads_unlike_one_for_a_refused_connection() -> None:
    """A log that prints the message of a NetworkError alone still says which failure it was."""
    release = threading.Event()

    def reply(handler: BaseHTTPRequestHandler) -> None:
        release.wait(3)

    try:
        with (
            local_server(reply) as url,
            sdk.EcourierClient("key", base_url=url, request_timeout=0.2) as client,
            pytest.raises(sdk.NetworkError) as timed_out,
        ):
            client.companies.find("company")
    finally:
        release.set()
    # Nothing listens on port 1, so the connection is refused.
    with (
        sdk.EcourierClient("key", base_url="http://127.0.0.1:1/v1") as client,
        pytest.raises(sdk.NetworkError) as refused,
    ):
        client.companies.find("company")
    assert timed_out.value.message != refused.value.message
    assert "Timeout" in timed_out.value.message


def test_call_waits_for_a_free_connection_no_longer_than_to_connect() -> None:
    """With every connection held by an unread response, a call gives up at the connect timeout."""
    with (
        local_server(answer(200, b"{}")) as url,
        sdk.EcourierClient("key", base_url=url, connect_timeout=0.2, request_timeout=5) as client,
    ):
        # HTTPX keeps a hundred connections for a client, and an unread response keeps its own.
        held = [client.companies.get("company") for _ in range(100)]
        started = time.monotonic()
        with pytest.raises(sdk.NetworkError) as caught:
            client.companies.get("company")
        assert isinstance(caught.value.__cause__, httpx.PoolTimeout)
        assert time.monotonic() - started < 1
        for response in held:
            response.close()


def test_error_response_is_read_and_can_be_closed() -> None:
    """The response of an API error holds its body and behaves as one already read."""
    content = b'{"message":"No such company."}'
    with (
        local_server(answer(404, content)) as url,
        sdk.EcourierClient("key", base_url=url) as client,
        pytest.raises(sdk.NotFoundError) as caught,
    ):
        client.companies.find("company")
    response = caught.value.response
    assert response.content == content and response.is_closed
    assert response.elapsed.total_seconds() >= 0
    response.close()


def test_timeout_without_a_response_is_a_network_error() -> None:
    """A server that never answers raises NetworkError, with the timeout of HTTPX as its cause."""
    release = threading.Event()

    def reply(handler: BaseHTTPRequestHandler) -> None:
        release.wait(3)

    try:
        with (
            local_server(reply) as url,
            sdk.EcourierClient("key", base_url=url, request_timeout=0.2) as client,
        ):
            with pytest.raises(sdk.NetworkError) as caught:
                client.companies.find("company")
            assert isinstance(caught.value.__cause__, httpx.TimeoutException)
    finally:
        release.set()


@pytest.mark.parametrize("status", [200, 404])
def test_timeout_reading_partial_response(status: int) -> None:
    """A stalled response body is a network failure even after a 404."""
    release = threading.Event()

    def reply(handler: BaseHTTPRequestHandler) -> None:
        handler.send_response(status)
        handler.send_header("Content-Length", "30")
        handler.end_headers()
        handler.wfile.write(b"x")
        release.wait(3)

    try:
        with (
            local_server(reply) as url,
            sdk.EcourierClient("key", base_url=url, request_timeout=0.2) as client,
        ):
            with pytest.raises(sdk.NetworkError) as caught:
                client.companies.find("company")
            assert isinstance(caught.value.__cause__, (TimeoutError, httpx.TimeoutException))
    finally:
        release.set()


@pytest.mark.parametrize(
    "malformed", [b"invalid response\r\n\r\n", b"HTTP/1.1 200 OK\r\nX-Oversized: " + b"a" * 200_000]
)
def test_unreadable_protocol_response_keeps_library_cause(malformed: bytes) -> None:
    """Malformed HTTP and excessive headers preserve the protocol error as the cause."""

    def reply(handler: BaseHTTPRequestHandler) -> None:
        handler.wfile.write(malformed)
        handler.close_connection = True

    with local_server(reply) as url, sdk.EcourierClient("key", base_url=url) as client:
        with pytest.raises(sdk.NetworkError) as caught:
            client.companies.find("company")
        assert isinstance(caught.value.__cause__, httpx.ProtocolError)


def test_exception_logging_keeps_traceback_and_cause() -> None:
    """Standard logging shows both exceptions and their traceback."""
    stream = io.StringIO()
    logger = logging.Logger("client-test")
    logger.addHandler(logging.StreamHandler(stream))
    try:
        try:
            raise OSError("connection interrupted")
        except OSError as cause:
            raise sdk.NetworkError("request interrupted") from cause
    except sdk.NetworkError:
        logger.exception("request failed")
    assert all(
        text in stream.getvalue()
        for text in (
            "Traceback",
            "OSError: connection interrupted",
            "NetworkError: request interrupted",
        )
    )


def test_stream_gives_bytes_before_the_body_ends() -> None:
    """A download hands over the first bytes while the server still holds the rest back."""
    release = threading.Event()

    def reply(handler: BaseHTTPRequestHandler) -> None:
        handler.send_response(200)
        handler.send_header("Content-Length", "2")
        handler.end_headers()
        handler.wfile.write(b"a")
        release.wait(5)
        handler.wfile.write(b"b")

    try:
        with (
            local_server(reply) as url,
            sdk.EcourierClient("key", base_url=url) as client,
            client.documents.content_as_xml("document") as stream,
        ):
            assert next(stream) == b"a"
            release.set()
            assert next(stream) == b"b"
    finally:
        release.set()


def test_stream_is_not_cut_off_by_the_request_timeout() -> None:
    """A download that arrives a little at a time, for longer than the timeout, arrives whole."""

    def reply(handler: BaseHTTPRequestHandler) -> None:
        handler.send_response(200)
        handler.send_header("Content-Length", "8")
        handler.end_headers()
        for _ in range(8):
            handler.wfile.write(b"b")
            time.sleep(0.1)

    with (
        local_server(reply) as url,
        sdk.EcourierClient("key", base_url=url, request_timeout=0.5) as client,
        client.documents.content_as_xml("document") as stream,
    ):
        assert b"".join(stream) == b"b" * 8


def test_stream_that_sends_nothing_ends_after_the_request_timeout() -> None:
    """A download whose server goes quiet ends the caller's read with the timeout of HTTPX."""
    release = threading.Event()

    def reply(handler: BaseHTTPRequestHandler) -> None:
        handler.send_response(200)
        handler.send_header("Content-Length", "8")
        handler.end_headers()
        release.wait(5)

    try:
        with (
            local_server(reply) as url,
            sdk.EcourierClient("key", base_url=url, request_timeout=0.3) as client,
            client.documents.content_as_xml("document") as stream,
        ):
            started = time.monotonic()
            with pytest.raises(httpx.ReadTimeout):
                next(stream)
            assert time.monotonic() - started < 2
    finally:
        release.set()


@pytest.mark.parametrize("raw", [False, True])
def test_close_with_unread_body(raw: bool) -> None:
    """Closing the client releases an outstanding raw response or download."""
    release = threading.Event()

    def reply(handler: BaseHTTPRequestHandler) -> None:
        handler.send_response(200)
        handler.send_header("Content-Length", "12")
        handler.end_headers()
        release.wait(3)

    try:
        with local_server(reply) as url, sdk.EcourierClient("key", base_url=url) as client:
            response = client.documents.get("id") if raw else client.documents.content_as_xml("id")
            start = time.monotonic()
            client.close()
            assert time.monotonic() - start < 1
            response.close()
    finally:
        release.set()


def test_request_timeout_ends_a_body_that_keeps_arriving() -> None:
    """Regular incoming bytes cannot prolong a typed request indefinitely."""

    def reply(handler: BaseHTTPRequestHandler) -> None:
        handler.send_response(200)
        handler.send_header("Content-Length", "100")
        handler.end_headers()
        for _ in range(100):
            handler.wfile.write(b"x")
            time.sleep(0.05)

    with (
        local_server(reply) as url,
        sdk.EcourierClient("key", base_url=url, request_timeout=0.5) as client,
    ):
        started = time.monotonic()
        with pytest.raises(sdk.NetworkError) as caught:
            client.companies.find("company")
        assert isinstance(caught.value.__cause__, TimeoutError)
        # The whole body would take five seconds, and the timeout is a fifth of the limit here.
        assert time.monotonic() - started < 2.5
