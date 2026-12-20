import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from reloop.routing import route_item, route_all, summarize


def item(name, condition="unknown", material="", confidence=0.9, hazards=None):
    return {"name": name, "condition": condition, "material": material,
            "confidence": confidence, "hazards": hazards or [],
            "suggested_route": "donate", "verification_question": None}


def test_hazardous_battery_never_sold():
    r = route_item(item("swollen lithium battery", "damaged"))
    assert r["route"] == "hazardous"


def test_hazard_list_wins_over_good_condition():
    r = route_item(item("paint can", "good", hazards=["chemical paint"]))
    assert r["route"] == "hazardous"


def test_broken_fan_repairs_and_asks():
    r = route_item(item("electric fan", "broken"))
    assert r["route"] == "repair" and r["needs_verification"]


def test_verification_answer_changes_route():
    fan = item("electric fan", "broken")
    assert route_item(fan, {"electric fan": {"still_works": True}})["route"] == "sell"
    assert route_item(fan, {"electric fan": {"still_works": False}})["route"] == "repair"


def test_cardboard_recycles():
    r = route_item(item("cardboard boxes", "worn", "cardboard"))
    assert r["route"] == "recycle"


def test_good_shoes_sell():
    assert route_item(item("shoes", "good"))["route"] == "sell"


def test_clothes_donate():
    assert route_item(item("clothes", "good"))["route"] == "donate"


def test_low_confidence_asks_first():
    r = route_item(item("mystery object", "unknown", confidence=0.3))
    assert r["needs_verification"]


def test_summary_counts_all_routes():
    routed = route_all([item("battery", "broken"), item("clothes", "good"),
                        item("cardboard", "worn", "cardboard")])
    s = summarize(routed)
    assert s["hazardous"] == 1 and s["donate"] == 1 and s["recycle"] == 1
