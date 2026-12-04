#!/usr/bin/env python3
"""Build GT-vs-generated overlay images for the full-50 baseline low-F1 parts.

Same recipe as runs/h002-baseline-probe3/make_overlays.py (CairoSVG on white,
grey < 200 counts as ink; overlay: overlap black, GT-only blue, gen-only red),
by default only for the renderable parts with line_f1 < 0.8 (the low tail that
needs error classification). Part 00306516 (runaway, no SVG) is skipped.

Sanity check: GT ink count must match the report's ink_gt.
"""
import argparse
import io
import json
import re
import zipfile
from pathlib import Path

import cairosvg
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
ZIP = ROOT / "data/cadvg/svg_raw.zip"
SIZE = 512
INK_THRESHOLD = 200
SVG_RE = re.compile(r"<svg\b.*?</svg>", re.DOTALL)
F1_CUTOFF = 0.8


def svg_to_mask(svg_text: str, size: int = SIZE):
    png = cairosvg.svg2png(bytestring=svg_text.encode("utf-8"),
                           output_width=size, output_height=size,
                           background_color="white")
    with Image.open(io.BytesIO(png)) as im:
        grey = np.asarray(im.convert("L"))
    return grey < INK_THRESHOLD, grey


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--all', action='store_true', help='Review all renderable parts in ID order without F1 labels')
    parser.add_argument('--run-dir', type=Path, default=Path(__file__).resolve().parent,
                        help='Run directory containing eval_report.json and gen/')
    args = parser.parse_args()
    report = json.loads((args.run_dir / 'eval_report.json').read_text(encoding='utf-8'))
    out = args.run_dir / ('overlays-all' if args.all else 'overlays')
    out.mkdir(parents=True, exist_ok=True)
    z = zipfile.ZipFile(ZIP)
    names = z.namelist()
    rows = [r for r in report["rows"]
            if r["renderable"] and r.get("line_f1") is not None and (args.all or r["line_f1"] < F1_CUTOFF)]
    rows.sort(key=lambda r: r["part_id"] if args.all else r["line_f1"])
    print(f"{len(rows)} renderable parts selected")
    summary = []
    for row in rows:
        part_id = row["part_id"]
        stem = Path(row["image"]).stem
        hits = [n for n in names if f"/{part_id}/" in n and n.endswith("_FrontTopRight.svg")]
        assert len(hits) == 1, f"{part_id}: expected 1 FrontTopRight member, got {hits}"
        raw = z.read(hits[0]).decode("utf-8")
        gt_svg = SVG_RE.search(raw).group(0)
        gen_svg = (args.run_dir / "gen" / f"{stem}.svg").read_text(encoding="utf-8")

        mask_gt, grey_gt = svg_to_mask(gt_svg)
        mask_gen, grey_gen = svg_to_mask(gen_svg)

        ink_gt_mine = int(mask_gt.sum())
        ink_gt_report = row["ink_gt"]
        gt_ok = ink_gt_mine == ink_gt_report
        ink_gen_mine = int(mask_gen.sum())
        print(f"{part_id}: F1 {row['line_f1']:.4f} ink_gt mine={ink_gt_mine} "
              f"report={ink_gt_report} {'OK' if gt_ok else 'MISMATCH!'} | "
              f"ink_gen mine={ink_gen_mine} report={row['ink_gen']}")

        if not gt_ok or ink_gen_mine != row["ink_gen"]:
            raise ValueError(f"{part_id}: raster ink differs from the evaluation report")

        overlap = mask_gt & mask_gen
        gt_only = mask_gt & ~mask_gen
        gen_only = mask_gen & ~mask_gt
        n_overlap, n_gt_only, n_gen_only = (int(overlap.sum()),
                                            int(gt_only.sum()),
                                            int(gen_only.sum()))
        summary.append(dict(part_id=part_id, line_f1=row["line_f1"],
                            ink_gt=ink_gt_mine, ink_gen=ink_gen_mine,
                            overlap=n_overlap, gt_only=n_gt_only,
                            gen_only=n_gen_only, gt_ok=gt_ok))

        rgb = np.full((SIZE, SIZE, 3), 255, dtype=np.uint8)
        rgb[overlap] = (0, 0, 0)
        rgb[gt_only] = (0, 0, 255)
        rgb[gen_only] = (255, 0, 0)
        overlay = Image.fromarray(rgb)

        gt_img = Image.fromarray(grey_gt).convert("RGB")
        gen_img = Image.fromarray(grey_gen).convert("RGB")
        label_h = 28
        sheet = Image.new("RGB", (SIZE * 3, SIZE + label_h), "white")
        draw = ImageDraw.Draw(sheet)
        try:
            font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 18)
        except OSError:
            font = ImageFont.load_default()
        for x, img, label in ((0, gt_img, "GT"),
                              (SIZE, gen_img, "generated" if args.all else f"generated (F1 {row['line_f1']:.4f})"),
                              (SIZE * 2, overlay, "overlay: black=match blue=GT-only red=gen-only")):
            sheet.paste(img, (x, label_h))
            draw.text((x + 8, 5), label, fill="black", font=font)
        overlay.save(out / f"{stem}_overlay.png")
        sheet.save(out / f"{stem}_compare.png")
        print(f"  wrote {stem}_overlay.png and {stem}_compare.png "
              f"(overlap={n_overlap} gt_only={n_gt_only} gen_only={n_gen_only})")

    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("\nSummary (blue = lines GT has that the model missed; red = lines the model added):")
    for s in summary:
        print(f"  {s['part_id']}: F1 {s['line_f1']:.4f}  GT-only {s['gt_only']}  "
              f"gen-only {s['gen_only']}  overlap {s['overlap']}  GT-OK {s['gt_ok']}")
    assert all(s["gt_ok"] for s in summary), "GT ink mismatch — overlays untrustworthy"
    print("All GT ink counts match the report. Overlays are trustworthy.")


if __name__ == "__main__":
    main()
