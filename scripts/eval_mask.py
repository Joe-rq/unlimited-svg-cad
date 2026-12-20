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
      [--eval-size 512] [--tol 2.0] [--ink-threshold 200] [--out out.json]

Preconditions for the same-image line F1 >= 0.95 property are listed in
svg_png_line_f1's docstring and README §5.

Run tests / CLI with DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib on macOS
(cairosvg needs the Homebrew cairo library; same as the other render tests).
"""
import argparse
import base64
import io
import json
import math
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import eval_render  # noqa: E402

SIZE = 512
TOL = 2.0
INK_THRESHOLD = 200
MAX_SIZE = 4096
MAX_PIXELS = 25_000_000
MAX_TOL_FRAC = 0.05  # distance tolerance may not exceed 5% of the canvas
SCHEMA = "usvg-mask-f1-v1"
SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
PNG_MODES = ("1", "L", "LA", "P", "RGB", "RGBA")


def _validate_size(size):
    if (isinstance(size, bool) or not isinstance(size, int)
            or not 1 <= size <= MAX_SIZE):
        raise ValueError(
            f"size must be an integer in [1, {MAX_SIZE}], got {size!r}")


def _validate_render_args(size, ink_threshold, tol=None):
    _validate_size(size)
    if (isinstance(ink_threshold, bool)
            or not isinstance(ink_threshold, (int, float))
            or not 1 <= ink_threshold <= 255):
        raise ValueError(
            f"ink_threshold must be in [1, 255], got {ink_threshold!r}")
    if tol is None:
        return
    if (isinstance(tol, bool) or not isinstance(tol, (int, float))
            or not math.isfinite(tol) or tol < 0
            or tol > size * MAX_TOL_FRAC):
        raise ValueError(
            f"tol must be in [0, {size * MAX_TOL_FRAC:g}] "
            f"({MAX_TOL_FRAC:.0%} of size), got {tol!r}")


def _validate_dimensions(width, height):
    if width <= 0 or height <= 0:
        raise ValueError(f"image size must be positive, got {width}x{height}")
    if width * height > MAX_PIXELS:
        raise ValueError(
            f"image too large: {width}x{height} exceeds "
            f"MAX_PIXELS={MAX_PIXELS}")


def _png_bytes_and_size(png):
    """Accept PNG bytes, a path, or a PIL Image -> (PNG bytes, width, height)."""
    if isinstance(png, Image.Image):
        width, height = png.size
        _validate_dimensions(width, height)
        im = png if png.mode in PNG_MODES else png.convert("RGB")
        buf = io.BytesIO()
        try:
            im.save(buf, format="PNG")
        except (OSError, ValueError) as exc:
            raise ValueError(f"cannot encode image as PNG: {exc}") from exc
        return buf.getvalue(), width, height
    data = (bytes(png) if isinstance(png, (bytes, bytearray, memoryview))
            else Path(png).read_bytes())
    try:
        im = Image.open(io.BytesIO(data))
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ValueError(f"cannot decode PNG/image: {exc}") from exc
    with im:
        width, height = im.size
        _validate_dimensions(width, height)
        if im.format == "PNG":
            return data, width, height
        if im.mode not in PNG_MODES:
            im = im.convert("RGB")
        buf = io.BytesIO()
        try:
            im.save(buf, format="PNG")
        except (OSError, ValueError) as exc:
            raise ValueError(f"cannot encode image as PNG: {exc}") from exc
    return buf.getvalue(), width, height


def letterbox_placement(width, height, size=SIZE):
    """Nominal integer placement box for a non-square image on a square canvas.

    Uniform meet scale min(size/W, size/H), round()ed scaled size and centred
    offsets ((size - scaled)//2). This approximates cairosvg's placement
    (continuous floating-point scale/translate + bilinear filtering): for
    reasonably sized images it agrees within a pixel or two, but tiny images
    or extreme aspect ratios can bleed or vanish by several pixels (see
    README §5).
    """
    _validate_size(size)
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
    Limits: size in [1, MAX_SIZE], image <= MAX_PIXELS pixels.
    """
    _validate_render_args(size, ink_threshold)
    data, width, height = _png_bytes_and_size(png)
    uri = "data:image/png;base64," + base64.b64encode(data).decode("ascii")
    svg = (f'<svg xmlns="{SVG_NS}" xmlns:xlink="{XLINK_NS}" '
           f'viewBox="0 0 {width} {height}">'
           f'<image width="{width}" height="{height}" xlink:href="{uri}"/>'
           f'</svg>')
    try:
        return eval_render.svg_to_mask(svg, size, ink_threshold)
    except Exception as exc:
        raise ValueError(f"cannot render PNG to mask: {exc}") from exc


def _check_svg_viewport(svg_text):
    """Reject viewport/viewBox aspect combinations that are not isomorphic.

    eval_render renders the SVG into a square canvas by fitting its viewBox.
    A native PNG fits the viewBox into the root viewport first, then
    png_to_mask fits the whole viewport into a square. The two agree when the
    viewport aspect equals the viewBox aspect, or when the viewport is square;
    any other combination (e.g. width=1200 height=600 viewBox="0 0 600 600")
    letterboxes differently and must be rejected rather than scored.
    """
    try:
        root = ET.fromstring(svg_text)
    except ET.ParseError:
        return  # the renderer will report the malformed SVG
    viewbox = root.get("viewBox")
    if not viewbox:
        return
    nums = re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", viewbox)
    if len(nums) != 4:
        return
    vbw, vbh = float(nums[2]), float(nums[3])
    if vbw <= 0 or vbh <= 0:
        return

    def dim(attr):
        raw = root.get(attr)
        if not raw:
            return None
        match = re.match(
            r"^\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)"
            r"\s*([a-zA-Z%]*)\s*$", raw)
        if not match:
            return None
        value = float(match.group(1))
        if not math.isfinite(value):
            return None
        return value, match.group(2).lower()

    px_per_unit = {"": 1.0, "px": 1.0, "in": 96.0, "cm": 96.0 / 2.54,
                   "mm": 96.0 / 25.4, "pt": 96.0 / 72.0, "pc": 16.0,
                   "q": 96.0 / 101.6}
    width, height = dim("width"), dim("height")
    if not width or not height:
        return
    if width[1] not in px_per_unit or height[1] not in px_per_unit:
        return  # percentage / unknown unit: cannot judge statically
    w_px = width[0] * px_per_unit[width[1]]
    h_px = height[0] * px_per_unit[height[1]]
    if w_px <= 0 or h_px <= 0:
        return
    r_vp = w_px / h_px
    r_vb = vbw / vbh
    if abs(r_vp - 1.0) <= 0.01:
        return
    if abs(r_vp - r_vb) <= 0.01 * max(r_vp, r_vb):
        return
    raise ValueError(
        f"SVG viewport aspect {r_vp:.4g} differs from viewBox aspect "
        f"{r_vb:.4g}; eval_render maps the viewBox to a square while a "
        f"native PNG maps the viewport, so the masks are not isomorphic")


def _render_svg_mask(svg_text, size, ink_threshold):
    _check_svg_viewport(svg_text)
    try:
        return eval_render.svg_to_mask(svg_text, size, ink_threshold)
    except Exception as exc:
        raise ValueError(f"cannot render SVG: {exc}") from exc


def _masks(svg_text, png, size, ink_threshold, tol=TOL):
    _validate_render_args(size, ink_threshold, tol)
    return (_render_svg_mask(svg_text, size, ink_threshold),
            png_to_mask(png, size, ink_threshold))


def svg_png_line_f1(svg_text, png, size=SIZE, tol=TOL,
                    ink_threshold=INK_THRESHOLD):
    """Distance-tolerant line F1 between an SVG render and a PNG raster.

    Preconditions for the ``>= 0.95`` same-image property (see README §5):
    * the SVG has a viewBox, or absolute pixel width/height (not missing /
      percentage width, which cairosvg resolves against the 512 viewport);
    * the viewport aspect (width/height) equals the viewBox aspect or is
      square -- otherwise cairosvg's square render and a native PNG letterbox
      differently and ValueError is raised;
    * the PNG is a native-aspect render of the same frame with enough
      resolution (short side >= ~300 px recommended; thin lines vanish below
      ~100 px at 512 px evaluation);
    * content lies inside the viewBox and preserveAspectRatio is xMidYMid
      meet (cairosvg's default).
    """
    svg_mask, png_mask = _masks(svg_text, png, size, ink_threshold, tol)
    return float(eval_render.line_f1(svg_mask, png_mask, tol))


def _write_output(path, text):
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + f".tmp.{os.getpid()}")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, out)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--svg", required=True)
    ap.add_argument("--png", required=True)
    ap.add_argument("--eval-size", "--size", dest="size", type=int,
                    default=SIZE, help="square canvas size (default 512)")
    ap.add_argument("--tol", type=float, default=TOL)
    ap.add_argument("--ink-threshold", type=int, default=INK_THRESHOLD)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    try:
        svg_text = Path(args.svg).read_text(encoding="utf-8")
        png_bytes = Path(args.png).read_bytes()
        svg_mask, png_mask = _masks(svg_text, png_bytes, args.size,
                                    args.ink_threshold, args.tol)
    except Exception as exc:
        raise SystemExit(f"eval_mask: {exc}") from exc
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
    text = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False)
    if args.out:
        _write_output(args.out, text + "\n")
        print(f"eval_mask: size={args.size} tol={args.tol} "
              f"ink_threshold={args.ink_threshold} "
              f"line_f1={payload['line_f1']:.6f} "
              f"ink_svg={payload['ink_svg']} ink_png={payload['ink_png']} "
              f"-> {args.out}")
    else:
        print(text)


if __name__ == "__main__":
    main()
