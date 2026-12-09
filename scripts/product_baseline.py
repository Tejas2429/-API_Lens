"""Deterministic product acceptance cases, optionally against two API Lens checkouts."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "data" / "product_baseline_cases.json"


def evaluate(project: Path, case_file: Path) -> dict:
    # Separate interpreters avoid reusing loaded Python modules between versions.
    child = r"""
import json, os, sys
from fastapi.testclient import TestClient
from apilens.app import app

with open(sys.argv[1], encoding="utf-8") as f:
    cases = json.load(f)

out = []
with TestClient(app) as client:
    meta = client.get("/api/providers/catalog").json()
    health = client.get("/api/health").json()
    for c in cases:
        r = client.post("/api/providers/recommend",json={"query":c["query"], **c.get("input", {})})
        if r.status_code != 200:
            out.append({"id":c["id"],"flow":c["flow"],"query":c["query"],"passed":False,
                        "actual":{"http_status":r.status_code},"failures":["Expected HTTP 200"]})
            continue
        payload = r.json()
        cards = payload.get("cards", [])
        ids = [item["id"] for item in cards]
        failures = []
        for k in ("status","category"):
            if k in c and payload.get(k) != c[k]:
                failures.append(f"{k}: expected {c[k]}, got {payload.get(k)}")
        if "first" in c and (not ids or ids[0] != c["first"]):
            failures.append(f"first: expected {c['first']}, got {ids[:1]}")
        if "minimum" in c and len(ids) < c["minimum"]:
            failures.append(f"at least {c['minimum']} expected, got {len(ids)}")
        if "exact_count" in c and len(ids) != c["exact_count"]:
            failures.append(f"exactly {c['exact_count']} expected, got {len(ids)}")
        if not set(c.get("include", ())) <= set(ids):
            failures.append("missing expected providers")
        if set(c.get("exclude", ())) & set(ids):
            failures.append("unexpected providers included")
        if "options" in c and not set(c["options"]) <= set(payload.get("options", ())):
            failures.append("expected clarification options missing")
        for k in ("access","auth","commercial","billing"):
            if k in c and any(row.get(k) != c[k] for row in cards):
                failures.append(f"unexpected {k}")
        out.append({"id":c["id"],"flow":c["flow"],"query":c["query"],"passed":not failures,
                    "actual":{"status":payload.get("status"),"category":payload.get("category"),"ids":ids},
                    "failures":failures})
print(json.dumps({"version":health.get("version"),"catalog":{"categories":len(meta["categories"]),
      "listings":meta["total_providers"]},"cases":out}, ensure_ascii=False))
"""
    clean_env = {k: v for k, v in os.environ.items() if not k.startswith("APILENS_")}
    clean_env.pop("PYTHONPATH", None)
    env = {**clean_env, "APILENS_SEMANTIC": "0", "PYTHONIOENCODING": "utf-8"}
    result = subprocess.run([sys.executable, "-c", child, str(case_file.resolve())], cwd=project.resolve(),
                            env=env, check=True, capture_output=True, encoding="utf-8")
    data = json.loads(result.stdout)
    groups = {}
    for row in data["cases"]:
        bucket = groups.setdefault(row["flow"], {"passed": 0, "total": 0})
        bucket["total"] += 1
        bucket["passed"] += row["passed"]
    data["summary"] = {"passed": sum(c["passed"] for c in data["cases"]), "total":len(data["cases"]), "groups": groups}
    return data


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--before", type=Path, help="Trusted previous checkout (optional)")
    cli.add_argument("--after", type=Path, default=ROOT)
    cli.add_argument("--out", type=Path)
    cli.add_argument("--verify", action="store_true", help="Exit non-zero if the after version fails a case")
    args = cli.parse_args()
    results = {"cases_sha256":sha256(CASES.read_bytes()).hexdigest(),
               "after":evaluate(args.after, CASES)}
    if args.before:
        results["before"] = evaluate(args.before, CASES)
    for side in ("before","after"):
        if side in results:
            data = results[side]
            print(f"{side} {data['version']}: {data['summary']['passed']}/{data['summary']['total']}")
            for case in data["cases"]:
                if not case["passed"]:
                    print(" ",case["id"],case["query"],"; ".join(case["failures"]))
    if args.out:
        args.out.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if args.verify and results["after"]["summary"]["passed"] != results["after"]["summary"]["total"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
