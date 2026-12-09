"""Convert a trusted local OpenAPI 3 JSON specification into an API Lens catalog.

No fetching, $ref resolution, endpoint execution, or automatic merging.
"""
import argparse
import csv
import json
from pathlib import Path
import re

from .catalog import Endpoint, METHODS, valid_url


def clean(value: object, limit: int) -> str:
    return " ".join(value.split())[:limit] if isinstance(value, str) else ""


def convert(spec: dict, docs_url: str, category: str = "Imported") -> list[Endpoint]:
    if not valid_url(docs_url):
        raise ValueError("Supply an HTTPS URL for the official documentation.")
    if not isinstance(spec, dict) or not str(spec.get("openapi", "")).startswith("3."):
        raise ValueError("Expected an OpenAPI 3 JSON object.")
    if not isinstance(spec.get("paths"), dict) or not isinstance(spec.get("info"), dict):
        raise ValueError("The specification needs an info object and paths object.")
    service = clean(spec["info"].get("title"), 120)
    if not service:
        raise ValueError("Missing info.title")
    rows = []
    for route, path_item in sorted(spec["paths"].items()):
        if not route.startswith("/") or not isinstance(path_item, dict):
            continue
        for method, operation in sorted(path_item.items()):
            if method.upper() not in METHODS or not isinstance(operation, dict):
                continue
            if not clean(operation.get("description"), 750) and not clean(operation.get("summary"), 150):
                continue
            security = operation.get("security", spec.get("security"))
            if security == []:
                auth = "None"
            elif isinstance(security, list) and security and all(isinstance(x, dict) for x in security):
                auth = "Conditional" if {} in security else "Required"
            else:
                auth = "Unknown"
            title = clean(operation.get("summary"), 150) or f"{method.upper()} {route}"
            answer = clean(operation.get("description"), 750) or title
            stem = re.sub(r"[^a-z0-9]+", "-", f"{service}-{method}-{route}".lower()).strip("-")
            rows.append(Endpoint(
                f"{stem}-{len(rows)+1}", service, category, auth, method.upper(),
                route, title, answer, docs_url,
            ))
    if not rows:
        raise ValueError("No documented operations found; external references are not resolved.")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", type=Path, help="Local OpenAPI 3 JSON file")
    parser.add_argument("--docs-url", required=True, help="Official HTTPS documentation URL")
    parser.add_argument("--output", required=True, type=Path, help="New catalog TSV file")
    args = parser.parse_args()
    try:
        if args.spec.stat().st_size > 10_000_000:
            raise ValueError("Spec exceeds 10 MB")
        spec = json.loads(args.spec.read_text(encoding="utf-8-sig"))
        rows = convert(spec, args.docs_url)
        with args.output.open("x", encoding="utf-8", newline="") as f:
            out = csv.writer(f, delimiter="\t")
            out.writerow(Endpoint.__dataclass_fields__)
            for ep in rows:
                out.writerow([getattr(ep, key) for key in Endpoint.__dataclass_fields__])
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"Wrote {len(rows)} documented operations to {args.output}")


if __name__ == "__main__":
    main()
