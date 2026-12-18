# Design and upgrade plan

> Historical design note: subsequent releases added provider-level SAW/TOPSIS and an optional source-linked generated-answer flow. See the current README and `docs/V6.md` for the current capabilities. The older limitations below describe the original endpoint-search design.

## Problem and scope

API documentation gives you facts about endpoints once you find the right one. This app starts from a task in plain English and shows the operation that best matches it. The target user is a developer deciding which endpoint to read, not someone asking the app to perform an operation. The local catalogue is intentionally limited to five public documentation sets. The system does not test availability of the upstream APIs, contact them on a search, send sample requests, or collect query histories.

## Architecture

```text
Curated TSV / trusted OpenAPI 3 JSON
              │
     validate rows and provenance
              │
      in-memory catalog + indexes
              │
 Browser / Swagger → POST /api/search → validate question + filters
              │
 keyword baseline | BM25 | MiniLM/FAISS | RRF hybrid
              │
    lexical evidence and operation compatibility check
           ╱                              ╲
  answer from top source             insufficient evidence
  + ranked operations                + no fabricated endpoint
```

1. **Represent each operation** with its provider, category, explicit method/path, short explanation, auth requirement and official docs link. The app returns a stored paraphrase, not generated text. This prioritizes verifiability and a zero-cost demo over conversational flexibility.
2. **Compare four rankers.** Keyword counts distinct exact terms. BM25 weights distinctive words and normalizes for document length; simple normalization handles common inflections. MiniLM encodes questions and operations, with normalized vectors and inner product for cosine search in a FAISS flat index. Hybrid uses reciprocal rank fusion (RRF) so lexical and semantic scores don't need a common scale.
3. **Separate retrieval and answering.** The top retrieved item must pass a term-coverage check. A leading write verb constrains candidate HTTP methods to avoid unsafe-looking recommendations such as using a lookup to buy a book. This is a narrow heuristic, not proof that the answer fits. Each ranker uses the same filters and decision logic.
4. **Expose evidence.** An answer is tied to its top operation's citation. Every result has its own source. Ranking scores are inspectable, but they are not measures of correctness.
5. **Measure the right things.** Recall@5 and MRR describe the ranked list before abstention. Correct supported answer rate measures when the first result is both relevant and shown. Unsupported false answers and false abstentions expose the cost of the gate.

Compared with the supplied report excerpts, this implementation keeps the intent → retrieval → recommendation idea, but ranks endpoint-level records and measures the abstention boundary. It deliberately avoids unsupported values for latency, uptime, usability or popularity of third-party APIs. No old report scores were copied. It isn't a multi-turn LLM chat system and doesn't include TOPSIS/SAW, adaptive feedback, an IDE plug-in, or a hosted dashboard.

## Recommended upgrades, in order

| Priority | Modification | Proof that it improved the project |
|---|---|---|
| 1 | Build an independent holdout set with paraphrases, multi-answer and out-of-scope questions. Include ownership qualifiers, latest/all distinctions, and requests that need multiple operations. | Ask someone else to label it without seeing the model output. Show out-of-scope false-answer and answerable false-abstention counts, not just aggregate Recall@5. |
| 2 | Add versioned OpenAPI ingestion with per-operation anchors, checksums, deprecation flags, and explicit rate-limit/region metadata where documented. Keep counts of skipped or unresolved operations. | Demonstrate one spec update and evaluate on two new providers. Refresh only affected records and confirm every recommendation still points to a real source. |
| 3 | Calibrate abstention on the dev split; improve disambiguation by asking a targeted follow-up and adding operation intent and resource type signals. Compare BM25, semantic, and hybrid before introducing a slower cross-encoder. | Report how many mistakes versus how many valid answers each threshold adds. Evaluate latency and recall on the untouched holdout. |
| 4 | Restore the original report's multi-criteria idea as an optional experiment: use SAW or TOPSIS to rank already relevant operations by verified auth burden, deprecation, and fit. Keep relevance mandatory before comparing preferences. | Compare against similarity-only ranking on preference-specific cases. Report missing metadata and never infer availability, price or performance. |
| 5 | Add citation-constrained generation only if one endpoint's stored explanation is not enough. Retrieve parameter-level evidence; use structured output and reject unsupported methods, paths or params. Treat docs as untrusted content. | Use clause-level evidence labels, examples where the model must abstain, and regression tests for invented parameters, conflicting docs, and unsupported claims. |
| 6 | Persist versioned indexes, add signed release artifacts, CI smoke tests, request limits and privacy-preserving metrics before deploying to other users. | Demo a clean install and rollback, run concurrency tests, and verify no raw queries or secrets appear in logs. |

## Two-minute interview demo

1. In BM25 mode, ask “Which files changed in a pull request?” and open the official evidence.
2. Ask “Convert a postal code into latitude and longitude.” Compare rankers and explain why shared terms can misrank forecast vs geocoding.
3. Ask to buy a book by ISBN and show why a lookup doesn't qualify.
4. Run the benchmark and explain one false answer or false abstention. That tells an interviewer more than an accuracy claim without a denominator.

Suggested personal work before presenting: add one new provider, label ten previously unseen questions, run and interpret the comparison, and commit that change yourself. Describe exactly what you changed and what still fails.

## Reading

- [FastAPI static files](https://fastapi.tiangolo.com/tutorial/static-files/)
- [Sentence Transformers semantic similarity](https://www.sbert.net/docs/sentence_transformer/usage/semantic_textual_similarity.html)
- [FAISS distance metrics and cosine similarity](https://github.com/facebookresearch/faiss/wiki/MetricType-and-distances)
- [OpenAPI specification](https://spec.openapis.org/oas/latest.html)
