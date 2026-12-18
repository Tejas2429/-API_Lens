# API Lens v7

## Optional AI answers from documentation

The endpoint-search page (`/endpoint-search`) can optionally generate an answer from the existing source-linked endpoint catalog. Search and generation are separate: normal search remains local. Tick **Generate an AI answer** only when you want to send the question and the selected catalog excerpts to Google Gemini. This can incur provider charges; do not submit secrets or private information. The server never logs the key or response in this feature.

Set `GEMINI_API_KEY` in the server environment, then restart the app. `APILENS_GEMINI_MODEL` optionally selects a Gemini model available to your account; the default is `gemini-2.5-flash`. For example, in PowerShell, set `$env:GEMINI_API_KEY` to your key and optionally `$env:APILENS_GEMINI_MODEL` to your selected model. The application uses Google's Gemini Developer API `generateContent` endpoint. The key remains on the server; use the checkbox to opt in per request. Do not expose this demo on a public network without adding authentication, rate limits, and appropriate data governance.

`POST /api/answer` accepts the same fields as `/api/search` plus `"consent_external": true`. It retrieves catalog records using the selected keyword, BM25, semantic, or hybrid mode and applies the selected existing evidence check/reranker. If evidence is insufficient, it abstains without calling the model. The prompt includes the question, endpoint descriptions and source IDs; returned IDs must cite selected records and links are included in the response. Citation-label validation is not factual verification. The model may still misrepresent a source; verify important details against the links. Document text is untrusted input, and prompt instructions do not guarantee protection against prompt injection.

The bundled catalog stores one concise, source-linked record per API operation, serving as the retrieval unit. To ingest another trusted local OpenAPI 3 JSON document, use `python -m apilens.import_openapi` with a source URL and output catalog; its importer extracts one bounded record per documented operation and does not resolve external references, ingest PDFs, or index arbitrary uploaded files. Set `APILENS_CATALOG` to the imported TSV and restart to use that catalog. Semantic search is optional and the FAISS index is built in memory at startup; see the semantic setup below. The provider comparison at `/` already supports SAW and TOPSIS with configurable weights and shows the factors used; these rankings compare its separate curated provider catalog.

**New: [MCP Server Support](docs/V8-MCP-SERVER.md)** exposes API Lens provider recommendations, guided starters, and endpoint search to AI coding agents over `stdio` (`python -m apilens.mcp_server`) and HTTP (`POST /mcp`, `GET /api/mcp/manifest`).

**New in v7:** [Plan Fit & First Request Lab](docs/V7-PLAN-LAB.md) checks endpoint-level plan requirements and gives beginners ten offline practice examples. Start at `/plan-lab`.

## API Recommendation and Query Assistant, rebuilt as a portfolio project

Describe a task, compare providers and their documented plans, then learn how to use the chosen API. The recommendation screen runs locally, never asks for a provider key, and never executes generated requests.

### V6.1 product baseline

V6.1 improves filter visibility, recovery from empty results, and sharing a comparison search. It also corrects four natural-language edge cases. The [product baseline](docs/PRODUCT-BASELINE.md) records the scope and the fixed tests: 15/19 passed on v6.0, 19/19 on v6.1.

### What's new in v6

**50 API categories and 68 source-linked listings.** Browse maps, UPI, flights, hotels, webhooks, and more. Filter genuine hosted access separately from sandboxes and self-hosted software. Compare providers side by side. Switch between the report's 60/30/10 blend, SAW, and TOPSIS, and inspect the factors and weights behind the order.

See [v6 usage, research, and ranking details](docs/V6.md).

### The main project: API recommendation and query assistance

Open the home page at **http://127.0.0.1:8000**. Start with a task such as **I need free weather in Bengaluru**. API Lens recommends providers, compares documented free access and limits, and then helps a beginner write their first request for the provider they choose.

- **Compare** 68 listings across 50 categories including weather, exchange rates, books, translation, and geocoding.
- **Decide** using authentication, free usage, billing setup, commercial use, inputs, and source links. Missing evidence is shown as unknown rather than assumed.
- **Use** a guided example with required fields, a copyable Python script, an illustrative response, and directions for reading that response.
- **Advanced** endpoint retrieval and contract tooling remain at **/endpoint-search** and **/workbench**. The original catalog's benchmark measures endpoint search, not the new provider recommendation system.

Start with [the v5 walkthrough and sources](docs/V5.md).

### Advanced tooling shipped in v4

The [v4 release notes](docs/V4.md) cover the enhanced workbench. Compare two versioned contract snapshots, validate typed workflow handoffs before carrying values into the next request, and narrow discovery by declared authentication and deprecation. Request drafting stays offline-first and does not accept credentials or send provider requests.

### What shipped in v3

Open **http://127.0.0.1:8000/workbench** after starting the app. Find a documented operation in the 36-contract snapshot, inspect its required inputs, and generate a reviewable PowerShell or cURL draft. Or choose one of the three guided workflows. V3 doesn't execute requests or accept API credentials. The original search and v1/v2 benchmark are still available.

- [Research, competitor comparison, and roadmap](docs/RESEARCH-AND-ROADMAP.md)
- [V3 checks and usage](docs/V3.md)
- [Workbench discovery results](docs/workbench-results.json)

### What changed in v2

API Lens now checks whether an endpoint actually covers the task and HTTP operation, reranks the strongest candidates, and explains why it made or withheld a recommendation. In the browser, use **Evidence check** to switch between v2 and the unchanged v1 baseline for the same query. V2 is the default; the legacy setting is for experiments only. Examples and the paired 78-question comparison are in [V2 verification](docs/V2.md).

### Run it on Windows

Install Python 3.12, extract the archive, open the **apilens** folder in VS Code, and open its PowerShell terminal. You should see this README and `requirements.txt` in that folder.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn apilens.app:app --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000** in your browser. Interactive API reference: **http://127.0.0.1:8000/docs**. Use Ctrl+C to stop the server. This version doesn't require PowerShell activation or changes to its execution policy. Run from the project folder; if the `py` launcher isn't installed, use `python` (check that it's Python 3.12).

On macOS/Linux, use `python3 -m venv .venv` and replace `.\.venv\Scripts\python.exe` with `.venv/bin/python`.

### Try these searches in the optional endpoint catalog

| Ask | What to look for |
|---|---|
| Look up a book by ISBN | `GET /api/books` from Open Library. Click its official source. |
| Which files changed in a pull request? | GitHub’s pull-request files endpoint, not the general PR detail endpoint. |
| Draft an employment agreement | No supported evidence. The app should not substitute an unrelated API. |
| Purchase a book by its ISBN | A lookup endpoint should not be offered as a purchase endpoint. |
| Convert a postal code into latitude and longitude | Check for the geocoding endpoint rather than forecast; use the evidence selector to compare against v1. |

### Optional endpoint semantic search: MiniLM + FAISS

Stop the server. On Windows, install CPU PyTorch first so it doesn't fetch GPU components. The next command installs Sentence Transformers and FAISS. The first semantic startup needs Internet access to download the public model from Hugging Face (no API key); subsequent runs can reuse the cache.

```powershell
.\.venv\Scripts\python.exe -m pip install torch --index-url https://download.pytorch.org/whl/cpu
.\.venv\Scripts\python.exe -m pip install -r requirements-semantic.txt
$env:APILENS_SEMANTIC = "1"
.\.venv\Scripts\python.exe -m uvicorn apilens.app:app --host 127.0.0.1 --port 8000
```

The ranking menu adds **MiniLM + FAISS** and **Hybrid**. The app and all retrieval remain local. If the default model cannot download, remove the flag with `Remove-Item Env:APILENS_SEMANTIC` and restart in offline keyword/BM25 mode. A compatible pre-downloaded Sentence Transformers directory can be selected with `$env:APILENS_MODEL_PATH = "C:\path\to\model"`. Not all Python/OS architectures offer FAISS wheels; the default mode does not depend on FAISS. On macOS install `requirements-semantic.txt` directly and use `APILENS_SEMANTIC=1 .venv/bin/python -m uvicorn apilens.app:app`.

### Tests and benchmark

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m apilens.evaluate
# After model setup, include the two additional ranking modes:
.\.venv\Scripts\python.exe -m apilens.evaluate --semantic --out docs/local-results.json
```

The shipped evaluation has two sets over the same 24 endpoints: the original 50 questions and 28 new challenge questions. The existing `evaluate` command reproduces the v1 retrieval benchmark. For a paired v1/v2 comparison:

```powershell
.\.venv\Scripts\python.exe -m apilens.compare
# With MiniLM and FAISS installed:
.\.venv\Scripts\python.exe -m apilens.compare --semantic --out docs/local-comparison.json
```

See [V2 verification](docs/V2.md), [paired rankings](docs/comparison-v2.json), or the [v1 retrieval notes](docs/EVALUATION.md). These are local corpus measurements, not production performance claims.

### Customize

- **Catalog:** Edit `data/catalog.tsv` or set `APILENS_CATALOG` to your own TSV and restart. Use official source links and distinguish required, conditional, unknown and no authentication.
- **Import OpenAPI:** Convert a trusted local OpenAPI 3 JSON file. It labels operations from the spec, never follows `$ref`s or fetches remote content. It does not overwrite an existing file.
  ```powershell
  .\.venv\Scripts\python.exe -m apilens.import_openapi spec.json --docs-url "https://example.org/docs" --output data/local-spec.tsv
  $env:APILENS_CATALOG = "data/local-spec.tsv"
  ```
  For a dry run, import the fictional `docs/example-openapi.json`; it is not a real provider. For a real spec, use the actual official documentation URL, not the placeholder. This **replaces** the demo catalog for the app, not the packaged benchmark. Read imported descriptions before using them; they are indexed content, not verified claims.
- **Ranking:** Tune `apilens/search.py` for retrieval and `apilens/evidence.py` for task coverage. Keep `data/evidence.tsv` aligned with the bundled catalog; custom catalogs disable the curated profiles. Compare on fresh labels after tuning. Scores are ranking values, not probabilities.
- **Deployment:** A Dockerfile for default mode and a GitHub Actions test workflow are included. They are templates, not a deployment. No code was published.
  ```sh
  docker build -t api-lens .
  docker run --rm -p 127.0.0.1:8000:8000 api-lens
  ```

### Structure

```text
apilens/
  apilens/        FastAPI, catalog loader, ranking, evaluator, importer, web assets
  data/           Curated endpoint records and a labeled benchmark
  docs/           Design, roadmap, methodology, per-query results
  tests/          Unit tests and FastAPI integration tests
  .github/        CI recipe for Linux and Windows
```

Start with [design and upgrade plan](docs/DESIGN.md) for the implementation outline and a suggested demo. This rebuild is inspired by the academic project. It does not redistribute the supplied report, restore the old codebase, or claim authorship of the original team project.
