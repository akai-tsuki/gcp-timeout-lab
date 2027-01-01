"""HTTP function that waits for a requested time, used to observe timeouts."""

import hmac
import json
import os
import re
import sys
import time
import traceback
from datetime import datetime, timezone

import functions_framework

API_PATH = "/timeout-test"
MAX_DELAY_SECONDS = 120
DELAY_PATTERN = re.compile(r"[0-9]{1,3}(\.[0-9]{1,3})?")
TEST_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")


class InvalidRequest(ValueError):
    """The query string does not satisfy the API contract."""


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def write_log(severity, event, **fields):
    """Write one structured log line; Cloud Logging parses JSON on stdout.

    event_time is recorded explicitly because CPU may be throttled once the
    platform has answered, which can delay ingestion of the completion log.
    """
    entry = {"severity": severity, "message": event, "event": event, "event_time": utc_now()}
    print(json.dumps({**entry, **fields}), file=sys.stdout, flush=True)


def single_param(args, name):
    values = args.getlist(name)
    if len(values) != 1:
        raise InvalidRequest(f"{name} must be specified exactly once")
    return values[0]


def parse_params(args):
    test_id = single_param(args, "id")
    if not TEST_ID_PATTERN.fullmatch(test_id):
        raise InvalidRequest("id must be 1-64 characters of A-Z a-z 0-9 . _ -")
    raw_delay = single_param(args, "delay")
    if not DELAY_PATTERN.fullmatch(raw_delay) or float(raw_delay) > MAX_DELAY_SECONDS:
        raise InvalidRequest(f"delay must be a number from 0 to {MAX_DELAY_SECONDS}")
    return test_id, float(raw_delay)


def is_authorized(request):
    """Check X-Lab-Token, but only where REQUIRED_TOKEN is configured."""
    required = os.environ.get("REQUIRED_TOKEN", "")
    given = request.headers.get("X-Lab-Token", "")
    return not required or hmac.compare_digest(given.encode(), required.encode())


def response_headers(request):
    """CORS controls which pages may read responses. It is not access control."""
    headers = {
        "Cache-Control": "no-store",
        "Content-Type": "application/json; charset=utf-8",
        "Vary": "Origin",
        "X-Content-Type-Options": "nosniff",
    }
    allowed = os.environ.get("ALLOWED_ORIGIN", "")
    if allowed and request.headers.get("Origin") == allowed:
        headers["Access-Control-Allow-Origin"] = allowed
    return headers


def error(status, message, headers):
    return json.dumps({"result": "error", "error": message}), status, headers


@functions_framework.http
def timeout_test(request):
    headers = response_headers(request)

    if request.path != API_PATH:
        return error(404, "not found", headers)
    if request.method == "OPTIONS":
        if "Access-Control-Allow-Origin" in headers:
            headers["Access-Control-Allow-Methods"] = "GET"
            headers["Access-Control-Max-Age"] = "600"
        return "", 204, headers
    if request.method != "GET":
        headers["Allow"] = "GET, OPTIONS"
        return error(405, "method not allowed", headers)
    if not is_authorized(request):
        write_log("WARNING", "request_rejected", reason="unauthorized")
        return error(401, "unauthorized", headers)

    try:
        test_id, delay = parse_params(request.args)
    except InvalidRequest as exc:
        write_log("WARNING", "request_rejected", reason=str(exc))
        return error(400, str(exc), headers)

    started_at, start = utc_now(), time.monotonic()
    write_log("INFO", "request_started", test_id=test_id, delay_seconds=delay)
    try:
        time.sleep(delay)
        elapsed = round(time.monotonic() - start, 3)
        body = json.dumps(
            {
                "result": "ok",
                "id": test_id,
                "delay_seconds": delay,
                "elapsed_seconds": elapsed,
                "started_at": started_at,
                "completed_at": utc_now(),
            }
        )
    except Exception:
        write_log(
            "ERROR",
            "request_failed",
            test_id=test_id,
            elapsed_seconds=round(time.monotonic() - start, 3),
            stack_trace=traceback.format_exc(),
        )
        return error(500, "internal error", headers)
    # Means "the handler finished", not "the client received the response".
    write_log("INFO", "request_completed", test_id=test_id, delay_seconds=delay, elapsed_seconds=elapsed)
    return body, 200, headers
