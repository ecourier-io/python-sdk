"""Run an ordered conversation on an ephemeral loopback port."""

import json
import re
from collections.abc import Generator
from contextlib import contextmanager
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import parse_qs, unquote, urlsplit

from ._fixture import Mismatch, Record, keys


class Conversation:
    """Track requests independently of the SDK result."""

    def __init__(self, exchanges: list[Record], files: Path) -> None:
        self.exchanges = exchanges
        self.files = files
        self.count = 0
        self.failure: Exception | None = None

    def handle(self, handler: BaseHTTPRequestHandler) -> None:
        index = self.count
        self.count += 1
        path = f"exchanges[{index}]"
        if index >= len(self.exchanges):
            raise Mismatch(path, "unexpected request")
        exchange = self.exchanges[index]
        root = path + ".request."
        self._check_target(handler, exchange["request"], root)
        self._check_headers(handler, exchange["request"], root)
        self._check_body(handler, exchange["request"], root)
        self._reply(handler, exchange["response"])

    def _check_target(self, handler: BaseHTTPRequestHandler, request: Record, root: str) -> None:
        url = urlsplit(handler.path)
        parts = [unquote(part) for part in url.path.split("/")]
        if request["method"] != handler.command:
            raise Mismatch(root + "method")
        if parts != ["", "v1", *[unquote(part) for part in request["path"].split("/")[1:]]]:
            raise Mismatch(root + "path")
        query = {
            key: value if isinstance(value, list) else [value]
            for key, value in request.get("query", {}).items()
        }
        if parse_qs(url.query, keep_blank_values=True) != query:
            raise Mismatch(root + "query")

    def _check_headers(self, handler: BaseHTTPRequestHandler, request: Record, root: str) -> None:
        expected = {"Authorization": "Bearer test-api-key", **request.get("headers", {})}
        for key, value in expected.items():
            actual = handler.headers.get(key)
            if isinstance(value, dict):
                keys(value, "matches", root + "headers." + key)
                if actual is None or not re.fullmatch(value["matches"], actual):
                    raise Mismatch(root + "headers")
            elif actual != value:
                raise Mismatch(root + "headers")

    def _check_body(self, handler: BaseHTTPRequestHandler, request: Record, root: str) -> None:
        body = handler.rfile.read(int(handler.headers.get("Content-Length", 0)))
        if "json" in request:
            try:
                received = json.loads(body)
            except ValueError as exc:
                raise Mismatch(root + "json") from exc
            if json.dumps(received, sort_keys=True) != json.dumps(request["json"], sort_keys=True):
                raise Mismatch(root + "json")
        elif "form" in request:
            self._form(handler.headers["Content-Type"], body, request["form"], root + "form")
        elif "body" in request:
            if body != (self.files / request["body"]["file"]).read_bytes():
                raise Mismatch(root + "body")
        elif body:
            # A body nobody expected is reported as the kind of body it claims to be.
            media = handler.headers.get_content_type()
            kinds = {"application/json": "json", "multipart/form-data": "form"}
            raise Mismatch(root + kinds.get(media, "body"))

    def _reply(self, handler: BaseHTTPRequestHandler, response: Record) -> None:
        if response.get("disconnect"):
            handler.close_connection = True
            return
        headers = dict(response.get("headers", {}))
        if "json" in response:
            payload = json.dumps(response["json"]).encode()
            headers.setdefault("Content-Type", "application/json")
        elif "body" in response:
            payload = (self.files / response["body"]["file"]).read_bytes()
        else:
            payload = b""
        handler.send_response(response["status"])
        for key, value in headers.items():
            handler.send_header(key, value)
        handler.send_header("Content-Length", str(len(payload)))
        handler.end_headers()
        if response.get("cut_off"):
            payload = payload[: len(payload) // 2]
            handler.close_connection = True
        handler.wfile.write(payload)

    def _form(self, content_type: str, body: bytes, expected: Record, path: str) -> None:
        message = BytesParser(policy=policy.default).parsebytes(
            f"Content-Type: {content_type}\r\n\r\n".encode() + body
        )
        seen: set[str] = set()
        for part in message.iter_parts():
            name = part.get_param("name", header="content-disposition")
            if not isinstance(name, str) or name in seen or name not in expected:
                raise Mismatch(path)
            seen.add(name)
            item = expected[name]
            if isinstance(item, dict):
                filename = part.get_filename()
                if not filename or item["filename"] not in ("*", filename):
                    raise Mismatch(path)
                wanted = (self.files / item["file"]).read_bytes()
            else:
                wanted = item.encode()
            if part.get_payload(decode=True) != wanted:
                raise Mismatch(path)
        if seen != set(expected):
            raise Mismatch(path)


@contextmanager
def serve(state: Conversation) -> Generator[str]:
    """Serve the specified exchanges and close every listening socket on exit."""

    class Handler(BaseHTTPRequestHandler):
        def _exchange(self) -> None:
            try:
                state.handle(self)
            except Exception as exc:
                state.failure = exc
                self.close_connection = True

        def __getattr__(self, name: str) -> object:
            if name.startswith("do_"):
                return self._exchange
            raise AttributeError(name)

        def log_message(self, format: str, *args: object) -> None:
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.003})
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1"
        finally:
            server.shutdown()
            thread.join()
