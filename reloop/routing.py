"""Deterministic routing rules for ReLoop.

The vision model only reports what it sees (item, visible condition,
material, hazards). The route is decided here, by transparent rules,
never by the model alone.
"""
from __future__ import annotations

ROUTES = ("repair", "sell", "donate", "recycle", "hazardous")

HAZARD_KEYWORDS = (
    "battery", "batteries", "lithium", "swollen", "chemical", "paint",
    "solvent", "pesticide", "gas canister", "propane", "asbestos",
    "mercury", "fluorescent", "oil", "fuel", "acid", "bleach",
    "circuit board", "pcb", "integrated circuit", "processor socket",
    "motherboard", "e-waste", "electronic waste",
)
RECYCLABLE_MATERIALS = (
    "cardboard", "paper", "pet", "plastic bottle", "glass", "aluminium",
    "aluminum", "tin", "steel", "copper", "textile scrap",
)
REPAIRABLE_KINDS = (
    "fan", "chair", "table", "lamp", "bicycle", "bike", "shoe", "shoes",
    "bag", "jacket", "electronics", "appliance", "furniture", "toy",
)
DONATABLE_KINDS = (
    "clothes", "clothing", "shirt", "shoes", "book", "books", "toy",
    "blanket", "jacket", "bag",
)


def _text(item: dict) -> str:
    parts = [item.get("name", ""), item.get("material", ""),
             item.get("condition", ""), " ".join(item.get("hazards") or [])]
    return " ".join(str(p) for p in parts).lower()


def route_item(item: dict, answers: dict | None = None) -> dict:
    """Return {route, reason, needs_verification}.

    answers: optional user answers keyed by item name, e.g.
    {"electric fan": {"still_works": False}}.
    """
    answers = answers or {}
    name = str(item.get("name", "")).lower()
    condition = str(item.get("condition", "")).lower()
    confidence = float(item.get("confidence") or 0)
    text = _text(item)
    ans = {}
    if isinstance(answers, dict):
        ans = answers.get(str(item.get("id", "")), answers.get(name, {})) or {}

    # 1. Safety first: anything hazardous never goes to sell/donate.
    if item.get("hazards") or any(k in text for k in HAZARD_KEYWORDS):
        return {"route": "hazardous",
                "reason": "Possible hazardous material — take to an official "
                          "hazardous-waste / e-waste facility. Do not open, "
                          "burn, or throw in household trash.",
                "needs_verification": False}

    # 2. Low confidence: ask the user before routing.
    if confidence and confidence < 0.5:
        return {"route": "donate",
                "reason": "Low detection confidence — confirm the item first.",
                "needs_verification": True}

    broken = any(w in condition for w in
                 ("broken", "damaged", "torn", "cracked", "not working",
                  "worn out", "rusty", "stained"))
    good = any(w in condition for w in
               ("good", "working", "intact", "like new", "usable", "clean"))

    # 3. Verification answers override the photo guess.
    if ans.get("still_works") is True:
        return {"route": "sell",
                "reason": "Confirmed working — list it for sale.",
                "needs_verification": False}
    if ans.get("still_works") is False:
        return {"route": "repair",
                "reason": "Confirmed not working — repair before reuse.",
                "needs_verification": False}

    # 4. Recyclable material in bulk / scrap condition.
    if any(m in text for m in RECYCLABLE_MATERIALS) and not good:
        return {"route": "recycle",
                "reason": "Recyclable material — sort and take to a waste bank.",
                "needs_verification": False}

    # 5. Broken but repairable kind.
    if broken and any(k in name for k in REPAIRABLE_KINDS):
        return {"route": "repair",
                "reason": "Damaged but repairable — fix before deciding.",
                "needs_verification": True}

    # 6. Good condition: sell valuable kinds, donate the rest.
    if good and any(k in name for k in REPAIRABLE_KINDS):
        return {"route": "sell",
                "reason": "Good condition — it still has resale value.",
                "needs_verification": False}
    if any(k in name for k in DONATABLE_KINDS):
        return {"route": "donate",
                "reason": "Usable by someone else — donate.",
                "needs_verification": not good}

    if broken:
        return {"route": "recycle",
                "reason": "Broken with no clear repair path — recycle parts.",
                "needs_verification": True}
    return {"route": "donate",
            "reason": "No damage seen — pass it on.",
            "needs_verification": True}


def route_all(items: list[dict], answers: dict | None = None) -> list[dict]:
    from .validate import confidence_label

    out = []
    for item in items:
        r = route_item(item, answers)
        confidence = float(item.get("confidence") or 0)
        out.append({
            **item, **r,
            "confidence_label": item.get("confidence_label")
            or confidence_label(confidence),
            # Hazardous is sticky: verification answers may escalate a
            # route, never downgrade a hazardous item to sell/donate.
            "overridable": r["route"] != "hazardous",
        })
    return out


def summarize(routed: list[dict]) -> dict:
    counts = {r: 0 for r in ROUTES}
    for item in routed:
        counts[item["route"]] = counts.get(item["route"], 0) + 1
    return counts
