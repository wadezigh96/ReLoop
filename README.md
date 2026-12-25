<img src="static/logo.svg" alt="ReLoop logo — a loop of five route arcs" width="96">

# ReLoop — One Photo, Five Second Lives

Photograph one pile of unused or broken household items. **NVIDIA Nemotron
3.5 Super VL**, served by **Nebius Token Factory**, identifies every item,
its visible condition and material. Transparent app rules then route each
item to one of five second lives:

- 🔧 **Repair** — damaged but fixable
- 💚 **Sell** — good condition, still has value
- 💜 **Donate** — usable by someone else
- 🟠 **Recycle** — sorted for a waste bank (*bank sampah*)
- 🔴 **Hazardous** — official hazardous-waste / e-waste facility only

When a photo cannot decide, ReLoop asks one verification question
("Does the fan still turn on?") and the answer changes the route.
Unknown/unverified items and untested electronics (adapters, power
strips, possible power banks) route to **Check first** — never
straight to a listing, even when they look "good" and a verification
question is still unanswered.
Single-use waste (trash-bag liners, bandages, tissues, packaging,
foil/multilayer snack packets and sachets) is never listed and never
put on a waste-bank deposit card. A listing is
drafted only for clearly usable items: good visible condition, or
confirmed usable by the owner.
Outputs: an action card per item, a sell/donate listing draft, a
waste-bank deposit card, and kilograms diverted from weight **you**
enter — never guessed from the photo.

Built for the **Nebius AI Builder Hackathon** (deadline 12 Mar 2027).
For households, boarding-house rooms, families moving house, and waste
banks — anywhere piles of stuff sit undecided.

## How Nebius / Nemotron is used

Every live analysis is a runtime API call to Nebius Token Factory
(`POST https://api.tokenfactory.nebius.com/v1/chat/completions`,
OpenAI-compatible) with model `nvidia/Nemotron-3.5-Super-VL` and the pile
photo as a base64 `image_url` part. The model returns strict JSON
(name, condition, material, confidence, hazards, verification question).
The model only reports what it sees — **routing is decided by
deterministic rules in `reloop/routing.py`**, so hazardous items can
never be routed to sell/donate, whatever the model suggests.

Verified 21 Dec 2026 on 10 licensed test photos: 71 items detected,
≈90% semantic recall, zero hazardous items misrouted after a rule fix,
total cost ≈ $0.028 (model pricing $0.30/1M input, $0.90/1M output
tokens — one photo costs well under one US cent).

## Run it

Hosted demo: https://reloop-t6zy.onrender.com/ — free tier, so it may
sleep when idle and the first load can take up to a minute. Live photo
analysis needs a Nebius Token Factory API key (with available
balance/credits) configured on the server; without one, or if the
provider is unreachable / out of credits / rate-limited, the app says
live analysis is unavailable and offers the recorded demo photo or a
retry — it never invents items or listings.

Python 3.10+, standard library only. No dependencies to install.

```bash
# Demo mode (no key): recorded real Nemotron result, clearly labelled
python3 app.py                 # http://localhost:8000

# Live mode: your own Token Factory key, only in your environment
export NEBIUS_API_KEY=<your key>   # never commit it, never paste in chat
python3 app.py
```

Create a key at tokenfactory.nebius.com → API keys → Create API key.

## Use it from your AI agent (MCP)

ReLoop is also a stdio **MCP server** for Claude (Desktop/Code),
Grok, Codex, and Muse: `analyze_pile_photo`, `route_items`,
`draft_listing`, `deposit_card`. Setup per client: [docs/MCP.md](docs/MCP.md).

```bash
python3 mcp_server.py   # stdio; NEBIUS_API_KEY in env for live mode
```

## Test

```bash
python3 -m pytest tests/ -q    # 60 tests: routing, MCP, client, app,
                               # provider failure states
python3 run_test.py            # 10 photos -> results/*.json (needs key)
python3 score.py               # recall vs fixtures/ground_truth.json
```

## Layout

- `app.py` — web server + JSON API (`/api/analyze`, `/api/reroute`, `/api/demo`)
- `mcp_server.py` — stdio MCP server ([docs/MCP.md](docs/MCP.md))
- `reloop/validate.py` — input caps, image magic-byte checks
- `reloop/outputs.py` — listing drafts + waste-bank deposit cards
- `AUDIT.md` — enforced safeguards and honest limits
- `static/index.html` — mobile-first UI, English + Bahasa Indonesia toggle
- `reloop/prompt.py` — vision prompt + strict JSON schema
- `reloop/client.py` — Token Factory client, key from environment only
- `reloop/routing.py` — transparent routing rules
- `fixtures/` — licensed test photos (see `fixtures/photos/SOURCES.md`)
  and the recorded demo result

## Honest limits

- Detection on crowded piles can miss items; the app shows confidence
  and asks verification questions instead of pretending certainty.
- The model cannot know if electronics work, what anything weighs, or
  what it is worth — verification answers and user-entered weight only.
- Hazardous items get a warning and official-facility routing, never
  disassembly instructions.
- Live analysis depends on the Nebius API key and account balance on
  the server; provider failures (timeout, 401/402/429/5xx, invalid
  model JSON) surface as "analysis unavailable — try the demo photo
  or retry", with no fabricated results.
- The waste-bank card reports only kilograms you weighed; it does not
  estimate waste-bank points or money (rates differ per bank).
- No payments, no marketplace, no accounts, photos are not stored.

## License

Apache-2.0. Test photos keep their own licenses
(`fixtures/photos/SOURCES.md`).
## Strengthened for judging (21 Dec 2026)
- Textile-aware vision prompt: garments split by type/colour, wear
  verification question ("torn, stained, or still wearable?").
- Bahasa Indonesia toggle, accessibility labels, live-region status.
- Local impact log (piles / items / weighed kg) in the browser only,
  plus downloadable/printable action cards.
- "How Nemotron decided" trace panel so judges see the model's role.
- Docs: [video storyboard](docs/VIDEO.md) · [real-user pilot](docs/PILOT.md) · [deploy guide](docs/DEPLOY.md) · [MCP](docs/MCP.md)
