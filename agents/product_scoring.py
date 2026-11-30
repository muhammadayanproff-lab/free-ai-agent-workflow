"""Deterministic helpers for product discovery: filtering, rubric scoring, history, JSON parsing.

No network call except history_exclusions(), which reads this repository's own issues and
fails safe (returns an empty set) when GitHub is unreachable.
"""
import json
import os
import re
import urllib.request
from datetime import datetime, timedelta, timezone

RESTRICTED = re.compile(
    r"weapon|knife|blade|gun\b|firearm|pistol|taser|stun|pepper spray|replica|first copy|master copy|"
    r"supplement|medicine|drug|tablet|capsule|syrup|herbal|slimming|weight loss|fairness|whitening|"
    r"hair growth|enlargement|adult|sex|vape|cigarette|tobacco|hookah|alcohol|medical|surgical|"
    r"pesticide|chemical|lighter fluid|laser pointer|spy|hidden camera",
    re.I,
)
USEFUL = re.compile(
    r"clean|storage|organi[sz]|kitchen|cook|chopper|grinder|lamp|light|charger|holder|stand|pump|tool|"
    r"repair|car|bike|water|bottle|fan|vacuum|brush|portable|saver|rack|container|cutter|sealer|"
    r"dispenser|measuring|timer|mount|cable|remover|trimmer|massager|steamer|mop|sprayer|bag|mat",
    re.I,
)
WEIGHTS = {
    "problem_urgency": 0.22,
    "visual_demo": 0.20,
    "market_evidence": 0.20,
    "low_risk": 0.16,
    "price_accessibility": 0.12,
    "competition_gap": 0.10,
}
MARKER = re.compile(r"<!--\s*product_id:\s*([\w-]+)\s*-->")


def parse_price(value):
    try:
        return float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def heuristic_score(product):
    title = str(product.get("title", ""))
    price = parse_price(product.get("price_pkr")) or 0
    score = 0.0
    if USEFUL.search(title):
        score += 4
    if 600 <= price <= 3500:
        score += 3
    elif price <= 6000:
        score += 2
    else:
        score += 1
    if len(product.get("image_urls", [])) >= 2:
        score += 1
    if str(product.get("category", "")).lower() in {"kitchenware", "storage & cleaning", "car & bike accessories",
                                                     "electronics", "home & living", "personal care appliances"}:
        score += 1
    if re.search(r"only\s+\d+\s+left", str(product.get("stock_label", "")), re.I):
        score += 0.5
    return score


def prefilter(products, excluded_ids=(), min_price=None, max_price=None, per_category=12, limit=120):
    """Drop risky/unsuitable listings, keep category diversity, rank by cheap heuristics."""
    min_price = float(os.getenv("PRODUCT_MIN_PRICE", "400")) if min_price is None else min_price
    max_price = float(os.getenv("PRODUCT_MAX_PRICE", "9000")) if max_price is None else max_price
    excluded = {str(x) for x in excluded_ids}
    kept, dropped = [], {"restricted": 0, "price": 0, "no_image": 0, "recent": 0, "clothing": 0}
    for product in products:
        title = str(product.get("title", ""))
        category = str(product.get("category", ""))
        price = parse_price(product.get("price_pkr"))
        if str(product.get("product_id")) in excluded:
            dropped["recent"] += 1
        elif RESTRICTED.search(title) or RESTRICTED.search(category):
            dropped["restricted"] += 1
        elif "clothing" in category.lower():
            dropped["clothing"] += 1
        elif price is None or not (min_price <= price <= max_price):
            dropped["price"] += 1
        elif not product.get("image_urls"):
            dropped["no_image"] += 1
        else:
            kept.append(dict(product, prefilter_score=heuristic_score(product)))
    kept.sort(key=lambda p: (-p["prefilter_score"], parse_price(p.get("price_pkr")) or 0, str(p.get("title", "")).lower()))
    counts, result = {}, []
    for product in kept:
        category = product.get("category", "")
        if counts.get(category, 0) >= per_category:
            continue
        counts[category] = counts.get(category, 0) + 1
        result.append(product)
    return result[:limit], dropped


def history_exclusions(repository, token, days=60):
    """Product IDs already promoted recently, read from '<!-- product_id: X -->' markers in issues."""
    if not repository or not token:
        return set()
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    url = f"https://api.github.com/repos/{repository}/issues?state=all&per_page=60&since={since}"
    request = urllib.request.Request(url, headers={"Authorization": "Bearer " + token,
                                                   "Accept": "application/vnd.github+json",
                                                   "User-Agent": "click-collect-researcher"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            issues = json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        print(f"Promotion history unavailable ({exc}); not excluding recent products.")
        return set()
    found = set()
    for issue in issues if isinstance(issues, list) else []:
        found.update(MARKER.findall(str(issue.get("body") or "")))
    return found


def extract_json(text):
    """Parse a JSON object from model text, tolerating code fences and surrounding prose."""
    if isinstance(text, dict):
        return text
    if not isinstance(text, str):
        return None
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.I)
    try:
        value = json.loads(cleaned)
        return value if isinstance(value, dict) else None
    except json.JSONDecodeError:
        pass
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start != -1 and end > start:
        try:
            value = json.loads(cleaned[start:end + 1])
            return value if isinstance(value, dict) else None
        except json.JSONDecodeError:
            return None
    return None


def _num(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if 1 <= number <= 10 else None


def weighted_score(subscores):
    """Weighted 1-10 score from the six rubric parts; None unless every part is present."""
    if not isinstance(subscores, dict):
        return None
    values = {key: _num(subscores.get(key)) for key in WEIGHTS}
    if any(v is None for v in values.values()):
        return None
    score = sum(values[key] * weight for key, weight in WEIGHTS.items())
    # Hard caps: unproven demand or high risk can never look like a winner.
    if values["market_evidence"] <= 3:
        score = min(score, 6.9)
    if values["low_risk"] <= 3:
        score = min(score, 6.0)
    return round(score, 2)


def rerank(shortlist, valid_ids, excluded_ids=()):
    """Recompute scores from rubric sub-scores, sort, and return (shortlist, best_item_or_None)."""
    excluded = {str(x) for x in excluded_ids}
    items = []
    for item in shortlist:
        if not isinstance(item, dict) or str(item.get("product_id")) not in valid_ids:
            continue
        item = dict(item)
        computed = weighted_score(item.get("subscores"))
        if computed is not None:
            item["model_score"] = item.get("score")
            item["score"] = computed
            item["score_method"] = "weighted_rubric"
        items.append(item)
    items.sort(key=lambda i: -(_num(i.get("score")) or 0))
    best = next((i for i in items
                 if (_num(i.get("score")) or 0) >= 7 and str(i.get("recommendation", "")).upper() != "REJECT"
                 and str(i.get("product_id")) not in excluded), None)
    return items, best
