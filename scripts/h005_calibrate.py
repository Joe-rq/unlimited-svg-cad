#!/usr/bin/env python3
"""h005: calibrate tau_dup from the sampled candidate pool.

Reads the candidates JSONL produced by modal/h005_sample.py, computes
dup_seg_len_ratio for each candidate SVG (eval_vector_metrics), filters to
renderable && selector >= 0.95, and applies the frozen rule:

  tau_dup = min(50th percentile (numpy linear interpolation) of the
  filtered dup distribution, 0.25). The dup rejection rate uses all
  sampled candidates as its denominator.

Outputs a calibration report with the distribution, tau_dup, counts, and
the SHA-256 of the input candidates file.

Usage:
  .venv/bin/python scripts/h005_calibrate.py \
      --candidates _tmp/h005-candidates-test.jsonl \
      --out runs/h005/calibration.json
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from eval_vector_metrics import metrics_for_svg  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidates", required=True)
    ap.add_argument("--out", default="runs/h005/calibration.json")
    ap.add_argument("--expect-candidates", type=int, default=None)
    ap.add_argument("--expect-parts", type=int, default=None)
    args = ap.parse_args()

    path = Path(args.candidates)
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    if not rows:
        raise SystemExit("no candidates")
    keys = [(r.get("part"), r.get("sample")) for r in rows]
    input_parts = {r.get("part") for r in rows}
    if len(set(keys)) != len(keys):
        raise SystemExit("duplicate (part, sample) candidate keys")
    if args.expect_candidates is not None and len(rows) != args.expect_candidates:
        raise SystemExit(f"candidate count {len(rows)} != {args.expect_candidates}")
    if args.expect_parts is not None and len(input_parts) != args.expect_parts:
        raise SystemExit(f"input part count {len(input_parts)} != {args.expect_parts}")

    scored = []
    for rec in rows:
        svg = rec.get("svg")
        if not svg:
            continue
        try:
            m = metrics_for_svg(svg)
        except Exception:
            continue
        scored.append({**rec, "vector_ok": m["vector_ok"],
                       "dup_seg_len_ratio": m["dup_seg_len_ratio"],
                       "node_redundancy": m["node_redundancy"]})

    filtered = [r for r in scored
                if r.get("selector") is not None
                and r["selector"] >= 0.95
                and r.get("dup_seg_len_ratio") is not None]
    ratios = np.array([r["dup_seg_len_ratio"] for r in filtered],
                      dtype=float)
    if len(ratios) < 20:
        raise SystemExit(f"calibration uncertain: only {len(ratios)} filtered")
    n_filtered_parts = len({r["part"] for r in filtered})
    if n_filtered_parts < 10:
        raise SystemExit(f"calibration uncertain: only {n_filtered_parts} parts")

    q50 = float(np.percentile(ratios, 50, method="linear"))
    tau = min(q50, 0.25)
    n_rejected = int((ratios > tau).sum())
    rejection_rate = n_rejected / len(rows)
    status = "uncertain" if rejection_rate > 0.50 else "ok"
    report = {
        "input": str(path),
        "input_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "n_candidates": len(rows),
        "n_input_parts": len(input_parts),
        "n_scored": len(scored),
        "n_filtered": len(filtered),
        "dup_percentiles": {
            "p25": float(np.percentile(ratios, 25)),
            "p50": float(np.percentile(ratios, 50)),
            "p75": float(np.percentile(ratios, 75)),
            "p90": float(np.percentile(ratios, 90)),
            "p95": float(np.percentile(ratios, 95)),
        },
        "tau_dup": tau,
        "n_rejected": n_rejected,
        "rejection_rate": round(rejection_rate, 4),
        "rejection_rate_filtered": round(n_rejected / len(filtered), 4),
        "status": status,
        "n_parts": n_filtered_parts,
        "filtered": [{"part": r["part"], "sample": r["sample"],
                      "dup_seg_len_ratio": r["dup_seg_len_ratio"]}
                     for r in filtered],
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False),
                   encoding="utf-8")
    print(json.dumps({"n_filtered": len(filtered), "tau_dup": tau,
                      "n_rejected": n_rejected,
                      "rejection_rate": report["rejection_rate"],
                      "status": status}))
    print(f"h005_calibrate: {len(filtered)} filtered, tau_dup={tau} -> {out}")
    if status != "ok":
        raise SystemExit("calibration uncertain: dup rejection rate > 50% of all candidates")


if __name__ == "__main__":
    main()
