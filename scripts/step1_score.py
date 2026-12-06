#!/usr/bin/env python3
"""h004 step 1 scoring: oracle@N and deployable selection@N on fresh 24.

Run locally after downloading the ModelScope results (base.jsonl,
samples.jsonl, renders/*.png, run_meta.json). No cairosvg needed: the
notebook already rendered every SVG to 512px PNGs.

  python scripts/step1_score.py --results _tmp/20261206-bestofn/results/usvg-step1 \
      --images _tmp/20261206-bestofn/images --n 8

Reads:
  renders/<part>_gt.png     GT render (512)
  renders/<part>_base.png   greedy base render
  renders/<part>_s<i>.png   sampled candidate renders
  base.jsonl / samples.jsonl  metadata (ok, tokens, seconds, hit_limit)

Gates (from SYNTHESIS.md):
  oracle ΔF1 < +0.02            -> stop Best-of-N (no headroom)
  oracle ≥ +0.02, capture ≥50%  -> promising
  oracle high, capture <30%     -> selector bottleneck -> A2 timeboxed sprint
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from eval_render import line_f1  # noqa: E402

SIZE = 512
INK = 200
TOL = 2.0


def mask_from_png(path: Path) -> np.ndarray:
    im = Image.open(path).convert("L")
    if im.size != (SIZE, SIZE):
        im = im.resize((SIZE, SIZE), Image.LANCZOS)
    return np.asarray(im) < INK


def f1_or_zero(path: Path, gt: np.ndarray) -> float:
    if not path.exists():
        return 0.0
    try:
        return float(line_f1(mask_from_png(path), gt, TOL))
    except Exception:
        return 0.0


def selector_score(cand: np.ndarray, inp: np.ndarray) -> float:
    """No-GT selector: agreement with the input drawing, minus overdraw."""
    agree = line_f1(cand, inp, TOL)
    ink_ratio = cand.sum() / max(int(inp.sum()), 1)
    over = max(0.0, ink_ratio - 1.10)
    under = max(0.0, 0.60 - ink_ratio)
    return float(agree - 0.5 * over - 0.5 * under)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", required=True)
    ap.add_argument("--images", required=True)
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    res = Path(args.results)
    renders = res / "renders"
    base_rows = [json.loads(l) for l in (res / "base.jsonl").read_text().splitlines() if l.strip()]
    samp_rows = [json.loads(l) for l in (res / "samples.jsonl").read_text().splitlines() if l.strip()]
    base_ok = {r["part"]: r.get("svg") is not None for r in base_rows}
    parts = sorted({r["part"] for r in base_rows} | {r["part"] for r in samp_rows})

    rows = []
    for part in parts:
        gt_path = renders / f"{part}_gt.png"
        gt = mask_from_png(gt_path) if gt_path.exists() else None
        inp_path = Path(args.images) / f"{part}_FrontTopRight.png"
        inp = mask_from_png(inp_path) if inp_path.exists() else None
        base_f1 = f1_or_zero(renders / f"{part}_base.png", gt) if gt is not None else 0.0
        cands = []
        for i in range(args.n):
            p = renders / f"{part}_s{i}.png"
            f1 = f1_or_zero(p, gt) if gt is not None else 0.0
            cands.append({"sample": i, "f1": f1, "exists": p.exists(),
                          "selector": (selector_score(mask_from_png(p), inp)
                                       if p.exists() and inp is not None else -1e9)})
        oracle = max((c["f1"] for c in cands), default=0.0)
        chosen = max(cands, key=lambda c: c["selector"]) if cands else None
        sel_f1 = chosen["f1"] if chosen else 0.0
        rows.append({"part": part, "base_f1": round(base_f1, 4),
                     "oracle_f1": round(oracle, 4),
                     "selected_f1": round(sel_f1, 4),
                     "selected_sample": chosen["sample"] if chosen else None,
                     "n_valid": sum(1 for c in cands if c["exists"]),
                     "candidates": cands})
    n = len(rows)
    base_mean = float(np.mean([r["base_f1"] for r in rows])) if n else 0.0
    oracle_mean = float(np.mean([r["oracle_f1"] for r in rows])) if n else 0.0
    sel_mean = float(np.mean([r["selected_f1"] for r in rows])) if n else 0.0
    delta = oracle_mean - base_mean
    capture = (sel_mean - base_mean) / delta if delta > 1e-9 else 0.0
    oracle_005 = sum(1 for r in rows if r["oracle_f1"] - r["base_f1"] >= 0.05)
    out = {
        "n_parts": n,
        "base_mean_f1": round(base_mean, 4),
        "oracle_mean_f1": round(oracle_mean, 4),
        "selected_mean_f1": round(sel_mean, 4),
        "oracle_delta": round(delta, 4),
        "selection_capture": round(capture, 4),
        "oracle_improved_005": oracle_005,
        "gate": ("stop_no_headroom" if delta < 0.02 else
                 "promising" if capture >= 0.5 else
                 "selector_bottleneck" if capture < 0.3 else "weak"),
        "parts": rows,
    }
    path = Path(args.out) if args.out else res / "score_report.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({k: v for k, v in out.items() if k != "parts"},
                     ensure_ascii=False, indent=2))
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
