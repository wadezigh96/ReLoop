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
    assert r["route"] == "check" and r["needs_verification"]
    assert not r["listing_eligible"]


# --- Regression: live pile that produced junk listings (21 Dec 2026) ---
USER_PILE = [
    item("white rectangular device (possible power bank)",
         "unknown", "unknown"),
    item("black waste bin", "good", "plastic"),
    item("black plastic trash bag liner", "good", "plastic"),
    item("white two-pin power adapter", "unknown", "plastic"),
    item("white power adapter (partially visible, top right)",
         "unknown", "plastic"),
    item("pink adhesive strip or bandage", "unknown", "unknown"),
]


def test_user_pile_no_junk_listings():
    routed = route_all(USER_PILE)
    by_name = {i["name"]: i for i in routed}
    # Only the clearly usable waste bin may be listed (donate).
    listed = [i["name"] for i in routed if i["listing_eligible"]]
    assert listed == ["black waste bin"]
    assert by_name["black waste bin"]["route"] == "donate"
    # Possible power bank + adapters: check first, with a question.
    for name in ("white rectangular device (possible power bank)",
                 "white two-pin power adapter",
                 "white power adapter (partially visible, top right)"):
        r = by_name[name]
        assert r["route"] == "check" and r["needs_verification"], name
        assert r["verification_question"], name
    # Single-use waste: recycle/trash, never listed, never a deposit.
    for name in ("black plastic trash bag liner",
                 "pink adhesive strip or bandage"):
        r = by_name[name]
        assert r["route"] == "recycle", name
        assert not r["listing_eligible"] and not r["deposit_eligible"]


def test_unknown_condition_never_sell_or_donate():
    for name in ("wooden stool", "clothes", "shoes", "mystery box"):
        r = route_item(item(name, "unknown"))
        assert r["route"] == "check" and not r["listing_eligible"], name


def test_electronics_need_confirmation_before_listing():
    fan = item("electric fan", "good")
    assert route_item(fan)["route"] == "check"
    ok = route_item(fan, {"electric fan": {"still_works": True}})
    assert ok["route"] == "sell" and ok["listing_eligible"]


def test_power_bank_confirmed_safe_sells_dead_is_hazardous():
    bank = item("power bank", "unknown")
    assert route_item(bank)["route"] == "check"
    ok = route_item(bank, {"power bank": {"still_works": True}})
    assert ok["route"] == "sell" and ok["listing_eligible"]
    dead = route_item(bank, {"power bank": {"still_works": False}})
    assert dead["route"] == "hazardous" and not dead["listing_eligible"]


def test_adapter_confirmed_donates_dead_is_ewaste():
    adapter = item("white two-pin power adapter", "unknown", "plastic")
    ok = route_item(adapter, {adapter["name"]: {"still_works": True}})
    assert ok["route"] == "donate" and ok["listing_eligible"]
    dead = route_item(adapter, {adapter["name"]: {"still_works": False}})
    assert dead["route"] == "hazardous"


def test_single_use_never_listed_even_if_confirmed():
    liner = item("black plastic trash bag liner", "good", "plastic")
    r = route_item(liner, {liner["name"]: {"still_works": True}})
    assert r["route"] == "recycle" and not r["listing_eligible"]


def test_worn_clothes_check_then_donate_or_recycle():
    clothes = item("mixed clothing", "worn", "cotton")
    assert route_item(clothes)["route"] == "check"
    ok = route_item(clothes, {"mixed clothing": {"still_works": True}})
    assert ok["route"] == "donate" and ok["listing_eligible"]
    bad = route_item(clothes, {"mixed clothing": {"still_works": False}})
    assert bad["route"] == "recycle" and bad["deposit_eligible"]


def test_summary_counts_all_routes():
    routed = route_all([item("battery", "broken"), item("clothes", "good"),
                        item("cardboard", "worn", "cardboard")])
    s = summarize(routed)
    assert s["hazardous"] == 1 and s["donate"] == 1 and s["recycle"] == 1


# --- Regression: live retest screenshot (21 Dec 2026) ---
# Foil snack packets landed on the waste-bank deposit card, and a
# good-looking power strip was DONATE/listed while its verification
# question was still unanswered.
def test_foil_snack_packets_never_deposit_or_listing():
    for name, material in (
            ("Gold Foil Snack Packet (Indocafe)", "foil"),
            ("Pink And Gold Foil Snack Packet", "foil"),
            ("coffee sachet", "multilayer foil"),
            ("shiny pouch", "metallized film")):
        r = route_item(item(name, "worn", material))
        assert r["route"] == "recycle", name
        assert not r["listing_eligible"], name
        assert not r["deposit_eligible"], name
        # Even a "still usable" answer cannot make it a deposit.
        confirmed = route_item(
            item(name, "worn", material),
            {name.lower(): {"still_works": True}})
        assert confirmed["route"] == "recycle", name
        assert not confirmed["deposit_eligible"], name
    routed = route_all([item("Gold Foil Snack Packet (Indocafe)",
                             "worn", "foil")])
    assert routed[0]["overridable"] is False


def test_worn_deposit_only_for_waste_bank_material():
    paper = route_item(item("old magazines", "worn", "paper"))
    assert paper["route"] == "recycle" and paper["deposit_eligible"]
    ceramic = route_item(item("chipped ceramic mug", "worn", "ceramic"))
    assert ceramic["route"] == "recycle"
    assert not ceramic["deposit_eligible"]


def test_power_strip_unanswered_is_check_not_donate():
    strip = item("White Power Strip With Multiple Outlets",
                 "good", "plastic")
    strip["verification_question"] = \
        "Do all outlets on the power strip still work?"
    r = route_item(strip)
    assert r["route"] == "check" and r["needs_verification"]
    assert not r["listing_eligible"] and not r["deposit_eligible"]
    assert r["verification_question"] == strip["verification_question"]
    # Only a Yes answer may list it; No is e-waste, never a listing.
    key = strip["name"].lower()
    ok = route_item(strip, {key: {"still_works": True}})
    assert ok["route"] == "donate" and ok["listing_eligible"]
    dead = route_item(strip, {key: {"still_works": False}})
    assert dead["route"] == "hazardous" and not dead["listing_eligible"]
    # Answered items carry no pending question in route_all output.
    routed = route_all([strip], {key: {"still_works": True}})
    assert routed[0]["route"] == "donate"
    assert routed[0]["verification_question"] is None


def test_electrical_accessories_and_pending_question_check_first():
    for name in ("extension cord", "surge protector",
                 "white power board"):
        r = route_item(item(name, "good", "plastic"))
        assert r["route"] == "check" and not r["listing_eligible"], name
    # Electrical by its pending question alone: still check first.
    odd = item("white strip on the floor", "good", "plastic")
    odd["verification_question"] = "Do all outlets still work safely?"
    r = route_item(odd)
    assert r["route"] == "check" and not r["listing_eligible"]
