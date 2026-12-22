from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from claimable.api import create_app

H = {"X-Claimable": "1"}
TEXT = "I live alone in Ohio. I am 30, I make $1,500 a month and rent is $700."


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("CLAIMABLE_RATE", "5")
    return TestClient(create_app(model=None))


def test_health_and_page(client: TestClient) -> None:
    assert client.get("/api/health").json() == {"ok": True, "reader_model": None}
    page = client.get("/")
    assert page.status_code == 200 and "Claimable" in page.text
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]


def test_post_needs_the_custom_header(client: TestClient) -> None:
    assert client.post("/api/check", json={"text": TEXT}).status_code == 403


def test_check_returns_results(client: TestClient) -> None:
    r = client.post("/api/check", json={"text": TEXT}, headers=H)
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "done" and body["per_year"] > 0
    assert r.headers["cache-control"] == "no-store"


def test_check_rejects_bad_input(client: TestClient) -> None:
    assert client.post("/api/check", json={"text": "hi"}, headers=H).status_code == 422
    assert client.post("/api/check", json={"text": "x" * 3001}, headers=H).status_code == 422


def test_evaluate_structured(client: TestClient) -> None:
    hh = {"state": "TX", "people": [{"age": 30, "earned_monthly": 1000}, {"age": 5, "relationship": "child"}], "rent_monthly": 700}
    r = client.post("/api/evaluate", json=hh, headers=H)
    assert r.status_code == 200
    assert {p["program"] for p in r.json()["programs"]} >= {"snap", "eitc", "ctc", "medicaid"}
    bad = {"state": "ZZ", "people": [{"age": 30}]}
    assert client.post("/api/evaluate", json=bad, headers=H).status_code == 422


def test_rate_limit(client: TestClient) -> None:
    codes = [client.post("/api/check", json={"text": TEXT}, headers=H).status_code for _ in range(6)]
    assert codes[:5] == [200] * 5 and codes[5] == 429


def test_examples(client: TestClient) -> None:
    ex = client.get("/api/examples").json()
    assert len(ex) == 4 and all(e["text"] for e in ex)
