"""Run TC01-TC07 in series with curl and record the evidence."""

import argparse
import csv
import json
import shutil
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode, urlsplit

ROOT = Path(__file__).resolve().parent.parent
CURL_TIMEOUT = 28


@dataclass(frozen=True)
class Case:
    id: str
    target: str
    delay: float
    limit: float
    expected: str  # "ok", "function_timeout" or "client_timeout"


CASES = (
    Case("TC01", "connectivity", 0, 90, "ok"),
    Case("TC02", "normal", 10, 90, "ok"),
    Case("TC03", "T2", 29, 90, "ok"),
    Case("TC04", "T2", 31, 90, "ok"),
    Case("TC05", "T2", 50, 90, "ok"),
    Case("TC06", "T3", 70, 90, "function_timeout"),
    Case("TC07", "T1", 40, 30, "client_timeout"),
)


def is_local(url):
    return urlsplit(url).hostname in ("localhost", "127.0.0.1")


def check_url(url):
    parts = urlsplit(url)
    if parts.query or parts.fragment or parts.username or not parts.hostname:
        raise ValueError("URL must not contain credentials, a query or a fragment")
    if parts.scheme != "https" and not (parts.scheme == "http" and is_local(url)):
        raise ValueError("URL must use https (http is allowed for localhost only)")


def judge(case, result, local):
    """Compare with the expected value. Logs are still needed to locate the cause."""
    code, status, seconds = result["curl_exit_code"], result["http_status"], result["time_total"]
    if case.expected == "function_timeout":
        if local:
            return "NOT_APPLICABLE", "the 60 s function timeout does not exist locally"
        if code == 0 and status == 504 and 59 <= seconds <= 75:
            return "PASS", "HTTP 504 after about 60 s; confirm with the Cloud Run log"
    elif case.expected == "client_timeout":
        if code == CURL_TIMEOUT and status is None and case.limit - 0.5 <= seconds <= case.limit + 3:
            return "PASS", "curl stopped waiting at its own limit"
    else:
        body = result["response"] if isinstance(result["response"], dict) else {}
        matches = body.get("id") == result["test_id"] and body.get("result") == "ok"
        if code == 0 and status == 200 and matches and seconds >= case.delay - 0.1:
            return "PASS", "HTTP 200 with the matching test ID"
    return "FAIL", f"expected {case.expected}, got curl exit {code}, HTTP {status}, {seconds:.3f} s"


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def run_case(case, url, out_dir, curl, origin=None, token=None):
    test_id = f"{case.id}-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{uuid.uuid4().hex[:8]}"
    body_file, header_file = out_dir / f"{test_id}.body", out_dir / f"{test_id}.headers"
    command = [
        curl, "--disable", "--silent", "--show-error",
        "--proto", "=http,https" if is_local(url) else "=https",
        "--max-time", str(case.limit),
        "--output", str(body_file), "--dump-header", str(header_file),
        "--write-out", "%{http_code} %{time_total} %{time_connect} %{time_appconnect} %{time_starttransfer}",
    ]  # fmt: skip
    if origin:
        command += ["--header", f"Origin: {origin}"]
    if token:
        command += ["--header", "@-"]
    command.append(f"{url}?{urlencode({'delay': f'{case.delay:g}', 'id': test_id})}")

    started_at = now()
    # The token goes through stdin: arguments are visible in the process list.
    secret = f"X-Lab-Token: {token}\n" if token else ""
    done = subprocess.run(command, input=secret, capture_output=True, text=True, check=False)
    finished_at = now()
    try:
        status, total, connect, tls, first_byte = done.stdout.split()
    except ValueError:
        raise RuntimeError(f"curl failed to start the request: {done.stderr.strip()}") from None

    text = body_file.read_text(encoding="utf-8", errors="replace") if body_file.exists() else ""
    try:
        response = json.loads(text)
    except ValueError:
        response = text[:500] or None
    return {
        "test_case": case.id,
        "target": case.target,
        "test_id": test_id,
        "delay_seconds": case.delay,
        "client_limit_seconds": case.limit,
        "started_at": started_at,
        "finished_at": finished_at,
        "curl_exit_code": done.returncode,
        "http_status": int(status) or None,
        "time_total": float(total),
        "time_connect": float(connect),
        "time_tls": float(tls),
        "time_first_byte": float(first_byte),
        "curl_error": done.stderr.strip() or None,
        "response": response,
    }


def settle_seconds(case, result, interval):
    """Wait until the server-side handler should be done, plus the interval."""
    return max(0.0, case.delay - result["time_total"]) + interval


def save(results, out_dir):
    (out_dir / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    with (out_dir / "results.csv").open("w", newline="", encoding="utf-8") as file:
        fields = [name for name in results[0] if name != "response"]
        writer = csv.DictWriter(file, fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(results)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="API URL, e.g. https://API_DOMAIN/timeout-test")
    parser.add_argument("--cases", nargs="+", choices=[c.id for c in CASES], metavar="TCnn")
    parser.add_argument("--interval", type=float, default=15, help="extra seconds between cases (default: 15)")
    parser.add_argument("--origin", help="send this Origin header to check CORS")
    parser.add_argument("--confirm-cloud", action="store_true", help="required for any non-local URL")
    args = parser.parse_args(argv)

    try:
        check_url(args.url)
    except ValueError as exc:
        parser.error(str(exc))
    local = is_local(args.url)
    if not local and not args.confirm_cloud:
        parser.error("this sends requests to a cloud environment; add --confirm-cloud once approved")
    curl = shutil.which("curl")
    if not curl:
        parser.error("curl was not found")

    out_dir = ROOT / "evidence" / f"curl-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{uuid.uuid4().hex[:6]}"
    out_dir.mkdir(parents=True)
    selected = [c for c in CASES if not args.cases or c.id in args.cases]
    results = []
    for index, case in enumerate(selected):
        result = run_case(case, args.url, out_dir, curl, args.origin)
        result["verdict"], result["reason"] = judge(case, result, local)
        results.append(result)
        save(results, out_dir)  # Keep what is done if the run is interrupted.
        print(
            f"{case.id} {result['verdict']:<14} HTTP={result['http_status']} exit={result['curl_exit_code']} "
            f"{result['time_total']:.3f}s  {result['reason']}",
            flush=True,
        )
        if index < len(selected) - 1:
            time.sleep(settle_seconds(case, result, args.interval))
    print(f"Evidence: {out_dir}")
    return 1 if any(r["verdict"] == "FAIL" for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
