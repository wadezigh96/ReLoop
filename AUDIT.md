# ReLoop audit — honest limits

Last reviewed 21 Dec 2026, alongside the MCP server addition.
43 automated tests (`tests/`), CI on every push
(`.github/workflows/ci.yml`). No third-party security audit.

## What is enforced in code

- **Hazardous is sticky.** Routing checks hazards first
  (`reloop/routing.py`); verification answers are read only for the
  `still_works` boolean (`reloop/validate.py`) and cannot set a route
  or clear a hazard. `route_items` marks hazardous items
  `overridable: false`. Covered by tests.
- **Listing gate.** Listing drafts refuse hazardous items, single-use
  waste (trash-bag liners, bandages, tissues, packaging,
  foil/multilayer snack packets and sachets), and
  unknown/unverified items (`reloop/outputs.py`). Unknown condition,
  low confidence, uncertain identity, worn textiles, and untested
  electronics — including power strips/extension cords that look
  "good" with a verification question still unanswered — route to
  `check` with a verification question; only good-condition or
  owner-confirmed items are `listing_eligible`.
  Single-use waste is also excluded from waste-bank deposit cards
  (`deposit_eligible: false`); multilayer foil is not a waste-bank
  deposit. Regression-tested against real live piles that produced
  junk listings / deposit rows on 21 Dec 2026.
- **Input caps.** Photos ≤ 8 MB decoded, checked by magic bytes, not
  file name; ≤ 50 items; strings capped at 200 chars with control
  characters stripped; confidence clamped to 0–1; weights 0–1000 kg.
- **Mode is always labelled.** Every MCP/app response carries
  `mode: live | demo | rules | draft`. Demo output is a recorded real
  Nemotron result, never presented as the user's photo.
- **Key handling.** `NEBIUS_API_KEY` from environment only, or the
  Muse Secure Vault surrogate with `RELOOP_CONNECTOR=1`. The key is
  never logged, returned, or committed; `.gitignore` covers `.env`
  and `*.key`. Provider errors are truncated and key-free.
- **Retry discipline.** Network errors, 429, and 5xx retry at most
  twice with backoff; other 4xx never retry, except the single
  `json_schema` → `json_object` response-format fallback.
- **Optional photo-path allowlist.** `RELOOP_ALLOWED_PHOTO_DIRS`
  restricts MCP `photo_path` input to named directories.

## Known limits (not fixed, stated plainly)

- **Vision can miss or misread items**, especially in crowded piles
  and clothing bundles (weakest test photo). A hazardous item the
  model fails to flag *and* whose name/material contains no hazard
  keyword can still be misrouted. Confidence labels and verification
  questions reduce, not remove, this risk. This is a sorting aid, not
  a safety certification.
- **Text inside photos is untrusted.** Labels/notes in a pile photo
  could try to steer the vision model. Model output is validated and
  routing is rule-based, and item text is never fed back as
  instructions — but a crafted label could still cause a wrong item
  name or condition.
- **Photos may contain PII** (faces, documents, serial numbers).
  ReLoop does not strip EXIF or redact faces; photos are sent to
  Nebius Token Factory for analysis and are not stored by ReLoop.
  Do not photograph sensitive documents.
- **No accounts, payments, or marketplace.** Listing drafts and
  deposit cards are drafts for the owner to review; nothing is posted
  or credited automatically. Weight and price are never inferred.
- **MCP stdio implies local trust.** Anyone who can run the server
  process can read photo paths it can read (use the allowlist) and
  spend the configured Nebius key. There is no per-caller auth or
  rate limiting beyond provider limits.
- **Demo photo/result are fixtures.** The 10 licensed test photos are
  not in the git repo (binary); sources and licenses are in
  `fixtures/photos/SOURCES.md`.
- **Public demo is live** at https://reloop-t6zy.onrender.com/
  (Render free tier, server-side key in host env). Anyone with the URL
  can spend a small amount of the owner's Nebius credit per photo
  (well under one US cent); there is no per-visitor rate limit yet.
