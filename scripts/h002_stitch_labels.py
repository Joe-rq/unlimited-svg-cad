#!/usr/bin/env python3
"""h002: stitch blind case-id labels -> locked part-id label file.

Frozen with research/h002-pilot-5k/prereg.md. Run AFTER labels are locked
and BEFORE the sealed mapping is opened elsewhere; this script itself opens
the mapping (that is its single job), so its operator must be recorded.

Input case labels (one JSON object per line):
  {"case_id": "case-001", "tags": ["A"], "note": "...", "borderline": false}
Mapping (sealed file from h002_make_blind_overlays.py):
  {"case-001": {"arm": "base"|"lora", "part_id": "..."}, ...}

Output per arm: {"locked": true, "source": "...", "sha256": "...",
                 "labels": {"<part_id>": {"tags": [...], "note": "..."}}}

Usage:
  python3 scripts/h002_stitch_labels.py --mapping mapping.sealed.json \
      --e-parts e_parts.json --cases case-labels.jsonl \
      --locked-cases-sha256 <sha256 recorded/signed BEFORE opening mapping> \
      --arm base --out base-locked.json
"""
import argparse
import hashlib
import json
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mapping", required=True)
    ap.add_argument("--e-parts", required=True,
                    help="e_parts.json written by h002_make_blind_overlays.py")
    ap.add_argument("--cases", required=True)
    ap.add_argument("--cases-index", default=None,
                    help="cases_index.json (case -> overlay sha256) from the blind builder")
    ap.add_argument("--locked-cases-sha256", required=True,
                    help="sha256 of --cases, recorded before the mapping was opened")
    ap.add_argument("--arm", required=True, choices=["base", "lora"])
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    cases_sha = hashlib.sha256(Path(a.cases).read_bytes()).hexdigest()
    if cases_sha != a.locked_cases_sha256:
        raise SystemExit(
            "case labels changed after their hash was locked — refusing to "
            f"stitch (recorded {a.locked_cases_sha256}, actual {cases_sha})")

    mapping = json.loads(Path(a.mapping).read_text())
    labels = {}
    for line in Path(a.cases).read_text().splitlines():
        if not line.strip():
            continue
        c = json.loads(line)
        case = c["case_id"]
        if case not in mapping:
            raise SystemExit(f"unknown case id: {case}")
        m = mapping[case]
        if m["arm"] != a.arm:
            continue
        if c.get("borderline"):
            raise SystemExit(
                f"{case}: borderline case must be adjudicated (Sato) before "
                "stitching — not stitched automatically")
        tags = c["tags"]
        if not tags or any(t not in ("A", "B", "C", "D", "F", "none") for t in tags):
            raise SystemExit(f"{case}: invalid tags {tags}")
        labels[m["part_id"]] = {"tags": tags, "note": c.get("note", ""),
                                "borderline": False}

    # Parts with no SVG (no triptych) are E by instrument, not by judgment:
    # add them mechanically from the sidecar so all 50 IDs are covered.
    for e in json.loads(Path(a.e_parts).read_text()):
        if e["arm"] == a.arm:
            labels[e["part_id"]] = {"tags": ["E"],
                                    "note": "no SVG (generation/parse failure)",
                                    "borderline": False}

    out = {"locked": True, "arm": a.arm,
           "source_cases_sha256": cases_sha,
           "locked_cases_sha256": a.locked_cases_sha256,
           "cases_index_sha256": (hashlib.sha256(
               Path(a.cases_index).read_bytes()).hexdigest()
               if a.cases_index else None),
           "mapping_sha256": hashlib.sha256(
               Path(a.mapping).read_bytes()).hexdigest(),
           "n": len(labels), "labels": labels}
    Path(a.out).write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({"arm": a.arm, "n": len(labels), "out": a.out,
                      "sha256": hashlib.sha256(Path(a.out).read_bytes()).hexdigest()}))


if __name__ == "__main__":
    main()
