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

    # Held-out set, split BY PART (all 4 views of one part stay together):
    #   --heldout-n picks N parts deterministically (sha256 order of the
    #   part id), excluding every part already in the train pool.
    python scripts/prepare_data.py --split heldout --view FrontTopRight \
        --heldout-n 50 --exclude data/cadvg/pilot.jsonl
    # Another view of the SAME held-out parts (uses the .parts file):
    python scripts/prepare_data.py --split heldout-top --view Top \
        --parts data/cadvg/heldout.parts

Splitting rule (2026-12-02, after an external review caught the old bug):
the unit of a split is the PART, never the file. The old behaviour took
the first N sorted files for every split, so a separately generated
held-out set fell entirely inside the train set. --exclude / --parts /
--heldout-n now enforce part-level disjointness; the selected part ids
are written to data/cadvg/<split>.parts as the auditable split record.
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "cadvg"
VIEWS = ["Front", "Top", "Right", "FrontTopRight"]
PROMPT = "<image> SVG:"

# Pillow < 9.1 has no Image.Resampling (e.g. Ubuntu 22.04 system Pillow 9.0.1)
try:
    _BICUBIC = Image.Resampling.BICUBIC
except AttributeError:
    _BICUBIC = Image.BICUBIC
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


def part_id_of(svg_path: Path, view: str) -> str:
    # Canonical layout: svg_raw/<shard>/<id>/<id>_<View>.svg — the
    # parent directory IS the part id. Fall back to the file stem.
    if svg_path.parent.name and svg_path.parent.name != "svg_raw":
        return svg_path.parent.name
    stem = svg_path.stem
    return stem[: -len(f"_{view}")] if stem.endswith(f"_{view}") else stem


def part_ids_from_file(path: Path) -> set:
    """Part ids listed in a file: a .jsonl (via its image field,
    images/<id>_<view>.png) or a .parts file (one id per line)."""
    ids = set()
    if path.suffix == ".jsonl":
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            image = json.loads(line)["image"]  # images/<id>_<view>.png
            stem = Path(image).stem
            ids.add(stem.rsplit("_", 1)[0])
    else:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                ids.add(line)
    return ids


def select_heldout(part_ids, n: int, excluded: set) -> list:
    """Deterministically pick n parts: sha256 order of the part id,
    skipping excluded parts. Same input -> same output, no seed needed."""
    ordered = sorted(set(part_ids) - excluded,
                     key=lambda p: hashlib.sha256(p.encode()).hexdigest())
    if len(ordered) < n:
        raise SystemExit(
            f"heldout-n={n} but only {len(ordered)} parts available "
            f"after excluding {len(set(part_ids) & excluded)}")
    return ordered[:n]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="pilot")
    ap.add_argument("--n", type=int, default=5000,
                    help="files to write in head mode (ignored with --heldout-n)")
    ap.add_argument("--view", default="FrontTopRight", choices=VIEWS)
    ap.add_argument("--max-tokens", type=int, default=2048,
                    help="drop targets longer than this (token estimate)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--exclude", action="append", default=[],
                    metavar="FILE",
                    help="exclude every part listed in FILE (.jsonl or .parts); "
                         "repeatable. A held-out set must exclude the train pool.")
    ap.add_argument("--parts", metavar="FILE",
                    help="restrict to the part ids in FILE (one per line); "
                         "all views of a part stay in the same split")
    ap.add_argument("--heldout-n", type=int, default=None, metavar="N",
                    help="pick N parts deterministically (sha256 order) "
                         "instead of taking the first N files")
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

    # --- part-level split (the unit of a split is the PART) ---
    excluded = set()
    for path in args.exclude:
        excluded |= part_ids_from_file(Path(path))
    wanted = None
    if args.parts:
        wanted = part_ids_from_file(Path(args.parts))
    by_part = {}
    for p in svg_files:
        by_part.setdefault(part_id_of(p, args.view), p)
    if wanted is not None:
        by_part = {k: v for k, v in by_part.items() if k in wanted}
    if args.heldout_n is not None:
        chosen_parts = select_heldout(by_part.keys(), args.heldout_n, excluded)
    else:
        chosen_parts = [p for p in sorted(by_part) if p not in excluded][: args.n]
    # Defense in depth: the chosen set must be disjoint from excluded.
    overlap = set(chosen_parts) & excluded
    assert not overlap, f"split overlaps excluded parts: {sorted(overlap)[:5]}"
    chosen_files = [by_part[p] for p in chosen_parts]
    parts_path = DATA / f"{args.split}.parts"
    if args.heldout_n is not None or args.parts:
        parts_path.write_text("\n".join(chosen_parts) + "\n", encoding="utf-8")

    written, dropped, missing = 0, 0, 0
    with out_path.open("w", encoding="utf-8") as f:
        for svg_path in chosen_files:
            model_id = part_id_of(svg_path, args.view)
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
                                 (2048, 2048), method=_BICUBIC,
                                 color=(127, 127, 127)).save(png_path)
            f.write(json.dumps({"image": f"images/{png_name}", "prompt": PROMPT,
                                "target": svg_clean}, ensure_ascii=False) + "\n")
            written += 1

    print(f"split={args.split} view={args.view} written={written} "
          f"dropped={dropped} missing_view={missing} "
          f"parts={len(chosen_parts)} excluded={len(excluded)} -> {out_path}")


if __name__ == "__main__":
    main()
