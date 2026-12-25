"""Listing drafts and waste-bank deposit cards.

Shared by the web app and the MCP server. Drafts only use facts the
user/model actually reported — no invented prices, weights, or claims.

Listing gate: only clearly usable items may be listed — good visible
condition, or a positive verification answer. Hazardous items,
single-use waste, and unknown/unverified items are refused, even if
the caller asks for a sell/donate route explicitly.
"""
from __future__ import annotations

from .routing import route_item
from .validate import (ValidationError, validate_answers, validate_item,
                       validate_weight_kg)


def draft_listing(raw_item: dict, route: str | None = None,
                  answers: dict | None = None) -> dict:
    item = validate_item(raw_item)
    decided = route_item(item, validate_answers(answers))
    if decided["route"] == "hazardous" or route == "hazardous":
        raise ValidationError(
            "hazardous items cannot be listed — take them to an official "
            "hazardous-waste / e-waste facility")
    if not decided["listing_eligible"]:
        raise ValidationError(
            f"not listable yet ({decided['route']}): {decided['reason']} "
            "Listings are only drafted for clearly usable items — "
            "good condition, or confirmed usable by the owner.")
    route = route or decided["route"]
    if route not in ("sell", "donate"):
        raise ValidationError(
            f"draft_listing only drafts sell/donate listings, not {route!r}")
    if route != decided["route"]:
        raise ValidationError(
            f"route is {decided['route']!r} by the rules; refusing to "
            f"draft it as {route!r}")
    verb = "For sale" if route == "sell" else "Free to a good home"
    title = f"{verb}: {item['name']}"[:120]
    lines = [
        title,
        "",
        f"Condition: {item['condition']}",
    ]
    if item["material"]:
        lines.append(f"Material: {item['material']}")
    lines += [
        "",
        "Please check the item in person before taking it. "
        "No price is set here — agree it with the owner.",
        "",
        "Drafted with ReLoop from a pile photo; details may need "
        "correction by the owner.",
    ]
    return {"mode": "draft", "route": route, "title": title,
            "body": "\n".join(lines), "item": item}


def deposit_card(raw_items: list, weights_kg: dict | None = None) -> dict:
    """Waste-bank deposit card for deposit-eligible recycle items.

    Single-use waste (bandages, tissues, trash-bag liners,
    foil/multilayer snack packets and sachets) routes to
    recycle/trash honestly but is never a waste-bank deposit.
    weights_kg maps item id or name -> kilograms the USER weighed.
    Weight is never guessed from a photo; unweighed items are listed
    without a weight and excluded from the total. No waste-bank
    points or money value is estimated — rates differ per bank, so
    the card reports weighed kilograms only.
    """
    from .validate import validate_items

    items = validate_items(raw_items)
    weights = weights_kg or {}
    if not isinstance(weights, dict):
        raise ValidationError("weights_kg must be an object")
    rows, total, skipped = [], 0.0, []
    name_weight_used: set = set()
    for item in items:
        decided = route_item(item)
        if decided["route"] != "recycle" or not decided["deposit_eligible"]:
            skipped.append({"name": item["name"], "route": decided["route"]})
            continue
        if item["id"] in weights:
            weight = weights[item["id"]]
        elif item["name"] in weights \
                and item["name"] not in name_weight_used:
            # A name-keyed weight is one weighing; applying it to every
            # same-named row would double-count the same kilograms.
            # Weigh same-named items separately by id instead.
            weight = weights[item["name"]]
            name_weight_used.add(item["name"])
        else:
            weight = None
        weight = validate_weight_kg(weight) if weight is not None else None
        if weight is not None:
            total += weight
        rows.append({"id": item["id"], "name": item["name"],
                     "material": item["material"] or "mixed",
                     "weight_kg": weight})
    lines = ["ReLoop waste-bank deposit card", ""]
    for row in rows:
        weight = (f"{row['weight_kg']} kg" if row["weight_kg"] is not None
                  else "not weighed yet")
        lines.append(f"- {row['name']} ({row['material']}): {weight}")
    if not rows:
        lines.append("- No waste-bank deposit items in this pile.")
    lines += ["", f"Total weighed: {round(total, 3)} kg "
                  "(user-entered weights only)"]
    return {"mode": "draft", "card": "\n".join(lines), "rows": rows,
            "total_kg": round(total, 3), "skipped": skipped}
