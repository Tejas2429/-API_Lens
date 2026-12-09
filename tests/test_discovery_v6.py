import pytest
from fastapi.testclient import TestClient

from apilens.app import app
from apilens.discovery import catalog, catalog_summary, guide, recommend
from apilens.mcdm import CRITERIA, normalized_weights, scores


def test_50_distinct_categories_68_options_with_sources():
    summary = catalog_summary()
    assert len(summary["categories"]) == 50
    assert summary["total_providers"] == 68
    assert sum(c["count"] for c in summary["categories"]) == 68
    required = {"upi", "maps", "flights", "hotels", "transit", "webhooks"}
    assert required <= {c["id"] for c in summary["categories"]}
    for row in catalog().values():
        assert row["pricing"].startswith("https://") and row["docs"].startswith("https://")
        assert row["checked"] == "2026-12-09"


def test_saw_and_topsis_have_expected_scores_on_simple_case():
    w = normalized_weights({k: (1.0 if k=="task" else 0.0) for k in CRITERIA})
    rows = [{k:n for k in CRITERIA} for n in [1.0, .5, 0.0]]
    assert scores(rows, "saw", w) == [1, .5, 0]
    assert scores(rows, "topsis", w) == pytest.approx([1, .5, 0])
    assert scores(rows[:1], "topsis", w) == [.5]
    assert scores([rows[1], rows[1]], "topsis", w) == [.5,.5]


def test_weight_validation_and_zero_column():
    with pytest.raises(ValueError):
        normalized_weights({k:0 for k in CRITERIA})
    with pytest.raises(ValueError):
        normalized_weights({"bogus":.5})
    with pytest.raises(ValueError):
        normalized_weights({"task":float("inf")})
    with pytest.raises(ValueError):
        normalized_weights({"task":-.5})
    case = [{**dict.fromkeys(CRITERIA,.4),"docs":0},{"docs":0,**{k:.7 for k in CRITERIA if k!="docs"}}]
    assert scores(case,"topsis",normalized_weights()) == [0,1]


def test_report_default_uses_preregistered_weights():
    result = recommend("I need free weather in Bengaluru")
    assert result["ranking"] == "report"
    assert result["cards"][0]["id"] == "weatherapi"
    for card in result["cards"]:
        parts = card["blend"]
        expected = .60*parts["document_similarity"] + .30*parts["query_match"] + .10*parts["decision_rank"]
        assert abs(expected-card["score"]) < .015


def test_weights_change_ranking_in_comparison_mode():
    task_only = dict.fromkeys(CRITERIA,0) | {"task":1}
    ease_only = dict.fromkeys(CRITERIA,0) | {"friction":1}
    query = "I need free weather in Bengaluru"
    assert recommend(query, ranking="saw", weights=task_only)["cards"][0]["id"] == "weatherapi"
    assert recommend(query, ranking="saw", weights=ease_only)["cards"][0]["id"] == "open-meteo"


def test_fintech_sandbox_is_never_shown_as_free_production():
    result = recommend("Free UPI APIs")
    assert len(result["cards"]) == 2
    assert all(card["access"] == "sandbox" for card in result["cards"])
    assert not recommend("UPI production")["cards"]
    assert not recommend("UPI", access="production")["cards"]
    assert not recommend("UPI", commercial=True)["cards"]
    assert guide("razorpay-upi-test")["request_example"] is None


def test_travel_does_not_confuse_live_prices_with_test_data():
    assert recommend("travel")["status"] == "choose_category"
    assert {c["id"] for c in recommend("Flight fare API")["cards"]} == {"duffel-flights-test"}
    assert not recommend("Flight fare API for production")["cards"]
    assert {c["id"] for c in recommend("Flight status API")["cards"]} == {"aviationstack-flights"}


def test_catalog_and_guides_http_v6(monkeypatch):
    monkeypatch.delenv("APILENS_SEMANTIC", raising=False)
    with TestClient(app) as client:
        meta = client.get("/api/providers/catalog").json()
        assert meta["total_providers"] == 68 and len(meta["categories"]) == 50
        assert client.get("/api/health").json()["version"] == "6.0.0"
        assert "Know what" in client.get("/").text
        assert client.post("/api/providers/recommend",json={"category":"no-such-category"}).status_code == 422
        assert client.post("/api/providers/recommend",json={"category":"maps","weights":{"unknown":5}}).status_code == 422
        got = client.post("/api/providers/recommend",json={"category":"maps","access":"production","ranking":"topsis"}).json()
        assert got["ranking"] == "topsis"
        assert len(got["cards"]) == 2
        assert got["cards"][0]["score"] >= got["cards"][1]["score"]
        assert client.get("/api/providers/google-public-dns-json/guide").json()["mode"] == "documentation"
        assert client.get("/api/providers/weatherapi/guide?city=Chennai").json()["values"]["city"] == "Chennai"
