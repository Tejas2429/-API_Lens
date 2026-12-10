"""Zero-dependency Model Context Protocol (MCP) server for API Lens.

Exposes API Lens's offline provider recommendation, guided first-request
snippets, endpoint evidence search, and category catalog over JSON-RPC 2.0
(both stdio transport and FastAPI HTTP transport).
"""
from dataclasses import asdict
from functools import lru_cache
import json
import os
from pathlib import Path
import sys
from typing import Any, Callable

from .catalog import CATALOG, load_catalog
from .discovery import catalog_summary, categories, guide, recommend
from .evidence import EvidenceEngine
from .search import SearchEngine

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "api-lens", "version": "8.0.0"}
CATALOG_RESOURCE_URI = "apilens://catalog/summary"


@lru_cache(maxsize=1)
def _evidence_engine() -> EvidenceEngine:
    path = Path(os.environ.get("APILENS_CATALOG", str(CATALOG)))
    return EvidenceEngine(
        SearchEngine(load_catalog(path), semantic=os.environ.get("APILENS_SEMANTIC") == "1"),
        use_profiles=path.resolve() == CATALOG.resolve(),
    )


def _tool_recommend_apis(args: dict[str, Any]) -> dict[str, Any]:
    query = str(args.get("query", "")).strip()
    if not query and args.get("category", "auto") == "auto":
        raise ValueError("Provide either 'query' or a specific 'category'.")
    return recommend(
        query=query,
        category=str(args.get("category", "auto")),
        no_key=bool(args.get("no_key", False)),
        commercial=bool(args.get("commercial", False)),
        no_billing=bool(args.get("no_billing", False)),
        access=str(args.get("access", "any")),
        ranking=str(args.get("ranking", "report")),
    )


def _tool_get_api_guide(args: dict[str, Any]) -> dict[str, Any]:
    provider = str(args.get("provider", "")).strip()
    if not provider:
        raise ValueError("Missing required 'provider' slug (e.g., 'open-meteo').")
    use = args.get("use")
    city = args.get("city")
    values = args.get("values")
    return guide(provider, use=use, values=values, city=city)


def _tool_search_endpoints(args: dict[str, Any]) -> dict[str, Any]:
    query = str(args.get("query", "")).strip()
    if len(query) < 2:
        raise ValueError("'query' must be at least 2 characters.")
    mode = str(args.get("mode", "bm25"))
    k = int(args.get("k", 5))
    k = max(1, min(k, 10))
    service = args.get("service")
    auth = args.get("auth")

    active = _evidence_engine()
    if mode not in active.retriever.modes:
        raise ValueError(f"Unsupported mode '{mode}'. Available: {active.retriever.modes}")
    decision = active.search(query, mode=mode, k=k, service=service, auth=auth, verifier="evidence")
    evidence = decision.answer_hit is not None
    return {
        "status": "supported" if evidence else "insufficient_evidence",
        "mode": mode,
        "evidence": asdict(decision.evidence),
        "answer": decision.answer_hit.endpoint.answer if evidence else (
            "The indexed documentation does not provide strong enough evidence."
        ),
        "recommendations": [
            {**asdict(h.endpoint), "score": round(h.score, 5), "matches": list(h.matches)}
            for h in decision.hits
        ] if evidence else [],
    }


def _tool_list_api_categories(_args: dict[str, Any]) -> dict[str, Any]:
    cats = categories()
    return {"total": len(cats), "categories": cats}


TOOL_REGISTRY: dict[str, tuple[dict[str, Any], Callable[[dict[str, Any]], dict[str, Any]]]] = {
    "recommend_apis": (
        {
            "name": "recommend_apis",
            "description": (
                "Recommend and rank API providers across 50+ categories using documented "
                "free tiers, auth requirements, commercial terms, and MCDM ranking."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Task description, e.g. 'free weather in Bengaluru'"},
                    "category": {"type": "string", "default": "auto", "description": "Category slug or 'auto'"},
                    "no_key": {"type": "boolean", "default": False, "description": "Require zero API key / sign-up"},
                    "commercial": {"type": "boolean", "default": False, "description": "Require commercial use allowed"},
                    "no_billing": {"type": "boolean", "default": False, "description": "Require no credit card / billing"},
                    "access": {
                        "type": "string",
                        "enum": ["any", "public", "free_tier", "sandbox", "self_hosted", "production"],
                        "default": "any",
                    },
                    "ranking": {
                        "type": "string",
                        "enum": ["report", "saw", "topsis"],
                        "default": "report",
                    },
                },
            },
        },
        _tool_recommend_apis,
    ),
    "get_api_guide": (
        {
            "name": "get_api_guide",
            "description": (
                "Get a guided first-request example, required inputs, copyable Python snippet, "
                "and illustrative response for a provider slug."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "provider": {"type": "string", "description": "Provider slug, e.g. 'open-meteo' or 'weatherapi'"},
                    "use": {"type": "string", "description": "Optional operation/use case tag"},
                    "city": {"type": "string", "description": "Optional city hint for weather/geocoding"},
                    "values": {"type": "object", "description": "Optional field overrides for the starter snippet"},
                },
                "required": ["provider"],
            },
        },
        _tool_get_api_guide,
    ),
    "search_endpoints": (
        {
            "name": "search_endpoints",
            "description": (
                "Search documented API endpoints with evidence coverage verification "
                "(checks whether the endpoint matches the requested task and HTTP operation)."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Endpoint search query, e.g. 'look up a book by ISBN'"},
                    "mode": {"type": "string", "enum": ["keyword", "bm25"], "default": "bm25"},
                    "k": {"type": "integer", "minimum": 1, "maximum": 10, "default": 5},
                    "service": {"type": "string", "description": "Optional service filter"},
                    "auth": {"type": "string", "enum": ["None", "Conditional", "Required", "Unknown"]},
                },
                "required": ["query"],
            },
        },
        _tool_search_endpoints,
    ),
    "list_api_categories": (
        {
            "name": "list_api_categories",
            "description": "List all supported API categories and provider counts in API Lens.",
            "inputSchema": {"type": "object", "properties": {}},
        },
        _tool_list_api_categories,
    ),
}

TOOL_DEFINITIONS = [schema for schema, _ in TOOL_REGISTRY.values()]


def _jsonrpc_result(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def handle_mcp_message(payload: dict[str, Any]) -> dict[str, Any] | None:
    """Handle a single MCP JSON-RPC 2.0 request or notification."""
    if not isinstance(payload, dict) or payload.get("jsonrpc") != "2.0":
        return _jsonrpc_error(payload.get("id") if isinstance(payload, dict) else None, -32600, "Invalid Request")

    method = payload.get("method")
    req_id = payload.get("id")
    params = payload.get("params") or {}
    is_notification = "id" not in payload

    if method == "initialize":
        result = {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {}, "resources": {}},
            "serverInfo": SERVER_INFO,
        }
        return None if is_notification else _jsonrpc_result(req_id, result)

    if method == "notifications/initialized":
        return None

    if method == "ping":
        return None if is_notification else _jsonrpc_result(req_id, {})

    if method == "tools/list":
        return None if is_notification else _jsonrpc_result(req_id, {"tools": TOOL_DEFINITIONS})

    if method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if name not in TOOL_REGISTRY:
            return None if is_notification else _jsonrpc_error(req_id, -32602, f"Unknown tool: {name}")
        _, handler = TOOL_REGISTRY[name]
        try:
            output = handler(arguments)
            result = {"content": [{"type": "text", "text": json.dumps(output, indent=2)}], "isError": False}
        except (KeyError, ValueError, TypeError) as exc:
            result = {"content": [{"type": "text", "text": f"Error: {exc}"}], "isError": True}
        return None if is_notification else _jsonrpc_result(req_id, result)

    if method == "resources/list":
        resources = [
            {
                "uri": CATALOG_RESOURCE_URI,
                "name": "API Lens Provider Catalog Summary",
                "description": "Summary of all API categories, provider counts, and MCDM ranking criteria.",
                "mimeType": "application/json",
            }
        ]
        return None if is_notification else _jsonrpc_result(req_id, {"resources": resources})

    if method == "resources/read":
        uri = params.get("uri")
        if uri != CATALOG_RESOURCE_URI:
            return None if is_notification else _jsonrpc_error(req_id, -32602, f"Unknown resource URI: {uri}")
        result = {
            "contents": [
                {
                    "uri": CATALOG_RESOURCE_URI,
                    "mimeType": "application/json",
                    "text": json.dumps(catalog_summary(), indent=2),
                }
            ]
        }
        return None if is_notification else _jsonrpc_result(req_id, result)

    return None if is_notification else _jsonrpc_error(req_id, -32601, f"Method not found: {method}")


def run_stdio() -> None:
    """Run the MCP server over stdin/stdout newline-delimited JSON-RPC."""
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            response = _jsonrpc_error(None, -32700, "Parse error")
        else:
            response = handle_mcp_message(payload)
        if response is not None:
            sys.stdout.write(json.dumps(response) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    run_stdio()
