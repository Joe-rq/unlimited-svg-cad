#!/usr/bin/env python3
"""h009 (#34): PNG -> ink mask with cairosvg's letterbox placement.

eval_render.svg_to_mask rasterises an SVG on a square size x size canvas via
cairosvg (output_width = output_height = size). For a non-square drawing
cairosvg fits the viewBox uniformly (preserveAspectRatio="xMidYMid meet") and
centres it, leaving white letterbox bands (cairosvg/surface.py +
helpers.preserve_ratio). A PNG ground-truth raster compared against that
mask must be placed the same way: non-uniformly stretching the PNG to a
square misaligns it (exp002: line F1 0.39 stretched, 0.974 letterboxed).

png_to_mask embeds the PNG in an SVG whose viewBox is its own pixel size
(W x H, 1 SVG unit = 1 pixel) and hands that to eval_render.svg_to_mask.
That makes the PNG side and the SVG side share the exact same cairosvg
placement and rasterisation path: uniform scale min(size/W, size/H), centred
padding, white background, grey < ink_threshold (default 200). The pure
placement arithmetic is exposed as letterbox_placement().

svg_png_line_f1 is the matching same-image comparison: SVG side through the
frozen eval_render.svg_to_mask, PNG side through png_to_mask, distance-
tolerant F1 through eval_render.line_f1 (defaults 512 px / 2 px / ink 200).

Usage:
  python scripts/eval_mask.py --svg file.svg --png file.png \
      [--size 512] [--tol 2.0] [--ink-threshold 200] [--out out.json]

Run tests / CLI with DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib on macOS
(cairosvg needs the Homebrew cairo library; same as the other render tests).
"""
import argparse
import base64
import io
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import eval_render  # noqa: E402

SIZE = 512
TOL = 2.0
INK_THRESHOLD = 200
SCHEMA = "usvg-mask-f1-v1"
SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"


def _png_bytes_and_size(png):
    """Accept PNG bytes, a path, or a PIL Image -> (PNG bytes, width, height)."""
    if isinstance(png, Image.Image):
        im = png
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        return buf.getvalue(), im.size[0], im.size[1]
    if isinstance(png, (bytes, bytearray, memoryview)):
        data = bytes(png)
        with Image.open(io.BytesIO(data)) as im:
            size = im.size
            if im.format == "PNG":
                return data, size[0], size[1]
        buf = io.BytesIO()
        with Image.open(io.BytesIO(data)) as im:
            im.save(buf, format="PNG")
        return buf.getvalue(), size[0], size[1]
    path = Path(png)
    data = path.read_bytes()
    with Image.open(io.BytesIO(data)) as im:
        size = im.size
        if im.format == "PNG":
            return data, size[0], size[1]
    buf = io.BytesIO()
    with Image.open(io.BytesIO(data)) as im:
        im.save(buf, format="PNG")
    return buf.getvalue(), size[0], size[1]


def letterbox_placement(width, height, size=SIZE):
    """Uniform meet scale + centred paste box, as cairosvg places a non-square viewBox.

    Returns (scaled_width, scaled_height, x_offset, y_offset) on a size x size
    canvas. Offsets are integer pixels (floor of (size - scaled) / 2).
    """
    if size <= 0:
        raise ValueError(f"size must be positive, got {size!r}")
    if width <= 0 or height <= 0:
        raise ValueError(f"image size must be positive, got {width}x{height}")
    scale = min(size / width, size / height)
    scaled_w = max(1, round(width * scale))
    scaled_h = max(1, round(height * scale))
    return (scaled_w, scaled_h,
            (size - scaled_w) // 2, (size - scaled_h) // 2)


def png_to_mask(png, size=SIZE, ink_threshold=INK_THRESHOLD):
    """Raster PNG -> boolean ink mask (True = ink), size x size, letterboxed.

    png may be bytes (e.g. a parquet image cell), a path, or a PIL Image.
    The PNG is embedded in an SVG with its own pixel size as viewBox and
    rendered by eval_render.svg_to_mask, so the placement (uniform fit +
    centring) and rasterisation are exactly cairosvg's, never a non-uniform
    stretch. Transparent pixels composite onto the white background.
    """
    if size <= 0:
        raise ValueError(f"size must be positive, got {size!r}")
    data, width, height = _png_bytes_and_size(png)
    letterbox_placement(width, height, size)  # validates the dimensions too
    uri = "data:image/png;base64," + base64.b64encode(data).decode("ascii")
    svg = (f'<svg xmlns="{SVG_NS}" xmlns:xlink="{XLINK_NS}" '
           f'viewBox="0 0 {width} {height}">'
           f'<image width="{width}" height="{height}" xlink:href="{uri}"/>'
           f'</svg>')
    return eval_render.svg_to_mask(svg, size, ink_threshold)


def svg_png_line_f1(svg_text, png, size=SIZE, tol=TOL,
                    ink_threshold=INK_THRESHOLD):
    """Distance-tolerant line F1 between an SVG render and a PNG raster."""
    svg_mask = eval_render.svg_to_mask(svg_text, size, ink_threshold)
    png_mask = png_to_mask(png, size, ink_threshold)
    return float(eval_render.line_f1(svg_mask, png_mask, tol))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--svg", required=True)
    ap.add_argument("--png", required=True)
    ap.add_argument("--size", type=int, default=SIZE)
    ap.add_argument("--tol", type=float, default=TOL)
    ap.add_argument("--ink-threshold", type=int, default=INK_THRESHOLD)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    svg_text = Path(args.svg).read_text(encoding="utf-8")
    png_bytes = Path(args.png).read_bytes()
    svg_mask = eval_render.svg_to_mask(svg_text, args.size,
                                       args.ink_threshold)
    png_mask = png_to_mask(png_bytes, args.size, args.ink_threshold)
    payload = {
        "schema": SCHEMA,
        "svg": str(args.svg),
        "png": str(args.png),
        "size": args.size,
        "tol": args.tol,
        "ink_threshold": args.ink_threshold,
        "line_f1": float(eval_render.line_f1(svg_mask, png_mask, args.tol)),
        "ink_svg": int(svg_mask.sum()),
        "ink_png": int(png_mask.sum()),
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
