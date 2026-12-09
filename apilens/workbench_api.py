from dataclasses import asdict
import json
from pathlib import Path
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from typing import Annotated, Literal
from starlette.concurrency import run_in_threadpool

from .contracts import Contract, parse_contracts
from .handoff import build_handoff
from .specdiff import compare_contracts, demo_compare
from .flows import list_flows
from .workbench import indexed, lookup, make_draft

router = APIRouter()
STATIC = Path(__file__).with_name("static")
Value = Annotated[str, Field(max_length=300)] | int | float | bool | None


class DraftInput(BaseModel):
    values: dict[Annotated[str, Field(max_length=120)], Value] = Field(default_factory=dict, max_length=40)


def get_operation(operation: str) -> Contract:
    found = indexed().get(operation)
    if found is None:
        raise HTTPException(404, detail="Operation not in the selected snapshot.")
    return found


@router.get("/workbench", include_in_schema=False)
def page():
    return FileResponse(STATIC / "workbench.html")


@router.get("/api/workbench/operations")
def operations(q: str = Query(default="", max_length=300),
               service: str | None = Query(default=None, max_length=120),
               method: str | None = Query(default=None, pattern=r"^(GET|HEAD|POST|PATCH|PUT|DELETE)$"),
               auth: Literal["None", "Conditional", "Required", "Unknown"] | None = None,
               include_deprecated: bool = True,
               limit: int = Query(default=16, ge=1, le=50)):
    rows = indexed()
    services = sorted({x.service for x in rows.values()})
    if service and service not in services:
        raise HTTPException(422, detail="Service not in the selected snapshot.")
    matches = lookup(rows.values(), q, service, method, auth, include_deprecated)
    return {
        "total_catalog": len(rows),
        "total_matches": len(matches),
        "services": services,
        "operations": [
            {
                "id": x.id, "title": x.title, "service": x.service, "method": x.method,
                "path": x.path, "authentication": x.authentication, "deprecated": x.deprecated,
            }
            for x in matches[:limit]
        ],
    }


@router.get("/api/workbench/operations/{operation}", response_model=Contract)
def operation_detail(operation: str):
    return get_operation(operation)


@router.post("/api/workbench/operations/{operation}/draft")
def request_draft(operation: str, body: DraftInput):
    return asdict(make_draft(get_operation(operation), body.values))


@router.get("/api/workbench/workflows")
def workflows():
    return {"workflows": list_flows(indexed()), "mode": "manual_review_only"}


class HandoffInput(BaseModel):
    payload: str | None = Field(default=None, max_length=100_000)
    selected: int | None = Field(default=None, ge=0, le=10000, strict=True)
    context: dict[Annotated[str, Field(max_length=40)], Annotated[str, Field(max_length=150)]] = Field(default_factory=dict, max_length=2)


@router.post("/api/workbench/workflows/{flow}/handoff")
def workflow_handoff(flow: str, body: HandoffInput):
    contracts = indexed()
    if flow not in {entry["id"] for entry in list_flows(contracts)}:
        raise HTTPException(404, detail="Workflow unavailable.")
    try:
        payload = json.loads(body.payload) if body.payload is not None else None
    except (json.JSONDecodeError, RecursionError):
        raise HTTPException(422, detail="Paste a valid, bounded JSON response.") from None
    if body.payload is not None and payload is None:
        raise HTTPException(422, detail="The pasted response cannot be null.")
    try:
        return asdict(build_handoff(flow, contracts, payload, body.selected, body.context))
    except ValueError as error:
        raise HTTPException(422, detail=str(error)) from None


@router.get("/api/workbench/compare/demo")
def compare_demo():
    return demo_compare()


@router.post("/api/workbench/compare")
async def compare_snapshots(request: Request):
    data = bytearray()
    async for part in request.stream():
        if len(data) + len(part) > 2_000_000:
            raise HTTPException(413, detail="Snapshots must total less than 2 MB.")
        data.extend(part)
    try:
        body = json.loads(data)
        if not isinstance(body, dict) or set(body) != {"before", "after"}:
            raise ValueError("Expected before and after snapshots.")
        left, right = parse_contracts(body["before"]), parse_contracts(body["after"])
        return await run_in_threadpool(compare_contracts, left, right)
    except (ValueError, TypeError, RecursionError):
        # Don't echo an arbitrary local snapshot field or sensitive input.
        raise HTTPException(422, detail="Could not compare the snapshots. Use two API Lens contract JSON exports with unique operations.") from None
