"""SAW and TOPSIS for benefit criteria on a common 0–1 scale."""
from math import isfinite, sqrt

CRITERIA = {
    "task": ("Task fit", 0.40),
    "friction": ("Ease of getting started", 0.20),
    "cost": ("Free access fit", 0.20),
    "rights": ("Commercial-use clarity", 0.10),
    "docs": ("Example and docs coverage", 0.10),
}


def normalized_weights(values=None):
    values = values or {}
    if set(values) - CRITERIA.keys():
        raise ValueError("Unrecognized ranking criterion.")
    weights = {k: values.get(k, row[1]) for k, row in CRITERIA.items()}
    if any(not isfinite(v) or v < 0 for v in weights.values()):
        raise ValueError("Ranking weights must be finite and nonnegative.")
    total = sum(weights.values())
    if not isfinite(total) or total <= 0:
        raise ValueError("Choose at least one positive finite weight.")
    return {k: v / total for k, v in weights.items()}


def scores(matrix, method, weights):
    """Return 0–1 scores; TOPSIS is relative to the eligible candidate set."""
    if not matrix:
        return []
    keys = list(weights)
    for row in matrix:
        if any(not 0 <= row[k] <= 1 for k in keys):
            raise ValueError("Ranking factors must be in [0, 1].")
    if method == "saw":
        return [sum(row[k] * weights[k] for k in keys) for row in matrix]
    if method != "topsis":
        raise ValueError("Ranking must be SAW or TOPSIS.")
    norms = {k: sqrt(sum(x[k] ** 2 for x in matrix)) for k in keys}
    weighted = [
        {k: (row[k] / norms[k]) * weights[k] if norms[k] else 0 for k in keys}
        for row in matrix
    ]
    best = {k: max(r[k] for r in weighted) for k in keys}
    worst = {k: min(r[k] for r in weighted) for k in keys}

    def closeness(r):
        positive = sqrt(sum((r[k] - best[k]) ** 2 for k in keys))
        negative = sqrt(sum((r[k] - worst[k]) ** 2 for k in keys))
        return negative / (positive + negative) if positive + negative else 0.5

    return [closeness(r) for r in weighted]
