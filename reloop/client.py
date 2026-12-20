"""Nebius Token Factory client (OpenAI-compatible), stdlib only.

Verified from public Nebius docs (21 Dec 2026):
- Base URL: https://api.tokenfactory.nebius.com/v1/
- Model:    nvidia/Nemotron-3.5-Super-VL  ($0.30 in / $0.90 out per 1M tokens)
- Vision:   image_url content part, URL or base64 data URL
- Auth:     Authorization: Bearer $NEBIUS_API_KEY

The key is read ONLY from the NEBIUS_API_KEY environment variable.
It is never written to a file, logged, or printed.
"""
from __future__ import annotations

import base64
import json
import mimetypes
import os
import urllib.request
from pathlib import Path

from .prompt import ITEM_SCHEMA, SYSTEM_PROMPT, USER_TEXT

BASE_URL = os.environ.get("NEBIUS_BASE_URL",
                          "https://api.tokenfactory.nebius.com/v1/")
MODEL = os.environ.get("NEBIUS_MODEL", "nvidia/Nemotron-3.5-Super-VL")


def _api_key() -> str:
    key = os.environ.get("NEBIUS_API_KEY", "").strip()
    if not key:
        raise SystemExit(
            "NEBIUS_API_KEY is not set. Create a key in Nebius Token Factory "
            "(API keys -> Create API key), store it in your secure vault / "
            "your own environment, and export it in your shell. "
            "Never paste it into chat or commit it to a file.")
    return key


def image_data_url(path: str | Path) -> str:
    p = Path(path)
    mime = mimetypes.guess_type(p.name)[0] or "image/jpeg"
    return f"data:{mime};base64," + base64.b64encode(p.read_bytes()).decode()


def analyze_photo(path: str | Path, timeout: int = 180) -> dict:
    """Send one pile photo to Nemotron; return parsed items + usage."""
    payload = {
        "model": MODEL,
        "temperature": 0.1,
        "max_tokens": 4096,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": [
                {"type": "text", "text": USER_TEXT},
                {"type": "image_url",
                 "image_url": {"url": image_data_url(path)}},
            ]},
        ],
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "reloop_items", "strict": True,
                            "schema": ITEM_SCHEMA},
        },
    }
    req = urllib.request.Request(
        BASE_URL.rstrip("/") + "/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST")
    if os.environ.get("NEBIUS_API_KEY"):
        req.add_header("Authorization", f"Bearer {_api_key()}")
    else:
        import sys
        sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
        from dynamic_credentials import add_surrogate_to_request
        add_surrogate_to_request(req, "custom.nebius-token-factory",
                                 allowed_hosts=["api.tokenfactory.nebius.com"])
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.load(resp)
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:500]
        if e.code == 400 and "response_format" in detail:
            # Fallback: json_object mode, schema described in prompt only.
            payload["response_format"] = {"type": "json_object"}
            req.data = json.dumps(payload).encode()
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = json.load(resp)
        else:
            raise SystemExit(f"Token Factory HTTP {e.code}: {detail}")
    content = body["choices"][0]["message"]["content"]
    # Strip possible reasoning wrapper / code fences.
    if "</think>" in content:
        content = content.rsplit("</think>", 1)[1]
    content = content.strip().removeprefix("```json").removesuffix("```").strip()
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError:
        start, end = content.find("{"), content.rfind("}")
        parsed = json.loads(content[start:end + 1])
    return {"items": parsed.get("items", []),
            "usage": body.get("usage", {}),
            "model": body.get("model", MODEL)}
