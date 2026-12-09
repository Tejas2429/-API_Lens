import csv

import pytest

from apilens.catalog import CATALOG, load_catalog, valid_url
from apilens.evaluate import BENCHMARK, load_cases, run
from apilens.import_openapi import convert
from apilens.search import SearchEngine, tokens


def test_loaded_catalog_unique_source_records():
    rows = load_catalog()
    assert len({x.id for x in rows}) == len(rows)
    assert len({(x.service, x.method, x.path) for x in rows}) == len(rows)
    assert len({x.service for x in rows}) == 5


@pytest.mark.parametrize("value", ["javascript:alert(1)", "http://example.test", "https://a@b.test", "https://", "https://a.test/ /b"])
def test_rejects_invalid_source(value):
    assert not valid_url(value)


def test_duplicate_catalog_row_rejected(tmp_path):
    path = tmp_path / "duplicate.tsv"
    with CATALOG.open(encoding="utf-8") as file:
        rows = list(csv.reader(file, delimiter="\t"))
    with path.open("w", encoding="utf-8", newline="") as file:
        csv.writer(file, delimiter="\t").writerows(rows[:2] + rows[1:2])
    with pytest.raises(ValueError, match="Invalid catalog record"):
        load_catalog(path)


def test_tokens_and_deterministic_ties():
    engine = SearchEngine(load_catalog())
    assert tokens("Pokémon repos", normalize=True) == ["pokemon", "repository"]
    first = engine.search("GitHub repositories", "keyword")
    assert first == engine.search("GitHub repositories", "keyword")
    assert engine.search("book ISBN", service="GitHub", auth="None") == []


def test_benchmark_smoke():
    cases = load_cases(BENCHMARK)
    assert len(cases) == 50
    assert len({c.id for c in cases}) == 50
    active = SearchEngine(load_catalog())
    report = run(active, cases, "bm25")
    assert len(report["cases"]) == 50
    assert report["recall_at_5"] >= 0.8
    assert report["out_of_scope_false_answers"] <= 3


def test_import_spec_does_not_resolve_refs():
    spec = {"openapi": "3.1.0", "info": {"title": "Demo"}, "security": [{"Bearer": []}],
            "paths": {"/items": {"get": {"summary": "Read items", "security": []},
                                 "post": {"description": "Create an item"},
                                 "parameters": [{"$ref": "https://external.invalid/ref"}]},
                      "/external": {"$ref": "https://external.invalid/ref"}}}
    rows = convert(spec, "https://example.test/docs")
    assert [(r.method, r.auth) for r in rows] == [("GET", "None"), ("POST", "Required")]


def test_empty_import_rejected():
    with pytest.raises(ValueError, match="No documented operations"):
        convert({"openapi": "3.0.3", "info": {"title": "Demo"}, "paths": {}}, "https://example.test/docs")
