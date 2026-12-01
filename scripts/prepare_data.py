#!/usr/bin/env python3
"""CAD-VGDrawing -> Unlimited-SVG training pairs.

Input:  data/cadvg/svg_raw/<shard>/<id>/<id>_<View>.svg  (4 views per model,
        from Drawing2CAD's Google Drive download, extracted under data/cadvg/)
        e.g. svg_raw/0000/00000007/00000007_FrontTopRight.svg
Output: data/cadvg/<split>.jsonl  +  data/cadvg/images/<id>_<view>.png

Each JSONL record: {"image": "images/<id>_<view>.png",
                    "prompt": "<image> SVG:", "target": "<svg>...</svg>"}

PNGs are rendered at 2048px (CairoSVG) then padded to a 2048x2048
canvas exactly like Unlimited-SVG's infer_hf.py (ImageOps.pad,
grey 127, bicubic, alpha flattened to white), so train/inference
preprocessing match. Targets longer than max_seq_len tokens are
dropped and counted (CAD-VGDrawing is short: <=100 SVG commands
per drawing, so drops should be rare for single-view).

Usage:
    python scripts/prepare_data.py --split pilot --n 5000 --view FrontTopRight
    python scripts/prepare_data.py --split single_view --n 20000 --view FrontTopRight
"""
import argparse
import json
import re
import sys
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "cadvg"
VIEWS = ["Front", "Top", "Right", "FrontTopRight"]
PROMPT = "<image> SVG:"


def flatten_alpha(image: Image.Image) -> Image.Image:
    if image.mode not in ("RGBA", "LA", "PA") and "transparency" not in image.info:
        return image.convert("RGB")
    rgba = image.convert("RGBA")
    white = Image.new("RGB", rgba.size, (255, 255, 255))
    white.paste(rgba, mask=rgba.getchannel("A"))
    return white


def svg_token_estimate(svg: str) -> int:
    # Rough: ~4 chars/token for SVG code. Only used for the drop count;
    # the trainer enforces the real max_seq_len.
    return len(svg) // 4


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="pilot")
    ap.add_argument("--n", type=int, default=5000)
    ap.add_argument("--view", default="FrontTopRight", choices=VIEWS)
    ap.add_argument("--max-tokens", type=int, default=2048,
                    help="drop targets longer than this (token estimate)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    svg_root = DATA / "svg_raw"
    if not svg_root.is_dir():
        print(f"Missing {svg_root}/", file=sys.stderr)
        print("Download CAD-VGDrawing from the Drawing2CAD repo "
              "(https://github.com/lllssc/Drawing2CAD -> Dataset, Google Drive)",
              file=sys.stderr)
        print("and extract it under data/cadvg/ so svg_raw/<shard>/<id>/<id>_<View>.svg exists.",
              file=sys.stderr)
        sys.exit(2)

    try:
        import cairosvg
    except ImportError:
        print("pip install cairosvg  (needs system libcairo)", file=sys.stderr)
        sys.exit(2)

    # Actual release layout (verified against svg_raw.zip 2026-12-01):
    #   svg_raw/<4-digit shard>/<id>/<id>_<View>.svg
    # e.g. svg_raw/0000/00000007/00000007_FrontTopRight.svg
    # (NOT the flat svg_raw/<id>/<View>.svg the docstring first assumed.)
    svg_files = sorted(svg_root.rglob(f"*_{args.view}.svg"))
    if not svg_files:
        svg_files = sorted(svg_root.rglob(f"{args.view}.svg"))
    out_dir = DATA / "images"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = DATA / f"{args.split}.jsonl"

    written, dropped, missing = 0, 0, 0
    with out_path.open("w", encoding="utf-8") as f:
        for svg_path in svg_files:
            if written >= args.n:
                break
            model_id = svg_path.stem[: -len(f"_{args.view}")] \
                if svg_path.stem.endswith(f"_{args.view}") else svg_path.stem
            svg = svg_path.read_text(encoding="utf-8")
            m = re.search(r"<svg\b.*?</svg>", svg, re.DOTALL)
            if not m:
                dropped += 1
                continue
            svg_clean = m.group(0)
            if svg_token_estimate(svg_clean) > args.max_tokens:
                dropped += 1
                continue
            png_name = f"{model_id}_{args.view}.png"
            png_path = out_dir / png_name
            if not args.dry_run:
                png_bytes = cairosvg.svg2png(url=str(svg_path),
                                             output_width=2048, output_height=2048,
                                             background_color="white")
                import io
                with Image.open(io.BytesIO(png_bytes)) as im:
                    ImageOps.pad(flatten_alpha(ImageOps.exif_transpose(im)),
                                 (2048, 2048), method=Image.Resampling.BICUBIC,
                                 color=(127, 127, 127)).save(png_path)
            f.write(json.dumps({"image": f"images/{png_name}", "prompt": PROMPT,
                                "target": svg_clean}, ensure_ascii=False) + "\n")
            written += 1

    print(f"split={args.split} view={args.view} written={written} "
          f"dropped={dropped} missing_view={missing} -> {out_path}")


if __name__ == "__main__":
    main()
