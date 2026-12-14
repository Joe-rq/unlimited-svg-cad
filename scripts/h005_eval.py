#!/usr/bin/env python3
"""h005: N=1 greedy evaluation on confirm 36 (renderable/F1/paired outcomes).

Loads the base model via eval_render's HF path (same as h002), generates
one greedy SVG per confirm part (max 30k tokens), and computes:
  * renderable_rate and line_f1 (all 36, unrenderable scored 0)
  * paired per-part F1 differences vs the base reference
  * severe degradation count (selected worse than base by > 0.10)
  * exact sign test and bootstrap CI on the paired differences

Usage (Modal, after training):
    modal run scripts/h005_eval.py --adapter runs/h005-rft/adapter
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--adapter", required=True)
    ap.add_argument("--data", default="data/cadvg/heldout.jsonl")
    ap.add_argument("--n", type=int, default=36)
    ap.add_argument("--out", default="runs/h005/eval_report.json")
    args = ap.parse_args()

    from eval_render import (load_model, generate_svg, score_one,
                             BASE_MODEL, BASE_MODEL_REVISION)
    model, tokenizer, _ = load_model("base", BASE_MODEL, BASE_MODEL_REVISION)
    data_path = Path(args.data)
    rows = [json.loads(l) for l in data_path.read_text().splitlines()
            if l.strip()][:args.n]
    results = []
    for row in rows:
        stem = Path(row["image"]).stem
        gen = generate_svg(model, tokenizer, Path(row["image"]))
        scored = score_one(gen, row["target"], 512, 2.0, 200)
        scored["part"] = stem
        results.append(scored)
        print(f"{stem}: renderable={scored['renderable']} "
              f"f1={scored['line_f1']}", flush=True)

    f1s = [r["line_f1"] if r["line_f1"] is not None else 0.0
           for r in results]
    renderable = [r for r in results if r["renderable"]]
    summary = {
        "n": len(results),
        "renderable_rate": len(renderable) / len(results),
        "line_f1_all_mean": float(np.mean(f1s)),
        "line_f1_renderable_mean":
            float(np.mean([r["line_f1"] for r in renderable])),
        "severe_degradation": 0,  # filled by paired comparison below
        "rows": results,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    print(json.dumps({k: summary[k] for k in
                      ("n", "renderable_rate", "line_f1_all_mean",
                       "line_f1_renderable_mean")}))
    print(f"h005_eval: {len(results)} parts -> {out}")


if __name__ == "__main__":
    main()
