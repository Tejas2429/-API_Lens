"""Provider comparison from a dated, sourced catalog; no upstream requests."""
from functools import lru_cache
import json
import math
import re
from urllib.parse import quote, urlencode, urlsplit

from .catalog import ROOT, valid_url

CATEGORIES = {
    "weather": "Weather", "currency": "Currency exchange", "books": "Book metadata",
    "translation": "Text translation", "geocoding": "Address geocoding",
}
CATEGORY_PATTERN = {
    "weather": r"\b(weather|forecast|temperature|rainfall|will it rain|humidity|wind speed)\b",
    "currency": r"\b(exchange rates?|currency|convert\s+(?:\d+(?:\.\d+)?\s+)?(?:usd|inr|eur|gbp|dollars?|rupees?)|usd\s+to\s+inr|forex)\b",
    "books": r"\b(books?|authors?|isbn|novels?|book titles?|library catalog)\b",
    "translation": r"\b(translat\w*|language translation|kannada\s+to\s+english)\b",
    "geocoding": r"\b(geocod\w*|address lookup|postal code to coordinates|address to coordinates|convert an address)\b",
}
DEFAULT_USE = {"weather": "current", "currency": "rates", "books": "search", "translation": "translate", "geocoding": "geocode"}
UNSUPPORTED = {
    "weather": r"\b(historical|archive|past weather|last year|past decade|radar|air quality|weather alerts|forecast\s+for\s+\d+\s+days)\b",
    "currency": r"\b(live|real[ -]?time|intraday|trading|tick[ -]by[ -]tick|historical|crypto|bitcoin)\b",
    "books": r"\b(full[ -]?text|pirat\w*|download\w*|ebook files?)\b",
    "translation": r"\b(speech|audio|translate\s+(?:a\s+)?pdf|bulk documents?)\b",
    "geocoding": r"\b(reverse geocod\w*|autocomplete|turn.by.turn|directions|routing)\b",
}


@lru_cache(maxsize=1)
def providers():
    rows = json.loads((ROOT / "data" / "providers.json").read_text(encoding="utf-8"))
    indexed = {}
    for row in rows:
        if (row["id"] in indexed or row["category"] not in CATEGORIES
                or not all(valid_url(row[p]) for p in ("origin", "pricing", "docs"))
                or row["auth"] not in ("none", "key") or row["billing"] not in ("no", "required", "check")
                or row["commercial"] not in ("allowed", "noncommercial", "check")):
            raise ValueError("Invalid provider metadata")
        for sample in row["requests"].values():
            part = urlsplit(sample["path"])
            if (sample["method"] not in ("GET", "POST") or part.netloc or part.scheme
                    or not part.path.startswith("/") or part.path.startswith("//")
                    or part.query or part.fragment or
                    (sample["key"] is not None and not re.fullmatch(r"[A-Z][A-Z0-9_]+", sample["key"]["env"]))):
                raise ValueError("Invalid provider example")
        indexed[row["id"]] = row
    return indexed


def classify(query):
    return [category for category, pattern in CATEGORY_PATTERN.items() if re.search(pattern, query, re.I)]


def public_card(row, use, reasons):
    return {k: row[k] for k in ("id", "name", "category", "auth", "billing", "commercial",
            "plan", "limit", "fit", "tradeoff", "pricing", "docs", "checked")} | {
                "use": use, "reasons": reasons,
                "inputs": [f["label"] for f in row["requests"][use]["fields"]],
            }


def city_hint(query):
    match = re.search(r"\b(?:weather|forecast|temperature)\s+(?:in|for)\s+([\w ,.-]{1,80})", query, re.I)
    if not match:
        return None
    chunk = re.split(r"\s+\b(?:tomorrow|today|without|with|for|using|no|and|please|this|at|i)\b",
                     match.group(1), maxsplit=1, flags=re.I)[0].strip(" ,.")
    return chunk if chunk and any(c.isalpha() for c in chunk) else None


def recommend(query, category="auto", no_key=False, commercial=False, no_billing=False):
    query = query.strip()
    lowered = query.casefold()
    detected = classify(query) if category == "auto" else [category]
    if len(detected) != 1:
        return {"status": "choose_category" if detected else "unsupported", "categories": CATEGORIES,
                "options": detected or list(CATEGORIES), "cards": [],
                "message": "Choose one API category." if detected else
                "No catalog match. Try weather, exchange rates, books, text translation or geocoding."}
    cat = detected[0]
    use = "forecast" if cat == "weather" and re.search(r"\b(forecast|tomorrow|next [23] days|will it rain)\b", lowered) else DEFAULT_USE[cat]
    extra = UNSUPPORTED.get(cat)
    if extra and re.search(extra, lowered):
        # Short forecasts of three days are in the curated catalog.
        if cat != "weather" or not (
            re.search(r"\bforecast\s+for\s+[123]\s+days\b", lowered)
            and not re.search(r"\b(historical|archive|past weather|last year|past decade|radar|air quality|weather alerts)\b", lowered)
        ):
            return {"status": "unsupported", "category": cat, "cards": [],
                    "message": "This specific capability or usage requirement is not verified in the local catalog."}
    no_key = no_key or bool(re.search(r"\b(no|without|zero)\s+(?:an?\s+)?(?:api\s+key|key|signup|sign-up|account)\b", lowered))
    no_billing = no_billing or bool(re.search(r"\b(no|without)\s+(?:a\s+)?(?:credit card|billing|payment method)\b", lowered))
    commercial = commercial or bool(re.search(r"\b(commercial|business|paid product|startup)\b", re.sub(r"\bnon[ -]?commercial\b", "", lowered)))
    street = cat == "geocoding" and bool(re.search(r"\b(street|address)\b", lowered))
    city = cat == "weather" and bool(re.search(r"\b(city|weather (?:in|for)|forecast (?:in|for))\b", lowered))
    hint = city_hint(query) if cat == "weather" else None
    require_free = bool(re.search(r"\b(free|zero[ -]cost|no[ -]cost)\b", lowered))
    options = []
    for row in providers().values():
        if row["category"] != cat or use not in row["requests"]:
            continue
        if (no_key and row["auth"] != "none" or no_billing and row["billing"] != "no"
                or commercial and row["commercial"] != "allowed" or street and row["id"] == "open-meteo-geocoding"
                or require_free and row["plan"] == "Project quota"):
            continue
        score, reasons = 0, []
        if city and row["id"] == "weatherapi":
            score += 5
            reasons.append("Takes a city name directly; no separate coordinate lookup.")
        if row["auth"] == "none":
            score += 3
            reasons.append("No API key or account needed for this endpoint.")
        if row["billing"] == "no":
            score += 1
        if row["billing"] == "required":
            score -= 2
        if row["plan"] == "Project quota":
            score -= 1
        if commercial:
            reasons.append("Provider documentation permits commercial use subject to its terms.")
        if not reasons:
            reasons.append(row["fit"])
        options.append((score, public_card(row, use, reasons)))
    options.sort(key=lambda x: (-x[0], x[1]["name"]))
    if hint:
        for _, card in options:
            card["city_hint"] = hint
    return {"status": "matched" if options else "no_match", "category": cat, "use": use,
            "filters": {"no_key": no_key, "commercial": commercial, "no_billing": no_billing},
            "cards": [card for _, card in options],
            "message": "Compare the verified plans before choosing an API." if options else
            "No provider has verified support for all of those constraints. Loosen a filter or check official docs."}


def get_recipe(provider, use=None):
    row = providers().get(provider)
    if row is None:
        raise KeyError(provider)
    if use is None:
        use = DEFAULT_USE[row["category"]]
    if use not in row["requests"]:
        raise KeyError(use)
    return row, row["requests"][use], use


def value(field, raw):
    label, kind = field["label"], field["kind"]
    if not isinstance(raw, str) or not raw.strip() or any(ord(c) < 32 or ord(c) == 127 for c in raw):
        raise ValueError(f"{label}: enter a non-empty value on one line.")
    raw = raw.strip()
    if len(raw) > 350:
        raise ValueError(f"{label}: input is too long for the starter.")
    if kind in ("latitude", "longitude"):
        bound = 90 if kind == "latitude" else 180
        try:
            v = float(raw)
        except (ValueError, OverflowError):
            v = math.inf
        if not math.isfinite(v) or abs(v) > bound:
            raise ValueError(f"{label}: use a number between {-bound} and {bound}.")
        return str(v)
    if kind == "currency":
        if not re.fullmatch(r"[A-Za-z]{3}", raw):
            raise ValueError(f"{label}: use a three-letter currency code.")
        return raw.upper()
    if kind == "language":
        if not re.fullmatch(r"[A-Za-z]{2,3}(?:-[A-Za-z]{2,4})?", raw):
            raise ValueError(f"{label}: use a language code such as kn or en.")
        return raw.lower()
    return raw


def guide(provider, use, values=None, city=None):
    row, recipe, use = get_recipe(provider, use)
    fields = {f["name"]: f for f in recipe["fields"]}
    if values is None:
        values = {name: f["example"] for name, f in fields.items()}
        if city and "city" in values:
            values["city"] = city
    if set(values) != set(fields):
        raise ValueError("Fill only the fields shown. Do not enter an API key or token here.")
    values = {name: value(field, values[name]) for name, field in fields.items()}
    if provider == "mymemory" and len(values["text"].encode("utf-8")) > 500:
        raise ValueError("Text to translate: the provider allows at most 500 UTF-8 bytes per request.")
    path_args = {name: quote(v, safe="") for name, v in values.items()}
    endpoint = row["origin"] + recipe["path"].format_map(path_args)
    query = {key: v.format_map(values) for key, v in recipe["query"].items()}
    body = {key: v.format_map(values) for key, v in recipe["body"].items()}
    secret = recipe["key"]
    preview = query | ({secret["param"]: f"<{secret['env']}>" } if secret else {})
    sample_url = endpoint + ("?" + urlencode(query) if query else "")
    imports = ["import json", "from urllib.parse import urlencode", "from urllib.request import Request, urlopen"]
    if secret:
        imports.insert(1, "import os")
    lines = imports + ["", f"url = {endpoint!r}", f"params = {query!r}"]
    if secret:
        lines.append(f"params[{secret['param']!r}] = os.environ[{secret['env']!r}]")
    lines += ['if params:', '    url += "?" + urlencode(params)']
    if recipe["method"] == "POST":
        lines += [f"body = {body!r}", 'request = Request(url, data=json.dumps(body).encode("utf-8"),',
                  '                  headers={"Content-Type": "application/json"}, method="POST")']
    else:
        lines.append('request = Request(url, method="GET")')
    lines += ["", "with urlopen(request, timeout=15) as response:", "    data = json.load(response)",
              "print(json.dumps(data, indent=2, ensure_ascii=False))"]
    return {
        "provider": public_card(row, use, []), "setup": row["setup"], "fields": list(fields.values()),
        "values": values, "method": recipe["method"], "endpoint": endpoint, "query": preview,
        "body": body, "credential_env": secret["env"] if secret else None,
        "url_example": sample_url if not secret and recipe["method"] == "GET" else None,
        "python": "\n".join(lines) + "\n", "sample_response": recipe["sample"],
        "sample_label": "Illustrative response, not live.", "read": recipe["read"],
        "geocoder": ("https://geocoding-api.open-meteo.com/v1/search?" + urlencode({"name": city or "Bengaluru", "count": 3}))
                    if provider == "open-meteo" else None,
        "coordinate_note": ("The coordinates below are Bengaluru sample values. Confirm or replace them using the geocoder before using this request for a different city."
                            if provider == "open-meteo" and city and city.casefold() != "bengaluru" else None),
    }
