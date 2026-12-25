"""ReLoop web app — stdlib only.

Run:  python3 app.py            # http://localhost:8000
Live analysis needs NEBIUS_API_KEY in the environment (or, inside Muse,
the Secure Vault connector). Without a key the app runs in clearly
labelled demo mode with a recorded real Nemotron result.
"""
from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from reloop.client import ProviderError, analyze_photo_bytes, has_credentials
from reloop.demo_photo import DEMO_PHOTO_BYTES
from reloop.routing import route_all, summarize
from reloop.validate import (ValidationError, decode_base64_photo,
                             validate_answers, validate_items)

ROOT = Path(__file__).parent
DEMO_RESULT = ROOT / "fixtures" / "demo_result.json"
MAX_BODY = 12 * 1024 * 1024  # 12 MB upload cap


def has_key() -> bool:
    return has_credentials()


def demo_payload() -> dict:
    data = json.loads(DEMO_RESULT.read_text())
    items = route_all(validate_items(data["items"]))
    return {"mode": "demo", "model": data.get("model", "recorded"),
            "items": items, "summary": summarize(items)}


def analyze_payload(image_b64: str, mime: str = "image/jpeg") -> dict:
    raw, _mime = decode_base64_photo(image_b64)
    result = analyze_photo_bytes(raw)
    items = route_all(result["items"])
    return {"mode": "live", "model": result["model"], "usage": result["usage"],
            "items": items, "summary": summarize(items)}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        try:
            self._get()
        except Exception:  # never drop the connection on one request
            self._send(500, {"error": "Something went wrong on the "
                                      "server. Please retry."})

    def _get(self):
        if self.path in ("/", "/index.html"):
            self._send(200, (ROOT / "static" / "index.html").read_bytes(),
                       "text/html; charset=utf-8")
        elif self.path in ("/logo.svg", "/favicon.svg", "/favicon.ico"):
            self._send(200, (ROOT / "static" / "logo.svg").read_bytes(),
                       "image/svg+xml")
        elif self.path == "/api/health":
            self._send(200, {"ok": True, "live": has_key(),
                             "model": "nvidia/Nemotron-3.5-Super-VL"})
        elif self.path == "/api/demo":
            self._send(200, demo_payload())
        elif self.path == "/demo-photo.jpg":
            # Embedded copy: the binary fixture is not in the repo/deploy.
            self._send(200, DEMO_PHOTO_BYTES, "image/jpeg")
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return self._send(400, {"error": "invalid Content-Length"})
        if length < 0:
            return self._send(400, {"error": "invalid Content-Length"})
        if length > MAX_BODY:
            return self._send(413, {"error": "photo too large (max 12 MB)"})
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return self._send(400, {"error": "invalid JSON"})
        if not isinstance(body, dict):
            return self._send(400, {"error": "request body must be "
                                              "a JSON object"})
        if self.path == "/api/analyze":
            if not has_key() and not os.environ.get("RELOOP_CONNECTOR"):
                return self._send(200, {**demo_payload(),
                    "note": "No NEBIUS_API_KEY set — showing recorded demo."})
            if not body.get("image_b64"):
                return self._send(400, {"error": "Please take or upload "
                                                  "a photo first."})
            try:
                return self._send(200, analyze_payload(
                    body["image_b64"], body.get("mime", "image/jpeg")))
            except ValidationError as e:  # bad photo from the user
                return self._send(400, {"error": str(e)})
            except ProviderError as e:
                # Honest failure, no fabricated items, no raw provider
                # body and never the key. The UI offers demo / retry.
                return self._send(502, {
                    "error": str(e),
                    "code": "analysis_unavailable",
                    "provider_status": e.status})
            except Exception:  # never leak internals to the phone
                return self._send(500, {
                    "error": "Live analysis is unavailable right now. "
                             "Try the demo photo, or retry in a few "
                             "minutes.",
                    "code": "analysis_unavailable"})
        if self.path == "/api/reroute":
            try:
                items = route_all(validate_items(body.get("items", [])),
                                  validate_answers(body.get("answers", {})))
            except ValidationError as e:
                return self._send(400, {"error": str(e)})
            return self._send(200, {"items": items,
                                    "summary": summarize(items)})
        return self._send(404, {"error": "not found"})

    def log_message(self, *a):  # quiet
        pass


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    print(f"ReLoop on http://localhost:{port} "
          f"({'live' if has_key() else 'demo'} mode)")
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
