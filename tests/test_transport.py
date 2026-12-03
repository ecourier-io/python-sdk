"""Transport, configuration and error handling visible to Python callers."""

import inspect
import io
import json
import logging
import platform
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler
from importlib.metadata import PackageNotFoundError, version
from unittest.mock import patch

import httpx
import pytest

import ecourier as sdk

from ._http import answer, local_server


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


def test_constructor_defaults() -> None:
    """The constructor has the documented endpoint and finite timeouts."""
    options = inspect.signature(sdk.EcourierClient).parameters
    assert options["base_url"].default == "https://api.ecourier.io/v1"
    assert options["connect_timeout"].default == 10
    assert options["request_timeout"].default == 100


@pytest.mark.parametrize(
    "host", ["127.0.0.1:1", "127.255.255.255", "localhost", "app.localhost:8000", "[::1]:8000"]
)
def test_plain_http_is_accepted_for_loopback(host: str) -> None:
    """An unencrypted endpoint is accepted for every form of a loopback host."""
    sdk.EcourierClient("key", base_url=f"http://{host}/v1").close()


@pytest.mark.parametrize(
    "host", ["example.org", "localhost.example.org", "127.0.0.0", "128.0.0.1", "0.0.0.0", "[::2]"]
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
    with (
        sdk.EcourierClient("key", base_url="http://127.0.0.1:1/v1") as client,
        patch.object(httpx.Client, "send", side_effect=AssertionError("sent")) as send,
    ):
        with pytest.raises(ValueError):
            client.request("GET", path)
        send.assert_not_called()


def test_timeouts_reach_the_http_library() -> None:
    """Both timeouts given to the constructor configure the connection pool."""
    with (
        patch.object(httpx, "Client", wraps=httpx.Client) as library,
        sdk.EcourierClient("key", connect_timeout=2, request_timeout=7),
    ):
        assert library.call_args.kwargs["base_url"] == httpx.URL("https://api.ecourier.io/v1")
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


def test_user_agent_has_the_version_without_package_metadata() -> None:
    """An application built without the package's metadata still sends the release version."""
    agents: list[str] = []

    def reply(handler: BaseHTTPRequestHandler) -> None:
        agents.append(handler.headers["User-Agent"])
        handler.send_response(204)
        handler.end_headers()

    missing = PackageNotFoundError("ecourier")
    with (
        local_server(reply) as url,
        patch("ecourier._transport.version", side_effect=missing) as lookup,
        sdk.EcourierClient("key", base_url=url) as client,
    ):
        client.request("GET", "ping").read()
    lookup.assert_called_once_with("ecourier")
    # The version the SDK keeps for this case is the one in the installed package's metadata.
    assert agents == [_expected_user_agent()]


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


def test_general_request_keeps_client_headers() -> None:
    """A caller's Authorization, User-Agent and Host do not replace the client's own."""
    received: list[tuple[str, str, str]] = []

    def reply(handler: BaseHTTPRequestHandler) -> None:
        headers = handler.headers
        received.append((headers["Authorization"], headers["User-Agent"], headers["Host"]))
        handler.send_response(204)
        handler.end_headers()

    with local_server(reply) as url, sdk.EcourierClient("key", base_url=url) as client:
        client.request(
            "GET",
            "ping",
            headers={
                "User-Agent": "replacement",
                "AUTHORIZATION": "replacement",
                "Host": "example.org",
            },
        ).read()
    ((authorization, agent, host),) = received
    assert authorization == "Bearer key" and agent == _expected_user_agent()
    assert host.startswith("127.0.0.1:")


def test_client_runs_no_background_thread() -> None:
    """Requests run on the calling thread, so a client is safe to use after a fork."""
    before = threading.active_count()
    # Nothing listens on port 1, so the request ends without a local server's threads.
    with sdk.EcourierClient("key", base_url="http://127.0.0.1:1/v1") as client:
        with pytest.raises(sdk.NetworkError):
            client.companies.find("company")
        assert threading.active_count() == before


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


def test_stream_returns_before_body_and_outlives_request_timeout() -> None:
    """The first byte is readable while the rest is pending beyond the request deadline."""
    release = threading.Event()

    def reply(handler: BaseHTTPRequestHandler) -> None:
        handler.send_response(200)
        handler.send_header("Content-Length", "9")
        handler.end_headers()
        handler.wfile.write(b"a")
        if release.wait(5):
            for _ in range(8):
                time.sleep(0.1)
                handler.wfile.write(b"b")

    with (
        local_server(reply) as url,
        sdk.EcourierClient("key", base_url=url, request_timeout=0.5) as client,
        client.documents.content_as_xml("document") as stream,
    ):
        assert next(stream) == b"a"
        release.set()
        assert b"".join(stream) == b"b" * 8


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
        handler.send_header("Content-Length", "50")
        handler.end_headers()
        for _ in range(50):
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
        # The whole body would take 2.5 seconds.
        assert time.monotonic() - started < 1.5
