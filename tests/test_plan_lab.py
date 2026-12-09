from datetime import date
import socket

import pytest
from fastapi.testclient import TestClient

from apilens.app import app
from apilens import plan_lab as lab

REVIEW_DAY = date(2026, 12, 9)
F, N, U = "fits", "does_not_fit", "unverified"
OM, WA = "om-forecast", "wa-forecast"


@pytest.mark.parametrize("task,options,expected", [
    ("forecast", {"forecast_days": 7, "commercial": True, "environment": "production"}, {OM: N, WA: N}),
    ("forecast", {"forecast_days": 3, "commercial": True}, {OM: N, WA: F}),
    ("forecast", {"forecast_days": 7, "no_key": True}, {OM: F, WA: N}),
    ("forecast", {"forecast_days": 16, "no_key": True}, {OM: F, WA: N}),
    ("forecast", {"forecast_days": 17, "no_key": True}, {OM: N, WA: N}),
    ("forecast", {"forecast_days": 3, "commercial": True, "no_key": True}, {OM: N, WA: N}),
    ("forecast", {"per_day": 10000, "no_key": True}, {OM: F, WA: N}),
    ("forecast", {"per_day": 10001}, {OM: N, WA: U}),
    ("forecast", {"per_month": 100000}, {OM: U, WA: F}),
    ("forecast", {"per_month": 100001}, {OM: U, WA: N}),
    ("forecast", {"per_day": 100, "per_month": 3000}, {OM: U, WA: U}),
    ("forecast", {"no_billing": True}, {OM: F, WA: U}),
    ("forecast", {"permanent_free": True, "environment": "sandbox"}, {OM: N, WA: N}),
    ("current", {"commercial": True}, {"om-current": N, "wa-current": F}),
    ("current", {"no_key": True}, {"om-current": F, "wa-current": N}),
    ("current", {"per_month": 200, "no_billing": True}, {"om-current": U, "wa-current": U}),
    ("map", {"offline": True}, {"osm-tile": N}),
    ("map", {"offline": True, "no_key": True, "commercial": True}, {"osm-tile": N}),
    ("map", {"no_key": True, "no_billing": True}, {"osm-tile": F}),
    ("map", {"commercial": True}, {"osm-tile": U}),
    ("map", {"per_month": 100}, {"osm-tile": U}),
    ("flight", {"environment": "production"}, {"duffel-request": N, "duffel-offers": N}),
    ("flight", {"environment": "sandbox", "permanent_free": False}, {"duffel-request": F, "duffel-offers": F}),
    ("flight", {"environment": "sandbox", "permanent_free": True}, {"duffel-request": N, "duffel-offers": N}),
    ("flight", {"environment": "sandbox", "permanent_free": False, "no_key": True}, {"duffel-request": N, "duffel-offers": N}),
    ("upi", {"environment": "production"}, {"rz-pay": N}),
    ("upi", {"environment": "sandbox", "permanent_free": False, "per_day": 1}, {"rz-pay": U}),
    ("upi", {"environment": "sandbox", "permanent_free": False}, {"rz-pay": F}),
    ("webhook", {"environment": "sandbox", "permanent_free": False}, {"stripe-hook": F, "rz-hook": F}),
    ("webhook", {"environment": "production", "permanent_free": False}, {"stripe-hook": N, "rz-hook": N}),
])
def test_plan_briefs(task, options, expected):
    result = lab.evaluate(lab.PlanBrief(task=task, **options), today=REVIEW_DAY)
    assert {row["id"]: row["verdict"] for row in result["results"]} == expected
    for row in result["results"]:
        assert ("rank_score" in row) == (row["verdict"] == F)
        assert all(c["source"].startswith("https://") for c in row["checks"])


def test_change_one_constraint_and_keep_commercial():
    brief = lab.PlanBrief(task="forecast", forecast_days=7, commercial=True)
    before = lab.evaluate(brief, REVIEW_DAY)["results"]
    option = next(r for r in before if r["id"] == WA)
    assert option["relaxation"]["value"] == 3
    after = lab.evaluate(brief.model_copy(update={"forecast_days": 3}), REVIEW_DAY)["results"]
    assert [(r["id"], r["verdict"]) for r in after] == [(WA, F), (OM, N)]


def test_stale_source_never_ranks_as_verified():
    result = lab.evaluate(lab.PlanBrief(task="forecast"), today=date(2027, 4, 1))
    assert all(x["verdict"] == U and "rank_score" not in x for x in result["results"])


def test_api_validates_and_serves_all_fixtures_without_network(monkeypatch):
    def no_network(*_a, **_kw):
        pytest.fail("Local fixture attempted a network connection")
    monkeypatch.setattr(socket, "create_connection", no_network)
    with TestClient(app) as client:
        assert client.get("/plan-lab").status_code == 200
        assert "/plan-lab" in client.get("/").text
        data = client.get("/api/plan-lab").json()
        assert len(data["examples"]) == 10
        assert len({r["domain"] for r in data["examples"]}) == 5
        for row in data["examples"]:
            path = f"/api/plan-lab/examples/{row['id']}/mock"
            response = client.get(path)
            assert response.json()["mode"] == "mock" and response.status_code == 200
        assert client.get("/api/plan-lab/examples/unknown/mock").status_code == 404
        errors = ({"task":"forecast","forecast_days":0}, {"task":"map","forecast_days":2},
                  {"task":"forecast","nope":True}, {"task":"upi","environment":"live_and_test"})
        for invalid in errors:
            assert client.post("/api/plan-lab/fit", json=invalid).status_code == 422


def test_mock_trial_success_does_not_upgrade_permanent_free(monkeypatch):
    monkeypatch.setattr(lab, "current_day", lambda: REVIEW_DAY)
    with TestClient(app) as client:
        brief = {"task": "forecast", "commercial": True, "forecast_days": 7}
        before = client.post("/api/plan-lab/fit", json=brief).json()
        trial = client.get("/api/plan-lab/examples/wa-forecast/mock?scenario=trial").json()
        assert trial["credential_context"] == "illustrative_business_trial"
        assert len(trial["payload"]["forecast"]["forecastday"]) == 7
        assert client.post("/api/plan-lab/fit", json=brief).json() == before
        assert all(row["verdict"] == N for row in before["results"])
        response = client.get("/api/plan-lab/examples/wa-forecast/mock?scenario=rate_limit")
        assert response.status_code == 429 and response.headers["Retry-After"] == "30"
        assert client.get("/api/plan-lab/examples/rz-pay/mock?scenario=trial").status_code == 422


def test_live_is_opt_in_fixed_read_only_and_result_separate(monkeypatch):
    calls = []
    def fake_fetch(url):
        calls.append(url)
        return {"daily": {"time": ["2026-12-09"]}}
    monkeypatch.setattr(lab, "fetch_demo", fake_fetch)
    monkeypatch.delenv("APILENS_ENABLE_PUBLIC_DEMOS", raising=False)
    with TestClient(app) as client:
        base = "/api/plan-lab/examples/"
        route = base + "om-forecast/live"
        assert client.post(route, json={"confirm": True}).status_code == 403
        monkeypatch.setenv("APILENS_ENABLE_PUBLIC_DEMOS", "1")
        assert client.post(route, json={"confirm": False}).status_code == 422
        assert client.post(route, json={"confirm": True, "url": "http://localhost/"}).status_code == 422
        assert client.post(base + "rz-pay/live", json={"confirm": True}).status_code == 404
        assert not calls
        response = client.post(route, json={"confirm": True})
        assert response.status_code == 200
        assert response.json()["mode"] == "live"
        assert "does not verify plan eligibility" in response.json()["note"]
        assert calls == [lab.LIVE_ENDPOINTS["om-forecast"]]
        monkeypatch.setattr(lab, "fetch_demo", lambda _: {"unexpected": 1})
        assert client.post(route, json={"confirm": True}).status_code == 502
