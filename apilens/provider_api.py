from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .discovery import catalog_summary, guide, recommend

router = APIRouter()
STATIC = Path(__file__).with_name("static")


class RecommendationInput(BaseModel):
    query: str = Field(default="", max_length=300)
    category: str = Field(default="auto", max_length=60)
    no_key: bool = False
    commercial: bool = False
    no_billing: bool = False
    access: Literal["any","public","free_tier","sandbox","self_hosted","production"] = "any"
    ranking: Literal["report","saw","topsis"] = "report"
    weights: dict[str, Annotated[float, Field(ge=0, le=100, allow_inf_nan=False)]] | None = Field(default=None, max_length=5)


class GuideInput(BaseModel):
    use: str | None = Field(default=None, max_length=20)
    city: str | None = Field(default=None, max_length=80)
    values: dict[Annotated[str, Field(max_length=25)], Annotated[str, Field(max_length=350)]] = Field(max_length=8)


@router.get("/", include_in_schema=False)
def provider_home():
    return FileResponse(STATIC / "providers.html")


@router.get("/api/providers/catalog")
def provider_catalog():
    return catalog_summary()


@router.post("/api/providers/recommend")
def recommend_providers(body: RecommendationInput):
    try:
        return recommend(**body.model_dump())
    except ValueError as error:
        raise HTTPException(422, str(error)) from None


@router.get("/api/providers/{provider}/guide")
def provider_guide(provider: str, use: str | None = Query(default=None, max_length=20),
                   city: str | None = Query(default=None, max_length=80)):
    try:
        return guide(provider, use, city=city)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    except KeyError:
        raise HTTPException(404, "No starter for that provider and operation.") from None


@router.post("/api/providers/{provider}/guide")
def edit_provider_guide(provider: str, body: GuideInput):
    try:
        return guide(provider, body.use, body.values, city=body.city)
    except KeyError:
        raise HTTPException(404, "No starter for that provider and operation.") from None
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
