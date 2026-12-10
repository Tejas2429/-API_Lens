# API Lens MCP Server (Model Context Protocol)

API Lens can run as a zero-dependency **Model Context Protocol (MCP)** server so AI coding agents (Claude Code, Cursor, Antigravity, Cline, etc.) can discover, compare, and generate starter code for APIs offline.

## Exposed MCP Tools

| Tool | Purpose |
|---|---|
| `recommend_apis` | Rank providers across 50+ categories with `no_key`, `commercial`, `no_billing`, `access`, and `ranking` (`report`, `saw`, `topsis`) filters |
| `get_api_guide` | Return required fields, a copyable Python starter script, and an illustrative response for a provider |
| `search_endpoints` | Search documented endpoints with evidence coverage verification |
| `list_api_categories` | List all supported API categories and provider counts |

## Exposed MCP Resource

- `apilens://catalog/summary` — JSON summary of categories, provider counts, and MCDM criteria.

## Run over stdio

```powershell
.\.venv\Scripts\python.exe -m apilens.mcp_server
```

Example `mcpServers` config snippet:

```json
{
  "mcpServers": {
    "api-lens": {
      "command": "python",
      "args": ["-m", "apilens.mcp_server"]
    }
  }
}
```

## Run over HTTP (FastAPI)

Start the API Lens server as usual, then send JSON-RPC 2.0 requests to `POST /mcp` or inspect `GET /api/mcp/manifest`.
