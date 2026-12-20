"""ReLoop MCP server — stdio, standard library only.

Lets Claude (Desktop/Code), Grok, Codex, Muse, and any other MCP
client call ReLoop as tools:

- analyze_pile_photo  photo path OR base64 -> items + routes
- route_items         items + verification answers -> routes
- draft_listing       one sell/donate item -> listing draft
- deposit_card        recycle items + user weights -> waste-bank card

Run:  python3 mcp_server.py
Live analysis needs NEBIUS_API_KEY in the environment (or, inside
Muse, RELOOP_CONNECTOR=1 for the Secure Vault connector). Without
credentials, analyze_pile_photo returns a clearly labelled recorded
demo result — mode is present in EVERY response.

Safety: photo size/type caps, optional RELOOP_ALLOWED_PHOTO_DIRS
allowlist for path input, hazardous routing is sticky and cannot be
downgraded by verification answers, listing drafts refuse hazardous
items, weights are user-entered only.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

from reloop.client import ProviderError, analyze_photo_bytes, has_credentials
from reloop.outputs import deposit_card, draft_listing
from reloop.routing import route_all, summarize
from reloop.validate import (ValidationError, decode_base64_photo,
                             sniff_image, validate_answers, validate_items)

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "reloop", "version": "0.2.0"}

ITEM_SCHEMA = {
    "type": "object",
    "properties": {
        "id": {"type": "string"},
        "name": {"type": "string"},
        "condition": {"type": "string",
                      "enum": ["good", "worn", "damaged", "broken", "unknown"]},
        "material": {"type": "string"},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        "hazards": {"type": "array", "items": {"type": "string"}},
        "suggested_route": {"type": "string"},
        "verification_question": {"type": ["string", "null"]},
    },
    "required": ["name"],
}

TOOLS = [
    {
        "name": "analyze_pile_photo",
        "description": (
            "Analyze one photo of a pile of unused/broken household "
            "items with NVIDIA Nemotron vision on Nebius Token Factory. "
            "Returns each item with condition, material, confidence "
            "label, and a deterministic route (check/repair/sell/"
            "donate/recycle/hazardous). Unknown/unverified items and "
            "untested electronics route to check, never a listing; "
            "single-use waste is never listed. Without a Nebius key, "
            "returns a labelled recorded demo (mode=demo)."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "photo_path": {"type": "string",
                               "description": "Local path to a JPEG/PNG/"
                                              "WebP photo (max 8 MB)"},
                "image_base64": {"type": "string",
                                 "description": "Base64 or data-URL photo "
                                                "(max 8 MB decoded)"},
            },
        },
    },
    {
        "name": "route_items",
        "description": (
            "Route already-detected items with ReLoop's transparent "
            "rules. Verification answers ({item_id_or_name: "
            "{still_works: bool}}) can change repair/sell routes but "
            "can NEVER downgrade a hazardous item."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "items": {"type": "array", "items": ITEM_SCHEMA},
                "answers": {"type": "object"},
            },
            "required": ["items"],
        },
    },
    {
        "name": "draft_listing",
        "description": (
            "Draft a sell/donate listing for one clearly usable item. "
            "Refuses hazardous, single-use waste, and unknown/"
            "unverified items (pass answers={name:{still_works:true}} "
            "after the owner confirms). Never invents a price."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "item": ITEM_SCHEMA,
                "route": {"type": "string", "enum": ["sell", "donate"]},
                "answers": {"type": "object"},
            },
            "required": ["item"],
        },
    },
    {
        "name": "deposit_card",
        "description": (
            "Build a waste-bank deposit card for recycle-route items. "
            "weights_kg maps item id/name to kilograms the user "
            "weighed; weight is never guessed from a photo."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "items": {"type": "array", "items": ITEM_SCHEMA},
                "weights_kg": {"type": "object"},
            },
            "required": ["items"],
        },
    },
]


def _demo_result() -> dict:
    data = json.loads((ROOT / "fixtures" / "demo_result.json").read_text())
    items = route_all(validate_items(data["items"]))
    return {"mode": "demo", "model": data.get("model", "recorded"),
            "note": "Recorded real Nemotron result (no Nebius key set). "
                    "Set NEBIUS_API_KEY for live analysis.",
            "items": items, "summary": summarize(items)}


def _read_photo_path(path_value) -> bytes:
    if not isinstance(path_value, str) or not path_value.strip():
        raise ValidationError("photo_path must be a non-empty string")
    path = Path(path_value).expanduser().resolve()
    allowed = os.environ.get("RELOOP_ALLOWED_PHOTO_DIRS", "")
    if allowed:
        roots = [Path(d).expanduser().resolve()
                 for d in allowed.split(os.pathsep) if d.strip()]
        if not any(path == r or r in path.parents for r in roots):
            raise ValidationError(
                "photo_path is outside RELOOP_ALLOWED_PHOTO_DIRS")
    if not path.is_file():
        raise ValidationError(f"photo not found: {path}")
    raw = path.read_bytes()
    sniff_image(raw)  # size + magic-byte check
    return raw


def call_tool(name: str, args: dict) -> dict:
    if not isinstance(args, dict):
        raise ValidationError("tool arguments must be an object")
    if name == "analyze_pile_photo":
        has_path = bool(args.get("photo_path"))
        has_b64 = bool(args.get("image_base64"))
        if has_path == has_b64:
            raise ValidationError(
                "give exactly one of photo_path or image_base64")
        if not has_credentials():
            return _demo_result()
        raw = (_read_photo_path(args["photo_path"]) if has_path
               else decode_base64_photo(args["image_base64"])[0])
        result = analyze_photo_bytes(raw)
        items = route_all(result["items"])
        return {"mode": "live", "model": result["model"],
                "usage": result["usage"], "items": items,
                "summary": summarize(items)}
    if name == "route_items":
        items = route_all(validate_items(args.get("items")),
                          validate_answers(args.get("answers")))
        return {"mode": "rules", "items": items,
                "summary": summarize(items)}
    if name == "draft_listing":
        return draft_listing(args.get("item") or {}, args.get("route"),
                             args.get("answers"))
    if name == "deposit_card":
        return deposit_card(args.get("items") or [], args.get("weights_kg"))
    raise ValidationError(f"unknown tool: {name}")


def handle(message: dict) -> dict | None:
    method = message.get("method", "")
    msg_id = message.get("id")
    if method.startswith("notifications/"):
        return None
    try:
        if method == "initialize":
            result = {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": SERVER_INFO,
                "instructions": (
                    "ReLoop routes unused household items from one pile "
                    "photo. Check mode in every result: demo means a "
                    "recorded result, not the user's photo. Hazardous "
                    "items must go to an official facility; never list "
                    "them for sale or donation."),
            }
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            params = message.get("params") or {}
            try:
                payload = call_tool(params.get("name", ""),
                                    params.get("arguments") or {})
                result = {
                    "content": [{"type": "text",
                                 "text": json.dumps(payload)}],
                    "structuredContent": payload,
                    "isError": False,
                }
            except (ValidationError, ProviderError) as e:
                result = {
                    "content": [{"type": "text", "text": str(e)}],
                    "isError": True,
                }
        else:
            return {"jsonrpc": "2.0", "id": msg_id,
                    "error": {"code": -32601,
                              "message": f"method not found: {method}"}}
    except Exception as e:  # never crash the stdio loop on one call
        return {"jsonrpc": "2.0", "id": msg_id,
                "error": {"code": -32603, "message": str(e)[:300]}}
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        response = handle(message)
        if response is not None:
            sys.stdout.write(json.dumps(response) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
