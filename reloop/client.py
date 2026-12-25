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

Failure contract: every provider failure (timeout, 401/402/403/429/
5xx, invalid JSON, unexpected shape) raises ProviderError with an
honest, user-safe message — never the key, never the raw provider
body, never a fabricated result. Callers show the message and offer
the recorded demo photo / a retry instead.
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
from .validate import ValidationError, sniff_image, validate_items

BASE_URL = os.environ.get("NEBIUS_BASE_URL",
                          "https://api.tokenfactory.nebius.com/v1/")
MODEL = os.environ.get("NEBIUS_MODEL", "nvidia/Nemotron-3.5-Super-VL")
DEFAULT_TIMEOUT = 120
MAX_RETRIES = 2


UNAVAILABLE = ("Live analysis is unavailable right now. "
               "Try the demo photo, or retry in a few minutes.")


class ProviderError(RuntimeError):
    """Token Factory call failed; message never contains the key.

    status: provider HTTP status when there is one (401/402/429/...),
    else None (timeout, network, invalid model output).
    """

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


def _http_message(code: int) -> str:
    if code in (401, 403):
        why = "the API key was rejected or has no access"
    elif code == 402:
        why = "the Nebius account has no available balance/credits"
    elif code == 429:
        why = "the provider rate limit was hit"
    elif code >= 500:
        why = "the provider returned a server error"
    else:
        why = "the provider rejected the request"
    return f"{UNAVAILABLE} (Token Factory HTTP {code}: {why}.)"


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
    last_error: ProviderError | None = None
    for attempt in range(MAX_RETRIES + 1):
        try:
            with urllib.request.urlopen(_request(payload),
                                        timeout=timeout) as resp:
                body = json.load(resp)
            if not isinstance(body, dict):
                raise ProviderError(
                    f"{UNAVAILABLE} (Provider returned an unexpected "
                    "response.)")
            return body
        except ProviderError:
            raise
        except json.JSONDecodeError:
            # e.g. an HTML error/wake-up page instead of JSON.
            raise ProviderError(
                f"{UNAVAILABLE} (Provider returned invalid JSON.)"
            ) from None
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:500]
            if e.code == 400 and "response_format" in detail \
                    and payload.get("response_format", {}).get("type") \
                    == "json_schema":
                payload = {**payload,
                           "response_format": {"type": "json_object"}}
                continue
            # Raw provider body is never surfaced to the user.
            if e.code == 429 or e.code >= 500:
                last_error = ProviderError(_http_message(e.code),
                                           status=e.code)
            else:
                raise ProviderError(_http_message(e.code),
                                    status=e.code) from None
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            timed_out = isinstance(e, TimeoutError) or isinstance(
                getattr(e, "reason", None), TimeoutError)
            last_error = ProviderError(
                f"{UNAVAILABLE} (Token Factory "
                f"{'timed out' if timed_out else 'is unreachable'}.)")
        if attempt < MAX_RETRIES:
            time.sleep(1.5 * (attempt + 1))
    raise last_error or ProviderError(UNAVAILABLE)


def _parse_items(content) -> list[dict]:
    if not isinstance(content, str) or not content.strip():
        raise ProviderError(
            f"{UNAVAILABLE} (Model returned no usable output.)")
    if "</think>" in content:
        content = content.rsplit("</think>", 1)[1]
    content = content.strip().removeprefix("```json") \
        .removesuffix("```").strip()
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError:
        start, end = content.find("{"), content.rfind("}")
        if start < 0 or end <= start:
            raise ProviderError(
                f"{UNAVAILABLE} (Model returned non-JSON output.)"
            ) from None
        try:
            parsed = json.loads(content[start:end + 1])
        except json.JSONDecodeError:
            raise ProviderError(
                f"{UNAVAILABLE} (Model returned invalid JSON.)"
            ) from None
    if not isinstance(parsed, dict) \
            or not isinstance(parsed.get("items"), list):
        raise ProviderError(
            f"{UNAVAILABLE} (Model returned an unexpected result "
            "shape.)")
    try:
        return validate_items(parsed["items"])
    except ValidationError:
        raise ProviderError(
            f"{UNAVAILABLE} (Model returned invalid items.)") from None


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
        raise ProviderError(
            f"{UNAVAILABLE} (Unexpected Token Factory response.)"
        ) from None
    usage = body.get("usage")
    model = body.get("model")
    return {"items": _parse_items(content),
            "usage": usage if isinstance(usage, dict) else {},
            "model": model if isinstance(model, str) and model else MODEL}


def analyze_photo(path: str | Path, timeout: int = DEFAULT_TIMEOUT) -> dict:
    return analyze_photo_bytes(Path(path).read_bytes(), timeout=timeout)
