"""Extract a bounded, inspectable catalog from a local OpenAPI 3 JSON snapshot."""
from hashlib import sha256
import json
from pathlib import Path
import re
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field
from .catalog import Endpoint, ROOT, METHODS, valid_url

CONTRACTS = ROOT / "data" / "contracts.json"
MAX_SPEC_BYTES = 24 * 1024 * 1024
PATH_VAR = re.compile(r"\{([^{}]+)\}")
IDENTIFIER = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,110})\Z")


class Source(BaseModel):
    provider: str
    version: str
    url: str
    retrieved_on: str
    sha256: str
    kind: Literal["openapi", "reviewed_docs"]


class Parameter(BaseModel):
    name: str
    location: Literal["path", "query", "header", "cookie"]
    type: str = "unknown"
    required: bool = False
    description: str = ""
    choices: list[str | int | float | bool] = Field(default_factory=list)
    minimum: float | None = None
    maximum: float | None = None
    min_length: int | None = None
    max_length: int | None = None
    exclusive_min: bool = False
    exclusive_max: bool = False
    scalar: bool = False


class Contract(BaseModel):
    id: str
    operation_id: str
    service: str
    title: str
    description: str = ""
    method: str
    path: str
    base_url: str | None
    docs_url: str
    source: Source
    authentication: Literal["None", "Conditional", "Required", "Unknown"]
    auth_schemes: list[str] = Field(default_factory=list)
    deprecated: bool = False
    request_body: bool = False
    issues: list[str] = Field(default_factory=list)
    parameters: list[Parameter] = Field(default_factory=list)

    def endpoint(self) -> Endpoint:
        return Endpoint(self.id, self.service, "Spec workbench", self.authentication,
                        self.method, self.path, self.title,
                        self.description or self.title, self.docs_url)


def text(value, limit=240) -> str:
    return " ".join(value.split())[:limit] if isinstance(value, str) else ""


def obj(value) -> dict:
    return value if isinstance(value, dict) else {}


def base_address(value) -> str | None:
    if not isinstance(value, str) or any(c in value for c in "{}\\") or not valid_url(value):
        return None
    parts = urlsplit(value)
    if (parts.query or parts.fragment or not parts.netloc or "%" in parts.netloc or
            not re.fullmatch(r"[A-Za-z0-9.-]+(?::[0-9]{1,5})?", parts.netloc)):
        return None
    return value.rstrip("/")


def ref_node(value, spec: dict) -> dict | None:
    """Resolve JSON pointers in this document only; never load external files or URLs."""
    visited = set()
    for _ in range(24):
        if not isinstance(value, dict):
            return None
        if "$ref" not in value:
            return value
        ref = value.get("$ref")
        if not isinstance(ref, str) or not ref.startswith("#/") or ref in visited:
            return None
        visited.add(ref)
        value = spec
        for part in ref[2:].split("/"):
            if not isinstance(value, dict):
                return None
            value = value.get(part.replace("~1", "/").replace("~0", "~"))
    return None


def security(spec: dict, operation: dict) -> tuple[str, list[str]]:
    rule = operation.get("security", spec.get("security"))
    if rule == []:
        return "None", []
    if not isinstance(rule, list) or not rule or not all(isinstance(r, dict) for r in rule):
        return "Unknown", []
    names = sorted({x for combination in rule for x in combination})
    return ("Conditional" if {} in rule else "Required"), names


def parameter(raw, spec: dict) -> Parameter | None:
    record = ref_node(raw, spec)
    if not record:
        return None
    loc, name = record.get("in"), record.get("name")
    if loc not in {"query", "path", "header", "cookie"} or not isinstance(name, str) or not name:
        return None
    shape = ref_node(record.get("schema"), spec) or {}
    kind = shape.get("type")
    kind = kind if isinstance(kind, str) else "unknown"
    default_style = "form" if loc == "query" else "simple"
    choices = shape.get("enum")
    if not isinstance(choices, list) or not all(type(x) in {str, int, float, bool} for x in choices):
        choices = []
    min_length, max_length = shape.get("minLength"), shape.get("maxLength")
    mn, mx = shape.get("minimum"), shape.get("maximum")
    emn, emx = shape.get("exclusiveMinimum"), shape.get("exclusiveMaximum")
    emn_flag, emx_flag = emn is True, emx is True
    # 3.0 uses booleans next to bounds; 3.1 can use a numeric exclusive bound.
    if type(emn) in {int, float} and (type(mn) not in {int, float} or emn >= mn):
        mn, emn_flag = emn, True
    if type(emx) in {int, float} and (type(mx) not in {int, float} or emx <= mx):
        mx, emx_flag = emx, True
    return Parameter(
        name=name, location=loc, type=kind, required=loc == "path" or record.get("required") is True,
        description=text(record.get("description"), 190), choices=choices,
        minimum=mn if type(mn) in {int, float} else None,
        maximum=mx if type(mx) in {int, float} else None,
        exclusive_min=emn_flag, exclusive_max=emx_flag,
        min_length=min_length if type(min_length) is int and min_length >= 0 else None,
        max_length=max_length if type(max_length) is int else None,
        scalar=(
            loc in {"path", "query"} and kind in {"string", "integer", "number", "boolean"}
            and record.get("style", default_style) == default_style
            and record.get("allowReserved") is not True
            and not ("content" in record or any(
                flag in shape for flag in ("anyOf", "oneOf", "allOf", "not", "if", "const")
            ))
        ),
    )


def extract(spec: dict, source: Source, docs_url: str, prefix: str,
            select: set[str] | None = None) -> list[Contract]:
    if not IDENTIFIER.fullmatch(prefix):
        raise ValueError("Catalog prefix must be lowercase letters, digits and hyphens.")
    if not valid_url(docs_url) or not valid_url(source.url):
        raise ValueError("Documentation and source URLs must use HTTPS.")
    if not isinstance(spec, dict) or not str(spec.get("openapi", "")).startswith(("3.0.", "3.1.")):
        raise ValueError("Expected an OpenAPI 3.0 or 3.1 JSON document.")
    rows = []
    for route, raw in sorted(obj(spec.get("paths")).items()):
        path_item = ref_node(raw, spec) or {}
        if not route.startswith("/") or route.startswith("//") or any(c in route for c in "?#\\"):
            continue
        for method, operation in sorted(path_item.items()):
            if method.upper() not in METHODS or not isinstance(operation, dict):
                continue
            raw_id = text(operation.get("operationId"), 140) or (method + "-" + route)
            if select is not None and raw_id not in select:
                continue
            stable = re.sub(r"[^a-z0-9]+", "-", raw_id.lower()).strip("-")
            if not stable:
                continue
            if len(stable) > 75:
                stable = stable[:60] + "-" + sha256(raw_id.encode()).hexdigest()[:12]
            issue_list = []
            seen = {}
            for collection in (path_item.get("parameters", []), operation.get("parameters", [])):
                if not isinstance(collection, list):
                    issue_list.append("Unsupported parameters list")
                    continue
                for item in collection:
                    parsed = parameter(item, spec)
                    if parsed is None:
                        issue_list.append("At least one parameter is unresolved")
                        continue
                    # Operation-level parameters override the matching path-level declaration.
                    seen[(parsed.location, parsed.name)] = parsed
            server_list = operation.get("servers", path_item.get("servers", spec.get("servers", [])))
            server_list = server_list if isinstance(server_list, list) else []
            base = base_address(obj(server_list[0]).get("url")) if server_list else None
            if not base:
                issue_list.append("No fixed HTTPS server URL in the selected specification")
            doc = obj(operation.get("externalDocs")).get("url")
            doc = doc if isinstance(doc, str) and valid_url(doc) else docs_url
            auth, schemes = security(spec, operation)
            rows.append(Contract(
                id=f"{prefix}-{stable}", operation_id=raw_id, service=source.provider,
                title=text(operation.get("summary")) or f"{method.upper()} {route}",
                description=text(operation.get("description"), 360),
                method=method.upper(), path=route, base_url=base, docs_url=doc, source=source,
                parameters=list(seen.values()), authentication=auth, auth_schemes=schemes,
                deprecated=operation.get("deprecated") is True,
                request_body="requestBody" in operation, issues=list(dict.fromkeys(issue_list)),
            ))
    if select is not None and select != {row.operation_id for row in rows}:
        raise ValueError(f"Selected operations not found: {sorted(select - {row.operation_id for row in rows})}")
    return checked(rows)


def checked(rows: list[Contract]) -> list[Contract]:
    ids = set()
    for row in rows:
        p = row.path
        if (not IDENTIFIER.fullmatch(row.id) or row.id in ids or row.method not in METHODS
                or not p.startswith("/") or p.startswith("//")
                or any(c in p for c in "?#\\") or any(c.isspace() for c in p)
                or any(x in {".", ".."} for x in p.split("/"))
                or not valid_url(row.docs_url) or not valid_url(row.source.url)
                or (row.base_url is not None and base_address(row.base_url) != row.base_url)):
            raise ValueError(f"Invalid or duplicate contract: {row.id}")
        ids.add(row.id)
    if not rows:
        raise ValueError("No supported operations found")
    return rows


def parse_contracts(data: dict) -> list[Contract]:
    if not isinstance(data, dict) or data.get("format") != 1 or not isinstance(data.get("operations"), list):
        raise ValueError("Contract catalog format is not supported")
    if len(data["operations"]) > 1500:
        raise ValueError("Catalog exceeds 1,500 operations")
    return checked([Contract.model_validate(row) for row in data["operations"]])


def load_contracts(path: Path = CONTRACTS) -> list[Contract]:
    return parse_contracts(json.loads(path.read_text(encoding="utf-8")))


def write_contracts(path: Path, rows: list[Contract]) -> None:
    checked(rows)
    payload = {"format": 1, "operations": [row.model_dump() for row in sorted(rows, key=lambda x: x.id)]}
    with path.open("x", encoding="utf-8") as file:
        json.dump(payload, file, ensure_ascii=False, indent=2)
        file.write("\n")
