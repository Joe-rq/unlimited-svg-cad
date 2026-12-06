#!/usr/bin/env python3
"""h003 step 0: per-class F1 loss accounting + B-class global alignment upper bound.

Uses the pre-rendered PNGs to avoid cairosvg/libcairo:
  * <part>_gt.png      2048x2048 RGB  (GT render)
  * <part>_gen.svg.png 512x512 RGBA   (base model output render)

For each part:
  1. downsample GT to 512, threshold ink (grey < 200);
  2. baseline line_f1 (same formula as eval_render.line_f1);
  3. translation-only upper bound: FFT cross-correlation + local refine;
  4. similarity (rotation/scale) + translation upper bound, coarse grid.

Aggregate by ac-labels class (AC / B / D / E / none) and report the
step-0 gate: B gap vs AC gap, improved count and mean delta.

Output: runs/h003/b_upper_bound.json
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from eval_render import line_f1  # noqa: E402

DATA = ROOT / "_tmp/20261204-ac-overlays/data"
LABELS = ROOT / "runs/h002-baseline-full50/ac-labels.json"
REPORT = ROOT / "runs/h002-baseline-full50/eval_report.json"
OUT = ROOT / "runs/h003/b_upper_bound.json"
SIZE = 512
INK = 200
TOL = 2.0
MAX_SHIFT = 32


def load_mask(path, is_gt=False):
    im = Image.open(path)
    if is_gt:
        im = im.convert("RGB").resize((SIZE, SIZE), Image.LANCZOS)
        grey = np.asarray(im.convert("L"))
    else:
        im = im.convert("RGBA")
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        im = Image.alpha_composite(bg, im).convert("L")
        if im.size != (SIZE, SIZE):
            im = im.resize((SIZE, SIZE), Image.LANCZOS)
        grey = np.asarray(im)
    return grey < INK


def fft_shift(gen, gt):
    g = gen.astype(np.float32)
    t = gt.astype(np.float32)
    corr = np.fft.irfft2(np.fft.rfft2(t) * np.conj(np.fft.rfft2(g)), s=t.shape)
    iy, ix = np.unravel_index(np.argmax(corr), corr.shape)
    h, w = t.shape
    dy = iy if iy < h // 2 else iy - h
    dx = ix if ix < w // 2 else ix - w
    dy = int(max(-MAX_SHIFT, min(MAX_SHIFT, dy)))
    dx = int(max(-MAX_SHIFT, min(MAX_SHIFT, dx)))
    return dy, dx


def shift_mask(mask, dy, dx):
    return ndimage.shift(mask.astype(np.uint8), (dy, dx), order=0,
                         mode="constant", cval=0).astype(bool)


def dice(a, b):
    inter = np.logical_and(a, b).sum()
    denom = a.sum() + b.sum()
    return 2.0 * inter / denom if denom else 1.0


def best_translation(gen, gt, topk=5):
    """Fast Dice search for the best shift; line_f1 only on the top candidates."""
    dy0, dx0 = fft_shift(gen, gt)
    cands = []
    for sy in (dy0, -dy0):
        for sx in (dx0, -dx0):
            for oy in range(-2, 3):
                for ox in range(-2, 3):
                    dy, dx = sy + oy, sx + ox
                    if abs(dy) > MAX_SHIFT or abs(dx) > MAX_SHIFT:
                        continue
                    shifted = shift_mask(gen, dy, dx)
                    cands.append((dice(shifted, gt), int(dy), int(dx)))
    cands.sort(reverse=True)
    best = (-1.0, 0, 0)
    seen = set()
    for _, dy, dx in cands:
        if (dy, dx) in seen:
            continue
        seen.add((dy, dx))
        f1 = line_f1(shift_mask(gen, dy, dx), gt, TOL)
        if f1 > best[0]:
            best = (f1, dy, dx)
        if len(seen) >= topk:
            break
    return best


def warp_similarity(mask, angle, scale):
    h, w = mask.shape
    center = np.array([(h - 1) / 2.0, (w - 1) / 2.0])
    th = np.deg2rad(angle)
    c, s = np.cos(th), np.sin(th)
    A = np.array([[c, -s], [s, c]]) * scale
    Ainv = np.linalg.inv(A)
    offset = center - Ainv @ center
    out = ndimage.affine_transform(mask.astype(np.uint8), Ainv, offset=offset,
                                   output_shape=mask.shape, order=0,
                                   mode="constant", cval=0)
    return out.astype(bool)


def part_class(tags):
    if "A" in tags or "C" in tags:
        return "AC"
    if "B" in tags:
        return "B"
    if "D" in tags:
        return "D"
    if "E" in tags:
        return "E"
    return "none"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", nargs="*", help="only these part ids")
    ap.add_argument("--no-similarity", action="store_true")
    args = ap.parse_args()

    labels = json.loads(LABELS.read_text())["labels"]
    report = json.loads(REPORT.read_text())
    report_f1 = {r["part_id"]: r.get("line_f1") for r in report["rows"]}

    parts = sorted(labels)
    if args.quick:
        parts = [p for p in parts if p in set(args.quick)]

    rows = []
    for part in parts:
        tags = labels[part].get("tags", [])
        cls = part_class(tags)
        gt_path = DATA / f"{part}_gt.png"
        gen_path = DATA / f"{part}_gen.svg.png"
        row = {"part": part, "tags": tags, "class": cls,
               "report_f1": report_f1.get(part)}
        if not gt_path.exists() or not gen_path.exists():
            row.update({"png_f1": 0.0, "trans_f1": 0.0, "sim_f1": 0.0,
                        "trans_delta": 0.0, "sim_delta": 0.0,
                        "note": "missing png (E)"})
            rows.append(row)
            continue
        gt = load_mask(gt_path, is_gt=True)
        gen = load_mask(gen_path)
        base = line_f1(gen, gt, TOL)
        t_f1, dy, dx = best_translation(gen, gt)
        row.update({"png_f1": round(base, 4), "trans_f1": round(t_f1, 4),
                    "trans_dy": dy, "trans_dx": dx,
                    "trans_delta": round(t_f1 - base, 4)})
        if not args.no_similarity:
            best = (t_f1, 0.0, 1.0, dy, dx)
            for angle in (-2, 0, 2):
                for scale in (0.99, 1.0, 1.01):
                    if angle == 0 and scale == 1.0:
                        continue
                    warped = warp_similarity(gen, angle, scale)
                    f1, sy, sx = best_translation(warped, gt, topk=3)
                    if f1 > best[0]:
                        best = (f1, float(angle), float(scale), sy, sx)
            row.update({"sim_f1": round(best[0], 4),
                        "sim_angle": best[1], "sim_scale": best[2],
                        "sim_dy": best[3], "sim_dx": best[4],
                        "sim_delta": round(best[0] - base, 4)})
        else:
            row.update({"sim_f1": row["trans_f1"],
                        "sim_delta": row["trans_delta"]})
        rows.append(row)

    classes = {}
    for r in rows:
        cls = r["class"]
        f1 = r["report_f1"] if r["report_f1"] is not None else 0.0
        d = classes.setdefault(cls, {"n": 0, "f1_sum": 0.0, "gap_sum": 0.0,
                                     "png_f1_sum": 0.0, "trans_f1_sum": 0.0,
                                     "sim_f1_sum": 0.0})
        d["n"] += 1
        d["f1_sum"] += f1
        d["gap_sum"] += 1.0 - f1
        d["png_f1_sum"] += r["png_f1"]
        d["trans_f1_sum"] += r["trans_f1"]
        d["sim_f1_sum"] += r["sim_f1"]
    summary = {}
    for cls, d in classes.items():
        summary[cls] = {"n": d["n"],
                        "mean_report_f1": round(d["f1_sum"] / d["n"], 4),
                        "f1_gap_sum": round(d["gap_sum"], 4),
                        "mean_png_f1": round(d["png_f1_sum"] / d["n"], 4),
                        "mean_trans_f1": round(d["trans_f1_sum"] / d["n"], 4),
                        "mean_sim_f1": round(d["sim_f1_sum"] / d["n"], 4)}

    b_rows = [r for r in rows if r["class"] == "B"]

    def gate(rows_, key):
        imp = [r for r in rows_ if r.get(key, 0.0) >= 0.05]
        mean = float(np.mean([r.get(key, 0.0) for r in rows_])) if rows_ else 0.0
        return {"n": len(rows_), "improved_005": len(imp),
                "mean_delta": round(mean, 4)}

    gate_out = {
        "translation": gate(b_rows, "trans_delta"),
        "similarity": gate(b_rows, "sim_delta"),
        "b_vs_ac_gap": round(
            summary.get("B", {}).get("f1_gap_sum", 0.0)
            - summary.get("AC", {}).get("f1_gap_sum", 0.0), 4),
    }
    out = {"n_parts": len(rows), "size": SIZE, "tol": TOL, "ink": INK,
           "class_summary": summary, "b_gate": gate_out, "parts": rows}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"class_summary": summary, "b_gate": gate_out},
                     ensure_ascii=False, indent=2))
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
