"""Import a trusted local OpenAPI JSON file; this program never downloads a spec."""
import argparse
from datetime import date
from hashlib import sha256
import json
from pathlib import Path

from .contracts import MAX_SPEC_BYTES, Source, extract, text, write_contracts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", type=Path)
    parser.add_argument("--provider", required=True)
    parser.add_argument("--prefix", required=True)
    parser.add_argument("--source-url", required=True)
    parser.add_argument("--docs-url", required=True)
    parser.add_argument("--retrieved-on", type=date.fromisoformat, default=date.today())
    parser.add_argument("--select", nargs="+", help="Exact operation IDs to keep")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        with args.spec.open("rb") as file:
            raw = file.read(MAX_SPEC_BYTES + 1)
        if len(raw) > MAX_SPEC_BYTES:
            raise ValueError("Spec exceeds 24 MiB")
        spec = json.loads(raw)
        if not isinstance(spec, dict) or not isinstance(spec.get("info"), dict):
            raise ValueError("Expected a JSON object with OpenAPI info metadata")
        source = Source(
            provider=args.provider, kind="openapi", version=text(spec["info"].get("version")) or "unknown",
            retrieved_on=args.retrieved_on.isoformat(), url=args.source_url, sha256=sha256(raw).hexdigest(),
        )
        rows = extract(spec, source, args.docs_url, args.prefix, set(args.select) if args.select else None)
        write_contracts(args.out, rows)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"Wrote {len(rows)} operation contracts to {args.out}")


if __name__ == "__main__":
    main()
