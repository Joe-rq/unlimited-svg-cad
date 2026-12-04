#!/usr/bin/env python3
"""Build a synthetic calibration set with KNOWN ground truth.

No historical labels are used: positives are constructed by corrupting a
simple rectangle in a way the frozen rules must catch.

  A-positive (3): gen adds one extra diagonal stroke (independent red line).
  C-positive (3): gen tapers the rectangle into a trapezoid (width ratio ~1.5).
  none (4): gen is identical to GT.

Output: <out>/<case>/{gt.svg,gen.svg}, truth.json ({case: "A"|"C"|"none"}),
and (with cairosvg available) triptychs + cases_index.json.

Usage (run where cairosvg is available, e.g. Modal / Lenovo):
  python3 scripts/h002_make_calibration_set.py --out runs/h002-calibration
"""
import argparse
import hashlib
import json
from pathlib import Path

W = H = 200
RECT = "M 40,60 L 160,60 L 160,140 L 40,140 Z"
DIAG = "M 40,60 L 160,140"
TRAP = "M 30,80 L 170,80 L 170,120 L 30,120 Z"
# Trapezoid: right side pulled inward at top -> long edges non-parallel.
TRAP_TAPER = "M 30,80 L 170,80 L 170,120 L 30,140 Z"


def svg(paths):
    body = "".join(
        f'<path d="{d}" fill="none" stroke="black" stroke-width="1.5"/>'
        for d in paths)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
            f'viewBox="0 0 {W} {H}"><rect width="100%" height="100%" '
            f'fill="white"/>{body}</svg>')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out = Path(a.out)
    truth = {}
    SHIFT = "M 48,68 L 168,68 L 168,148 L 48,148 Z"      # displacement (B)
    NEAR = "M 30,80 L 170,80 L 170,120 L 44,126 Z"       # ratio 46/40=1.15 (B)
    plan = ([("A", [RECT], [RECT, DIAG])] * 3 +
            [("C", [TRAP], [TRAP_TAPER])] * 3 +
            [("none", [RECT], [SHIFT]), ("none", [RECT], [NEAR]),
             ("none", [RECT], [RECT]), ("none", [RECT], [RECT])])
    for i, (cls, gt_paths, gen_paths) in enumerate(plan, 1):
        cid = f"calib-{i:02d}"
        d = out / cid
        d.mkdir(parents=True, exist_ok=True)
        (d / "gt.svg").write_text(svg(gt_paths))
        (d / "gen.svg").write_text(svg(gen_paths))
        truth[cid] = cls
    (out / "truth.json").write_text(json.dumps(truth, indent=2))
    index = {}
    try:
        import io
        import numpy as np
        import cairosvg
        from PIL import Image, ImageDraw
        for cid in truth:
            d = out / cid
            def mask(svg_text):
                png = cairosvg.svg2png(bytestring=svg_text.encode(),
                                       output_width=512, output_height=512,
                                       background_color="white")
                im = Image.open(io.BytesIO(png)).convert("RGB")
                return np.asarray(im.convert("L")) < 200, im
            m_gt, gt = mask((d / "gt.svg").read_text())
            m_gen, gen = mask((d / "gen.svg").read_text())
            ov = np.full((512, 512, 3), 255, dtype=np.uint8)
            ov[m_gt & m_gen] = (0, 0, 0); ov[m_gt & ~m_gen] = (0, 0, 255)
            ov[~m_gt & m_gen] = (255, 0, 0)
            canvas = Image.new("RGB", (512 * 3 + 20, 542), "white")
            canvas.paste(gt, (0, 30)); canvas.paste(gen, (522, 30))
            canvas.paste(Image.fromarray(ov), (1044, 30))
            ImageDraw.Draw(canvas).text((4, 8), cid, fill="black")
            f = out / f"{cid}.png"; canvas.save(f)
            index[cid] = hashlib.sha256(f.read_bytes()).hexdigest()
        (out / "cases_index.json").write_text(json.dumps(index, indent=2))
        print("triptychs:", len(index))
    except Exception as e:  # cairosvg/PIL unavailable: builder still valid
        print("NOTE: triptych rendering skipped:", e)
    print(json.dumps({"cases": len(plan),
                      "truth_sha256": hashlib.sha256(
                          (out / "truth.json").read_bytes()).hexdigest()}))


if __name__ == "__main__":
    main()
