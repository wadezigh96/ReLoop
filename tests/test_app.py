import json
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent.parent))
import app


def test_demo_payload_routes_items():
    d = app.demo_payload()
    assert d["mode"] == "demo" and d["items"]
    assert sum(d["summary"].values()) == len(d["items"])


def test_analyze_payload_uses_mocked_nemotron():
    fake = {"model": "nvidia/Nemotron-3.5-Super-VL", "usage": {},
            "items": [{"name": "electric fan", "condition": "broken",
                       "material": "plastic", "confidence": 0.9,
                       "hazards": [], "suggested_route": "repair",
                       "verification_question": "Does the fan still turn on?"},
                      {"name": "swollen lithium battery", "condition": "damaged",
                       "material": "lithium", "confidence": 0.95,
                       "hazards": ["swollen battery"],
                       "suggested_route": "hazardous",
                       "verification_question": None}]}
    import base64
    with patch.object(app, "analyze_photo_bytes", return_value=fake):
        d = app.analyze_payload(base64.b64encode(b"\xff\xd8\xfffakejpg").decode(),
                                "image/jpeg")
    routes = {i["name"]: i["route"] for i in d["items"]}
    assert routes["electric fan"] == "repair"
    assert routes["swollen lithium battery"] == "hazardous"


def test_demo_photo_embedded_jpeg():
    # /demo-photo.jpg must work in a fresh checkout/deploy where the
    # binary fixture is absent: bytes are embedded as base64 text.
    assert app.DEMO_PHOTO_BYTES[:3] == b"\xff\xd8\xff"  # JPEG magic
    assert app.DEMO_PHOTO_BYTES[-2:] == b"\xff\xd9"  # JPEG EOI
    assert len(app.DEMO_PHOTO_BYTES) > 10_000


def test_logo_svg_and_dark_identity():
    logo = (Path(__file__).parent.parent / "static" / "logo.svg").read_text()
    assert logo.count("<path") >= 5  # five route arcs + arrowhead
    assert "#06231F" in logo and "#A3E635" in logo
    html = (Path(__file__).parent.parent / "static" / "index.html").read_text()
    assert '/logo.svg' in html and '#06231F' in html
    assert '#faf7f0' not in html  # old cream identity is gone
