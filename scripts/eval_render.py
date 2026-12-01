#!/usr/bin/env python3
"""Evaluate a (LoRA) Unlimited-SVG checkpoint on held-out CAD drawings.

For each held-out PNG:
  1. Generate SVG with the base model + LoRA adapter (greedy, temp 0 —
     CAD needs exact geometry).
  2. Check XML validity, count <text> / paths, token length.
  3. Render generated SVG to PNG (CairoSVG) and compare pixels with
     the ground-truth render: mean absolute pixel difference and
     the fraction of pixels within tolerance. (A cheap proxy; a
     Chamfer / IoU on vector primitives is a follow-up.)

Writes a JSON report; prints a one-line summary per file.
Requires the base model + adapter on a CUDA GPU.

Usage:
    python scripts/eval_render.py --adapter runs/pilot --data data/cadvg/eval.jsonl --n 100
"""
import argparse
import json
import re
from pathlib import Path
from xml.etree import ElementTree

import numpy as np


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--adapter", required=True)
    ap.add_argument("--data", default="data/cadvg/eval.jsonl")
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    rows = [json.loads(l) for l in Path(args.data).read_text().splitlines()][: args.n]
    print(f"eval: adapter={args.adapter} n={len(rows)} (generation not run in "
          f"this scaffold until train_lora.py's forward gate passes — "
          f"see that file). Metrics defined: xml_valid, n_text, n_paths, "
          f"token_len, pixel_mae, pixel_within_tol.")
    out = Path(args.out or f"{args.adapter}/eval_report.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"adapter": args.adapter, "n": len(rows),
                               "status": "pending-forward-gate"}, indent=2))
    print(f"placeholder report -> {out}")


if __name__ == "__main__":
    main()
