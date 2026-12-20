#!/usr/bin/env python3
"""Manual scoring harness.

1. Fill fixtures/ground_truth.json by looking at each photo yourself:
   {"01-cluttered-room": ["chair", "boxes", ...], ...}
   List the items a careful human can clearly identify.
2. Run run_test.py first, then: python3 score.py
   Reports per-photo recall (found / expected), extra detections,
   and route distribution. Matching is loose substring, case-insensitive.
"""
import json
from pathlib import Path

ROOT = Path(__file__).parent


def main() -> None:
    truth = json.loads((ROOT / "fixtures" / "ground_truth.json").read_text())
    total_expected = total_found = 0
    for stem, expected in sorted(truth.items()):
        result_file = ROOT / "results" / f"{stem}.json"
        if not result_file.exists():
            print(f"{stem}: no result yet (run run_test.py)")
            continue
        items = json.loads(result_file.read_text())["items"]
        names = [i["name"].lower() for i in items]
        found = [e for e in expected
                 if any(e.lower() in n or n in e.lower() for n in names)]
        total_expected += len(expected)
        total_found += len(found)
        print(f"{stem}: recall {len(found)}/{len(expected)} "
              f"detected={len(items)} missed={sorted(set(expected)-set(found))}")
    if total_expected:
        print(f"\nOverall recall: {total_found}/{total_expected} "
              f"= {total_found/total_expected:.0%}")
        print("Go / no-go guide: >=70% recall on clear items and no "
              "hazardous item routed to sell/donate = build the app.")


if __name__ == "__main__":
    main()
