#!/usr/bin/env python3
"""Run the Nemotron pile-detection test over fixtures/photos/.

Usage (key from your own environment, never from chat/files):
    export NEBIUS_API_KEY=...        # your shell only
    python3 run_test.py              # all 10 photos
    python3 run_test.py fixtures/photos/02-garage-sale.jpg

Writes results/<photo>.json and prints a route summary per photo.
Estimated cost: ~$0.30/1M input + $0.90/1M output tokens; one photo is
typically a few thousand tokens, i.e. well under one US cent per photo.
"""
import json
import sys
from pathlib import Path

from reloop.client import analyze_photo
from reloop.routing import route_all, summarize

ROOT = Path(__file__).parent


def main() -> None:
    photos = [Path(p) for p in sys.argv[1:]] or sorted(
        (ROOT / "fixtures" / "photos").glob("*.jpg"))
    out_dir = ROOT / "results"
    out_dir.mkdir(exist_ok=True)
    for photo in photos:
        print(f"\n== {photo.name}")
        result = analyze_photo(photo)
        routed = route_all(result["items"])
        print(f"   model={result['model']} usage={result['usage']}")
        print(f"   items={len(routed)} routes={summarize(routed)}")
        for it in routed:
            print(f"   - {it['name']} [{it['condition']}, "
                  f"conf={it['confidence']}] -> {it['route']}"
                  + (f"  ? {it['verification_question']}"
                     if it.get("verification_question") else ""))
        (out_dir / (photo.stem + ".json")).write_text(json.dumps(
            {"photo": photo.name, "usage": result["usage"],
             "items": routed}, indent=2, ensure_ascii=False))
    print("\nDone. Score the results with score.py (manual ground truth).")


if __name__ == "__main__":
    main()
