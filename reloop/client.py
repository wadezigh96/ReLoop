"""Nebius Token Factory client (OpenAI-compatible), stdlib only.

Verified from public Nebius docs (21 Dec 2026):
- Base URL: https://api.tokenfactory.nebius.com/v1/
- Model:    nvidia/Nemotron-3.5-Super-VL  ($0.30 in / $0.90 out per 1M tokens)
- Vision:   image_url content part, URL or base64 data URL
- Auth:     Authorization: Bearer $NEBIUS_API_KEY

The key is read ONLY from the NEBIUS_API_KEY environment variable (or,
inside Muse, the Secure Vault connector surrogate). It is never
written to a file, logged, or printed.

Retries: network errors, HTTP 429 and 5xx are retried up to 2 extra
times with backoff. Other 4xx are never retried, except the one
response_format fallback (json_schema -> json_object).
"""
from __future__ import annotations

import base64
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

from .prompt import ITEM_SCHEMA, SYSTEM_PROMPT, USER_TEXT
from .validate import sniff_image, validate_items

BASE_URL = os.environ.get("NEBIUS_BASE_URL",
                          "https://api.tokenfactory.nebius.com/v1/")
MODEL = os.environ.get("NEBIUS_MODEL", "nvidia/Nemotron-3.5-Super-VL")
DEFAULT_TIMEOUT = 120
MAX_RETRIES = 2


class ProviderError(RuntimeError):
    """Token Factory call failed; message never contains the key."""


def has_credentials() -> bool:
    return bool(os.environ.get("NEBIUS_API_KEY")
                or os.environ.get("RELOOP_CONNECTOR"))


def _request(payload: dict) -> urllib.request.Request:
    req = urllib.request.Request(
        BASE_URL.rstrip("/") + "/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST")
    key = os.environ.get("NEBIUS_API_KEY", "").strip()
    if key:
        req.add_header("Authorization", f"Bearer {key}")
    elif os.environ.get("RELOOP_CONNECTOR"):
        import sys
        sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
        from dynamic_credentials import add_surrogate_to_request
        add_surrogate_to_request(req, "custom.nebius-token-factory",
                                 allowed_hosts=["api.tokenfactory.nebius.com"])
    else:
        raise ProviderError(
            "NEBIUS_API_KEY is not set. Create a key in Nebius Token "
            "Factory (API keys -> Create API key) and put it in your "
            "environment / secure vault. Never paste it into chat.")
    return req


def _post(payload: dict, timeout: int) -> dict:
    last_error: Exception | None = None
    for attempt in range(MAX_RETRIES + 1):
        try:
            with urllib.request.urlopen(_request(payload),
                                        timeout=timeout) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:500]
            if e.code == 400 and "response_format" in detail \
                    and payload.get("response_format", {}).get("type") \
                    == "json_schema":
                payload = {**payload,
                           "response_format": {"type": "json_object"}}
                continue
            if e.code == 429 or e.code >= 500:
                last_error = ProviderError(f"Token Factory HTTP {e.code}")
            else:
                raise ProviderError(
                    f"Token Factory HTTP {e.code}: {detail}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last_error = ProviderError(f"Token Factory unreachable: {e}")
        if attempt < MAX_RETRIES:
            time.sleep(1.5 * (attempt + 1))
    raise last_error or ProviderError("Token Factory call failed")


def _parse_items(content: str) -> list[dict]:
    if "</think>" in content:
        content = content.rsplit("</think>", 1)[1]
    content = content.strip().removeprefix("```json") \
        .removesuffix("```").strip()
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError:
        start, end = content.find("{"), content.rfind("}")
        if start < 0 or end <= start:
            raise ProviderError("model returned non-JSON output") from None
        parsed = json.loads(content[start:end + 1])
    return validate_items(parsed.get("items", []))


def analyze_photo_bytes(raw: bytes, timeout: int = DEFAULT_TIMEOUT) -> dict:
    """Send one pile photo (bytes) to Nemotron; return validated items."""
    mime = sniff_image(raw)
    data_url = f"data:{mime};base64," + base64.b64encode(raw).decode()
    payload = {
        "model": MODEL,
        "temperature": 0.1,
        "max_tokens": 4096,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": [
                {"type": "text", "text": USER_TEXT},
                {"type": "image_url", "image_url": {"url": data_url}},
            ]},
        ],
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "reloop_items", "strict": True,
                            "schema": ITEM_SCHEMA},
        },
    }
    body = _post(payload, timeout)
    try:
        content = body["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise ProviderError("unexpected Token Factory response") from None
    return {"items": _parse_items(content),
            "usage": body.get("usage", {}),
            "model": body.get("model", MODEL)}


def analyze_photo(path: str | Path, timeout: int = DEFAULT_TIMEOUT) -> dict:
    return analyze_photo_bytes(Path(path).read_bytes(), timeout=timeout)
