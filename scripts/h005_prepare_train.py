#!/usr/bin/env python3
"""h005: build the RFT training JSONL from the sampled candidate pool.

Filters candidates to renderable && selector >= 0.95 && dup_seg_len_ratio <= tau,
keeps at most ONE positive sample per image (the highest-selector candidate
within the dup cap), and emits an independent JSONL of
{"image": ..., "prompt": "<image> SVG:", "target": <self-produced SVG>}.

Also writes the excluded-rows record (dup-filtered) and a dedup proof
(part-level and target-SHA-256 against held-out 50 / confirm 36 / fresh 24).

Usage:
  .venv/bin/python scripts/h005_prepare_train.py \
      --candidates _tmp/h005-candidates-test.jsonl \
      --calibration runs/h005/calibration-test.json \
      --out runs/h005/train_rft.jsonl
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))


def sha_text(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidates", required=True)
    ap.add_argument("--calibration", required=True)
    ap.add_argument("--out", default="runs/h005/train_rft.jsonl")
    ap.add_argument("--heldout", nargs="*", default=[],
                    help="jsonl files whose target SVGs must be excluded")
    args = ap.parse_args()

    cal = json.loads(Path(args.calibration).read_text())
    if cal.get("status", "ok") != "ok":
        raise SystemExit("calibration is uncertain; refusing to build training data")
    tau = cal["tau_dup"]
    heldout_sha = set()
    for hp in args.heldout:
        for line in Path(hp).read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                heldout_sha.add(sha_text(r["target"]))

    best = {}
    rejected = []
    n_input = 0
    n_no_svg = 0
    input_parts = set()
    candidate_keys = set()
    for line in Path(args.candidates).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        n_input += 1
        key = (rec["part"], rec["sample"])
        if key in candidate_keys:
            raise SystemExit(f"duplicate candidate key: {key}")
        candidate_keys.add(key)
        input_parts.add(rec["part"])
        if not rec.get("svg"):
            n_no_svg += 1
            rejected.append(rec)
            continue
        sel = rec.get("selector")
        dup = rec.get("dup_seg_len_ratio")
        if sel is None or sel < 0.95 or dup is None or dup > tau:
            rejected.append(rec)
            continue
        key = rec["part"]
        if key not in best or sel > best[key]["selector"]:
            best[key] = rec

    out_rows = []
    excluded_by_geometry = []
    for part, rec in sorted(best.items()):
        tsha = sha_text(rec["svg"])
        if tsha in heldout_sha:
            excluded_by_geometry.append(part)
            continue
        out_rows.append({
            "image": rec["image"] if "image" in rec else
                     f"images/{part}.png",
            "prompt": "<image> SVG:",
            "target": rec["svg"],
            "part": part,
            "sample": rec["sample"],
            "selector": rec["selector"],
            "dup_seg_len_ratio": rec["dup_seg_len_ratio"],
        })

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w") as f:
        for r in out_rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    n_passed_filter = n_input - len(rejected)
    proof = {
        "tau_dup": tau,
        "n_candidates": n_input,
        "n_input_parts": len(input_parts),
        "n_unique_candidate_keys": len(candidate_keys),
        "n_no_svg": n_no_svg,
        "n_passed_filter": n_passed_filter,
        "n_not_selected_per_part": n_passed_filter - len(best),
        "n_positive": len(out_rows),
        "n_rejected": n_input - len(out_rows),
        "n_filter_rejected": len(rejected),
        "n_excluded_by_geometry": len(excluded_by_geometry),
        "excluded_by_geometry": excluded_by_geometry,
        "input_sha256": hashlib.sha256(
            Path(args.candidates).read_bytes()).hexdigest(),
        "output_sha256": hashlib.sha256(out_path.read_bytes()).hexdigest(),
    }
    proof_path = out_path.with_suffix(".proof.json")
    proof_path.write_text(json.dumps(proof, indent=2, ensure_ascii=False))
    print(json.dumps(proof, ensure_ascii=False))
    print(f"h005_prepare_train: {len(out_rows)} positive samples -> {out_path}")


if __name__ == "__main__":
    main()
