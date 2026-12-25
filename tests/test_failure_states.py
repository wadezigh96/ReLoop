"""Provider failure states must degrade honestly, never fabricate.

Nebius timeout / 401 / 402 / 429 / 5xx / invalid JSON -> a clear
"analysis unavailable, try the demo photo / retry" message, no raw
provider body, no key, no invented items or listings. Also covers
the listing/deposit gates and deposit-weight math.
"""
import base64
import http.client
import io
import json
import os
import subprocess
import sys
import threading
import urllib.error
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent.parent))
import app
import mcp_server
from reloop import client
from reloop.outputs import deposit_card, draft_listing
from reloop.validate import ValidationError

JPEG = b"\xff\xd8\xfffake-jpeg"
KEY = {"NEBIUS_API_KEY": "test-key-never-leak"}


class FakeResp:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self.body


def _http_error(code, detail=b"raw provider detail must not leak"):
    return urllib.error.HTTPError("https://x", code, "err", {},
                                  io.BytesIO(detail))


def _analyze_with(urlopen):
    with patch.dict(os.environ, KEY), \
            patch.object(client.urllib.request, "urlopen", urlopen), \
            patch.object(client.time, "sleep", lambda s: None):
        try:
            client.analyze_photo_bytes(JPEG)
        except client.ProviderError as e:
            return e
    raise AssertionError("expected ProviderError")


def _assert_unavailable(e, status=None):
    msg = str(e)
    assert "Live analysis is unavailable" in msg
    assert "demo photo" in msg and "retry" in msg
    assert "raw provider detail" not in msg
    assert "test-key-never-leak" not in msg
    assert e.status == status


def test_http_402_no_balance_no_retry_friendly():
    calls = {"n": 0}

    def denied(req, timeout=None):
        calls["n"] += 1
        raise _http_error(402)

    e = _analyze_with(denied)
    _assert_unavailable(e, status=402)
    assert "balance" in str(e)
    assert calls["n"] == 1  # paying again will not fix an empty balance


def test_http_403_friendly_no_retry():
    calls = {"n": 0}

    def denied(req, timeout=None):
        calls["n"] += 1
        raise _http_error(403)

    _assert_unavailable(_analyze_with(denied), status=403)
    assert calls["n"] == 1


def test_http_429_and_5xx_retry_then_unavailable():
    for code in (429, 500, 503):
        calls = {"n": 0}

        def failing(req, timeout=None):
            calls["n"] += 1
            raise _http_error(code)

        _assert_unavailable(_analyze_with(failing), status=code)
        assert calls["n"] == client.MAX_RETRIES + 1


def test_timeout_retries_then_unavailable():
    calls = {"n": 0}

    def slow(req, timeout=None):
        calls["n"] += 1
        raise TimeoutError("timed out")

    e = _analyze_with(slow)
    _assert_unavailable(e)
    assert "timed out" in str(e)
    assert calls["n"] == client.MAX_RETRIES + 1


def test_network_error_unavailable():
    def down(req, timeout=None):
        raise urllib.error.URLError("connection refused")

    e = _analyze_with(down)
    _assert_unavailable(e)
    assert "unreachable" in str(e)


def test_invalid_json_body_unavailable_not_crash():
    e = _analyze_with(lambda req, timeout=None:
                      FakeResp(b"<html>waking up</html>"))
    _assert_unavailable(e)
    assert "invalid JSON" in str(e)


def test_broken_model_output_unavailable_not_crash():
    bodies = [
        "sorry, no json here",
        '{"items": [}',                       # broken JSON
        '{"items": {"a": 1}}',                # items not a list
        '{"items": [{"condition": "good"}]}',  # item without a name
        None,                                  # null content
        "",                                    # empty content
    ]
    for content in bodies:
        body = json.dumps({"choices": [{"message":
                                        {"content": content}}]}).encode()
        _assert_unavailable(_analyze_with(
            lambda req, timeout=None, b=body: FakeResp(b)))


# --- Web app: failure is a clean JSON error, never fabricated items ---

def _serve():
    server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def _post(server, path, payload):
    conn = http.client.HTTPConnection("127.0.0.1", server.server_port,
                                      timeout=10)
    conn.request("POST", path, json.dumps(payload),
                 {"Content-Type": "application/json"})
    resp = conn.getresponse()
    return resp.status, json.loads(resp.read())


def test_web_analyze_provider_failure_is_honest_502():
    server = _serve()
    try:
        err = client.ProviderError(
            "Live analysis is unavailable right now. Try the demo "
            "photo, or retry in a few minutes. (Token Factory HTTP "
            "402: the Nebius account has no available "
            "balance/credits.)", status=402)
        with patch.object(app, "has_key", return_value=True), \
                patch.object(app, "analyze_payload", side_effect=err):
            status, body = _post(server, "/api/analyze", {
                "image_b64": base64.b64encode(JPEG).decode()})
        assert status == 502
        assert body["code"] == "analysis_unavailable"
        assert body["provider_status"] == 402
        assert "demo photo" in body["error"]
        assert "items" not in body  # nothing fabricated
    finally:
        server.shutdown()


def test_web_analyze_bad_input_is_400_not_502():
    server = _serve()
    try:
        with patch.object(app, "has_key", return_value=True):
            status, body = _post(server, "/api/analyze", {})
            assert status == 400 and "photo" in body["error"]
            status, body = _post(server, "/api/analyze",
                                 {"image_b64": "!!!not-base64!!!"})
            assert status == 400
            status, _ = _post(server, "/api/analyze", ["not", "a", "dict"])
            assert status == 400
    finally:
        server.shutdown()


def test_web_health_and_demo_still_work():
    server = _serve()
    try:
        conn = http.client.HTTPConnection("127.0.0.1",
                                          server.server_port, timeout=10)
        conn.request("GET", "/api/health")
        health = json.loads(conn.getresponse().read())
        assert health["ok"] is True and "live" in health
        conn.request("GET", "/api/demo")
        demo = json.loads(conn.getresponse().read())
        assert demo["mode"] == "demo" and demo["items"]
    finally:
        server.shutdown()


# --- MCP: provider failure is isError, stdio loop stays alive ---

def test_mcp_analyze_provider_failure_no_fabrication():
    err = client.ProviderError(client.UNAVAILABLE, status=402)
    with patch.dict(os.environ, KEY), \
            patch.object(mcp_server, "analyze_photo_bytes",
                         side_effect=err):
        resp = mcp_server.handle({
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "analyze_pile_photo", "arguments": {
                "image_base64": base64.b64encode(JPEG).decode()}}})
    result = resp["result"]
    assert result["isError"] is True
    assert "unavailable" in result["content"][0]["text"]
    assert "structuredContent" not in result


def test_mcp_stdio_smoke():
    lines = "\n".join(json.dumps(m) for m in [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "route_items", "arguments": {"items": [
             {"name": "mystery object", "condition": "unknown",
              "material": "unknown", "confidence": 0.9,
              "hazards": []}]}}},
    ]) + "\n"
    env = {k: v for k, v in os.environ.items()
           if k not in ("NEBIUS_API_KEY", "RELOOP_CONNECTOR")}
    proc = subprocess.run(
        [sys.executable, str(Path(__file__).parent.parent
                             / "mcp_server.py")],
        input=lines, capture_output=True, text=True, timeout=30,
        env=env)
    assert proc.returncode == 0, proc.stderr
    replies = [json.loads(line) for line in proc.stdout.splitlines()]
    assert [r["id"] for r in replies] == [1, 2, 3]
    tools = [t["name"] for t in replies[1]["result"]["tools"]]
    assert "analyze_pile_photo" in tools
    item = replies[2]["result"]["structuredContent"]["items"][0]
    assert item["route"] == "check" and not item["listing_eligible"]


# --- Gates + deposit math regressions ---

def test_unknown_and_single_use_never_listed_or_deposited():
    unknown = {"name": "mystery object", "condition": "unknown",
               "material": "unknown", "confidence": 0.9, "hazards": []}
    tissue = {"name": "used tissue", "condition": "good",
              "material": "paper", "confidence": 0.95, "hazards": []}
    for route in ("sell", "donate"):
        # Unknown/untested: Check first, never a listing as-is.
        try:
            draft_listing(unknown, route)
            raise AssertionError("unknown item must not list untested")
        except ValidationError:
            pass
        # Single-use trash: never listed, even if "confirmed usable".
        try:
            draft_listing(tissue, route,
                          {"used tissue": {"still_works": True}})
            raise AssertionError("single-use waste must never list")
        except ValidationError:
            pass
    for raw in (unknown, tissue):
        card = deposit_card([raw], {raw["name"]: 1.0})
        assert card["rows"] == [] and card["total_kg"] == 0


def test_deposit_name_weight_not_double_counted():
    bottles = [{"name": "plastic bottles", "condition": "worn",
                "material": "plastic bottle", "confidence": 0.9,
                "hazards": []} for _ in range(2)]
    card = deposit_card(bottles, {"plastic bottles": 2.0})
    assert card["total_kg"] == 2.0  # one weighing, counted once
    weighed = [r for r in card["rows"] if r["weight_kg"] is not None]
    assert len(weighed) == 1
    # Per-id weights still add up normally.
    by_id = deposit_card(bottles, {"item-1": 1.5, "item-2": 0.5})
    assert by_id["total_kg"] == 2.0


def test_deposit_rejects_nonsense_weights():
    cardboard = {"name": "cardboard boxes", "condition": "worn",
                 "material": "cardboard", "confidence": 0.9,
                 "hazards": []}
    for bad in (True, -1, 0, float("nan"), float("inf"), "heavy"):
        try:
            deposit_card([cardboard], {"cardboard boxes": bad})
            raise AssertionError(f"weight {bad!r} must be rejected")
        except ValidationError:
            pass
