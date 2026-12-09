"""Re-run the small, hand-labeled demonstration benchmark."""
import argparse
from collections import Counter
import csv
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import platform
from statistics import median, quantiles
from time import perf_counter

from .catalog import CATALOG, ROOT, load_catalog
from .search import SearchEngine

BENCHMARK = ROOT / "data" / "benchmark.tsv"


@dataclass(frozen=True)
class Case:
    id: str
    query: str
    relevant: frozenset[str]


def load_cases(path: Path) -> list[Case]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return [
            Case(row["id"], row["query"], frozenset(row["relevant"].split(",")) if row["relevant"] != "-" else frozenset())
            for row in csv.DictReader(f, delimiter="\t")
        ]


def run(searcher: SearchEngine, cases: list[Case], mode: str) -> dict:
    answerable = sum(bool(c.relevant) for c in cases)
    answerable_scores = Counter()
    unsupported = Counter()
    latencies, rows = [], []
    searcher.search("retrieve a weather forecast", mode)  # warm engine before timings
    for case in cases:
        start = perf_counter()
        ranked = searcher.search(case.query, mode, k=5)
        will_answer = searcher.supported(case.query, ranked[0] if ranked else None)
        latencies.append((perf_counter() - start) * 1000)
        ids = [row.endpoint.id for row in ranked]
        first = next((i for i, item in enumerate(ids, 1) if item in case.relevant), None)
        if case.relevant:
            answerable_scores["recall_at_5"] += len(case.relevant.intersection(ids)) / len(case.relevant)
            answerable_scores["mrr_at_5"] += 1 / first if first else 0.0
            answerable_scores["top1_relevant"] += first == 1
            answerable_scores["correct_supported_answer"] += first == 1 and will_answer
            answerable_scores["false_abstentions"] += not will_answer
        else:
            unsupported["false_answers"] += will_answer
        rows.append({
            "id": case.id, "query": case.query, "relevant": sorted(case.relevant),
            "ranked": ids, "will_answer": will_answer, "top1_is_relevant": first == 1,
        })
    metrics = {
        key: round(answerable_scores[key] / answerable, 4) for key in
        ("recall_at_5", "mrr_at_5", "top1_relevant", "correct_supported_answer")
    }
    return {
        "mode": mode, **metrics,
        "false_abstentions": answerable_scores["false_abstentions"],
        "out_of_scope_false_answers": unsupported["false_answers"],
        "median_ms": round(median(latencies), 3),
        "p95_ms": round(quantiles(latencies, n=100, method="inclusive")[94], 3),
        "cases": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--semantic", action="store_true", help="Include MiniLM/FAISS and hybrid")
    parser.add_argument("--out", type=Path, help="Save JSON metrics and per-query rankings")
    args = parser.parse_args()
    cases = load_cases(BENCHMARK)
    catalog = load_catalog()
    universe = {ep.id for ep in catalog}
    assert len(cases) == len({c.id for c in cases}) and all(c.relevant <= universe for c in cases)
    active = SearchEngine(catalog, semantic=args.semantic)
    counts = Counter("answerable" if c.relevant else "unanswerable" for c in cases)
    payload = {
        "counts": dict(counts), "catalog_size": len(catalog),
        "catalog_sha256": sha256(CATALOG.read_bytes()).hexdigest(),
        "benchmark_sha256": sha256(BENCHMARK.read_bytes()).hexdigest(),
        "python": platform.python_version(), "platform": platform.platform(),
        "results": [run(active, cases, mode) for mode in active.modes],
    }
    print(f"{len(catalog)} endpoints, {counts['answerable']} answerable, {counts['unanswerable']} unsupported")
    for mode in payload["results"]:
        print(f"{mode['mode']:8} Recall@5 {mode['recall_at_5']:.3f} | MRR@5 {mode['mrr_at_5']:.3f} | "
              f"Top1 {mode['top1_relevant']:.3f} | Correct returned {mode['correct_supported_answer']:.3f} | "
              f"False answers {mode['out_of_scope_false_answers']}/{counts['unanswerable']} | "
              f"p95 {mode['p95_ms']:.2f} ms")
    if args.out:
        args.out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
