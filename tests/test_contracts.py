import pytest

from apilens.contracts import Source, extract, load_contracts, ref_node, write_contracts


@pytest.fixture
def source():
    return Source(provider="Example", version="1", url="https://example.org/source",
                  retrieved_on="2026-12-09", sha256="0"*64, kind="openapi")


def test_publisher_snapshot_shape_and_provenance():
    rows = load_contracts()
    assert len(rows) == 36
    assert {x.service for x in rows} == {"GitHub", "Open-Meteo", "US National Weather Service"}
    assert {x.source.kind for x in rows} == {"reviewed_docs", "openapi"}
    assert all(len(x.source.sha256) == 64 and x.docs_url.startswith("https://") for x in rows)
    assert all(x.base_url and x.base_url.startswith("https://") for x in rows)
    prs = next(x for x in rows if x.id == "ghspec-pulls-list-files")
    assert prs.parameters[2].name == "pull_number"
    assert prs.parameters[2].required


def test_resolves_local_ref_and_rejects_external_and_cycle():
    s = {"a": {"c/d": {"type": "integer"}}, "loop": {"$ref": "#/loop"}}
    assert ref_node({"$ref": "#/a/c~1d"}, s) == {"type": "integer"}
    assert ref_node({"$ref": "#/loop"}, s) is None
    assert ref_node({"$ref": "https://example.org/remote.json"}, s) is None


def test_path_and_operation_parameters_merge(source, tmp_path):
    spec = {"openapi": "3.1.0", "servers": [{"url": "https://example.org"}],
            "security": [{"bearer": []}],
            "components": {"parameters": {"identifier": {"in": "path", "name": "id", "schema": {"type": "integer"}}}},
            "paths": {"/rows/{id}": {
                "parameters": [{"$ref": "#/components/parameters/identifier"},
                               {"in": "query", "name": "view", "schema": {"type": "string"}}],
                "get": {"operationId": "rows/read", "summary": "Find a row", "security": [{}, {"bearer": []}],
                        "parameters": [{"in": "query", "name": "view", "schema": {"type": "string", "enum": ["brief", "full"]}}]},
            }}}
    rows = extract(spec, source, "https://example.org/docs", "ex", {"rows/read"})
    assert len(rows) == 1
    assert rows[0].parameters[0].required
    assert rows[0].parameters[1].choices == ["brief", "full"]
    assert rows[0].authentication == "Conditional"
    catalog = tmp_path / "catalog.json"
    write_contracts(catalog, rows)
    assert load_contracts(catalog) == rows
    with pytest.raises(FileExistsError):
        write_contracts(catalog, rows)


def test_unknown_ref_is_not_silently_dropped(source):
    spec = {"openapi": "3.0.0", "paths": {"/row": {"get": {
        "parameters": [{"$ref": "https://example.org/remote.json"}],
    }}}}
    [row] = extract(spec, source, "https://example.org/docs", "ex")
    assert "At least one parameter is unresolved" in row.issues
    assert row.base_url is None


def test_template_hostname_unusable(source):
    spec = {"openapi": "3.0.0", "servers": [{"url": "https://{region}.example.org"}],
            "paths": {"/list": {"get": {"summary": "List"}}}}
    [row] = extract(spec, source, "https://example.org/docs", "ex")
    assert row.base_url is None
