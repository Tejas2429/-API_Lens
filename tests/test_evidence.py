import pytest
from fastapi.testclient import TestClient

from apilens.app import app
from apilens.catalog import Endpoint, load_catalog
from apilens.compare import BENCHMARK, compare, load_cases
from apilens.evidence import EvidenceEngine, classify, primary_request
from apilens.search import SearchEngine


@pytest.fixture
def verified():
    return EvidenceEngine(SearchEngine(load_catalog()))


@pytest.mark.parametrize(("query", "method", "intent"), [
    ("Please create a repository", {"POST", "PUT"}, "create"),
    ("DELETE a GitHub repository", {"DELETE"}, None),
    ("Find the latest release", None, "latest"),
    ("Browse all releases, not just the latest", None, "list"),
    ("Geocode a city name", None, "geocode"),
])
def test_operation_detection(query, method, intent):
    assert classify(query) == (method, intent)


def test_contrast_does_not_reverse_the_intent():
    assert primary_request("Browse releases, not just the latest") == "Browse releases"


@pytest.mark.parametrize(("query", "target"), [
    ("Which files changed in a pull request?", "gh-pr-files"),
    ("Convert a postal code into latitude and longitude", "meteo-city"),
    ("How many earthquakes matched the filter?", "usgs-count"),
    ("Browse all releases, not just the latest", "gh-releases"),
    ("Show the full history of tagged releases, not just the latest", "gh-releases"),
])
def test_evidence_reorders_candidates(verified, query, target):
    result = verified.search(query, "bm25", 5)
    assert result.answer_hit.endpoint.id == target
    assert result.evidence.reason == "documented_match"
    assert result.evidence.matched
    assert result.hits[0] == result.answer_hit


@pytest.mark.parametrize("query", [
    "List employee compensation details for an organization",
    "Show recipes for an organization",
    "Delete a repository from GitHub",
    "Purchase a book by ISBN",
])
def test_abstains_without_task_evidence(verified, query):
    result = verified.search(query, "bm25", 5)
    assert result.answer_hit is None
    assert not result.hits


def test_unknown_catalog_does_not_receive_bundled_profiles():
    endpoint = Endpoint(
        "gh-repo", "Example", "Demo", "None", "GET", "/vegetables",
        "List vegetables", "List carrots by name", "https://example.org/docs",
    )
    custom = EvidenceEngine(SearchEngine([endpoint]), use_profiles=False)
    assert custom.search("GitHub default branch", "bm25", 2).answer_hit is None
    assert custom.search("List carrots by name", "bm25", 2).answer_hit.endpoint.id == "gh-repo"


def test_abstention_keeps_raw_ranks_for_evaluation_only(verified):
    q = "List employee compensation details for an organization"
    revised = verified.search(q, "bm25", 5)
    legacy = verified.search(q, "bm25", 5, verifier="legacy")
    assert revised.ranked
    assert revised.answer_hit is None
    assert legacy.answer_hit.endpoint.id == "gh-org-repos"


def test_benchmark_regression(verified):
    result = compare(verified, load_cases(BENCHMARK), "bm25")
    assert result["metrics"]["evidence"]["correct_returned"] >= 33
    assert result["metrics"]["evidence"]["answered_unsupported"] == 0


def test_api_returns_explanation_and_allows_v1_comparison(monkeypatch):
    monkeypatch.delenv("APILENS_CATALOG", raising=False)
    monkeypatch.delenv("APILENS_SEMANTIC", raising=False)
    with TestClient(app) as client:
        query = {"query": "List employee compensation details for an organization"}
        modern = client.post("/api/search", json=query).json()
        legacy = client.post("/api/search", json={**query, "verifier": "legacy"}).json()
        assert modern["status"] == "insufficient_evidence"
        assert not modern["recommendations"]
        assert "compensation" in modern["evidence"]["unmatched"]
        assert legacy["status"] == "supported"
        assert legacy["verifier"] == "legacy"
        assert client.get("/api/health").json()["version"] == "7.0.0"
