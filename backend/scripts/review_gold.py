"""Interactive CLI to review, verify, edit, or reject items in backend/data/retrieval_gold.json."""

import argparse
import json
import math
from pathlib import Path
import re
import sys

GOLD_PATH = Path(__file__).resolve().parent.parent / "data" / "retrieval_gold.json"


def _wilson_ci(k: int, n: int, z: float = 1.96):
    """Return (rate, low, high) using Wilson 95% score interval."""
    if n == 0:
        return 0.0, 0.0, 0.0
    p = k / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)) / denom
    return round(p * 100, 2), round(max(0.0, center - half) * 100, 2), round(min(1.0, center + half) * 100, 2)


def main() -> int:
    parser = argparse.ArgumentParser(description="Review & spot-check retrieval_gold.json")
    parser.add_argument("--sample-file", default=None, help="Path to gold_review_sheet.md to review sampled IDs")
    parser.add_argument("--only-needs-human", action="store_true", help="Review only verification_status=needs_human items")
    args = parser.parse_args()

    if not GOLD_PATH.exists():
        print(f"Gold dataset not found at {GOLD_PATH}")
        return 1

    items = json.loads(GOLD_PATH.read_text(encoding="utf-8"))
    sample_ids = None
    if args.sample_file:
        txt = Path(args.sample_file).read_text(encoding="utf-8")
        sample_ids = set(re.findall(r"^###\s+(G\d{3})\b", txt, flags=re.MULTILINE))

    target_indices = []
    for i, x in enumerate(items):
        if x.get("verified_by_human"):
            continue
        if args.only_needs_human and x.get("verification_status") != "needs_human":
            continue
        if sample_ids is not None and x.get("id") not in sample_ids:
            continue
        target_indices.append(i)

    print(f"Loaded {len(items)} total items ({len(target_indices)} selected for review).")
    to_delete = set()
    reviewed = 0
    errors_found = 0

    for pos, idx in enumerate(target_indices, start=1):
        it = items[idx]
        print("\n" + "=" * 72)
        print(
            f"[{pos}/{len(target_indices)}] ID={it.get('id')} | Reg={it.get('regulation')} "
            f"| Status={it.get('verification_status')} | Type={it.get('question_type')}"
        )
        print(f"Question : {it.get('question')}")
        print(f"Doc/Page : {it.get('doc_id')} p.{it.get('gold_pages')}")
        print(f"Evidence : {it.get('evidence')}")
        choice = input("[v]erify / [e]dit question / [r]eject / [s]kip / [q]uit: ").strip().lower()

        if choice == "v":
            it["verified_by_human"] = True
            reviewed += 1
            print("-> Marked verified_by_human = true.")
        elif choice == "e":
            new_q = input("New question (blank to keep): ").strip()
            if new_q:
                it["question"] = new_q
            it["verified_by_human"] = True
            reviewed += 1
            errors_found += 1
            print("-> Edited and marked verified.")
        elif choice == "r":
            to_delete.add(idx)
            reviewed += 1
            errors_found += 1
            print("-> Marked as rejected.")
        elif choice == "q":
            break

    if to_delete:
        items = [it for i, it in enumerate(items) if i not in to_delete]

    GOLD_PATH.write_text(json.dumps(items, indent=2), encoding="utf-8")
    rate, lo, hi = _wilson_ci(errors_found, reviewed)
    print(f"\nSaved {len(items)} items -> {GOLD_PATH}")
    print(f"Human spot-check error rate: {rate}% ({errors_found}/{reviewed}, Wilson 95% CI [{lo}%, {hi}%])")
    return 0


if __name__ == "__main__":
    sys.exit(main())
