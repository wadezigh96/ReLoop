# Deploying the ReLoop demo

The app is stdlib-only Python. It needs one environment variable for
live analysis: `NEBIUS_API_KEY` (Nebius Token Factory). Without it the
app still serves the clearly labelled recorded demo, so judges can
always try something.

## Option A — Hugging Face Spaces (free, Docker)
1. Create a Space, SDK = Docker, visibility Public.
2. Push this repo (the included `Dockerfile` listens on `$PORT`, default 7860 via `PORT` env if set by the host).
3. Space Settings → Variables and secrets → add secret `NEBIUS_API_KEY`.
4. Open the Space URL, run the demo photo, then one real upload.

## Option B — Render / Railway / Fly free tier
1. New web service from the GitHub repo, start command `python3 app.py`.
2. Add env `NEBIUS_API_KEY`. The host sets `PORT` automatically.
3. Verify `/api/health` returns `{"ok": true, "live": true}`.

## Guardrails before sharing the URL
- Set a small spend cap / watch Token Factory balance: one photo costs
  well under one cent at Nemotron list prices, but a public URL can be
  abused. Demo mode is the safe fallback if credits run out.
- Credits expire 90 days after issuance — the demo must stay reachable
  through judging (to ~9 Apr 2027), so check the expiry date and keep
  demo mode working without a key.
- Never commit the key. It lives only in host secrets / Secure Vault.
