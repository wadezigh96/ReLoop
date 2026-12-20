import base64
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import mcp_server
from reloop.outputs import deposit_card, draft_listing
from reloop.validate import (ValidationError, confidence_label,
                             decode_base64_photo, sniff_image,
                             validate_answers, validate_items)

FAN = {"name": "electric fan", "condition": "broken", "material": "plastic",
       "confidence": 0.9, "hazards": [], "suggested_route": "repair",
       "verification_question": "Does the fan still turn on?"}
BATTERY = {"name": "swollen lithium battery", "condition": "damaged",
           "material": "lithium", "confidence": 0.95,
           "hazards": ["swollen battery"], "suggested_route": "hazardous",
           "verification_question": None}
CARDBOARD = {"name": "cardboard boxes", "condition": "worn",
             "material": "cardboard", "confidence": 0.9, "hazards": [],
             "suggested_route": "recycle", "verification_question": None}


def _call(name, args):
    resp = mcp_server.handle({"jsonrpc": "2.0", "id": 1,
                              "method": "tools/call",
                              "params": {"name": name, "arguments": args}})
    return resp["result"]


def test_initialize_and_tools_list():
    init = mcp_server.handle({"id": 1, "method": "initialize", "params": {}})
    assert init["result"]["serverInfo"]["name"] == "reloop"
    tools = mcp_server.handle({"id": 2, "method": "tools/list"})
    names = [t["name"] for t in tools["result"]["tools"]]
    assert names == ["analyze_pile_photo", "route_items",
                     "draft_listing", "deposit_card"]


def test_route_items_hazardous_cannot_be_overridden():
    result = _call("route_items", {
        "items": [BATTERY],
        "answers": {"swollen lithium battery": {"still_works": True}}})
    item = result["structuredContent"]["items"][0]
    assert item["route"] == "hazardous" and item["overridable"] is False
    assert result["structuredContent"]["mode"] == "rules"


def test_route_items_answer_by_id_changes_route():
    result = _call("route_items", {
        "items": [dict(FAN, id="fan-1")],
        "answers": {"fan-1": {"still_works": True}}})
    assert result["structuredContent"]["items"][0]["route"] == "sell"


def test_analyze_without_key_is_labelled_demo(monkeypatch=None):
    import os
    saved = {k: os.environ.pop(k, None)
             for k in ("NEBIUS_API_KEY", "RELOOP_CONNECTOR")}
    try:
        result = _call("analyze_pile_photo",
                       {"image_base64": base64.b64encode(
                           b"\xff\xd8\xfffake").decode()})
        payload = result["structuredContent"]
        assert payload["mode"] == "demo" and payload["items"]
    finally:
        for k, v in saved.items():
            if v is not None:
                os.environ[k] = v


def test_analyze_rejects_both_inputs():
    result = _call("analyze_pile_photo",
                   {"photo_path": "/tmp/x.jpg", "image_base64": "AAAA"})
    assert result["isError"]


def test_draft_listing_refuses_hazardous():
    result = _call("draft_listing", {"item": BATTERY, "route": "sell"})
    assert result["isError"] and "hazardous" in result["content"][0]["text"]


def test_draft_listing_no_invented_price():
    # Electronics list only after the owner confirms they work.
    draft = draft_listing(dict(FAN, condition="good"), "sell",
                          {"electric fan": {"still_works": True}})
    assert "For sale: electric fan" in draft["body"]
    assert "$" not in draft["body"]


def test_draft_listing_refuses_unverified_and_single_use():
    for raw, route in (
            ({"name": "white two-pin power adapter",
              "condition": "unknown", "material": "plastic",
              "confidence": 0.9, "hazards": []}, "sell"),
            ({"name": "black plastic trash bag liner",
              "condition": "good", "material": "plastic",
              "confidence": 0.9, "hazards": []}, "sell"),
            ({"name": "pink adhesive strip or bandage",
              "condition": "unknown", "material": "unknown",
              "confidence": 0.9, "hazards": []}, "donate"),
            (dict(FAN, condition="good"), "sell")):  # unconfirmed fan
        try:
            draft_listing(raw, route)
            assert False, f"expected refusal for {raw['name']}"
        except ValidationError:
            pass


def test_deposit_card_excludes_single_use_waste():
    card = deposit_card([
        {"name": "pink adhesive strip or bandage", "condition": "unknown",
         "material": "unknown", "confidence": 0.9, "hazards": []},
        {"name": "black plastic trash bag liner", "condition": "good",
         "material": "plastic", "confidence": 0.9, "hazards": []},
        CARDBOARD], {"cardboard boxes": 1.0})
    assert [r["name"] for r in card["rows"]] == ["cardboard boxes"]
    assert card["total_kg"] == 1.0 and len(card["skipped"]) == 2


def test_deposit_card_excludes_foil_snack_packets():
    # Live retest 21 Dec 2026: Indocafe foil packets were deposit rows.
    card = deposit_card([
        {"name": "Gold Foil Snack Packet (Indocafe)", "condition": "worn",
         "material": "foil", "confidence": 0.85, "hazards": []},
        {"name": "Pink And Gold Foil Snack Packet", "condition": "worn",
         "material": "foil", "confidence": 0.8, "hazards": []},
        CARDBOARD], {"cardboard boxes": 1.0})
    assert [r["name"] for r in card["rows"]] == ["cardboard boxes"]
    assert "Indocafe" not in card["card"]
    assert len(card["skipped"]) == 2


def test_draft_listing_refuses_unanswered_power_strip():
    strip = {"name": "White Power Strip With Multiple Outlets",
             "condition": "good", "material": "plastic",
             "confidence": 0.9, "hazards": [],
             "verification_question":
                 "Do all outlets on the power strip still work?"}
    try:
        draft_listing(strip, "donate")
        assert False, "expected refusal for unanswered power strip"
    except ValidationError:
        pass
    draft = draft_listing(
        strip, "donate",
        {"white power strip with multiple outlets":
         {"still_works": True}})
    assert "White Power Strip" in draft["body"]


def test_deposit_card_user_weights_only():
    card = deposit_card([CARDBOARD, FAN], {"cardboard boxes": 2.5})
    assert card["total_kg"] == 2.5
    assert card["skipped"][0]["name"] == "electric fan"
    unweighed = deposit_card([CARDBOARD])
    assert unweighed["total_kg"] == 0
    assert "not weighed yet" in unweighed["card"]


def test_validate_items_caps_and_clamps():
    items = validate_items([dict(FAN, confidence=7, name="x" * 500)])
    assert items[0]["confidence"] == 1.0
    assert len(items[0]["name"]) == 200
    assert items[0]["confidence_label"] == "Likely"
    try:
        validate_items([FAN] * 51)
        assert False, "expected cap"
    except ValidationError:
        pass


def test_confidence_labels():
    assert confidence_label(0.9) == "Likely"
    assert confidence_label(0.6) == "Probably"
    assert confidence_label(0.2) == "Not sure"


def test_image_magic_bytes_and_size():
    assert sniff_image(b"\xff\xd8\xff\xe0rest") == "image/jpeg"
    assert sniff_image(b"\x89PNG\r\n\x1a\nrest") == "image/png"
    for bad in (b"", b"not an image", b"\xff\xd8\xff" + b"0" * (9 * 1024 * 1024)):
        try:
            sniff_image(bad)
            assert False, "expected rejection"
        except ValidationError:
            pass


def test_base64_photo_validation():
    raw, mime = decode_base64_photo(
        "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xffx").decode())
    assert mime == "image/jpeg" and raw.startswith(b"\xff\xd8")
    try:
        decode_base64_photo("!!!not-base64!!!")
        assert False
    except ValidationError:
        pass


def test_answers_only_still_works_bool():
    assert validate_answers({"a": {"route": "sell"}}) == {"a": {}}
    try:
        validate_answers({"a": {"still_works": "yes"}})
        assert False
    except ValidationError:
        pass
