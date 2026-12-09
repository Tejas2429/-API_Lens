"""Offline planning only: inspect contracts and draft, never send a request."""
from dataclasses import dataclass
from functools import lru_cache
import math
import os
from pathlib import Path
import re
import shlex
from urllib.parse import quote, urlencode

from .contracts import CONTRACTS, Contract, Parameter, PATH_VAR, load_contracts
from .search import tokens


@dataclass(frozen=True)
class Draft:
    status: str
    missing: tuple[str, ...] = ()
    errors: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()
    url: str | None = None
    curl: str | None = None
    powershell: str | None = None


NO_WRITE = "Request drafts support only GET and HEAD. Use the official reference for this operation."


def serialize_value(parameter: Parameter, value) -> str:
    if not parameter.scalar:
        raise ValueError("this parameter is not supported by the scalar draft builder")
    kind = parameter.type
    if kind == "boolean":
        if type(value) is bool:
            converted = value
        elif isinstance(value, str) and value in {"true", "false"}:
            converted = value == "true"
        else:
            raise ValueError("enter true or false")
        output = str(converted).lower()
    elif kind in {"integer", "number"}:
        if isinstance(value, bool):
            raise ValueError(f"enter a valid {kind}")
        if kind == "integer":
            if not re.fullmatch(r"-?[0-9]{1,18}", str(value)):
                raise ValueError("enter an integer (up to 18 digits)")
            converted = int(value)
        else:
            try:
                converted = float(value)
            except (TypeError, ValueError, OverflowError):
                raise ValueError("enter a finite number") from None
            if not math.isfinite(converted):
                raise ValueError("enter a finite number")
        if parameter.minimum is not None and (converted < parameter.minimum or parameter.exclusive_min and converted == parameter.minimum):
            raise ValueError(f"must be {'greater than' if parameter.exclusive_min else 'at least'} {parameter.minimum:g}")
        if parameter.maximum is not None and (converted > parameter.maximum or parameter.exclusive_max and converted == parameter.maximum):
            raise ValueError(f"must be {'less than' if parameter.exclusive_max else 'at most'} {parameter.maximum:g}")
        output = str(converted)
    else:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("enter a non-empty value")
        if any(ord(c) < 32 or ord(c) == 127 for c in value):
            raise ValueError("control characters are not allowed")
        if parameter.min_length is not None and len(value) < parameter.min_length:
            raise ValueError(f"minimum length is {parameter.min_length}")
        if len(value) > min(parameter.max_length if parameter.max_length is not None else 300, 300):
            raise ValueError("value exceeds the allowed length")
        if parameter.location == "path" and (value in {".", ".."} or any(x in value for x in "/\\%")):
            raise ValueError("provide one path segment; encoded or nested paths are not supported")
        converted = output = value
    if parameter.choices and not any(type(converted) is type(c) and converted == c or
                                     type(converted) in {float, int} and type(c) in {float, int} and converted == c
                                     for c in parameter.choices):
        raise ValueError("value is not among the documented choices")
    return output


def sensitive_parameter(name: str) -> bool:
    simple = re.sub("[^a-z0-9]", "", name.lower())
    return any(secret in simple for secret in ("apikey", "accesstoken", "clientsecret", "password", "securitytoken")) or simple in {"authorization", "token", "secret"}


def make_draft(contract: Contract, values: dict) -> Draft:
    if contract.method not in {"GET", "HEAD"} or contract.request_body:
        return Draft("unsupported", notes=(NO_WRITE,))
    if not contract.base_url or contract.issues:
        return Draft("unsupported", notes=tuple(contract.issues) or ("No fixed HTTPS server is documented.",))
    params = {f"{p.location}.{p.name}": p for p in contract.parameters}
    missing = tuple(sorted(
        k for k, p in params.items() if p.required and p.location in {"path", "query"}
        and values.get(k) in (None, "")
    ))
    unsupported = tuple(k for k, p in params.items() if p.required and (not p.scalar or sensitive_parameter(p.name)))
    if unsupported:
        return Draft("unsupported", notes=("Required non-scalar fields must be filled using the official reference: " + ", ".join(unsupported),))
    errors = []
    if set(values) - params.keys():
        # Never reflect an arbitrary unknown key (which could be a secret).
        errors.append("One or more fields are not documented for this operation.")
    encoded = {}
    for key, p in params.items():
        value = values.get(key)
        if value in (None, ""):
            continue
        if sensitive_parameter(p.name):
            errors.append("Credentials are not accepted by the request draft builder.")
            continue
        try:
            encoded[key] = serialize_value(p, value)
        except ValueError as error:
            errors.append(f"{p.name}: {error}")
    if errors or missing:
        return Draft("incomplete", missing=missing, errors=tuple(errors))
    declared = {p.name for p in contract.parameters if p.location == "path"}
    if set(PATH_VAR.findall(contract.path)) != declared:
        return Draft("unsupported", notes=("Path variables do not match documented parameters.",))
    path = PATH_VAR.sub(lambda m: quote(encoded[f"path.{m.group(1)}"], safe=""), contract.path)
    params_q = sorted((key[6:], value) for key, value in encoded.items() if key.startswith("query."))
    url = contract.base_url + path + ("?" + urlencode(params_q) if params_q else "")
    # Commands are inert text, never sent to a shell or network by API Lens.
    curl = f"curl --globoff --request {contract.method} {shlex.quote(url)}"
    ps = f"Invoke-RestMethod -Method {contract.method} -Uri '" + url.replace("'", "''") + "'"
    notes = ["Draft only. Review the provider documentation before using it."]
    if contract.authentication != "None":
        notes.append(f"Auth: {contract.authentication.lower()}. No credentials are included. Check access, required headers and usage terms.")
    if contract.service == "US National Weather Service":
        notes.append("NWS documents a User-Agent that identifies your application and contact. Add it before using the draft.")
    if contract.deprecated:
        notes.append("This operation is marked deprecated in the source specification.")
    return Draft("draft", notes=tuple(notes), url=url, curl=curl, powershell=ps)


@lru_cache(maxsize=1)
def indexed() -> dict[str, Contract]:
    raw_path = os.getenv("APILENS_CONTRACTS")
    path = Path(raw_path) if raw_path else CONTRACTS
    return {op.id: op for op in load_contracts(path)}


GENERIC = set("find want some help need return get information api use many who keyword keywords by display".split())
SYN = {"opened": "open", "changed": "change", "changes": "change", "pulls": "pull",
       "requests": "request", "pr": "pull", "prs": "pull", "repositories": "repository",
       "repos": "repository", "repo": "repository", "alerts": "alert", "warn": "alert",
       "coordinates": "coordinate", "latitude": "coordinate", "longitude": "coordinate",
       "commits": "commit", "follows": "follower", "followers": "follower",
       "definitions": "glossary", "definition": "glossary", "username": "user", "states": "state", "locations": "location"}


def lookup(rows, query: str, service: str | None = None, method: str | None = None,
           auth: str | None = None, include_deprecated: bool = True):
    pool = [
        x for x in rows if (not service or x.service == service)
        and (not method or x.method == method)
        and (auth is None or x.authentication == auth)
        and (include_deprecated or not x.deprecated)
    ]
    if not query.strip():
        return sorted(pool, key=lambda x: (x.deprecated, x.service, x.title, x.id))
    rank_words = lambda s: {SYN.get(t, t) for t in tokens(s, normalize=True)} - GENERIC
    request = rank_words(query)
    scored = []
    exact = query.strip().casefold()
    providers = {x.service for x in pool if re.search(r"\b" + re.escape(x.service.casefold()) + r"\b", exact)}
    intent = next((verb for verb in ("count", "search", "list") if verb in request), None)
    for x in pool:
        if providers and x.service not in providers:
            continue
        if exact in {x.operation_id.casefold(), x.path.casefold(), f"{x.method} {x.path}".casefold()}:
            scored.append((999, x))
            continue
        core = (request - rank_words(x.service)) - {"count", "search", "list"}
        title = rank_words(x.title)
        route = rank_words(x.operation_id + " " + x.path)
        other = rank_words(x.description)
        matched = core & (title | route | other)
        if not matched or len(matched) < min(2, len(core)) or len(matched) / len(core) < 0.4:
            continue
        hits = 4 * len(core & title) + 2 * len(core & route) + len(core & other)
        hits += 5 if intent and intent in title else 0
        scored.append((hits - int(x.deprecated), x))
    return [x for _, x in sorted(scored, key=lambda pair: (-pair[0], pair[1].title, pair[1].id))]
