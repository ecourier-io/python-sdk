"""Exercise the installed public interface against local HTTP scenarios."""

import inspect
import json
import os
import subprocess
from collections.abc import Callable
from dataclasses import is_dataclass
from datetime import date, datetime
from enum import StrEnum
from itertools import islice
from pathlib import Path
from typing import get_args, get_origin, get_type_hints

import httpx
import yaml

import ecourier as sdk

from ._fixture import Mismatch, Record, compare, keys, snake
from ._server import Conversation, serve
from ._webhooks import run_webhook

# Only mutually incompatible positive scenarios may be listed, with the reason.
_SKIPPED: dict[str, str] = {}

_METHODS = {
    "lookupParticipant": ("lookup", "find_participant", "get"),
    "participants.index": ("participants", "list", ""),
    "participants.details": ("participants", "find", "get"),
    "participants.create": ("participants", "create", ""),
    "participants.update": ("participants", "update", ""),
    "participants.delete": ("participants", "delete", ""),
    "documents.index": ("documents", "list", ""),
    "documents.details": ("documents", "find", "get"),
    "documents.send-json": ("documents", "send_json", ""),
    "documents.send-xml": ("documents", "send_xml", ""),
    "documents.get-xml": ("documents", "content_as_xml", ""),
    "documents.get-html": ("documents", "render_as_html", ""),
    "documents.get-pdf": ("documents", "render_as_pdf", ""),
    "documents.mark-delivered": ("documents", "mark_delivered", ""),
    "companies.details": ("companies", "find", "get"),
    "companies.index": ("companies", "list", ""),
    "companies.create": ("companies", "create", ""),
    "companies.update": ("companies", "update", ""),
    "companies.delete": ("companies", "delete", ""),
    "companies.authorisation.pdf": ("companies", "submit_authorisation_pdf", ""),
}
_STREAMS = ("documents.get-xml", "documents.get-html", "documents.get-pdf")
_ERRORS: dict[type[Exception], str] = {
    sdk.EcourierError: "api",
    sdk.AuthenticationError: "authentication",
    sdk.NotFoundError: "not_found",
    sdk.BadRequestError: "bad_request",
    sdk.PaymentRequiredError: "payment_required",
    sdk.ForbiddenError: "forbidden",
    sdk.GoneError: "gone",
    sdk.ValidationError: "validation",
    sdk.FailedDependencyError: "failed_dependency",
    sdk.RateLimitExceededError: "rate_limit_exceeded",
    sdk.NetworkError: "network",
    sdk.UnexpectedResponseError: "unexpected_response",
    sdk.MissingResponseFieldError: "missing_response_field",
    sdk.InvalidResponseFieldError: "invalid_response_field",
    ValueError: "invalid_argument",
}


def _validate(fixture: Record) -> None:
    keys(fixture, "operation call request description outside_spec exchanges expect", "")
    keys(fixture["expect"], "result items page response stream error", "expect")
    if "stream" in fixture["expect"]:
        keys(fixture["expect"]["stream"], "file", "expect.stream")
    if "request" in fixture and "body" in fixture["request"]:
        keys(fixture["request"]["body"], "file", "request.body")
    if "call" in fixture:
        keys(fixture["call"], "args raw page take", "call")
    for index, exchange in enumerate(fixture["exchanges"]):
        root = f"exchanges[{index}]"
        keys(exchange, "request response", root)
        for side in ("request", "response"):
            if "body" in exchange[side]:
                keys(exchange[side]["body"], "file", f"{root}.{side}.body")
        for field, part in exchange["request"].get("form", {}).items():
            if isinstance(part, dict):
                keys(part, "file filename", f"{root}.request.form.{field}")
        keys(exchange["request"], "method path query headers body json form", root + ".request")
        keys(
            exchange["response"], "status headers json body disconnect cut_off", root + ".response"
        )
    if "error" in fixture["expect"]:
        keys(
            fixture["expect"]["error"],
            "type status code message fields response dataClass field "
            "retryAfter limit remaining resetsAt",
            "expect.error",
        )


def _union_argument(options: tuple[object, ...], value: object, files: Path) -> object:
    if isinstance(value, list):
        item_type = next((option for option in options if get_origin(option) is list), None)
        if item_type:
            return _argument(item_type, value, files)
    return _argument(options[0], value, files)


def _instance_argument(hint: type[object], value: object, files: Path) -> object:
    if issubclass(hint, StrEnum) and isinstance(value, str):
        try:
            return hint(value)
        except ValueError:
            return value
    if hint is datetime and isinstance(value, str):
        return datetime.fromisoformat(value)
    if hint is date and isinstance(value, str):
        return date.fromisoformat(value)
    if is_dataclass(hint) and isinstance(value, dict):
        hints = get_type_hints(hint)
        return hint(**{key: _argument(hints[key], item, files) for key, item in value.items()})
    return value


def _argument(hint: object, value: object, files: Path) -> object:
    if value is None:
        return None
    if isinstance(value, dict) and hint is bytes:
        keys(value, "file", "call.args")
        return (files / value["file"]).read_bytes()
    options = get_args(hint)
    if get_origin(hint) is list and isinstance(value, list):
        return [_argument(options[0], item, files) for item in value]
    if options:
        return _union_argument(options, value, files)
    if isinstance(hint, type):
        return _instance_argument(hint, value, files)
    return value


def _request_outside_the_methods(
    client: sdk.EcourierClient, fixture: Record, files: Path
) -> object:
    args = dict(fixture["request"])
    keys(args, "method path query headers json body", "request")
    if "body" in args:
        args["body"] = (files / args["body"]["file"]).read_bytes()
    return client.request(**args)


def _arguments(method: Callable[..., object], call: Record, files: Path) -> dict[str, object]:
    signature = inspect.signature(method)
    hints = get_type_hints(method)
    arguments = {}
    for wire, value in call["args"].items():
        key = snake(wire)
        if key not in signature.parameters:
            raise Mismatch("call.args." + wire)
        arguments[key] = _argument(hints[key], value, files)
    return arguments


def _read(result: object, operation: str, call: Record) -> object:
    """Read what a method returned as far as the fixture asks: a page, the items, or a stream."""
    if isinstance(result, sdk.EcourierPaginator):
        if "page" in call:
            return result.page(call["page"])
        items = result.items()
        return list(islice(items, call["take"]) if "take" in call else items)
    if operation in _STREAMS:
        if not isinstance(result, sdk.EcourierStream):
            raise Mismatch("expect.stream", "expected a stream")
        with result as stream:
            return b"".join(stream)
    return result


def _call(client: sdk.EcourierClient, fixture: Record, files: Path) -> object:
    if "request" in fixture:
        return _request_outside_the_methods(client, fixture, files)
    operation = fixture["operation"]
    if operation not in _METHODS:
        raise Mismatch("operation")
    resource, name, raw = _METHODS[operation]
    call = fixture["call"]
    method = getattr(getattr(client, resource), raw if call.get("raw") else name)
    result = method(**_arguments(method, call, files))
    if name == "list" and not isinstance(result, sdk.EcourierPaginator):
        raise Mismatch("expect.page" if "page" in call else "expect.items", "expected a paginator")
    return _read(result, operation, call)


def _response(expected: Record, result: object, path: str, *, raw: bool) -> None:
    keys(expected, "status json", path)
    if not isinstance(result, httpx.Response):
        raise Mismatch(path)
    compare(expected["status"], result.status_code, path + ".status")
    try:
        if raw:
            result.read()
        # Error response content must already be readable when the caller catches the exception.
        content = result.json()
    except Exception as exc:
        raise Mismatch(path + ".json") from exc
    compare(expected["json"], content, path + ".json")


def _check_error(expected: Record, error: Exception) -> None:
    compare(expected["type"], _ERRORS.get(type(error)), "expect.error.type")
    for key, value in expected.items():
        path = "expect.error." + key
        if key == "type":
            continue
        member = {"fields": "errors", "code": "error_code"}.get(key, snake(key))
        if not hasattr(error, member):
            raise Mismatch(path)
        actual = getattr(error, member)
        if key == "response":
            _response(value, actual, path, raw=False)
        else:
            compare(value, actual, path)


def _check_raised(expect: Record, error: Exception) -> None:
    forms = (str(error), repr(error), getattr(error, "message", ""))
    if any("test-api-key" in text for text in forms):
        raise Mismatch("expect.error", "credential exposed")
    if "error" not in expect:
        where = next(iter(expect), "")
        raise Mismatch(("expect." + where).rstrip("."), repr(error)) from error
    _check_error(expect["error"], error)


def _check_returned(expect: Record, result: object, files: Path) -> None:
    if "error" in expect:
        raise Mismatch("expect.error")
    if "response" in expect:
        _response(expect["response"], result, "expect.response", raw=True)
    elif "result" in expect:
        if not is_dataclass(result) or isinstance(result, type):
            raise Mismatch("expect.result", "expected a public data object")
        compare(expect["result"], result, "expect.result")
    elif "stream" in expect:
        compare((files / expect["stream"]["file"]).read_bytes(), result, "expect.stream")
    elif "items" in expect:
        compare(expect["items"], result, "expect.items")
    elif "page" in expect:
        keys(expect["page"], "items currentPage lastPage perPage total", "expect.page")
        compare(expect["page"], result, "expect.page")
    elif expect or result is not None:
        raise Mismatch("expect")


def run(fixture: Record, files: Path) -> None:
    """Run one scenario, raising a path-specific failure on mismatch."""
    if "webhook" in fixture:
        run_webhook(fixture, files)
        return
    _validate(fixture)
    state = Conversation(fixture["exchanges"], files)
    with serve(state) as url, sdk.EcourierClient("test-api-key", base_url=url) as client:
        error: Exception | None = None
        result: object = None
        try:
            result = _call(client, fixture, files)
        except Mismatch:
            raise
        except Exception as exc:
            error = exc
        if state.failure:
            raise state.failure
        if state.count != len(state.exchanges):
            raise Mismatch(f"exchanges[{min(state.count, len(state.exchanges))}]")
        if error is not None:
            _check_raised(fixture["expect"], error)
        else:
            _check_returned(fixture["expect"], result, files)


def check_file(path: Path, files: Path, required: str | None) -> str:
    """Check a scenario with exactly the same execution path for negative cases."""
    try:
        run(yaml.safe_load(path.read_text()), files)
    except Mismatch as exc:
        if required == exc.path:
            return f"failed at {exc.path} as required"
        raise
    if required is not None:
        raise AssertionError(f"passed, expected failure at {required}")
    return "passed"


def _check_pin(root: Path) -> None:
    lock_path = os.getenv("CONFORMANCE_LOCK")
    if not lock_path:
        raise SystemExit("CONFORMANCE_LOCK is unset.")
    commit = json.loads(Path(lock_path).read_text())["commit"]
    if commit is None:
        print("Running with an unpinned contract.")
        return

    def git(*args: str) -> str:
        return subprocess.check_output(["git", "-C", root, *args], text=True).strip()

    if git("rev-parse", "HEAD") != commit or git("status", "--porcelain"):
        raise SystemExit("Conformance checkout does not match the clean pinned commit.")


def _names(folder: Path) -> list[str]:
    names = [path.relative_to(folder).with_suffix("").as_posix() for path in folder.rglob("*.yaml")]
    if not names:
        raise SystemExit(f"No fixtures found in {folder.name}.")
    return sorted(names)


def main() -> None:
    """Validate the selected checkout and execute the full suite."""
    directory = os.getenv("CONFORMANCE_DIR")
    if not directory:
        print("Conformance fixtures were not run (CONFORMANCE_DIR is unset).")
        return
    suite = Path(directory) / "conformance"
    _check_pin(Path(directory))
    cases = yaml.safe_load((suite / "must-fail.yaml").read_text())["cases"]
    positive = _names(suite / "fixtures")
    negative = _names(suite / "must-fail")
    if set(cases) != set(negative):
        raise SystemExit("Negative cases and their manifest entries differ.")
    failures = 0
    for folder, name in [("fixtures", name) for name in positive] + [
        ("must-fail", name) for name in negative
    ]:
        if folder == "fixtures" and name in _SKIPPED:
            print(f"{folder}/{name} skipped: {_SKIPPED[name]}")
            continue
        try:
            required = cases[name]["at"] if folder == "must-fail" else None
            summary = check_file(suite / folder / f"{name}.yaml", suite / "files", required)
        except Exception as exc:
            failures += 1
            summary = "FAILED " + str(exc)
        print(f"{folder}/{name} {summary}")
    print(
        f"{len(positive)} fixtures, {len(negative)} must-fail cases, "
        f"{len(_SKIPPED)} skipped, {failures} failures"
    )
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
