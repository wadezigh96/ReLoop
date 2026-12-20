import io
import json
import os
import sys
import urllib.error
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent.parent))
from reloop import client

JPEG = b"\xff\xd8\xfffake-jpeg"
OK_BODY = {"model": "nvidia/Nemotron-3.5-Super-VL", "usage": {"total_tokens": 10},
           "choices": [{"message": {"content": json.dumps({"items": [
               {"name": "chair", "condition": "damaged", "material": "wood",
                "confidence": 0.9, "hazards": [],
                "suggested_route": "repair",
                "verification_question": None}]})}}]}


class FakeResp:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return json.dumps(OK_BODY).encode()


def _http_error(code, detail=b"error"):
    return urllib.error.HTTPError("https://x", code, "err", {},
                                  io.BytesIO(detail))


def test_analyze_bytes_validates_items():
    with patch.dict(os.environ, {"NEBIUS_API_KEY": "test-key"}), \
            patch.object(client.urllib.request, "urlopen",
                         return_value=FakeResp()):
        result = client.analyze_photo_bytes(JPEG)
    assert result["items"][0]["name"] == "chair"
    assert result["items"][0]["confidence_label"] == "Likely"


def test_retry_on_429_then_success():
    calls = {"n": 0}

    def flaky(req, timeout=None):
        calls["n"] += 1
        if calls["n"] == 1:
            raise _http_error(429)
        return FakeResp()

    with patch.dict(os.environ, {"NEBIUS_API_KEY": "test-key"}), \
            patch.object(client.urllib.request, "urlopen", flaky), \
            patch.object(client.time, "sleep", lambda s: None):
        result = client.analyze_photo_bytes(JPEG)
    assert calls["n"] == 2 and result["items"]


def test_no_retry_on_401():
    calls = {"n": 0}

    def denied(req, timeout=None):
        calls["n"] += 1
        raise _http_error(401, b"bad key")

    with patch.dict(os.environ, {"NEBIUS_API_KEY": "test-key"}), \
            patch.object(client.urllib.request, "urlopen", denied):
        try:
            client.analyze_photo_bytes(JPEG)
            assert False
        except client.ProviderError as e:
            assert "401" in str(e) and "test-key" not in str(e)
    assert calls["n"] == 1


def test_missing_key_is_clear_error():
    env = {k: v for k, v in os.environ.items()
           if k not in ("NEBIUS_API_KEY", "RELOOP_CONNECTOR")}
    with patch.dict(os.environ, env, clear=True):
        assert not client.has_credentials()
        try:
            client.analyze_photo_bytes(JPEG)
            assert False
        except client.ProviderError as e:
            assert "NEBIUS_API_KEY" in str(e)
