"""Exact term baseline, BM25, and optional normalized vectors in FAISS."""
from collections import Counter
from dataclasses import dataclass
from math import log
import os
import re
import unicodedata
from threading import Lock

from .catalog import Endpoint

STOP = frozenset(
    "a an the for of as i my we me can could should want need to with in on at by is "
    "what how which find using use please api rest endpoint give show where do does want "
    "me get tell about without and from it this that into their per you every its will".split()
)
ALIASES = {
    "repos": "repository", "repositories": "repository", "repo": "repository",
    "issues": "issue", "releases": "release", "users": "user",
    "pulls": "pull", "requests": "request", "prs": "pr",
    "coords": "coordinate", "coordinates": "coordinate",
    "books": "book", "authors": "author", "files": "file", "earthquakes": "earthquake",
    "counts": "count", "moves": "move", "sprites": "sprite",
    "temperatures": "temperature", "variables": "variable", "winds": "wind",
    "forecasting": "forecast", "historical": "history", "past": "history",
}
# Frozen default for repeatability. Override with an offline local model directory if needed.
MODEL = "sentence-transformers/all-MiniLM-L6-v2"
WRITE_VERBS = {
    "delete": {"DELETE"}, "remove": {"DELETE"},
    "purchase": {"POST"}, "buy": {"POST"}, "create": {"POST", "PUT"},
    "close": {"PATCH", "PUT", "POST"}, "update": {"PATCH", "PUT", "POST"},
}
MODEL_REVISION = "c9745ed1d9f207416be6d2e6f8de32d1f16199bf"


def tokens(value: str, normalize: bool = False) -> list[str]:
    raw = unicodedata.normalize("NFKD", value.casefold())
    raw = "".join(c for c in raw if not unicodedata.combining(c))
    parts = [t for t in re.findall(r"[a-z0-9]+", raw) if t not in STOP and not t.isdigit()]
    return [ALIASES.get(t, t) for t in parts] if normalize else parts


@dataclass(frozen=True)
class Hit:
    endpoint: Endpoint
    score: float
    matches: tuple[str, ...]


class DenseIndex:
    def __init__(self, endpoints: list[Endpoint]):
        import faiss
        import numpy as np
        import torch
        from sentence_transformers import SentenceTransformer

        torch.set_num_threads(1)
        faiss.omp_set_num_threads(1)
        local = os.environ.get("APILENS_MODEL_PATH")
        options = {"local_files_only": True} if local else {"revision": MODEL_REVISION}
        self.model = SentenceTransformer(local or MODEL, device="cpu", **options)
        matrix = np.ascontiguousarray(
            self.model.encode([d.text for d in endpoints], normalize_embeddings=True),
            dtype="float32",
        )
        self.index = faiss.IndexFlatIP(matrix.shape[1])
        self.index.add(matrix)
        self.lock = Lock()

    def scores(self, query: str) -> dict[int, float]:
        import numpy as np

        with self.lock:
            vector = np.ascontiguousarray(
                self.model.encode([query], normalize_embeddings=True), dtype="float32",
            )
            scores, indices = self.index.search(vector, self.index.ntotal)
        return {int(i): float(s) for i, s in zip(indices[0], scores[0]) if i >= 0}


class SearchEngine:
    def __init__(self, endpoints: list[Endpoint], semantic: bool = False):
        self.endpoints = endpoints
        self.raw = [set(tokens(d.text)) for d in endpoints]
        self.words = [
            Counter(tokens(f"{d.title} {d.title} {d.text}", normalize=True))
            for d in endpoints
        ]
        self.lens = [sum(c.values()) for c in self.words]
        self.avg = max(1, sum(self.lens) / len(self.lens))
        self.df = Counter(term for bag in self.words for term in bag)
        self.dense = DenseIndex(endpoints) if semantic else None
        self.modes = ["keyword", "bm25"] + (["semantic", "hybrid"] if self.dense else [])

    def weights(self, term: str) -> float:
        count = self.df[term]
        return log(1 + (len(self.words) - count + 0.5) / (count + 0.5))

    def bm25(self, terms: set[str], index: int) -> float:
        bag, total = self.words[index], 0.0
        norm = 1.2 * (0.25 + 0.75 * self.lens[index] / self.avg)
        for term in sorted(terms.intersection(bag)):
            tf = bag[term]
            total += self.weights(term) * (tf * 2.2) / (tf + norm)
        return total

    def search(self, query: str, mode: str = "bm25", k: int = 5,
               service: str | None = None, auth: str | None = None) -> list[Hit]:
        if mode not in self.modes:
            raise ValueError(f"Unavailable search mode: {mode}")
        indices = [
            i for i, ep in enumerate(self.endpoints)
            if (service is None or ep.service == service) and (auth is None or ep.auth == auth)
        ]
        qs, raw = set(tokens(query, normalize=True)), set(tokens(query))
        if not qs or not indices:
            return []
        words = tokens(query)
        if words[0] in WRITE_VERBS:
            indices = [i for i in indices if self.endpoints[i].method in WRITE_VERBS[words[0]]]
        # Keep the baseline and the other modes on the same filtered candidate set.
        if not indices:
            return []
        lexical = {i: self.bm25(qs, i) for i in indices}
        dense = self.dense.scores(query) if self.dense and mode in {"semantic", "hybrid"} else {}
        if mode == "keyword":
            scores = {i: len(raw & self.raw[i]) for i in indices}
        elif mode == "bm25":
            scores = lexical
        elif mode == "semantic":
            scores = {i: dense[i] for i in indices}
        else:
            # Reciprocal rank fusion doesn't assume BM25 scores and cosine use the same scale.
            scores = dict.fromkeys(indices, 0.0)
            for pool in (lexical, dense):
                ordered = sorted(
                    (i for i in indices if pool[i] > 0),
                    key=lambda i: (-pool[i], self.endpoints[i].id),
                )
                for rank, i in enumerate(ordered, 1):
                    scores[i] += 1 / (20 + rank)
        ordered = sorted(
            (i for i in indices if scores[i] > 0),
            key=lambda i: (-scores[i], self.endpoints[i].id),
        )
        return [
            Hit(self.endpoints[i], float(scores[i]), tuple(sorted(qs & self.words[i].keys())))
            for i in ordered[:k]
        ]

    def supported(self, query: str, first: Hit | None) -> bool:
        """Conservative lexical coverage heuristic. Not an entailment detector."""
        if not first or not first.matches:
            return False
        terms = set(tokens(query, normalize=True))
        # Unknown words still count, so an in-domain noun alone won't answer a novel request.
        weight = lambda t: self.weights(t) if self.df[t] else 2.3
        covered = sum(weight(t) for t in first.matches)
        total = sum(weight(t) for t in sorted(terms))
        return total > 0 and covered / total >= 0.34 and (len(first.matches) >= 2 or len(terms) == 1)
