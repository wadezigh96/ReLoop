"""Input validation shared by the web app and the MCP server.

Everything from a photo, a model, or an MCP caller is untrusted data:
strings are capped, numbers are clamped, images are checked by magic
bytes (never by file name), and item counts are bounded.
"""
from __future__ import annotations

import base64
import binascii
import re

MAX_PHOTO_BYTES = 8 * 1024 * 1024          # 8 MB decoded photo cap
MAX_ITEMS = 50
MAX_STRING = 200
CONDITIONS = ("good", "worn", "damaged", "broken", "unknown")
ROUTES = ("check", "repair", "sell", "donate", "recycle", "hazardous")

_MAGIC = (
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
)


class ValidationError(ValueError):
    """Caller input failed validation; message is safe to show."""


def sniff_image(raw: bytes) -> str:
    """Return the MIME type from magic bytes, or raise."""
    if not raw:
        raise ValidationError("photo is empty")
    if len(raw) > MAX_PHOTO_BYTES:
        raise ValidationError(
            f"photo too large ({len(raw)} bytes, max {MAX_PHOTO_BYTES})")
    for magic, mime in _MAGIC:
        if raw.startswith(magic):
            return mime
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    raise ValidationError("photo is not a JPEG, PNG, GIF, or WebP image")


def decode_base64_photo(value: str) -> tuple[bytes, str]:
    """Decode a base64 (or data-URL) photo; return (bytes, mime)."""
    if not isinstance(value, str) or not value.strip():
        raise ValidationError("image_base64 must be a non-empty string")
    text = value.strip()
    if text.startswith("data:"):
        head, _, text = text.partition(",")
        if ";base64" not in head:
            raise ValidationError("data URL must be base64-encoded")
    # Reject oversized payloads before decoding them into memory.
    if len(text) > (MAX_PHOTO_BYTES * 4 // 3) + 1024:
        raise ValidationError("photo too large (max 8 MB decoded)")
    try:
        raw = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        raise ValidationError("image_base64 is not valid base64") from None
    return raw, sniff_image(raw)


def _clean_str(value, field: str) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be a string")
    # Strip control characters (prompt-injection / log noise) and cap length.
    value = re.sub(r"[\x00-\x1f\x7f]", " ", value).strip()
    return value[:MAX_STRING]


def confidence_label(confidence: float) -> str:
    if confidence >= 0.8:
        return "Likely"
    if confidence >= 0.5:
        return "Probably"
    return "Not sure"


def validate_item(raw, index: int = 0) -> dict:
    """Normalize one item dict from the model or an MCP caller."""
    if not isinstance(raw, dict):
        raise ValidationError(f"items[{index}] must be an object")
    name = _clean_str(raw.get("name"), f"items[{index}].name")
    if not name:
        raise ValidationError(f"items[{index}].name is required")
    condition = _clean_str(raw.get("condition"), "condition").lower() or "unknown"
    if condition not in CONDITIONS:
        condition = "unknown"
    try:
        confidence = float(raw.get("confidence") or 0)
    except (TypeError, ValueError):
        raise ValidationError(
            f"items[{index}].confidence must be a number") from None
    confidence = min(1.0, max(0.0, confidence))
    hazards_raw = raw.get("hazards") or []
    if not isinstance(hazards_raw, list):
        raise ValidationError(f"items[{index}].hazards must be a list")
    hazards = [_clean_str(h, "hazards") for h in hazards_raw[:10]]
    hazards = [h for h in hazards if h]
    suggested = _clean_str(raw.get("suggested_route"), "suggested_route").lower()
    if suggested not in ROUTES:
        suggested = "donate"
    question = raw.get("verification_question")
    question = _clean_str(question, "verification_question") or None
    return {
        "id": _clean_str(raw.get("id"), "id") or f"item-{index + 1}",
        "name": name,
        "condition": condition,
        "material": _clean_str(raw.get("material"), "material"),
        "confidence": confidence,
        "confidence_label": confidence_label(confidence),
        "hazards": hazards,
        "suggested_route": suggested,
        "verification_question": question,
    }


def validate_items(raw) -> list[dict]:
    if not isinstance(raw, list):
        raise ValidationError("items must be a list")
    if len(raw) > MAX_ITEMS:
        raise ValidationError(f"too many items (max {MAX_ITEMS})")
    return [validate_item(item, i) for i, item in enumerate(raw)]


def validate_answers(raw) -> dict:
    """Answers keyed by item id or name: {key: {"still_works": bool}}.

    Only the still_works boolean is read. Answers can never set a route
    or clear a hazard — routing rules stay in charge.
    """
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValidationError("answers must be an object")
    out = {}
    for key, value in list(raw.items())[:MAX_ITEMS]:
        if not isinstance(value, dict):
            raise ValidationError(f"answers[{key!r}] must be an object")
        clean = {}
        if "still_works" in value:
            if not isinstance(value["still_works"], bool):
                raise ValidationError(
                    f"answers[{key!r}].still_works must be true or false")
            clean["still_works"] = value["still_works"]
        out[_clean_str(key, "answers key")] = clean
    return out


def validate_weight_kg(value, field: str = "weight_kg") -> float:
    if isinstance(value, bool):  # True is not "1 kg the user weighed"
        raise ValidationError(f"{field} must be a number")
    try:
        weight = float(value)
    except (TypeError, ValueError):
        raise ValidationError(f"{field} must be a number") from None
    if not (0 < weight <= 1000):
        raise ValidationError(f"{field} must be between 0 and 1000 kg")
    return round(weight, 3)
