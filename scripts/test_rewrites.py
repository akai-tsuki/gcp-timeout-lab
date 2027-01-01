"""Run R01-R07 in series: Firebase Hosting rewrites compared with direct Cloud Run.

Set LAB_TOKEN to the token. R01, R06 and R07 need Playwright (see test_browser.py).
"""

import argparse
import json
import os
import shutil
import sys
import time
import uuid
from datetime import datetime, timezone

import test_timeout as curl_runner

ROOT = curl_runner.ROOT
# (ID, client, path, delay, client limit). R02 is first: it checks access control.
CASES = (
    ("R02", "curl", "hosting", 0, 90),
    ("R01", "browser", "hosting", 0, 90),
    ("R03", "curl", "hosting", 50, 90),
    ("R04", "curl", "direct", 70, 90),
    ("R05", "curl", "hosting", 70, 90),
    ("R06", "browser", "hosting", 70, 90),
    ("R07", "browser", "hosting", 40, 30),
)


def judge(case_id, row, local):
    """Compare with the expected value. The logs are still needed to find the cause."""
    status, seconds = row["http_status"], row["seconds"]
    if case_id in ("R05", "R06") and local:
        return "NOT_APPLICABLE"  # The 60 s limit of Hosting does not exist locally.
    passed = {
        "R01": status == 200 and row["id_matches"],
        "R02": status == 401 and seconds < 10,
        "R03": status == 200 and row["id_matches"] and seconds >= 49.9,
        "R04": status == 200 and row["id_matches"] and seconds >= 69.9,
        "R05": status == 504 and 59 <= seconds <= 75,
        "R06": status == 504 and 59 <= seconds <= 75,
        "R07": row["outcome"] == "client_timeout" and 29.5 <= seconds <= 33,
    }[case_id]
    return "PASS" if passed else "FAIL"


def run_curl(case, url, token, out_dir):
    case_id, _, _, delay, limit = case
    curl_case = curl_runner.Case(case_id, "rewrites", delay, limit, "ok")
    result = curl_runner.run_case(curl_case, url, out_dir, shutil.which("curl"), token=token)
    body = result["response"] if isinstance(result["response"], dict) else {}
    return {
        "test_id": result["test_id"],
        "started_at": result["started_at"],
        "http_status": result["http_status"],
        "outcome": f"curl exit {result['curl_exit_code']}",
        "seconds": result["time_total"],
        "id_matches": body.get("id") == result["test_id"],
        "response": result["response"],
    }


def run_browser(case, web, token, out_dir):
    from playwright.sync_api import sync_playwright
    from test_browser import run_case

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        urls = []
        page.on("request", lambda request: urls.append(request.url))
        page.goto(web + "/")
        page.fill("#api-url", web + "/timeout-test")
        page.fill("#token", token)
        record = run_case(page, case[0])
        page.screenshot(path=out_dir / f"{record['test_id']}.png", full_page=True)
        browser.close()
    response = record["response"] if isinstance(record["response"], dict) else {}
    return {
        "test_id": record["test_id"],
        "started_at": record["started_at"],
        "http_status": record["http_status"],
        "outcome": record["outcome"],
        "seconds": record["elapsed_seconds"],
        "id_matches": response.get("id") == record["test_id"],
        "response": record["response"],
        "same_origin_only": all(url.startswith(web + "/") for url in urls),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("web", help="origin of the site with rewrites, e.g. https://SITE_ID.web.app")
    parser.add_argument("direct", help="direct URL of the second function, without a path")
    parser.add_argument("--cases", nargs="+", choices=[c[0] for c in CASES], metavar="Rnn")
    parser.add_argument("--interval", type=float, default=15)
    parser.add_argument("--confirm-cloud", action="store_true", help="required for any non-local URL")
    args = parser.parse_args()
    token = os.environ.get("LAB_TOKEN")
    if not token:
        parser.error("LAB_TOKEN is not set")
    urls = {"hosting": f"{args.web}/timeout-test", "direct": f"{args.direct}/timeout-test"}
    for url in urls.values():
        curl_runner.check_url(url)
    local = all(curl_runner.is_local(url) for url in urls.values())
    if not local and not args.confirm_cloud:
        parser.error("this sends requests to a cloud environment; add --confirm-cloud once approved")

    stamp = f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{uuid.uuid4().hex[:6]}"
    out_dir = ROOT / "evidence" / f"rewrites-{stamp}"
    out_dir.mkdir(parents=True)
    selected = [c for c in CASES if not args.cases or c[0] in args.cases]
    rows = []
    for case in selected:
        case_id, client, path, delay, _ = case
        if client == "browser":
            row = run_browser(case, args.web, token, out_dir)
        else:
            row = run_curl(case, urls[path], None if case_id == "R02" else token, out_dir)
        row = {"case": case_id, "client": client, "path": path, "delay": delay, **row}
        row["verdict"] = judge(case_id, row, local)
        rows.append(row)
        (out_dir / "results.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
        print(
            f"{case_id} {row['verdict']:<14} {client} via {path} HTTP={row['http_status']} {row['outcome']} "
            f"{row['seconds']:.3f}s {row['test_id']}",
            flush=True,
        )
        if case_id == "R02" and row["verdict"] == "FAIL":
            print("Access control is not working; stopping.")
            break
        if case is not selected[-1]:
            time.sleep(max(0, delay - row["seconds"]) + args.interval)
    print(f"Evidence: {out_dir}")
    return 1 if any(r["verdict"] == "FAIL" for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
