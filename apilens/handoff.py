"""Validate explicit workflow handoffs from synthetic or user-supplied JSON."""
from dataclasses import asdict, dataclass
from pathlib import Path
import json

from .contracts import ROOT, Contract
from .workbench import make_draft

EXAMPLES = ROOT / "data" / "examples"


@dataclass(frozen=True)
class Handoff:
    operation: str
    values: dict
    synthetic: bool
    draft: dict


# Fixed paths, never user-provided expressions or URIs.
RECIPES = {
    "city-to-forecast": ("meteo-forecast", "results", {"query.latitude": ("latitude",), "query.longitude": ("longitude",)}, ()),
    "repo-to-pr-files": ("ghspec-pulls-list-files", "", {"path.pull_number": ("number",)}, ("path.owner", "path.repo")),
    "us-point-to-forecast": ("nws-gridpoint-forecast", None, {"path.wfo": ("properties", "gridId"),
        "path.x": ("properties", "gridX"), "path.y": ("properties", "gridY")}, ()),
}


def read_field(payload: object, path: tuple[str, ...]) -> object:
    for key in path:
        if not isinstance(payload, dict) or key not in payload:
            raise ValueError("Response is missing " + ".".join(path) + ".")
        payload = payload[key]
    return payload


def build_handoff(flow: str, contracts: dict[str, Contract], payload: object, selected: int | None,
                  context: dict[str, str] | None = None) -> Handoff:
    recipe = RECIPES.get(flow)
    if recipe is None:
        raise ValueError("Unknown workflow.")
    destination, collection, bindings, expected_context = recipe
    if destination not in contracts:
        raise ValueError("The target operation is missing in the local snapshot.")
    synthetic = payload is None
    if synthetic:
        sample = json.loads((EXAMPLES / (flow + ".json")).read_text(encoding="utf-8"))
        payload = sample["response"]
        context = {**sample.get("context", {}), **(context or {})}
    context = context or {}
    if set(context) - set(expected_context):
        raise ValueError("Only the displayed workflow context fields are accepted.")
    if collection is not None:
        items = read_field(payload, (collection,)) if collection else payload
        if not isinstance(items, list) or not items:
            raise ValueError("No results to select. Check the preceding response.")
        if selected is None:
            if len(items) > 1:
                raise ValueError("More than one result. Enter its zero-based index explicitly.")
            selected = 0
        if type(selected) is not int or not 0 <= selected < len(items):
            raise ValueError("Result index is out of range.")
        payload = items[selected]
    values = dict(context)
    for target, path in bindings.items():
        value = read_field(payload, path)
        # Nulls and type coercion from arbitrary provider text are not accepted.
        if target in {"path.pull_number", "path.x", "path.y"} and type(value) is not int:
            raise ValueError("Expected an integer for " + ".".join(path) + ".")
        if target in {"query.latitude", "query.longitude"} and type(value) not in {int, float}:
            raise ValueError("Expected a number for " + ".".join(path) + ".")
        if target == "path.wfo" and (not isinstance(value, str) or not value.strip()):
            raise ValueError("Expected a non-empty grid identifier.")
        values[target] = value
    if flow == "city-to-forecast":
        # A useful starting variable, previewed and editable before any request.
        values["query.hourly"] = "temperature_2m"
    if flow == "repo-to-pr-files" and values["path.pull_number"] <= 0:
        raise ValueError("Pull request number must be positive.")
    result = make_draft(contracts[destination], values)
    if result.status != "draft":
        why = [*result.errors, *result.notes, *("Missing: " + f for f in result.missing)]
        raise ValueError("Cannot validate the handoff. " + " ".join(why))
    return Handoff(destination, values, synthetic, asdict(result))
