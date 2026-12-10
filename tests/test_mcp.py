"""Tests for the API Lens MCP server (JSON-RPC 2.0 handler and FastAPI HTTP transport)."""
import json

from fastapi.testclient import TestClient

from apilens.app import app
from apilens.mcp_server import CATALOG_RESOURCE_URI, PROTOCOL_VERSION, handle_mcp_message


def test_mcp_initialize_and_ping():
    init = handle_mcp_message({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init["id"] == 1
    assert init["result"]["protocolVersion"] == PROTOCOL_VERSION
    assert init["result"]["serverInfo"]["name"] == "api-lens"
    assert "tools" in init["result"]["capabilities"]

    assert handle_mcp_message({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None

    ping = handle_mcp_message({"jsonrpc": "2.0", "id": 2, "method": "ping"})
    assert ping == {"jsonrpc": "2.0", "id": 2, "result": {}}


def test_mcp_tools_list_and_call_recommend_and_guide():
    listed = handle_mcp_message({"jsonrpc": "2.0", "id": 3, "method": "tools/list"})
    names = {t["name"] for t in listed["result"]["tools"]}
    assert names == {"recommend_apis", "get_api_guide", "search_endpoints", "list_api_categories"}

    rec = handle_mcp_message({
        "jsonrpc": "2.0",
        "id": 4,
        "method": "tools/call",
        "params": {"name": "recommend_apis", "arguments": {"query": "free weather in Bengaluru", "no_key": True}},
    })
    assert rec["result"]["isError"] is False
    payload = json.loads(rec["result"]["content"][0]["text"])
    assert payload["status"] == "matched"
    assert payload["category"] == "weather"
    assert len(payload["cards"]) >= 1

    guided = handle_mcp_message({
        "jsonrpc": "2.0",
        "id": 5,
        "method": "tools/call",
        "params": {"name": "get_api_guide", "arguments": {"provider": "open-meteo", "city": "Bengaluru"}},
    })
    assert guided["result"]["isError"] is False
    guide_payload = json.loads(guided["result"]["content"][0]["text"])
    assert guide_payload["mode"] == "starter"
    assert guide_payload["python"]


def test_mcp_search_endpoints_and_categories():
    cats = handle_mcp_message({
        "jsonrpc": "2.0",
        "id": 6,
        "method": "tools/call",
        "params": {"name": "list_api_categories", "arguments": {}},
    })
    cats_payload = json.loads(cats["result"]["content"][0]["text"])
    assert cats_payload["total"] >= 45

    searched = handle_mcp_message({
        "jsonrpc": "2.0",
        "id": 7,
        "method": "tools/call",
        "params": {"name": "search_endpoints", "arguments": {"query": "look up a book by ISBN", "k": 3}},
    })
    assert searched["result"]["isError"] is False
    search_payload = json.loads(searched["result"]["content"][0]["text"])
    assert search_payload["status"] == "supported"
    assert len(search_payload["recommendations"]) >= 1


def test_mcp_resources_and_error_handling():
    res_list = handle_mcp_message({"jsonrpc": "2.0", "id": 8, "method": "resources/list"})
    assert res_list["result"]["resources"][0]["uri"] == CATALOG_RESOURCE_URI

    res_read = handle_mcp_message({
        "jsonrpc": "2.0",
        "id": 9,
        "method": "resources/read",
        "params": {"uri": CATALOG_RESOURCE_URI},
    })
    summary = json.loads(res_read["result"]["contents"][0]["text"])
    assert summary["total_providers"] >= 60

    bad_tool = handle_mcp_message({
        "jsonrpc": "2.0",
        "id": 10,
        "method": "tools/call",
        "params": {"name": "unknown_tool", "arguments": {}},
    })
    assert bad_tool["error"]["code"] == -32602

    bad_provider = handle_mcp_message({
        "jsonrpc": "2.0",
        "id": 11,
        "method": "tools/call",
        "params": {"name": "get_api_guide", "arguments": {"provider": "nonexistent-provider-xyz"}},
    })
    assert bad_provider["result"]["isError"] is True


def test_mcp_http_endpoints():
    with TestClient(app) as client:
        manifest = client.get("/api/mcp/manifest")
        assert manifest.status_code == 200
        body = manifest.json()
        assert body["server"]["name"] == "api-lens"
        assert "api-lens" in body["mcpServers"]
        assert len(body["tools"]) == 4

        rpc = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        assert rpc.status_code == 200
        assert len(rpc.json()["result"]["tools"]) == 4

        notif = client.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"})
        assert notif.status_code == 204

        invalid = client.post("/mcp", content="not-json", headers={"content-type": "application/json"})
        assert invalid.status_code == 400
