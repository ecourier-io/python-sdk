"""Local servers for transport behaviour that needs timing or malformed HTTP."""

from collections.abc import Callable, Generator
from contextlib import contextmanager, suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from unittest.mock import patch

import httpx

import ecourier as sdk


def answer(status: int, content: bytes) -> Callable[[BaseHTTPRequestHandler], None]:
    """Return a reply that sends the status and the whole body."""

    def reply(handler: BaseHTTPRequestHandler) -> None:
        handler.send_response(status)
        handler.send_header("Content-Length", str(len(content)))
        handler.end_headers()
        handler.wfile.write(content)

    return reply


@contextmanager
def client_that_sends_nothing() -> Generator[sdk.EcourierClient]:
    """Give a client, and fail the test where it tries to send a request.

    A request that is not made shows from outside as a server that hears nothing, and a server
    hears nothing too while a request is still on its way. So this replaces the send of HTTPX,
    which the SDK calls once for each request.
    """
    with (
        sdk.EcourierClient("key", base_url="http://127.0.0.1:1/v1") as client,
        patch.object(httpx.Client, "send", side_effect=AssertionError("sent")) as send,
    ):
        yield client
        send.assert_not_called()


def sent(call: Callable[[sdk.EcourierClient], object]) -> tuple[str, bytes]:
    """Make a call against a server that keeps its request, and return the type and the body.

    The server answers 500, so the call ends with the error for it, and has no result to read.
    """
    kept: list[tuple[str, bytes]] = []

    def reply(handler: BaseHTTPRequestHandler) -> None:
        body = handler.rfile.read(int(handler.headers["Content-Length"]))
        kept.append((handler.headers["Content-Type"], body))
        answer(500, b"")(handler)

    with (
        local_server(reply) as url,
        sdk.EcourierClient("key", base_url=url) as client,
        suppress(sdk.EcourierError),
    ):
        call(client)
    return kept[0]


@contextmanager
def local_server(reply: Callable[[BaseHTTPRequestHandler], None]) -> Generator[str]:
    """Run a local server with a caller-provided reply for each request."""

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def handle(self) -> None:
            # Some tests have the client give up or close before the reply is whole. The
            # connection is then reset, for the rest of the reply and for the read of the next
            # request on it, which some systems report as an error and others as an end.
            with suppress(ConnectionError):
                super().handle()

        def do_GET(self) -> None:
            reply(self)

        do_POST = do_PATCH = do_GET

        def log_message(self, format: str, *args: object) -> None:
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1"
        finally:
            server.shutdown()
            thread.join()
