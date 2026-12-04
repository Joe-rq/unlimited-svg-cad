#!/usr/bin/env python3
"""h002 re-test: blind mixed triptychs for both arms (frozen instrument).

Renders GT + generated SVGs with cairosvg (official recipe: 512px, white
background, ink grey<200; overlay black=overlap blue=GT-only red=gen-only),
then emits ANONYMIZED, shuffled triptychs titled by case id only -- no arm,
no F1. The case->(arm, part) mapping is written to a SEPARATE sealed file;
do not open it before labels are locked (see prereg blinding).

Run where cairosvg is available (Lenovo PC / Modal image). Zero project deps
beyond cairosvg/numpy/Pillow.

Usage:
  python3 scripts/h002_make_blind_overlays.py \
      --base-gen runs/h002-baseline-full50/gen \
      --lora-gen runs/h002-finetune-eval/gen \
      --heldout data/cadvg/heldout.jsonl \
      --out runs/h002-retest/blind --mapping-out runs/h002-retest/mapping.sealed.json
"""
import argparse
import io
import json
import random
from pathlib import Path

import cairosvg
import numpy as np
from PIL import Image, ImageDraw

SIZE = 512


def mask(svg_text):
    png = cairosvg.svg2png(bytestring=svg_text.encode("utf-8"),
                           output_width=SIZE, output_height=SIZE,
                           background_color="white")
    with Image.open(io.BytesIO(png)) as im:
        rgb = im.convert("RGB")
        grey = np.asarray(rgb.convert("L"))
    return grey < 200, rgb


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-gen", required=True)
    ap.add_argument("--lora-gen", required=True)
    ap.add_argument("--heldout", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--mapping-out", required=True)
    args = ap.parse_args()

    rows = [json.loads(l) for l in Path(args.heldout).read_text().splitlines() if l.strip()]
    assert len(rows) == 50
    gt = {Path(r["image"]).stem.split("_")[0]: r["target"] for r in rows}

    cases, e_parts = [], []
    for arm, gen_dir in (("base", Path(args.base_gen)), ("lora", Path(args.lora_gen))):
        for part in sorted(gt):
            f = gen_dir / f"{part}_FrontTopRight.svg"
            if f.exists():
                cases.append((arm, part, f))
            else:
                e_parts.append({"arm": arm, "part_id": part})  # E: no SVG
    random.SystemRandom().shuffle(cases)  # non-seeded: mapping is the only key

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    mapping, index = {}, {}
    for i, (arm, part, f) in enumerate(cases, 1):
        cid = f"case-{i:03d}"
        try:
            m_gt, gt_rgb = mask(gt[part])
            m_gen, gen_rgb = mask(f.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001 - any render failure = E
            e_parts.append({"arm": arm, "part_id": part,
                            "reason": f"parse/render failure: {e}"})
            continue
        overlay = np.full((SIZE, SIZE, 3), 255, dtype=np.uint8)
        overlay[m_gt & m_gen] = (0, 0, 0)
        overlay[m_gt & ~m_gen] = (0, 0, 255)
        overlay[~m_gt & m_gen] = (255, 0, 0)
        canvas = Image.new("RGB", (SIZE * 3 + 20, SIZE + 30), "white")
        canvas.paste(gt_rgb, (0, 30))
        canvas.paste(gen_rgb, (SIZE + 10, 30))
        canvas.paste(Image.fromarray(overlay), (SIZE * 2 + 20, 30))
        ImageDraw.Draw(canvas).text((4, 8), cid, fill="black")
        canvas.save(out / f"{cid}.png")
        import hashlib
        index[cid] = hashlib.sha256((out / f"{cid}.png").read_bytes()).hexdigest()
        mapping[cid] = {"arm": arm, "part_id": part,
                        "gen_svg_sha256": hashlib.sha256(
                            f.read_bytes()).hexdigest()}
    Path(args.mapping_out).write_text(json.dumps(mapping, indent=2))
    idx_path = Path(args.mapping_out).with_name("cases_index.json")
    idx_path.write_text(json.dumps(index, indent=2))
    e_path = Path(args.mapping_out).with_name("e_parts.json")
    e_path.write_text(json.dumps(e_parts, indent=2))
    print(json.dumps({"triptychs": len(index), "e_count": len(e_parts),
                      "e_parts_file": str(e_path),
                      "cases_index": str(idx_path),
                      "mapping_sealed_at": args.mapping_out}, ensure_ascii=False))


if __name__ == "__main__":
    main()
