# Evaluation: 50 questions, four rankers

Run: `python -m apilens.evaluate --semantic --out docs/results.json`

Corpus: 24 operation records across five providers. Labels: 39 answerable questions (several with multiple relevant operations), 11 without a supported endpoint. The small hand-authored set was inspected during development, so it is a regression/demo benchmark, not an independent test set.

| Ranker | Recall@5 | MRR@5 | Top-1 relevant | Correct answer shown | Wrongly refused answerable | Answered out of scope |
|---|---:|---:|---:|---:|---:|---:|
| keyword | 93.6% | 0.868 | 31/39 | 25/39 | 11/39 | 1/11 |
| bm25 | 100.0% | 0.906 | 32/39 | 26/39 | 9/39 | 1/11 |
| semantic | 98.7% | 0.914 | 33/39 | 26/39 | 11/39 | 1/11 |
| hybrid | 100.0% | 0.944 | 35/39 | 26/39 | 10/39 | 1/11 |

## What to take away

Hybrid put the right operation first for 35/39 answerable questions versus 31/39 for exact keyword search. But when the app's evidence check was applied, hybrid correctly answered only 26/39, the same as BM25. Better retrieval did not fix the decision to answer.

One hard negative asks for employee compensation details for an organization. The app can still recommend an unrelated organization/repository endpoint because both texts refer to an organization. That is a false answer even though the citation points to the real docs. A citation is provenance, not proof of relevance.

Recall@5 is the mean fraction of relevant IDs retrieved in the first five, before the gate. MRR@5 averages the inverse rank of the first relevant ID, or zero if missed. “Correct answer shown” requires the first ID to be labeled relevant and the evidence gate to pass. This does not measure clause-level factual accuracy. The benchmark times only warm in-process retrieval plus the gate, not model download, startup, front-end, upstream APIs or network overhead. See the JSON for timings and every query's outcome.

Because the catalog is small and GitHub-heavy, don't quote these percentages as a production promise. The most useful follow-up is a new set of domain-specific questions labeled independently and rerun with the same pipeline.
