"""Evidence-aware second pass, with v1 retained as an experiment baseline."""
from collections import Counter
import csv
from dataclasses import dataclass
from math import log
import re

from .catalog import ROOT, Endpoint
from .search import Hit, SearchEngine, tokens

PROFILES = ROOT / "data" / "evidence.tsv"
# Normalize genuine paraphrases; do not treat provider names or generic words as proof.
SYNONYMS = {
    "published": "publish", "owned": "own", "owns": "own", "opened": "open",
    "previews": "prerelease", "prereleases": "prerelease", "drafts": "draft",
    "touched": "change", "modified": "change", "changed": "change", "changes": "change",
    "filenames": "file", "filename": "file",
    "dates": "date", "days": "day", "hours": "hour",
    "projected": "forecast", "predicted": "forecast", "tomorrow": "forecast",
    "archive": "history", "archived": "history", "yesterday": "history",
    "rain": "precipitation", "rainfall": "precipitation",
    "magnitudes": "magnitude", "quakes": "earthquake",
    "tremor": "earthquake", "tremors": "earthquake", "seismic": "earthquake",
    "novelist": "author", "novelists": "author", "writer": "author", "writers": "author",
    "types": "type", "elemental": "type", "pokemon": "pokemon",
    "tally": "count", "numerous": "many", "shows": "show",
    "newest": "latest",
    "submits": "submit", "submitted": "submit", "filing": "file",
    "particular": "single", "specific": "single",
    "details": "detail", "skipping": "skip",
    "wrote": "author", "written": "author", "searches": "search", "tagged": "tags",
}
COMMON = frozenset("""
really want should would shall just know lookup look retrieve fetch returns return
take using given output data call access endpoint easiest possibly get display
information help need like best already rather only simple something tell the
into any some several those ever enough use usage could when string real value
such type based make kind directly matching query example json format possible
    up match them who endpoints let
""".split()) - {"type"}
MUTATIONS = {
    "create": {"POST", "PUT"}, "submit": {"POST", "PUT"}, "add": {"POST", "PUT", "PATCH"},
    "purchase": {"POST"}, "buy": {"POST"}, "pay": {"POST"}, "schedule": {"POST"},
    "file": {"POST"}, "delete": {"DELETE"}, "remove": {"DELETE"},
    "update": {"PATCH", "PUT", "POST"}, "rename": {"PATCH", "PUT"}, "close": {"PATCH", "PUT"},
    "send": {"POST"}, "cancel": {"DELETE", "POST", "PATCH"},
}
WRITE = frozenset({"POST", "PUT", "PATCH", "DELETE"})
FAMILY = (
    ("count", r"\b(how many|count|tally|number of|total number)\b"),
    ("latest", r"\b(latest|newest|most recent)\b"),
    ("history", r"\b(past weather|historical weather|archived temperature|past temperature|historical temperature)\b"),
    ("geocode", r"\b(geocode|postal code|zip code|place name|city name)\b"),
    ("forecast", r"\b(forecast|tomorrow|next day|next week)\b"),
    ("list", r"\b(list|browse|all|every)\b"),
    ("search", r"\b(search|find)\b"),
)


def concepts(text: str) -> set[str]:
    text = re.sub(r"(?:['’]s)\b", "", text.casefold())
    text = re.sub(r"\bpull[ -]+requests?\b", "pr", text)
    text = re.sub(r"\bhow many\b", "count", text)
    text = re.sub(r"\bmost recent\b", "latest", text)
    return {SYNONYMS.get(word, word) for word in tokens(text, normalize=True)} - COMMON


def primary_request(text: str) -> str:
    # A trailing contrast isn't a request for the excluded operation.
    return re.split(r"[,;]?\s+\b(?:not just|rather than|instead of|without)\b", text,
                    maxsplit=1, flags=re.IGNORECASE)[0]


def classify(text: str) -> tuple[set[str] | None, str | None]:
    explicit = re.search(r"^\s*(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\b", text)
    text = primary_request(text).casefold()
    # Analyze the leading command, not verbs in quoted data or subordinate clauses.
    clean = re.sub(r"^(?:(?:how|what|where|which|can|could|would|do|does|i|we|please|to|you|the|endpoint)\s+)+", "", text)
    leading = re.match(r"[a-z]+", clean)
    verb = leading.group() if leading else ""
    methods = {explicit.group(1)} if explicit else MUTATIONS.get(verb)
    if methods and methods & WRITE:
        family = "create" if verb in {"create", "submit", "add", "file"} else None
        return methods, family
    if re.search(r"\bnew\b.*\b(repository|repo)\b", text) and verb in {"start", "make", "create"}:
        return {"POST", "PUT"}, "create"
    if re.search(r"\b(?:open|submit|file)\s+(?:a\s+|an\s+|new\s+)*(?:ticket|bug report|issue)\b", text):
        return {"POST"}, "create"
    if "issue" in text and re.search(r"\bsubmits? a new\b", text):
        return {"POST"}, "create"
    if re.search(r"\b(?:full|complete)\s+(?:history|list)\b.*\breleases\b", text):
        return methods, "list"
    for family, pattern in FAMILY:
        if re.search(pattern, text):
            return methods, family
    return methods, None


@dataclass(frozen=True)
class Profile:
    family: str
    terms: frozenset[str]


def load_profiles() -> dict[str, Profile]:
    with PROFILES.open(encoding="utf-8", newline="") as handle:
        return {
            row["id"]: Profile(row["family"], frozenset(concepts(row["cues"])))
            for row in csv.DictReader(handle, delimiter="\t")
        }


@dataclass(frozen=True)
class Evidence:
    reason: str
    coverage: float
    matched: tuple[str, ...] = ()
    unmatched: tuple[str, ...] = ()
    operation: str | None = None


@dataclass(frozen=True)
class Decision:
    hits: tuple[Hit, ...]
    evidence: Evidence
    answer_hit: Hit | None = None
    ranked: tuple[Hit, ...] = ()


class EvidenceEngine:
    def __init__(self, retriever: SearchEngine, use_profiles: bool = True):
        self.retriever = retriever
        profiles = load_profiles() if use_profiles else {}
        self.families, self.terms, self.providers = {}, {}, {}
        for item in retriever.endpoints:
            profile = profiles.get(item.id)
            self.families[item.id] = profile.family if profile else None
            self.providers[item.id] = concepts(item.service) - {"api"}
            self.terms[item.id] = concepts(f"{item.title} {item.path} {item.answer}") | (
                profile.terms if profile else set()
            )
        self.df = Counter(t for values in self.terms.values() for t in values)

    def weight(self, term: str) -> float:
        if not self.df[term]:
            return 2.0
        return min(2.8, max(0.8, log(1 + (len(self.terms) + 0.5) / (self.df[term] + 0.5))))

    def search(self, query: str, mode: str, k: int, service: str | None = None,
               auth: str | None = None, verifier: str = "evidence") -> Decision:
        # Candidate generation is identical across versions. The second pass uses
        # up to 12 ranked candidates, so a near miss can overtake an ungrounded first hit.
        hits = self.retriever.search(query, mode, k if verifier == "legacy" else max(k, 12), service, auth)
        if verifier == "legacy":
            top = hits[0] if hits else None
            evidence = Evidence("legacy_coverage", 0.0, top.matches if top else ())
            return Decision(tuple(hits), evidence, top if self.retriever.supported(query, top) else None, tuple(hits))

        methods, operation = classify(query)
        requested = concepts(primary_request(query))
        candidates = []
        n = len(hits)
        for index, hit in enumerate(hits):
            ep = hit.endpoint
            if methods is not None and ep.method not in methods:
                continue
            if methods is None and ep.method in WRITE:
                continue
            available = self.terms[ep.id]
            # Provider mentions may influence base rank but cannot count as task evidence.
            task = requested - self.providers[ep.id]
            match = task & available
            missed = task - available
            total = sum(self.weight(t) for t in sorted(task))
            covered = sum(self.weight(t) for t in sorted(match))
            coverage = covered / total if total else 0.0
            family = self.families[ep.id]
            family_agrees = family is not None and operation == family
            conflict = (
                operation in {"count", "latest", "geocode", "forecast", "history", "create"}
                and family is not None and family != operation
            ) or (operation == "list" and family == "latest")
            # Rank contribution is bounded: high base rank cannot rescue poor evidence.
            score = 0.58 * coverage + 0.22 * (1 - index / max(n, 1)) + 0.20 * family_agrees - 0.20 * conflict
            min_matches = min(2, len(task))
            passes = coverage >= 0.48 and len(match) >= min_matches and not conflict
            evidence = Evidence(
                "documented_match" if passes else ("intent_mismatch" if conflict else "weak_documentation_match"),
                round(coverage, 4), tuple(sorted(match)), tuple(sorted(missed)), operation,
            )
            candidates.append((score, passes, Hit(ep, score, tuple(sorted(match))), evidence))
        if not candidates:
            return Decision((), Evidence(
                "no_compatible_operation" if methods else "no_candidates",
                0.0, (), tuple(sorted(requested)), operation,
            ))
        candidates.sort(key=lambda row: (-row[0], row[2].endpoint.id))
        ranked = tuple(row[2] for row in candidates[:k])
        eligible = [row for row in candidates if row[1]]
        if not eligible:
            return Decision((), candidates[0][3], ranked=ranked)
        _, _, answer, evidence = eligible[0]
        return Decision((answer,) + tuple(row[2] for row in eligible[1:k]), evidence, answer, ranked)
