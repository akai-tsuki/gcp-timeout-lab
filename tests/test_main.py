import json
from pathlib import Path

import main
import pytest
from functions_framework import create_app

ORIGIN = "https://example-lab.web.app"
SOURCE = str(Path(main.__file__))


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ALLOWED_ORIGIN", ORIGIN)
    return create_app("timeout_test", SOURCE).test_client()


@pytest.fixture
def sleeps(monkeypatch):
    calls = []
    monkeypatch.setattr("time.sleep", calls.append)
    return calls


def get(client, query="delay=0&id=TC01", path="/timeout-test", **kwargs):
    return client.get(f"{path}?{query}", **kwargs)


def logs(capsys):
    return [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")]


def test_success_body_and_logs(client, capsys):
    response = get(client, "delay=0.05&id=TC01-abc")
    assert response.status_code == 200
    assert response.json["result"] == "ok"
    assert response.json["id"] == "TC01-abc"
    assert response.json["delay_seconds"] == 0.05
    assert response.json["elapsed_seconds"] >= 0.04
    assert response.headers["Cache-Control"] == "no-store"
    started, completed = logs(capsys)
    assert (started["event"], completed["event"]) == ("request_started", "request_completed")
    assert started["test_id"] == completed["test_id"] == "TC01-abc"
    assert completed["elapsed_seconds"] == response.json["elapsed_seconds"]


@pytest.mark.parametrize("delay", ["0", "120", "120.0"])
def test_delay_boundaries(client, sleeps, delay):
    assert get(client, f"delay={delay}&id=x").status_code == 200
    assert sleeps == [float(delay)]


@pytest.mark.parametrize(
    "query",
    [
        "", "id=x", "delay=0", "delay=&id=x", "delay=-1&id=x", "delay=121&id=x", "delay=120.001&id=x",
        "delay=nan&id=x", "delay=inf&id=x", "delay=1e2&id=x", "delay=abc&id=x", "delay=%EF%BC%91&id=x",
        "delay=0&delay=1&id=x", "delay=0&id=x&id=y", "delay=0&id=", "delay=0&id=a%0Ab", "delay=0&id=a%0A",
        "delay=0&id=%3Cscript%3E", "delay=0&id=" + "a" * 65,
    ],
)  # fmt: skip
def test_invalid_input_is_rejected_without_waiting(client, sleeps, query):
    response = get(client, query, headers={"Origin": ORIGIN})
    assert response.status_code == 400
    assert response.json["result"] == "error"
    assert response.headers["Access-Control-Allow-Origin"] == ORIGIN
    assert sleeps == []


def test_cors_allows_only_the_configured_origin(client):
    allowed = get(client, headers={"Origin": ORIGIN})
    assert allowed.headers["Access-Control-Allow-Origin"] == ORIGIN
    for origin in ("https://evil.example", "null", ORIGIN + ".evil.example", ORIGIN.replace("https", "http")):
        response = get(client, headers={"Origin": origin})
        assert "Access-Control-Allow-Origin" not in response.headers
        assert response.headers["Vary"] == "Origin"


def test_cors_is_closed_when_not_configured(client, monkeypatch):
    monkeypatch.delenv("ALLOWED_ORIGIN")
    assert "Access-Control-Allow-Origin" not in get(client, headers={"Origin": ORIGIN}).headers


def test_preflight(client):
    response = client.options("/timeout-test", headers={"Origin": ORIGIN})
    assert response.status_code == 204
    assert response.headers["Access-Control-Allow-Methods"] == "GET"
    assert "Access-Control-Allow-Methods" not in client.options("/timeout-test").headers


def test_method_and_path(client):
    response = client.post("/timeout-test?delay=0&id=x")
    assert response.status_code == 405
    assert response.headers["Allow"] == "GET, OPTIONS"
    assert get(client, path="/other").status_code == 404


def test_unexpected_exception(client, monkeypatch, capsys):
    def fail(_):
        raise RuntimeError("secret detail")

    monkeypatch.setattr("time.sleep", fail)
    response = get(client, headers={"Origin": ORIGIN})
    assert response.status_code == 500
    assert response.json == {"result": "error", "error": "internal error"}
    assert response.headers["Access-Control-Allow-Origin"] == ORIGIN
    failed = logs(capsys)[-1]
    assert failed["event"] == "request_failed" and failed["severity"] == "ERROR"
    assert "RuntimeError" in failed["stack_trace"]


def test_token_is_required_only_when_configured(client, monkeypatch, sleeps, capsys):
    assert get(client).status_code == 200
    monkeypatch.setenv("REQUIRED_TOKEN", "right-token")
    sleeps.clear()
    for headers in ({}, {"X-Lab-Token": ""}, {"X-Lab-Token": "wrong"}, {"X-Lab-Token": "right-token2"}):
        response = get(client, "delay=70&id=x", headers=headers)
        assert response.status_code == 401
    assert sleeps == []
    assert get(client, headers={"X-Lab-Token": "right-token"}).status_code == 200
    output = capsys.readouterr().out
    assert "unauthorized" in output and "token2" not in output
