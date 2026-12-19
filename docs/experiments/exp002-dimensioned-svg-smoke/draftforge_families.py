#!/usr/bin/env python3
"""exp002 (K3, cross-family): DraftForge per-family stats on the published *test* shards.

Per family: drawings, views per drawing, annotation kinds, target-token lengths of the full-sheet
SVG and of each single view group (base-model tokenizer; budget as in token_lengths.py), and the
SVG-vs-shipped-PNG line F1 on the first rows (same placement cairosvg gives a non-square viewBox).

  uv run --no-project --with "tokenizers<1" --with pyarrow python -I \
      docs/experiments/exp002-dimensioned-svg-smoke/draftforge_families.py \
      <tokenizer.json> <out json> <parquet>...

Test rows are never used for training here; the canary string in `meta` is not copied anywhere.
"""
import copy
import io
import json
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter

import numpy as np
import pyarrow.parquet as pq
import tokenizers
from PIL import Image

sys.path.insert(0, "/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts")
import eval_render  # noqa: E402

TOK, OUT, *PARQUETS = sys.argv[1:]
tok = tokenizers.Tokenizer.from_file(TOK)
NS = "{http://www.w3.org/2000/svg}"
BUDGET = 3072 - 1 - 1057 - len(tok.encode(" SVG:", add_special_tokens=False).ids) - 1
F1_ROWS = 5


def n_tokens(text):
    return len(tok.encode(text, add_special_tokens=False).ids)


# 21-41% of rows embed a base64 shaded isometric inset in the SVG (id="iso_inset"). It is a raster,
# not something a vector target can reproduce, and it alone reaches 250k tokens — strip it first.
EMBEDDED_IMAGE = re.compile(r"<image [^>]*/>|<image [^>]*>.*?</image>", re.S)


def png_mask(im, size=512, thr=230):
    """Uniform scale (meet) + centring, like cairosvg's default placement of a non-square viewBox."""
    w, h = im.size
    s = min(size / w, size / h)
    nw, nh = max(1, round(w * s)), max(1, round(h * s))
    small = im.convert("L").resize((nw, nh), Image.LANCZOS)
    canvas = Image.new("L", (size, size), 255)
    canvas.paste(small, ((size - nw) // 2, (size - nh) // 2))
    return np.asarray(canvas) < thr


def view_svgs(svg, meta):
    root = ET.fromstring(svg)
    vb = [float(x) for x in root.get("viewBox").split()]
    k = meta["drawing"]["image"]["width"] / vb[2]
    style = root.find(NS + "style")
    by = {g.get("id"): g for g in root.iter(NS + "g") if (g.get("id") or "").startswith("view-")}
    for v in meta["views"]:
        g = by.get("view-" + v["name"])
        if g is None:
            continue
        x0, y0, x1, y1 = v["box"]
        out = ET.Element(NS + "svg", {
            "xmlns": "http://www.w3.org/2000/svg",
            "viewBox": f"{vb[0] + x0 / k:.2f} {vb[1] + y0 / k:.2f} {(x1 - x0) / k:.2f} {(y1 - y0) / k:.2f}"})
        out.append(copy.deepcopy(style))
        out.append(copy.deepcopy(g))
        yield ET.tostring(out, encoding="unicode")


def dist(xs):
    xs = sorted(xs)
    if not xs:
        return None
    q = lambda p: xs[min(len(xs) - 1, int(p * len(xs)))]
    return {"n": len(xs), "p10": q(0.10), "median": q(0.50), "p90": q(0.90), "max": xs[-1],
            "n_within_budget": sum(x <= BUDGET for x in xs)}


report = {"schema": "exp002-draftforge-families-v1", "svg_target_budget": BUDGET, "families": {}}
for path in PARQUETS:
    rows = pq.read_table(path).to_pylist()
    full, views, within, kinds, vkinds, f1s = [], [], [], Counter(), Counter(), []
    for i, r in enumerate(rows):
        svg = EMBEDDED_IMAGE.sub("", r["svg"])
        meta = json.loads(r["meta"])
        full.append(n_tokens(svg))
        n_in = 0
        for t in view_svgs(svg, meta):
            n = n_tokens(t)
            views.append(n)
            n_in += n <= BUDGET
        within.append((n_in, len(meta["views"])))
        for a in meta.get("annotations", []):
            kinds[a.get("kind")] += 1
        for v in meta.get("views", []):
            vkinds[v.get("kind")] += 1
        if i < F1_ROWS:  # fidelity uses the SVG as shipped (inset included, as in the PNG)
            f1s.append(round(eval_render.line_f1(png_mask(Image.open(io.BytesIO(r["image"]["bytes"]))),
                                                 eval_render.svg_to_mask(r["svg"], 512, 200), 2.0), 4))
    report["families"][r["family"]] = {
        "drawings": len(rows), "rows_with_embedded_image": sum(1 for r in rows if "<image" in r["svg"]),
        "views_per_drawing_median": float(np.median([nv for _, nv in within])),
        "full_sheet_tokens": dist(full), "single_view_tokens": dist(views),
        "drawings_with_all_views_within_budget": sum(1 for n_in, nv in within if n_in == nv),
        "drawings_with_any_view_within_budget": sum(1 for n_in, _ in within if n_in > 0),
        "annotation_kinds": dict(kinds), "view_kinds": dict(vkinds),
        "svg_vs_png_line_f1_first_rows": f1s,
    }
    f = report["families"][r["family"]]
    print(f"{r['family']:11s} n={f['drawings']:4d} (embedded image {f['rows_with_embedded_image']:3d}) views/drawing {f['views_per_drawing_median']:.0f} | "
          f"full median {f['full_sheet_tokens']['median']:5d} within {f['full_sheet_tokens']['n_within_budget']}/{f['drawings']} | "
          f"view p10 {f['single_view_tokens']['p10']:5d} median {f['single_view_tokens']['median']:5d} "
          f"within {f['single_view_tokens']['n_within_budget']}/{f['single_view_tokens']['n']} | "
          f"all-views-within {f['drawings_with_all_views_within_budget']} any-within {f['drawings_with_any_view_within_budget']} | f1 {f1s}")
open(OUT, "w", encoding="utf-8").write(json.dumps(report, ensure_ascii=False, indent=1) + "\n")
