import pytest
from fastapi.testclient import TestClient

from apilens.app import app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("APILENS_SEMANTIC", raising=False)
    monkeypatch.delenv("APILENS_CATALOG", raising=False)
    with TestClient(app) as session:
        yield session


def test_demo_assets_and_api_reference(client):
    assert "Find the right API" in client.get("/endpoint-search").text
    assert "api/search" in client.get("/static/app.js").text
    assert client.get("/docs").status_code == 200
    assert client.get("/api/health").json()["endpoints"] == 24


@pytest.mark.parametrize(("query", "id"), [
    ("Look up a book by ISBN", "ol-isbn"),
    ("Get the latest release for a GitHub repository", "gh-latest"),
    ("Get historical weather for a date range from coordinates", "meteo-history"),
])
def test_answer_includes_matching_source_and_method(client, query, id):
    response = client.post("/api/search", json={"query": query, "k": 2})
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "supported"
    first = data["recommendations"][0]
    assert first["id"] == id
    assert first["url"].startswith("https://")
    assert first["path"].startswith("/")
    assert data["answer"] == first["answer"]
    assert 1 <= len(data["recommendations"]) <= 2


@pytest.mark.parametrize("query", [
    "Draft an employment agreement",
    "Purchase a book by its ISBN.",
    "Delete a GitHub repository",
    "!!!",
])
def test_abstains_on_no_supported_operation(client, query):
    result = client.post("/api/search", json={"query": query}).json()
    assert result["status"] == "insufficient_evidence"
    assert not result["recommendations"]


@pytest.mark.parametrize("payload", [
    {"query": "  "},
    {"query": "a" * 351},
    {"query": "book ISBN", "k": 11},
    {"query": "book ISBN", "auth": "whatever"},
    {"query": "book ISBN", "service": "Not in the catalog"},
    {"query": "book ISBN", "mode": "semantic"},
])
def test_request_validation(client, payload):
    assert client.post("/api/search", json=payload).status_code == 422


def test_filter(client):
    resp = client.post("/api/search", json={
        "query": "look up ISBN metadata", "service": "Open Library", "auth": "None",
    }).json()
    assert resp["recommendations"][0]["id"] == "ol-isbn"
    assert all(x["auth"] == "None" and x["service"] == "Open Library" for x in resp["recommendations"])


def test_no_unexpected_cors(client):
    resp = client.get("/api/health", headers={"Origin": "https://example.org"})
    assert "access-control-allow-origin" not in resp.headers
