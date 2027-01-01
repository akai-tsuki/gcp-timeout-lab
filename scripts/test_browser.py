"""Run TC12, TC09 and TC08 in series in headless Chromium and record the evidence.

Needs Playwright, which is not part of the normal test requirements:
  pip install playwright && playwright install --with-deps chromium
"""

import argparse
import json
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
CASES = ("TC12", "TC09", "TC08")


def is_local(url):
    return urlsplit(url).hostname in ("localhost", "127.0.0.1")


def judge(record, requests, web, api, local):
    outcome, seconds = record["outcome"], record["elapsed_seconds"]
    if record["test_case"] == "TC09":
        return "PASS" if outcome == "client_timeout" and 29.5 <= seconds <= 33 else "FAIL"
    if record["test_case"] == "TC08":
        if local:
            return "NOT_APPLICABLE"
        answered = outcome == "http_error" and record["http_status"] == 504
        return "PASS" if (answered or outcome == "network_error") and 59 <= seconds <= 75 else "FAIL"
    page_files = {urlsplit(r["url"]).path for r in requests if r["url"].startswith(web + "/")}
    api_calls = [r["url"] for r in requests if "/timeout-test" in r["url"]]
    separated = {"/", "/app.js", "/style.css"} <= page_files and api_calls
    return "PASS" if outcome == "success" and separated and all(u.startswith(api + "?") for u in api_calls) else "FAIL"


def run_case(page, case):
    """Run one case in the page and return its exported record."""
    page.select_option("#test-case", case)
    page.click("#run")
    page.wait_for_selector("#abort:disabled", timeout=200_000)
    with page.expect_download() as download:
        page.click("#save")
    return json.loads(Path(download.value.path()).read_text(encoding="utf-8"))["results"][-1]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("web", help="page origin, e.g. https://PROJECT_ID.web.app")
    parser.add_argument("api", help="API URL, e.g. https://API_DOMAIN/timeout-test")
    parser.add_argument("--cases", nargs="+", choices=CASES, default=CASES, metavar="TCnn")
    parser.add_argument("--interval", type=float, default=15)
    parser.add_argument("--confirm-cloud", action="store_true", help="required for any non-local URL")
    args = parser.parse_args()
    local = is_local(args.web) and is_local(args.api)
    if not local and not args.confirm_cloud:
        parser.error("this sends requests to a cloud environment; add --confirm-cloud once approved")

    out_dir = ROOT / "evidence" / f"browser-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{uuid.uuid4().hex[:6]}"
    out_dir.mkdir(parents=True)
    requests, console, records, verdicts = [], [], [], []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.on("request", lambda r: requests.append({"method": r.method, "url": r.url, "type": r.resource_type}))
        page.on("console", lambda m: console.append({"type": m.type, "text": m.text}))
        response = page.goto(args.web + "/")
        print(f"page HTTP {response.status}, certificate issuer: {(response.security_details() or {}).get('issuer')}")
        page.fill("#api-url", args.api)
        for index, case in enumerate(args.cases):
            record = run_case(page, case)
            records.append(record)
            verdicts.append(judge(record, requests, args.web, args.api, local))
            print(
                f"{case} {verdicts[-1]} {record['test_id']} {record['started_at']} outcome={record['outcome']} "
                f"HTTP={record['http_status']} {record['elapsed_seconds']:.3f}s",
                flush=True,
            )
            if index < len(args.cases) - 1:
                time.sleep(max(0, record["delay_seconds"] - record["elapsed_seconds"]) + args.interval)
        page.screenshot(path=out_dir / "page.png", full_page=True)
        browser.close()
    for name, data in (("results", {"results": records}), ("requests", requests), ("console", console)):
        (out_dir / f"{name}.json").write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Evidence: {out_dir}")
    return 1 if "FAIL" in verdicts else 0


if __name__ == "__main__":
    sys.exit(main())
