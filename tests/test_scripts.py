import json
import shutil
import threading
import urllib.request

import local_api
import package_source
import pytest
import test_rewrites
import test_timeout as runner
from conftest import ROOT


@pytest.fixture(scope="module")
def servers():
    api, web = local_api.make_servers(0, 0)
    for server in (api, web):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{api.server_port}/timeout-test", f"http://127.0.0.1:{web.server_port}"
    api.shutdown()
    web.shutdown()


def case(expected, delay=0, limit=5):
    return runner.Case("TC00", "test", delay, limit, expected)


def result(code=0, status=200, seconds=1.0, response=None):
    return {"curl_exit_code": code, "http_status": status, "time_total": seconds, "test_id": "x", "response": response}


def test_cases_match_the_request():
    table = [(c.id, c.delay, c.limit) for c in runner.CASES]
    assert table == [
        ("TC01", 0, 90), ("TC02", 10, 90), ("TC03", 29, 90), ("TC04", 31, 90),
        ("TC05", 50, 90), ("TC06", 70, 90), ("TC07", 40, 30),
    ]  # fmt: skip


def test_real_curl_success_and_client_timeout(servers, tmp_path):
    api, web = servers
    curl = shutil.which("curl")
    ok = case("ok")
    good = runner.run_case(ok, api, tmp_path, curl, web)
    assert runner.judge(ok, good, True)[0] == "PASS"
    headers = (tmp_path / f"{good['test_id']}.headers").read_text().lower()
    assert f"access-control-allow-origin: {web}" in headers

    slow = case("client_timeout", delay=3, limit=1)
    stopped = runner.run_case(slow, api, tmp_path, curl)
    assert stopped["curl_exit_code"] == 28 and stopped["http_status"] is None
    assert runner.judge(slow, stopped, True)[0] == "PASS"
    assert 2.5 < runner.settle_seconds(slow, stopped, 1) < 3.5


@pytest.mark.parametrize(
    ("status", "seconds", "verdict"),
    [(504, 60.2, "PASS"), (504, 120.4, "FAIL"), (504, 30.1, "FAIL"), (200, 70.0, "FAIL"), (502, 60.0, "FAIL")],
)
def test_function_timeout_judgement(status, seconds, verdict):
    subject = case("function_timeout", 70, 90)
    assert runner.judge(subject, result(status=status, seconds=seconds), False)[0] == verdict
    assert runner.judge(subject, result(status=status, seconds=seconds), True)[0] == "NOT_APPLICABLE"


def test_success_requires_matching_id():
    body = {"result": "ok", "id": "other"}
    assert runner.judge(case("ok"), result(response=body), False)[0] == "FAIL"
    assert runner.judge(case("ok"), result(response="<html>"), False)[0] == "FAIL"


@pytest.mark.parametrize("url", ["http://api.example.com/", "https://u:p@api.example.com/", "https://a.example/?x=1", "x"])
def test_unsafe_urls_are_rejected(url):
    with pytest.raises(ValueError):
        runner.check_url(url)


def test_cloud_target_needs_confirmation(capsys):
    with pytest.raises(SystemExit):
        runner.main(["https://api.example.com/timeout-test"])
    assert "--confirm-cloud" in capsys.readouterr().err


def test_hosting_is_static_only(servers):
    config = json.loads((ROOT / "hosting" / "firebase.json").read_text(encoding="utf-8"))
    assert "rewrites" not in config["hosting"]
    with urllib.request.urlopen(servers[1] + "/app.js") as response:
        assert response.headers.get_content_type() == "text/javascript"
        assert "script-src 'self'" in response.headers["Content-Security-Policy"]


def test_package_is_reproducible(tmp_path):
    first = package_source.build(tmp_path / "a.zip").read_bytes()
    assert first == package_source.build(tmp_path / "b.zip").read_bytes()


def test_rewrites_config_only_adds_the_rewrite():
    plain, rewrites = (
        json.loads((ROOT / "hosting" / name).read_text(encoding="utf-8"))["hosting"]
        for name in ("firebase.json", "firebase.rewrites.json")
    )
    assert rewrites["public"] == plain["public"] and rewrites["headers"][:1] == plain["headers"]
    assert [r["source"] for r in rewrites["rewrites"]] == ["/timeout-test"]


def test_token_and_local_rewrite(tmp_path, monkeypatch):
    monkeypatch.setenv("REQUIRED_TOKEN", "right-token")
    api, web = local_api.make_servers(0, 0, rewrites=True)
    for server in (api, web):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{web.server_port}/timeout-test"
    curl = shutil.which("curl")
    assert runner.run_case(case("ok"), url, tmp_path, curl)["http_status"] == 401
    allowed = runner.run_case(case("ok"), url, tmp_path, curl, token="right-token")
    assert allowed["http_status"] == 200 and allowed["response"]["id"] == allowed["test_id"]
    assert "right-token" not in json.dumps(allowed)
    api.shutdown()
    web.shutdown()


@pytest.mark.parametrize(
    ("case_id", "status", "outcome", "seconds", "verdict"),
    [
        ("R02", 401, None, 0.2, "PASS"), ("R02", 200, None, 0.2, "FAIL"), ("R04", 200, None, 70.1, "PASS"),
        ("R04", 504, None, 60.1, "FAIL"), ("R05", 504, None, 60.1, "PASS"), ("R05", 200, None, 70.1, "FAIL"),
        ("R06", 504, "http_error", 60.1, "PASS"), ("R06", None, "network_error", 60.1, "FAIL"),
        ("R07", None, "client_timeout", 30.0, "PASS"),
    ],
)  # fmt: skip
def test_rewrites_judgement(case_id, status, outcome, seconds, verdict):
    row = {"http_status": status, "outcome": outcome, "seconds": seconds, "id_matches": True}
    assert test_rewrites.judge(case_id, row, False) == verdict
