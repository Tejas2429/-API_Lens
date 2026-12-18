"""FastAPI boundary. Discovery is offline; the lab can opt in to fixed read-only demos."""
from contextlib import asynccontextmanager
from dataclasses import asdict
from functools import lru_cache
import os
from pathlib import Path
from time import perf_counter
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from .catalog import CATALOG, load_catalog
from .evidence import EvidenceEngine
from .search import SearchEngine
from .workbench import indexed
from .discovery import catalog, categories
from .plan_lab import router as plan_router, lab_catalog
from .provider_api import router as provider_router
from .workbench_api import router as workbench_router
from .mcp_api import router as mcp_router
from .rag import GenerationError, build_messages, check_citations, generate

STATIC = Path(__file__).with_name("static")


@lru_cache(maxsize=1)
def engine() -> EvidenceEngine:
    path = Path(os.environ.get("APILENS_CATALOG", str(CATALOG)))
    return EvidenceEngine(
        SearchEngine(load_catalog(path), semantic=os.environ.get("APILENS_SEMANTIC") == "1"),
        use_profiles=path.resolve() == CATALOG.resolve(),
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    engine()  # Fail at startup if the selected catalog or model cannot load.
    catalog()  # Validate provider entries and category labels.
    categories()
    lab_catalog()
    indexed()  # Validate the configured offline workbench snapshot at startup.
    yield
    engine.cache_clear()
    indexed.cache_clear()


app = FastAPI(title="API Lens", version="7.0.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")
app.include_router(workbench_router)
app.include_router(provider_router)
app.include_router(plan_router)
app.include_router(mcp_router)


class SearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=350)
    mode: Literal["keyword", "bm25", "semantic", "hybrid"] = "bm25"
    verifier: Literal["evidence", "legacy"] = "evidence"
    k: int = Field(default=5, ge=1, le=10)
    service: str | None = Field(default=None, max_length=120)
    auth: Literal["None", "Conditional", "Required", "Unknown"] | None = None

    @field_validator("query", mode="before")
    @classmethod
    def trim(cls, value):
        return value.strip() if isinstance(value, str) else value


class Recommendation(BaseModel):
    id: str
    service: str
    category: str
    auth: str
    method: str
    path: str
    title: str
    answer: str
    url: str
    score: float
    matches: list[str]
    workbench_id: str | None = None


class EvidenceResponse(BaseModel):
    reason: str
    coverage: float
    matched: list[str]
    unmatched: list[str]
    operation: str | None


class SearchResponse(BaseModel):
    status: Literal["supported", "insufficient_evidence"]
    mode: str
    retrieval_ms: float
    answer: str
    recommendations: list[Recommendation]
    verifier: str
    evidence: EvidenceResponse


class AnswerRequest(SearchRequest):
    consent_external: Literal[True]


@app.get("/endpoint-search", include_in_schema=False)
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/health")
def health():
    active = engine().retriever
    return {
        "status": "ok",
        "version": app.version,
        "endpoints": len(active.endpoints),
        "modes": active.modes,
        "services": sorted({e.service for e in active.endpoints}),
    }


@app.post("/api/search", response_model=SearchResponse)
def search(request: SearchRequest):
    active = engine()
    if request.mode not in active.retriever.modes:
        raise HTTPException(422, detail="This mode requires the optional semantic setup.")
    if request.service and request.service not in {e.service for e in active.retriever.endpoints}:
        raise HTTPException(422, detail="Unknown service filter.")
    start = perf_counter()
    decision = active.search(request.query, request.mode, request.k, request.service, request.auth, request.verifier)
    evidence = decision.answer_hit is not None
    elapsed = (perf_counter() - start) * 1000
    contracts_by_route = {(c.service, c.method, c.path): c.id for c in indexed().values()}
    return {
        "status": "supported" if evidence else "insufficient_evidence",
        "mode": request.mode,
        "retrieval_ms": round(elapsed, 3),
        "verifier": request.verifier,
        "evidence": asdict(decision.evidence),
        "answer": decision.answer_hit.endpoint.answer if evidence else
            "The indexed documentation does not provide strong enough evidence. Try a more specific question or clear the filters.",
        "recommendations": [
            {**asdict(h.endpoint), "score": round(h.score, 5), "matches": list(h.matches),
             "workbench_id": contracts_by_route.get((h.endpoint.service, h.endpoint.method, h.endpoint.path))}
            for h in decision.hits
        ] if evidence else [],
    }


@app.post("/api/answer")
def answer(request: AnswerRequest):
    """Explicit opt-in sends the question and retrieved catalog records to Gemini."""
    active = engine()
    if request.mode not in active.retriever.modes:
        raise HTTPException(422, detail="This mode requires the optional semantic setup.")
    if request.service and request.service not in {e.service for e in active.retriever.endpoints}:
        raise HTTPException(422, detail="Unknown service filter.")
    start = perf_counter()
    decision = active.search(request.query, request.mode, request.k, request.service, request.auth, request.verifier)
    retrieval_ms = round((perf_counter() - start) * 1000, 3)
    if not decision.answer_hit:
        return {"status": "insufficient_evidence", "answer": "The catalog does not contain enough evidence to answer this question.",
                "sources": [], "retrieval_ms": retrieval_ms}
    hits = list(decision.hits)
    try:
        generated = generate(build_messages(request.query, hits))
        cited = check_citations(generated, hits)
    except GenerationError as error:
        raise HTTPException(502, detail=str(error)) from None
    return {"status": "generated", "answer": generated, "retrieval_ms": retrieval_ms,
            "sources": [{"id": h.endpoint.id, "title": h.endpoint.title,
                         "service": h.endpoint.service, "method": h.endpoint.method,
                         "path": h.endpoint.path, "excerpt": h.endpoint.answer,
                         "url": h.endpoint.url} for h in hits if h.endpoint.id in cited],
            "notice": "Citation labels were checked; factual support was not automatically verified."}
