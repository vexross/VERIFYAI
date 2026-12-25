"""
VERIFAI evaluation harness.

Runs VERIFAI over a labeled benchmark of factual claims (eval/claims.json) and
reports verdict accuracy. This is how we MEASURE the agent rather than just
demoing it — most single-tool agent projects skip evaluation entirely.

Usage (run from the verifai/ directory, with ANTHROPIC_API_KEY set in .env):

    python eval/eval.py            # run the full benchmark (~15 live API calls)
    python eval/eval.py 3          # run only the first N claims (quick smoke test)

Each claim is verified in "quick" mode to keep cost down. A claim is scored
correct if the returned verdict equals `expected` OR is in its `acceptable`
list (used for genuinely borderline claims).
"""

import json
import os
import sys
import time

# Make the parent package importable when run as `python eval/eval.py`.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agent import verify_claim  # noqa: E402

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "claims.json")


def load_claims():
    with open(DATA, "r", encoding="utf-8") as f:
        return json.load(f)["claims"]


def main():
    limit = None
    if len(sys.argv) > 1 and sys.argv[1].isdigit():
        limit = int(sys.argv[1])

    claims = load_claims()
    if limit:
        claims = claims[:limit]

    print(f"\nVERIFAI benchmark — {len(claims)} claim(s), mode=quick\n")
    print(f"{'#':>2}  {'RESULT':<6} {'GOT':<11} {'EXPECTED':<11} CLAIM")
    print("-" * 78)

    correct = 0
    rows = []
    for i, item in enumerate(claims, 1):
        claim = item["claim"]
        expected = item["expected"]
        acceptable = set(item.get("acceptable", [])) | {expected}

        try:
            result = verify_claim(claim, mode="quick")
            got = str(result.get("verdict", "ERROR")).upper()
        except Exception as exc:  # noqa: BLE001 — record, don't abort the run
            got = "ERROR"
            print(f"    (claim {i} raised: {exc})")

        hit = got in acceptable
        correct += int(hit)
        mark = "PASS" if hit else "FAIL"
        rows.append((mark, got, expected, claim))
        print(f"{i:>2}  {mark:<6} {got:<11} {expected:<11} {claim[:42]}")

        # Be gentle on rate limits between live calls.
        if i < len(claims):
            time.sleep(1)

    total = len(claims)
    acc = (correct / total * 100) if total else 0.0
    print("-" * 78)
    print(f"\nAccuracy: {correct}/{total} = {acc:.1f}%\n")

    return rows


if __name__ == "__main__":
    main()
