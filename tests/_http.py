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
