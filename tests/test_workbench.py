from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from apilens.app import app
from apilens.contracts import Parameter
from apilens.flows import list_flows
from apilens.workbench import indexed, lookup, make_draft


def test_required_params_and_encoding():
    search = indexed()["ghspec-search-repos"]
    assert make_draft(search, {}).missing == ("query.q",)
    result = make_draft(search, {"query.q":"language:python A&B 'quoted';", "query.per_page":10})
    assert result.status == "draft"
    parts = urlsplit(result.url)
    assert parts.hostname == "api.github.com"
    assert parse_qs(parts.query)["q"] == ["language:python A&B 'quoted';"]
    assert result.powershell.startswith("Invoke-RestMethod -Method GET")
    assert "%3B" in result.curl


@pytest.mark.parametrize("bad", ["../other","..","a/b","a%2fb","a\rb"])
def test_unsafe_path_segments_are_not_drafted(bad):
    result = make_draft(indexed()["ghspec-pulls-list-files"],
                        {"path.owner":bad,"path.repo":"project","path.pull_number":2})
    assert result.status == "incomplete" and result.errors
    assert result.url is None


def test_does_not_accept_undocumented_or_secret_values():
    target = indexed()["meteo-forecast"].model_copy(deep=True)
    target.parameters.append(Parameter(name="api_key", location="query", type="string", scalar=True))
    result = make_draft(target, {"query.latitude":12,"query.longitude":77,
                                "query.api_key":"example-secret",
                                "Authorization":"should-not-be-reflected"})
    assert result.status == "incomplete"
    assert all("example-secret" not in error and "should-not-be-reflected" not in error for error in result.errors)


def test_latitude_and_enums_checked():
    target = indexed()["meteo-forecast"]
    assert make_draft(target, {"query.latitude":91,"query.longitude":77}).errors
    assert make_draft(target, {"query.latitude":0,"query.longitude":0,"query.hourly":"unknown"}).errors
    assert make_draft(target, {"query.latitude":0,"query.longitude":0,"query.hourly":"precipitation"}).url


def test_write_operations_not_drafted():
    op = indexed()["ghspec-issues-create"]
    result = make_draft(op, {"path.owner":"owner","path.repo":"repo"})
    assert op.request_body
    assert result.status == "unsupported"
    assert result.powershell is None and result.curl is None


def test_discovery_exact_and_natural_language():
    rows = indexed().values()
    assert lookup(rows,"GET /repos/{owner}/{repo}/pulls/{pull_number}/files")[0].id == "ghspec-pulls-list-files"
    assert lookup(rows,"files changed in a pull request")[0].id == "ghspec-pulls-list-files"
    assert lookup(rows,"geocode a city")[0].id == "meteo-city"
    assert not lookup(rows,"book a dental appointment")


def test_flows_use_real_operations_and_exact_handoffs():
    operations = indexed()
    flows = list_flows(operations)
    assert len(flows) == 3
    assert all(len(flow["steps"]) == 2 for flow in flows)
    assert all(step["operation"] in operations and step["method"] == "GET"
               for flow in flows for step in flow["steps"])
    assert "path.pull_number" in flows[1]["steps"][1]["handoff"]
    assert not list_flows({})


def test_live_api_shapes_without_remote_access(monkeypatch):
    monkeypatch.delenv("APILENS_SEMANTIC", raising=False)
    monkeypatch.delenv("APILENS_CONTRACTS", raising=False)
    with TestClient(app) as client:
        assert "Integration" in client.get("/workbench").text
        assert client.get("/api/workbench/operations").json()["total_catalog"] == 36
        assert client.get("/api/workbench/workflows").json()["mode"] == "manual_review_only"
        assert client.get("/api/workbench/operations/bogus").status_code == 404
        assert client.get("/api/workbench/operations?service=bogus").status_code == 422
        r = client.post("/api/workbench/operations/ghspec-pulls-list-files/draft", json={
            "values":{"path.owner":"octocat","path.repo":"Hello-World","path.pull_number":15},
        })
        assert r.json()["url"] == "https://api.github.com/repos/octocat/Hello-World/pulls/15/files"
        old = client.post("/api/search", json={"query":"Which files changed in a pull request?"}).json()
        assert old["recommendations"][0]["workbench_id"] == "ghspec-pulls-list-files"
