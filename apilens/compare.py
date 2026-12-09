"""Run paired v1 vs v2 evaluation on the unchanged catalog."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
from time import perf_counter

from .catalog import CATALOG, ROOT, load_catalog
from .evidence import PROFILES, EvidenceEngine
from .evaluate import BENCHMARK, load_cases
from .search import MODEL, MODEL_REVISION, SearchEngine

CHALLENGE = ROOT / "data" / "challenge.tsv"


def compare(active: EvidenceEngine, cases, mode: str) -> dict:
    rows = []
    for case in cases:
        row = {"id": case.id, "query": case.query, "relevant": sorted(case.relevant)}
        for version in ("legacy", "evidence"):
            start = perf_counter()
            decision = active.search(case.query, mode, 5, verifier=version)
            elapsed = (perf_counter() - start) * 1000
            row[version] = {
                "ranked": [hit.endpoint.id for hit in decision.ranked],
                "recommended": decision.answer_hit.endpoint.id if decision.answer_hit else None,
                "reason": decision.evidence.reason,
                "matched": list(decision.evidence.matched),
                "unmatched": list(decision.evidence.unmatched),
                "latency_ms": round(elapsed, 3),
            }
        rows.append(row)
    total = sum(bool(row["relevant"]) for row in rows)
    assert 0 < total < len(rows), "Include both answerable and unsupported cases"
    metrics = {}
    for version in ("legacy", "evidence"):
        rec = lambda r: r[version]["recommended"]
        matched = lambda r: bool(r[version]["ranked"] and r[version]["ranked"][0] in r["relevant"])
        answerable = [r for r in rows if r["relevant"]]
        unsupported = [r for r in rows if not r["relevant"]]
        metrics[version] = {
            "ranked_top1": sum(matched(r) for r in answerable),
            "correct_returned": sum(rec(r) in r["relevant"] for r in answerable),
            "wrong_returned": sum(rec(r) is not None and rec(r) not in r["relevant"] for r in answerable),
            "abstained_answerable": sum(rec(r) is None for r in answerable),
            "answered_unsupported": sum(rec(r) is not None for r in unsupported),
            "median_ms": round(median(r[version]["latency_ms"] for r in rows), 3),
        }
    return {"mode": mode, "answerable": total, "unsupported": len(rows) - total, "metrics": metrics, "cases": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--semantic", action="store_true")
    parser.add_argument("--development-only", action="store_true")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    active = EvidenceEngine(SearchEngine(load_catalog(), semantic=args.semantic))
    selected = [BENCHMARK] if args.development_only else [BENCHMARK, CHALLENGE]
    payload = {
        "catalog_sha256": sha256(CATALOG.read_bytes()).hexdigest(),
        "profiles_sha256": sha256(PROFILES.read_bytes()).hexdigest(),
        "model": {"name": MODEL, "revision": MODEL_REVISION} if args.semantic else None,
        "sets": {},
    }
    valid = {item.id for item in active.retriever.endpoints}
    for file in selected:
        cases = load_cases(file)
        assert len({c.id for c in cases}) == len(cases)
        assert all(c.relevant <= valid for c in cases)
        modes = []
        for mode in active.retriever.modes:
            active.search("get tomorrow's forecast", mode, 5)
            result = compare(active, cases, mode)
            modes.append(result)
            for version, m in result["metrics"].items():
                print(f"{file.stem:10} {mode:8} {version:8} "
                      f"correct {m['correct_returned']}/{result['answerable']} | "
                      f"wrong {m['wrong_returned']} | abstentions {m['abstained_answerable']} | "
                      f"answered unsupported {m['answered_unsupported']}/{result['unsupported']}")
        payload["sets"][file.stem] = {"sha256": sha256(file.read_bytes()).hexdigest(), "modes": modes}
    if args.out:
        args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
