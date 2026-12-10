"""FastAPI router exposing API Lens over HTTP MCP (JSON-RPC 2.0) and a manifest."""
from typing import Any

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from .mcp_server import PROTOCOL_VERSION, SERVER_INFO, TOOL_DEFINITIONS, handle_mcp_message

router = APIRouter()


@router.post("/mcp")
async def mcp_http_endpoint(request: Request) -> Response:
    """Handle MCP JSON-RPC 2.0 requests over HTTP."""
    try:
        payload: Any = await request.json()
    except Exception:
        return JSONResponse(
            {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}},
            status_code=400,
        )

    reply = handle_mcp_message(payload)
    if reply is None:
        return Response(status_code=204)
    return JSONResponse(reply)


@router.get("/api/mcp/manifest")
def mcp_manifest() -> dict[str, Any]:
    """Return MCP server metadata, tool schemas, and client config snippets."""
    return {
        "server": SERVER_INFO,
        "protocolVersion": PROTOCOL_VERSION,
        "transport": {
            "stdio": {"command": "python", "args": ["-m", "apilens.mcp_server"]},
            "http": {"endpoint": "/mcp", "method": "POST"},
        },
        "mcpServers": {
            "api-lens": {
                "command": "python",
                "args": ["-m", "apilens.mcp_server"],
            }
        },
        "tools": TOOL_DEFINITIONS,
    }
