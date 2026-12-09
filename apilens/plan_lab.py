"""Small, curated endpoint/plan checks and explicitly separated mock requests."""
from datetime import date, datetime, timezone
from functools import lru_cache
import json
import os
from pathlib import Path
from typing import Literal
from urllib.error import URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .discovery import DATA, safe_sample
from .mcdm import normalized_weights, scores

router = APIRouter()
TASKS = {
    "forecast": "Daily weather forecast", "current": "Current weather", "map": "Map tile",
    "flight": "Flight offers", "upi": "Inspect a UPI payment", "webhook": "Practice reading a webhook",
}
MAX_AGE_DAYS = 90
MAX_LIVE_BYTES = 128_000
LIVE_ENDPOINTS = {
    "om-forecast": "https://api.open-meteo.com/v1/forecast?latitude=12.97&longitude=77.59&daily=temperature_2m_max&timezone=Asia%2FKolkata&forecast_days=3",
    "om-current": "https://api.open-meteo.com/v1/forecast?latitude=12.97&longitude=77.59&current=temperature_2m&timezone=Asia%2FKolkata",
}


def current_day():
    return datetime.now(timezone.utc).date()


@lru_cache(maxsize=1)
def lab_catalog():
    rows = {}
    for row in json.loads((DATA / "plan_lab.json").read_text(encoding="utf-8")):
        rid = row["id"]
        if rid in rows or row["task"] not in TASKS:
            raise ValueError("Duplicate or invalid Plan Fit record.")
        if not safe_sample(row["terms"]) or not safe_sample(row["documentation"]):
            raise ValueError("Official source links are required.")
        date.fromisoformat(row["checked"])
        rows[rid] = row
    return rows


class PlanBrief(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task: Literal["forecast", "current", "map", "flight", "upi", "webhook"]
    environment: Literal["any", "production", "sandbox"] = "any"
    permanent_free: bool = True
    commercial: bool = False
    no_key: bool = False
    no_billing: bool = False
    offline: bool = False
    forecast_days: int | None = Field(default=None, ge=1, le=365)
    per_day: int | None = Field(default=None, ge=1, le=100_000_000)
    per_month: int | None = Field(default=None, ge=1, le=100_000_000)

    @model_validator(mode="after")
    def task_limits(self):
        if (self.forecast_days is not None and self.task != "forecast") or (self.offline and self.task != "map"):
            raise ValueError("Forecast days and offline tiles apply only to their respective tasks.")
        return self


def assess(row, brief, today):
    checks = []

    def check(name, verdict, detail, source=None):
        checks.append({"criterion": name, "verdict": verdict, "detail": detail,
                       "source": source or row["terms"]})

    def flag(name, fact, yes, no, source=None):
        verdict = "pass" if fact is True else "fail" if fact is False else "unknown"
        check(name, verdict, yes if fact is True else no if fact is False else "Not verified for this endpoint and plan.", source)

    def limit(name, field, want, unit, source=None):
        if want is None:
            return
        cap = row.get(field)
        check(name, "unknown" if cap is None else "pass" if cap >= want else "fail",
              f"No verified {unit} limit for this plan." if cap is None else
              f"Needs {want:,}; the documented limit is {cap:,} {unit}.", source)

    # Sandboxes can be evaluated explicitly, but a trial/mock never counts as permanent production free.
    if brief.environment != "any":
        flag("Environment", brief.environment == row["environment"], f"Matches {brief.environment}.",
             f"This is {row['environment']} access, not {brief.environment}.")
    if brief.permanent_free:
        flag("Permanent free", False if row["environment"] != "production" else row["permanent"],
             "Ongoing free access is documented.", "This record is test-only, not permanent free production.")
    if brief.commercial:
        flag("Commercial use", row["commercial"], "Commercial use is documented.", "This free hosted plan is non-commercial.")
    if brief.no_key:
        flag("No API key", row["auth"] == "none", "Does not require an API key.", "Provider credentials are needed outside the mock.")
    if brief.no_billing:
        billing = row.get("billing")
        flag("No billing setup", None if billing is None else not billing, "Billing setup is not required.", "Billing setup is required.")
    if brief.offline:
        flag("Offline tiles", row.get("offline"), "The plan permits offline use.", "The public tile policy prohibits prefetch and offline use.")
    limit("Forecast length", "forecast_days", brief.forecast_days, "forecast days",
          row["documentation"] if row["id"].startswith("om-") else row["terms"])
    limit("Daily quota", "quota_day", brief.per_day, "calls/day")
    limit("Monthly quota", "quota_month", brief.per_month, "calls/month")
    age = (today - date.fromisoformat(row["checked"])).days
    fresh = 0 <= age <= MAX_AGE_DAYS
    if not fresh:
        check("Evidence freshness", "unknown", "The source needs a new review before this match can be verified.")
    failures = [c for c in checks if c["verdict"] == "fail"]
    unknowns = [c for c in checks if c["verdict"] == "unknown"]
    verdict = "unverified" if not fresh else "does_not_fit" if failures else "unverified" if unknowns else "fits"
    # Do not propose changing commercial rights, sandbox/live boundaries, or billing.
    edit = None
    if not unknowns and len(failures) == 1:
        c = failures[0]["criterion"]
        if c == "Forecast length":
            edit = {"field": "forecast_days", "value": row["forecast_days"], "label": f"Try {row['forecast_days']} forecast days"}
        elif c == "No API key":
            edit = {"field": "no_key", "value": False, "label": "Check again allowing an API key"}
    return {"id": row["id"], "provider": row["provider"], "title": row["title"], "plan": row["plan"],
            "path": row["path"], "environment": row["environment"], "checked": row["checked"], "terms": row["terms"],
            "verdict": verdict, "checks": checks, "relaxation": edit}


def evaluate(brief, today=None):
    today = today or current_day()
    rows = lab_catalog()
    results = [assess(row, brief, today) for row in rows.values() if row["task"] == brief.task]
    fits = [r for r in results if r["verdict"] == "fits"]
    # Retain the app's default SAW criteria as a tie-break only; no score can override a failed requirement.
    features = [
        {"task": 1, "friction": 1 if rows[r["id"]]["auth"] == "none" else .6,
         "cost": 1 if rows[r["id"]]["permanent"] else .75,
         "rights": 1 if rows[r["id"]]["commercial"] is not None else .5, "docs": 1}
        for r in fits
    ]
    for r, score in zip(fits, scores(features, "saw", normalized_weights())):
        r["rank_score"] = round(score * 100, 1)
    order = {"fits": 0, "unverified": 1, "does_not_fit": 2}
    results.sort(key=lambda r: (order[r["verdict"]], -r.get("rank_score", 0), r["provider"], r["title"]))
    return {"message": "Verified matches within this shortlist." if fits else "No verified match in this shortlist.", "results": results}


def enabled():
    return os.environ.get("APILENS_ENABLE_PUBLIC_DEMOS") == "1"


@router.get("/plan-lab", include_in_schema=False)
def plan_page():
    return FileResponse(Path(__file__).with_name("static") / "plan_lab.html")


@router.get("/api/plan-lab")
def overview():
    return {"tasks": TASKS, "live_enabled": enabled(), "examples": [
        {k: row[k] for k in ("id", "provider", "domain", "title", "path", "plan", "environment",
                             "documentation", "terms", "checked", "fields", "setup")}
        | {"live_supported": row["id"] in LIVE_ENDPOINTS}
        for row in lab_catalog().values()
    ]}


@router.post("/api/plan-lab/fit")
def fit(brief: PlanBrief):
    return evaluate(brief)


@router.get("/api/plan-lab/examples/{example_id}/mock")
def mock(example_id: str, scenario: Literal["success", "rate_limit", "trial"] = "success"):
    row = lab_catalog().get(example_id)
    if row is None:
        raise HTTPException(404, "Unknown lab example.")
    if scenario == "trial":
        if example_id != "wa-forecast":
            raise HTTPException(422, "This fixture only applies to WeatherAPI’s forecast example.")
        forecast = [{"date": f"2026-12-{day:02}", "day": {"maxtemp_c": 24 + day / 10}} for day in range(9, 16)]
        return {"mode": "mock", "credential_context": "illustrative_business_trial",
                "payload": {"forecast": {"forecastday": forecast}},
                "note": "Successful simulated trial response; the ongoing Free plan is still limited to three days."}
    if scenario == "rate_limit":
        return JSONResponse({"mode": "mock", "error": "rate_limited", "retry_after_seconds": 30,
                             "tip": "Honor Retry-After and avoid repeated immediate retries."}, status_code=429,
                            headers={"Retry-After": "30", "Cache-Control": "no-store"})
    return {"mode": "mock", "payload": row["fixture"],
            "note": "Illustrative sample. This request did not contact the provider or verify any plan rights."}


class LiveConsent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: Literal[True]


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch_demo(url):
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "API-Lens-Education/7.0"}, method="GET")
    # No proxy discovery, redirect or credentials here; the URL comes only from LIVE_ENDPOINTS.
    from urllib.request import ProxyHandler
    with build_opener(NoRedirect(), ProxyHandler({})).open(request, timeout=6) as response:
        if response.headers.get_content_type() != "application/json":
            raise ValueError("Expected a JSON response.")
        body = response.read(MAX_LIVE_BYTES + 1)
        if len(body) > MAX_LIVE_BYTES:
            raise ValueError("Response exceeded the demo limit.")
        parsed = json.loads(body)
        if not isinstance(parsed, dict):
            raise ValueError("Expected a JSON object.")
        return parsed


@router.post("/api/plan-lab/examples/{example_id}/live")
def live(example_id: str, consent: LiveConsent):
    url = LIVE_ENDPOINTS.get(example_id)
    if url is None:
        raise HTTPException(404, "Live runs are not available for this example.")
    if not enabled():
        raise HTTPException(403, "Live demos are disabled. Keep using the mock.")
    try:
        payload = fetch_demo(url)
        field = "daily" if example_id == "om-forecast" else "current"
        if not isinstance(payload.get(field), dict):
            raise ValueError("Expected the documented response field.")
    except (URLError, OSError, ValueError):
        raise HTTPException(502, "The provider did not return the expected response. Try the mock.") from None
    return JSONResponse({"mode": "live", "payload": payload, "checked_at": datetime.now(timezone.utc).isoformat(),
                         "note": "This run confirms only this request; it does not verify plan eligibility."},
                        headers={"Cache-Control": "no-store"})
