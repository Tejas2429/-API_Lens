"""Report local operation-discovery quality; no upstream requests are made."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from .contracts import CONTRACTS, ROOT, load_contracts
from .evaluate import load_cases
from .workbench import lookup

QUESTIONS = ROOT / "data" / "workbench_benchmark.tsv"


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path)
    cli.add_argument("--questions", type=Path, default=QUESTIONS)
    cli.add_argument("--min-top1", type=int, default=0)
    cli.add_argument("--max-false-candidates", type=int)
    args = cli.parse_args()
    rows = load_contracts()
    cases = load_cases(args.questions)
    supported = [c for c in cases if c.relevant]
    unsupported = [c for c in cases if not c.relevant]
    assert len(cases) == len({c.id for c in cases})
    assert all(c.relevant <= {row.id for row in rows} for c in cases)
    outcomes = []
    for case in cases:
        ids = [op.id for op in lookup(rows, case.query)[:3]]
        outcomes.append({"id": case.id, "query": case.query, "expected": sorted(case.relevant),
                         "top3": ids, "top1_correct": bool(ids and ids[0] in case.relevant),
                         "top3_contains_match": bool(case.relevant.intersection(ids))})
    metrics = {
        "answerable": len(supported), "out_of_scope": len(unsupported),
        "top1_correct": sum(x["top1_correct"] for x in outcomes),
        "top3_contains_match": sum(x["top3_contains_match"] for x in outcomes),
        "out_of_scope_with_candidates": sum(bool(x["top3"]) and not x["expected"] for x in outcomes),
    }
    print(metrics)
    if args.out:
        payload = {"metrics": metrics, "catalog_sha256": sha256(CONTRACTS.read_bytes()).hexdigest(),
                   "questions_sha256": sha256(args.questions.read_bytes()).hexdigest(), "outcomes": outcomes}
        args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if metrics["top1_correct"] < args.min_top1 or (
        args.max_false_candidates is not None and metrics["out_of_scope_with_candidates"] > args.max_false_candidates
    ):
        raise SystemExit("Workbench metrics did not meet the requested thresholds.")


if __name__ == "__main__":
    main()
