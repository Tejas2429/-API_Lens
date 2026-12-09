import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from apilens.app import app
from apilens.contracts import Parameter, load_contracts, parameter
from apilens.handoff import build_handoff
from apilens.specdiff import EXAMPLES, compare_contracts, demo_compare
from apilens.workbench import indexed, serialize_value


@pytest.mark.parametrize(("flow", "idx", "ending"), [
    ("city-to-forecast", 0, "/v1/forecast?hourly=temperature_2m&latitude=12.97&longitude=77.59"),
    ("repo-to-pr-files", 1, "/repos/octocat/Hello-World/pulls/42/files"),
    ("us-point-to-forecast", None, "/gridpoints/TOP/31,80/forecast"),
])
def test_typed_workflow_fixture_and_url(flow, idx, ending):
    h = build_handoff(flow, indexed(), None, idx)
    assert h.synthetic and h.draft["status"] == "draft"
    assert h.draft["url"].endswith(ending)


@pytest.mark.parametrize(("payload", "index", "message"), [
    ({"results":[]}, None, "No results"),
    ({"results":[{"latitude":1,"longitude":4},{"latitude":5,"longitude":9}]}, None, "More than one result"),
    ({"results":[{"latitude":1,"longitude":4}]}, 2, "out of range"),
    ({"results":[{"latitude":True,"longitude":4}]}, None, "Expected a number"),
    ({"results":[{"latitude":1}]}, None, "missing longitude"),
    ({"results":[{"latitude":91,"longitude":4}]}, None, "Cannot validate"),
])
def test_handoff_never_guesses(payload, index, message):
    with pytest.raises(ValueError, match=message):
        build_handoff("city-to-forecast", indexed(), payload, index)


def test_pr_requires_context_and_strict_positive_number():
    with pytest.raises(ValueError, match="Missing: path.owner"):
        build_handoff("repo-to-pr-files", indexed(), [{"number":9}], None)
    with pytest.raises(ValueError, match="positive"):
        build_handoff("repo-to-pr-files", indexed(), [{"number":0}], 0,
                      {"path.owner":"acct","path.repo":"repo"})
    with pytest.raises(ValueError, match="Expected an integer"):
        build_handoff("repo-to-pr-files", indexed(), [{"number":"9"}], 0,
                      {"path.owner":"acct","path.repo":"repo"})


def test_demo_diff_and_same_snapshot_results():
    report = demo_compare()
    fields = {row["field"] for row in report["changes"]}
    assert report["summary"] == {"potential_break":4,"review":0,"additive":1}
    assert {"operation","authentication","query.limit.maximum","query.warehouse"} == fields
    a = load_contracts(EXAMPLES / "inventory-before.json")
    assert not compare_contracts(a, a)["changes"]


def test_diff_detects_enum_and_boundary_narrowing():
    before = load_contracts(EXAMPLES / "inventory-before.json")[:1]
    after = [before[0].model_copy(deep=True)]
    before[0].parameters[0].choices = [1, 2]
    after[0].parameters[0].choices = [1]
    after[0].parameters[0].exclusive_max = True
    report = compare_contracts(before,after)
    assert report["summary"]["potential_break"] == 2


def test_diff_duplicate_route_fails_instead_of_overwriting():
    rows = load_contracts(EXAMPLES / "inventory-before.json")
    with pytest.raises(ValueError, match="Ambiguous"):
        compare_contracts(rows + [rows[0].model_copy(update={"id":"different-id"})], rows)


def test_exclusive_bounds_and_strings():
    p = parameter({"name":"n","in":"query","schema":{"type":"integer","minimum":0,"exclusiveMaximum":10}}, {})
    assert serialize_value(p, 9) == "9"
    with pytest.raises(ValueError, match="less than"):
        serialize_value(p, 10)
    p = parameter({"name":"n","in":"query","schema":{"type":"integer","minimum":0,"exclusiveMinimum":True}}, {})
    with pytest.raises(ValueError, match="greater than"):
        serialize_value(p, 0)
    p = Parameter(name="code",location="query",type="string",min_length=2,scalar=True)
    with pytest.raises(ValueError, match="minimum length"):
        serialize_value(p,"x")


def test_v4_http_comparison_filters_and_handoff(monkeypatch):
    monkeypatch.delenv("APILENS_SEMANTIC", raising=False)
    monkeypatch.delenv("APILENS_CONTRACTS", raising=False)
    with TestClient(app) as client:
        assert client.get("/api/health").json()["version"] == "7.0.0"
        auto = client.get("/api/workbench/compare/demo").json()
        before = json.loads((EXAMPLES/"inventory-before.json").read_text())
        after = json.loads((EXAMPLES/"inventory-after.json").read_text())
        custom = client.post("/api/workbench/compare",json={"before":before, "after":after})
        assert custom.status_code == 200
        assert custom.json() == auto
        wrong = client.post("/api/workbench/compare",json={"before":{},"after":after})
        assert wrong.status_code == 422
        too_large = client.post("/api/workbench/compare",content=b"x"*2_000_001)
        assert too_large.status_code == 413
        out = client.post("/api/workbench/workflows/city-to-forecast/handoff", json={"selected":0})
        assert out.json()["values"]["query.latitude"] == 12.97
        bad = client.post("/api/workbench/workflows/city-to-forecast/handoff", json={"payload":"{}"})
        assert bad.status_code == 422
        rows = client.get("/api/workbench/operations?method=GET&auth=None&include_deprecated=false").json()["operations"]
        assert rows and all(row["authentication"] == "None" and row["method"] == "GET" for row in rows)
