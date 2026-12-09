"""Catalog normalization, intent routing, and inspectable multi-criteria ranking."""
from collections import Counter
from functools import lru_cache
from math import log, sqrt
import json
import re
import unicodedata
from urllib.parse import parse_qsl, urlsplit

from .catalog import ROOT, valid_url
from .mcdm import CRITERIA, normalized_weights, scores
from .providers import (CATEGORIES, CATEGORY_PATTERN, DEFAULT_USE, UNSUPPORTED, city_hint,
                        guide as starter_guide, providers as starter_providers, public_card)

DATA = ROOT / "data"
CAPTURED = "2026-12-09"
ACCESS = {"public", "free_tier", "sandbox", "self_hosted"}
SECRET_NAMES = {"apikey", "accesskey", "clientsecret", "key", "token", "secret", "password", "appkey", "appid", "authorization", "accesstoken"}
ALIASES = {
    "invoicing": ("invoice", "invoice api", "invoices"),
    "travel-activities": ("tourist attractions", "travel activities", "things to do", "travel attraction"),
    "flights": ("flight", "flights", "flight search", "flight booking", "airfare"),
    "hotels": ("hotel", "hotels", "hotel search", "hotel booking"),
    "transit": ("public transit", "public transport", "bus arrivals", "train arrivals"),
    "maps": ("maps", "map tiles", "interactive map", "basemap", "slippy map"),
    "webhooks": ("webhook", "webhooks", "webhook testing", "webhook delivery"),
    "upi": ("upi", "upi sandbox", "upi payment", "upi payments", "unified payments interface"),
    "repository": ("github repo", "github repository"),
}
FLIGHT_USE = {
    "aviationstack-flights": r"\b(status|tracking|track|airport data|arrival|delay|delays)\b",
    "duffel-flights-test": r"\b(fares?|airfares?|prices?|offers?|booking|tickets?)\b",
}
LEGACY_ACCESS = {"google-books": "free_tier", "google-translate": "free_tier"}
LEGACY_METADATA = {
    "weather": ["weather", "three day forecast", "weather forecast"],
    "currency": ["currency exchange", "currency rates", "exchange rates"],
    "books": ["book metadata", "book search", "isbn"],
    "translation": ["translate text", "translation", "language translation"],
    "geocoding": ["geocode an address", "geocoding", "postal code coordinates"],
}
COMMERCIAL = r"\b(commercial|business|paid product|startup)\b"


def safe_sample(url):
    if not url:
        return None
    if not valid_url(url) or any(c in url for c in "\r\n"):
        raise ValueError("Sample must be a plain HTTPS URL.")
    parts = urlsplit(url)
    if any(re.sub(r"[^a-z0-9]","", key.casefold()) in SECRET_NAMES for key, _ in parse_qsl(parts.query)):
        raise ValueError("Credentials may not appear in a sample URL.")
    return url


@lru_cache(maxsize=1)
def catalog():
    rows = {}
    for pid, raw in starter_providers().items():
        access = LEGACY_ACCESS.get(pid, "public" if raw["auth"] == "none" else "free_tier")
        rows[pid] = {**raw, "access": access, "category_name": CATEGORIES[raw["category"]],
                     "keywords": LEGACY_METADATA[raw["category"]], "mode": "starter"}
    for path in sorted(DATA.glob("v6-*.json")):
        for raw in json.loads(path.read_text(encoding="utf-8")):
            row = {**raw, "checked": raw.get("checked", CAPTURED), "mode": "documentation"}
            pid = row["id"]
            if (pid in rows or not re.fullmatch(r"[a-z0-9-]{1,70}", pid)
                    or not re.fullmatch(r"[a-z0-9-]{1,60}", row["category"])
                    or not all(row.get(k) for k in ("name","category_name","keywords","plan","limit","fit","tradeoff","setup"))
                    or not all(isinstance(x, str) for x in row["keywords"])
                    or row["access"] not in ACCESS or row["auth"] not in {"none","key","oauth","signed"}
                    or row["billing"] not in {"no","required","check"}
                    or row["commercial"] not in {"allowed","noncommercial","check"}
                    or not all(valid_url(row[k]) for k in ("pricing","docs"))):
                raise ValueError(f"Invalid catalog entry: {pid}")
            safe_sample(row.get("request_example"))
            rows[pid] = row
    return rows


def categories():
    labels, counts, keywords = {}, Counter(), {}
    for row in catalog().values():
        key = row["category"]
        if key in labels and labels[key] != row["category_name"]:
            raise ValueError(f"Conflicting labels for category {key}.")
        labels[key] = row["category_name"]
        counts[key] += 1
        keywords.setdefault(key,set()).update(row["keywords"])
    return sorted([{"id":slug,"name":name,"count":counts[slug],"keywords":sorted(keywords[slug])} for slug,name in labels.items()],
                  key=lambda row: row["name"].casefold())


def catalog_summary():
    return {"categories": categories(), "total_providers": len(catalog()),
            "criteria": [{"id":k,"label":row[0],"weight":row[1]} for k,row in CRITERIA.items()]}


def words(s):
    s = unicodedata.normalize("NFKD", s.casefold())
    return " ".join(re.findall(r"[a-z0-9]+", s))


def phrase(text, keyword):
    key = words(keyword)
    return bool(key and re.search(r"(?<!\w)" + re.escape(key) + r"(?!\w)", text))


def detect(query):
    text = words(query)
    if phrase(text, "upi") or phrase(text, "unified payments interface"):
        return ["upi"]
    if text in {"travel","travel api","free travel api","travel apis","tourism"}:
        return ["flights","hotels","travel-activities","transit"]
    found = {cat: 1 for cat, pattern in CATEGORY_PATTERN.items() if re.search(pattern, query, re.I)}
    for row in catalog().values():
        cat = row["category"]
        hits = [len(words(k).split()) for k in row["keywords"] + [row["category_name"], row["name"]] if phrase(text,k)]
        hits += [len(words(k).split()) for k in ALIASES.get(cat, ()) if phrase(text,k)]
        if hits:
            found[cat] = max(found.get(cat, 0), max(hits))
    if "ip-geolocation" in found and "geocoding" in found and "address" in text and "ip" in text:
        found.pop("geocoding")
    if "routing" in found and "maps" in found and any(phrase(text,k) for k in ("directions","routing","route matrix")):
        found.pop("maps")
    return sorted(found, key=lambda cat: (-found[cat],cat))


def requested_case(category, query):
    tag = DEFAULT_USE.get(category, "docs")
    if category == "weather" and re.search(r"\b(forecast|tomorrow|next [23] days|will it rain)\b",query):
        tag = "forecast"
    if category == "news" and re.search(r"\b(?:sentiment (?:analysis|scoring|classification) (?:model|api|endpoint)|classify (?:stock|news) sentiment|predict sentiment)\b", query):
        return None  # News feeds supply articles, not a trained sentiment model.
    invalid = UNSUPPORTED.get(category)
    if invalid and re.search(invalid, query):
        short_forecast = category == "weather" and re.search(r"\bforecast\s+for\s+[123]\s+days\b",query)
        severe = re.search(r"\b(historical|archive|past weather|last year|past decade|radar|air quality|weather alerts)\b",query)
        if not short_forecast or severe:
            return None
    return tag


def card(row, use):
    if row["mode"] == "starter":
        result = public_card(row, use, [])
    else:
        result = {k:row[k] for k in ("id","name","category","auth","billing","commercial","plan","limit",
                  "fit","tradeoff","pricing","docs","checked")}
        result.update(use="docs", reasons=[], inputs=[])
    return {**result,"access":row["access"], "category_name":row["category_name"], "mode":row["mode"]}


def matrix_row(row, cat, query, commercial):
    q = words(query)
    named = phrase(q, row["name"])
    match = max((len(words(k).split()) for k in row["keywords"] if phrase(q,k)),default=0)
    task = min(.94, .70 + .075 * match) if match else .72
    if named:
        task = 1.0
    weather_city = cat == "weather" and bool(city_hint(query))
    if weather_city:
        task = .99 if row["id"] == "weatherapi" else .70
    friction = {"none": 1.0,"key": .67,"oauth": .44,"signed": .39}[row["auth"]]
    cost = {"public": 1.0, "free_tier": .85, "sandbox": .45, "self_hosted": .53}[row["access"]]
    if row["billing"] == "required":
        cost *= .65
    elif row["billing"] == "check":
        cost *= .88
    rights = {"allowed":1.0,"noncommercial":.40 if commercial else .66,"check":.55}[row["commercial"]]
    docs = 1.0 if row["mode"] == "starter" else (.83 if row.get("request_example") else .67)
    return {"task":task, "friction":friction, "cost":cost, "rights":rights, "docs":docs}


@lru_cache(maxsize=1)
def document_index():
    """Sparse cosine over locally reviewed catalog descriptions and their facets."""
    frequencies = Counter()
    docs = {}
    for op in catalog().values():
        # Match what the provider says the offer supports, not words in caveats.
        content = " ".join([op["name"], op["category_name"], op["fit"], " ".join(op["keywords"])])
        tf = Counter(words(content).split())
        frequencies.update(tf.keys())
        docs[op["id"]] = tf
    idf = {t: 1 + log((len(docs) + 1)/(count + 1)) for t,count in frequencies.items()}
    vector = lambda bag: {t: (1+log(n))*idf[t] for t,n in bag.items() if t in idf}
    normalized = {}
    for pid, tf in docs.items():
        v = vector(tf)
        length = sqrt(sum(x*x for x in v.values())) or 1
        normalized[pid] = {t:x/length for t,x in v.items()}
    return idf, normalized


def document_similarity(query, provider):
    idf, documents = document_index()
    tf = Counter(words(query).split())
    vector = {t:(1+log(n))*idf[t] for t,n in tf.items() if t in idf}
    length = sqrt(sum(x*x for x in vector.values()))
    if not length:
        return 0.0
    return min(1.0, sum(x*documents[provider].get(t,0.0) for t,x in vector.items())/length)


def recommend(query, category="auto", no_key=False, commercial=False, no_billing=False,
              access="any", ranking="report", weights=None):
    weight = normalized_weights(weights)
    labels = {r["id"]:r["name"] for r in categories()}
    cats = detect(query) if category == "auto" else [category]
    if category != "auto" and category not in labels:
        raise ValueError("Unknown API category.")
    if len(cats) != 1:
        return {"status":"choose_category" if cats else "unsupported", "categories":labels,"options":cats or list(labels),
                "cards":[], "message":"Choose a category to compare." if cats else "No supported category matched. Browse the catalog or rephrase."}
    cat = cats[0]
    q = query.casefold()
    use = requested_case(cat,q)
    if not use:
        return {"status":"unsupported","category":cat,"cards":[],
                "message":"This specific capability is not verified in the local catalog."}
    # Normalize curly apostrophes and hyphen/space variants of sign-up.
    constraints = q.replace("’", "'")
    no_key = no_key or bool(re.search(
        r"\b(?:(?:no|without|zero)\s+|(?:do not|don't)\s+(?:have|want)\s+|"
        r"(?:avoid|skip)\s+)(?:an?\s+)?(?:api\s+keys?|keys?|sign[ -]?up|registration|account)\b",
        constraints,
    ))
    no_billing = no_billing or bool(re.search(r"\b(no|without)\s+(?:a\s+)?(?:credit card|billing|payment method)\b",q))
    commercial = commercial or bool(re.search(COMMERCIAL,re.sub(r"\bnon[ -]?commercial\b","",q)))
    free = bool(re.search(r"\b(free|zero[ -]cost|no[ -]cost)\b",q))
    if access == "any":
        scope = re.sub(r"\b(?:no|not|without)\s+(?:live|real|production)(?:\s+(?:upi|payments?))?\b", "", q)
        if re.search(r"\b(sandbox|test mode|simulat\w*)\b",scope):
            access = "sandbox"
        elif re.search(r"\b(production|live payments?|real payments?)\b",scope) or (
            cat == "upi" and re.search(r"\b(live|real money|real transaction)\b",scope)
        ):
            access = "production"
    street = cat == "geocoding" and bool(re.search(r"\b(street|address)\b",q))
    candidates, factors = [], []
    group = [row for row in catalog().values() if row["category"] == cat]
    flight_requests = {pid for pid, pattern in FLIGHT_USE.items() if cat == "flights" and re.search(pattern,q)}
    for row in group:
        if flight_requests and row["id"] not in flight_requests:
            continue
        if (row["mode"] == "starter" and use not in row["requests"]
            or access == "production" and row["access"] not in {"free_tier","public"}
            or access not in {"any","production"} and row["access"] != access
            or no_key and row["auth"] != "none"
            or no_billing and row["billing"] != "no"
            or commercial and (row["commercial"] != "allowed" or row["access"] == "sandbox")
            or free and row["plan"] == "Project quota"
            or street and row["id"] == "open-meteo-geocoding"):
            continue
        candidates.append(row)
        factors.append(matrix_row(row,cat,query,commercial))
    ranked = []
    decision_scores = scores(factors, "saw" if ranking == "report" else ranking, weight)
    for decision,row,factor in zip(decision_scores,candidates,factors):
        item = card(row,use)
        score = decision
        if ranking == "report":
            # The report's 60/30/10 blend, using a local TF-IDF index and SAW
            # as the decision signal. No proprietary quality or traffic scores.
            similarity = document_similarity(query, row["id"])
            # Category-only browse has no query; neutral value for all candidates.
            if not words(query):
                similarity = .5
            score = .60 * similarity + .30 * factor["task"] + .10 * decision
            item["blend"] = {"document_similarity":round(similarity*100,2),
                             "query_match":round(factor["task"]*100,2), "decision_rank":round(decision*100,2)}
        item.update(score=round(score*100,2), factors={k:round(v*100,1) for k,v in factor.items()})
        reason = ["Takes the city name directly."] if cat=="weather" and city_hint(query) and row["id"]=="weatherapi" else [row["fit"]]
        if row["access"] == "sandbox":
            reason.append("Test access only; not a free production API.")
        elif row["access"] == "self_hosted":
            reason.append("Needs your own hosting; infrastructure is not included.")
        item["reasons"] = reason
        if cat == "weather" and city_hint(query):
            item["city_hint"] = city_hint(query)
        ranked.append((score,item))
    ranked.sort(key=lambda pair:(-pair[0],pair[1]["name"].casefold(),pair[1]["id"]))
    cards = [x for _,x in ranked]
    only_sandbox = bool(group) and all(row["access"]=="sandbox" for row in group)
    message = ("All verified options in this category are developer sandboxes; no free production option is verified."
        if only_sandbox else "Compare source-linked access conditions before choosing an API.")
    if not cards and not only_sandbox:
        message = "No catalog entry meets all of those constraints. Unverified billing and commercial terms are not assumed."
    return {"status":"matched" if cards else "no_match","category":cat,"use":use,"cards":cards,
            "ranking":ranking,"weights":weight,"message":message,
            "filters":{"no_key":no_key,"no_billing":no_billing,"commercial":commercial,"access":access}}


def guide(provider,use=None,values=None,city=None):
    row = catalog().get(provider)
    if not row:
        raise KeyError(provider)
    if row["mode"] == "starter":
        return {"mode":"starter",**starter_guide(provider,use,values,city=city)}
    if values is not None or use not in (None,"docs"):
        raise KeyError(use)
    example = row.get("request_example")
    return {"mode":"documentation","provider":card(row,"docs"),"setup":row["setup"],"fields":[],"values":{},
            "method":"GET" if example else None,"request_example":example,"endpoint":example,"python":None,
            "sample_response":None,"read":None,"credential_env":None,"url_example":None}
