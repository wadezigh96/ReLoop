"""Deterministic routing rules for ReLoop.

The vision model only reports what it sees (item, visible condition,
material, hazards). The route is decided here, by transparent rules,
never by the model alone.

Safety/quality gates, in order:
1. Hazardous items never sell/donate and cannot be overridden.
2. Single-use waste (trash-bag liners, bandages, tissues, packaging,
   foil/multilayer snack packets and sachets) is never listed and
   never put on a waste-bank deposit card — multilayer foil is not a
   waste-bank deposit.
3. Unknown / unverified items route to "check" (check first) with a
   verification question — never straight to sell/donate.
4. Electronics (including power strips / extension cords) need a
   confirmed "still works safely" answer before any listing; a
   pending verification question keeps them in "check". An
   unconfirmed battery device stays in "check", and a confirmed-dead
   battery device is hazardous e-waste.
5. Listings are eligible only for clearly usable sell/donate items:
   good visible condition, or a positive verification answer.
"""
from __future__ import annotations

import re

ROUTES = ("check", "repair", "sell", "donate", "recycle", "hazardous")

HAZARD_KEYWORDS = (
    "battery", "batteries", "lithium", "swollen", "chemical", "paint",
    "solvent", "pesticide", "gas canister", "propane", "asbestos",
    "mercury", "fluorescent", "oil", "fuel", "acid", "bleach",
    "circuit board", "pcb", "integrated circuit", "processor socket",
    "motherboard", "e-waste", "electronic waste",
)
# Disposable / single-use waste: never a listing, never a deposit.
# Foil/multilayer snack packets and sachets belong here: waste banks
# do not accept multilayer foil as a deposit.
SINGLE_USE_KEYWORDS = (
    "trash bag", "garbage bag", "bin liner", "trash liner",
    "plastic bags", "bandage", "adhesive strip", "plaster strip",
    "tissue", "paper towel", "napkin", "wet wipe", "diaper",
    "packaging", "wrapper", "disposable", "single-use", "single use",
    "food container", "styrofoam",
    "snack packet", "snack wrapper", "foil packet", "foil wrapper",
    "chip packet", "chip bag", "crisp packet", "food packet",
    "coffee packet", "noodle packet", "seasoning packet",
    "sauce packet", "condiment packet", "sachet",
    "multilayer packaging", "multilayer foil", "metallized film",
    "metallised film",
)
# A foil/multilayer material in packet form is single-use packaging,
# whatever the model called it ("gold foil snack packet (Indocafe)").
FOIL_MATERIALS = ("foil", "multilayer", "metallized", "metallised")
PACKET_FORMS = ("packet", "wrapper", "sachet", "packaging", "pouch")
# Devices that contain a battery: unknown state = check, dead = e-waste.
BATTERY_DEVICES = (
    "power bank", "powerbank", "phone", "smartphone", "laptop",
    "tablet", "earbuds", "earphones", "wireless speaker", "vape",
)
# Small electrical accessories: confirmed working -> donate (low value),
# confirmed dead -> e-waste, unconfirmed -> check. Power strips and
# extension cords count: a photo cannot prove every outlet is safe.
SMALL_ELECTRICS = (
    "power adapter", "adapter", "charger", "charging cable", "usb cable",
    "cable", "plug", "extension cord", "extension lead",
    "power strip", "power board", "power outlet", "multi plug",
    "multiplug", "surge protector", "socket", "outlet", "outlets",
)
# Words that mark an item/question as electrical even when the model
# named the item oddly; with a pending verification question these
# stay in "check" until the owner answers.
ELECTRIC_MARKERS = (
    "power", "electric", "electrical", "outlet", "outlets", "socket",
    "plug", "charger", "adapter", "cable", "voltage", "extension cord",
)
# Electronics whose working state a photo cannot prove.
ELECTRONICS = BATTERY_DEVICES + SMALL_ELECTRICS + (
    "fan", "lamp", "appliance", "electronics", "electronic device",
    "device", "monitor", "tv", "television", "computer", "printer",
    "microwave", "fridge", "refrigerator", "washing machine", "radio",
    "speaker", "camera", "console",
)
UNCERTAIN_MARKERS = (
    "possible", "possibly", "unidentified", "unknown", "partially visible",
    "maybe", "mystery", "unrecognised", "unrecognized",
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
    "blanket", "jacket", "bag", "basket", "pot", "bin", "hat",
)
TEXTILE_KINDS = (
    "clothes", "clothing", "shirt", "jacket", "blanket", "fabric",
    "textile", "dress", "jeans", "towel", "sheet", "hat", "bag",
    "handbag", "shoes", "shoe", "plush", "stuffed",
)


def _text(item: dict) -> str:
    parts = [item.get("name", ""), item.get("material", ""),
             item.get("condition", ""), " ".join(item.get("hazards") or [])]
    return " ".join(str(p) for p in parts).lower()


def _has(name: str, keywords) -> bool:
    """Word-boundary keyword match (so 'trash bag' != sellable 'bag')."""
    return any(re.search(r"\b" + re.escape(k) + r"\b", name)
               for k in keywords)


def _is_single_use(name: str, material: str = "") -> bool:
    """Single-use waste, including foil/multilayer packets.

    A snack packet named without the word "packaging" ("gold foil
    snack packet") is still multilayer packaging: recycle/trash
    honestly, never a listing and never a waste-bank deposit.
    """
    if _has(name, SINGLE_USE_KEYWORDS):
        return True
    foil_like = _has(f"{name} {material}", FOIL_MATERIALS)
    return foil_like and _has(name, PACKET_FORMS)


def _result(route, reason, needs_verification=False, question=None,
            listing_eligible=False, deposit_eligible=False):
    return {"route": route, "reason": reason,
            "needs_verification": needs_verification,
            "verification_question": question,
            "listing_eligible": listing_eligible,
            "deposit_eligible": deposit_eligible}


def _check(reason, question):
    return _result("check", reason, needs_verification=True,
                   question=question)


def route_item(item: dict, answers: dict | None = None) -> dict:
    """Return {route, reason, needs_verification, verification_question,
    listing_eligible, deposit_eligible}.

    answers: optional user answers keyed by item id or name, e.g.
    {"electric fan": {"still_works": False}}. still_works means the
    user confirmed the item works / is still usable, per its question.
    """
    answers = answers or {}
    name = str(item.get("name", "")).lower()
    condition = str(item.get("condition", "")).lower() or "unknown"
    confidence = float(item.get("confidence") or 0)
    text = _text(item)
    ans = {}
    if isinstance(answers, dict):
        ans = answers.get(str(item.get("id", "")),
                          answers.get(name, {})) or {}
    confirmed = ans.get("still_works")  # True / False / None

    broken = any(w in condition for w in
                 ("broken", "damaged", "torn", "cracked", "not working",
                  "worn out", "rusty", "stained"))
    good = condition == "good" or any(
        w in condition for w in ("working", "intact", "like new",
                                 "usable", "clean"))
    worn = "worn" in condition
    unknown = not (broken or good or worn)
    battery_device = _has(name, BATTERY_DEVICES)
    small_electric = _has(name, SMALL_ELECTRICS)
    electronic = _has(name, ELECTRONICS)
    uncertain = _has(name, UNCERTAIN_MARKERS)
    material = str(item.get("material", "")).lower()
    pending_question = item.get("verification_question") or None
    # Electrical by name or by the model's own pending question
    # (e.g. a power strip asked "do all outlets still work?").
    electric_hint = electronic or _has(
        f"{name} {pending_question or ''}".lower(), ELECTRIC_MARKERS)

    # 1. Safety first: hazardous never sells/donates, never overridden.
    #    A bare "possible power bank" is not proven hazardous, but a
    #    named battery / swollen / chemical item is.
    if item.get("hazards") or _has(text, HAZARD_KEYWORDS):
        return _result(
            "hazardous",
            "Possible hazardous material — take to an official "
            "hazardous-waste / e-waste facility. Do not open, burn, "
            "or throw in household trash.")

    # 2. Single-use waste is never a listing or a waste-bank deposit,
    #    whatever its visible condition or a verification answer says.
    #    Foil/multilayer snack packets and sachets count: waste banks
    #    do not accept multilayer foil as a deposit.
    if _is_single_use(name, material):
        return _result(
            "recycle",
            "Single-use waste — not something to sell or donate. "
            "Recycle only if local rules accept it clean; otherwise "
            "household trash. Not a waste-bank deposit.")

    # 3. Verification answers decide checked items.
    if confirmed is True:
        if small_electric:
            return _result(
                "donate",
                "Confirmed working — pass the electrical accessory on "
                "free; too small to sell honestly.",
                listing_eligible=True)
        if _has(name, TEXTILE_KINDS) or _has(name, DONATABLE_KINDS):
            return _result(
                "donate", "Confirmed still usable — donate it.",
                listing_eligible=True)
        if _has(name, ("bottle", "bottles", "container", "containers")):
            return _result(
                "recycle",
                "Confirmed empty — sort and take to a waste bank.",
                deposit_eligible=True)
        return _result(
            "sell", "Confirmed working/usable — list it for sale.",
            listing_eligible=True)
    if confirmed is False:
        if battery_device:
            return _result(
                "hazardous",
                "Battery device that does not work safely — official "
                "e-waste facility. Do not sell, donate, open, or bin it.")
        if small_electric:
            return _result(
                "hazardous",
                "Dead adapter/charger/power strip is e-waste — official "
                "e-waste facility, not household trash or a listing.")
        if _has(name, ("bottle", "bottles", "container", "containers")):
            return _result(
                "hazardous",
                "Container may hold chemicals — official "
                "hazardous-waste facility. Do not pour it out.")
        if _has(name, TEXTILE_KINDS):
            return _result(
                "recycle",
                "No longer usable — textile recycling / waste bank.",
                deposit_eligible=True)
        if electronic or _has(name, REPAIRABLE_KINDS):
            return _result(
                "repair", "Confirmed not working — repair before reuse.")
        return _result(
            "recycle", "Confirmed not usable — recycle the material.",
            deposit_eligible=_has(text, RECYCLABLE_MATERIALS))

    # 4. Low confidence or uncertain identity: check first.
    if confidence and confidence < 0.5:
        return _check(
            "Not sure what this is yet — confirm the item before any "
            "sell/donate decision.",
            "What is this item, and is it still usable?")
    if uncertain and not _has(text, RECYCLABLE_MATERIALS):
        if battery_device:
            return _check(
                "Unidentified possible battery device — check first. "
                "Never list it until it is identified and proven safe.",
                "Is it a power bank, and does it charge safely with no "
                "swelling, heat, smell, or damage?")
        if small_electric:
            return _check(
                "Partly seen adapter/charger — check first. Do not "
                "list an untested adapter.",
                "Does it power a device safely, with no frayed cable, "
                "heat, or smell?")
        return _check(
            "Identity or condition is unclear from the photo — check "
            "first before any sell/donate decision.",
            "What is this exactly, and is it still usable?")

    # 5. Electronics: a photo cannot prove they work safely. Any
    #    electrical item with a pending verification question stays
    #    in "check" — never donate/sell or listed — until the owner
    #    answers Yes (a power strip in "good" visible condition is
    #    still untested until every outlet is confirmed).
    if electric_hint and not broken:
        if battery_device:
            return _check(
                "Battery device, state unknown — check first. An "
                "unproven battery is never listed for sale/donation.",
                pending_question or
                "Does it charge and work safely, with no swelling, "
                "heat, smell, or damage?")
        if small_electric:
            return _check(
                "Electrical accessory, state unknown — check first. "
                "Do not list an untested adapter, charger, or power "
                "strip.",
                pending_question or
                "Does it power a device safely, with no frayed cable, "
                "heat, or smell?")
        return _check(
            "Electronics, working state unproven — check first.",
            pending_question or
            "Does it still turn on and work safely?")

    # 6. Containers of unknown contents, then clear recyclable material.
    if unknown and _has(name, ("bottle", "bottles", "container",
                               "containers", "canister", "jar")):
        return _check(
            "Container, contents unknown — check first. Never pour "
            "out or deposit an unidentified liquid.",
            "Is it empty and clean, with no chemical contents?")
    if _has(text, RECYCLABLE_MATERIALS) and not good:
        return _result(
            "recycle",
            "Recyclable material — sort and take to a waste bank.",
            deposit_eligible=True)

    # 7. Unknown condition: check first, never straight to a listing.
    if unknown:
        return _check(
            "Condition unknown — check first. Nothing is listed "
            "until the owner confirms it is usable.",
            "Is it clean, intact, and still usable?")

    # 8. Broken but repairable kind.
    if broken and _has(name, REPAIRABLE_KINDS):
        return _result(
            "repair", "Damaged but repairable — fix before deciding.",
            needs_verification=True,
            question="Is it worth repairing, or is it beyond repair?")

    # 9. Worn: possibly donatable, but only after the owner confirms
    #    it is still usable. No listing yet.
    if worn:
        if _has(name, TEXTILE_KINDS) or _has(name, DONATABLE_KINDS):
            return _check(
                "Worn — check first. Donate only if still clean and "
                "usable; otherwise recycle.",
                "Is it torn, stained, or still usable?")
        # Deposit only for material a waste bank actually takes;
        # worn foil/multilayer and other non-deposit material is
        # recycle/trash, not a deposit-card row.
        return _result(
            "recycle", "Worn out — recycle the material.",
            deposit_eligible=_has(text, RECYCLABLE_MATERIALS))

    # 10. Good condition: sell valuable kinds, donate the rest.
    if good and _has(name, ("shoes", "shoe", "bicycle", "bike",
                            "furniture", "chair", "table")):
        return _result(
            "sell", "Good condition — it still has resale value.",
            listing_eligible=True)
    if good:
        return _result(
            "donate", "Good condition — usable by someone else.",
            listing_eligible=True)

    if broken:
        return _result(
            "recycle", "Broken with no clear repair path — recycle parts.",
            needs_verification=True,
            deposit_eligible=_has(text, RECYCLABLE_MATERIALS),
            question="Can any part still be reused?")
    return _check(
        "Not enough information — check first.",
        "Is it clean, intact, and still usable?")


def route_all(items: list[dict], answers: dict | None = None) -> list[dict]:
    from .validate import confidence_label

    out = []
    for item in items:
        r = route_item(item, answers)
        confidence = float(item.get("confidence") or 0)
        merged = {**item, **r}
        # Keep the model's question when the rules did not set a
        # more specific one; a check route always carries a question.
        # A decided route carries no pending question: once the owner
        # answers Yes, the question must not reappear on the listing.
        if merged.get("needs_verification"):
            if not merged.get("verification_question"):
                merged["verification_question"] = item.get(
                    "verification_question")
        else:
            merged["verification_question"] = None
        merged["confidence_label"] = item.get("confidence_label") \
            or confidence_label(confidence)
        # Hazardous (and single-use waste) is sticky: verification
        # answers may escalate a route, never downgrade these.
        merged["overridable"] = r["route"] != "hazardous" and not \
            _is_single_use(str(item.get("name", "")).lower(),
                           str(item.get("material", "")).lower())
        out.append(merged)
    return out


def summarize(routed: list[dict]) -> dict:
    counts = {r: 0 for r in ROUTES}
    for item in routed:
        counts[item["route"]] = counts.get(item["route"], 0) + 1
    return counts
