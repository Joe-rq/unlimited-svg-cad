#!/usr/bin/env python3
"""exp002 (K3): target-token lengths with the base model's own tokenizer.

Length budget follows scripts/h005_train.py:214-218:
    sequence = [BOS] + prompt (1057 image tokens + text) + target + [EOS], max_seq_len = 3072
so the SVG target gets 3072 - 1 - 1057 - len(text tokens) - 1 tokens.

The tokenizer files are public on the model repo (tokenizer.json, 10,350,376 bytes,
sha256 prefix 1c48b414abc79b69); they were fetched unauthenticated into
_tmp/20261219-exp002/usvg-tokenizer/ and are not committed.

  uv run --no-project --with "tokenizers<1" --with pyarrow python -I \
      docs/experiments/exp002-dimensioned-svg-smoke/token_lengths.py \
      <tokenizer.json> <draftforge parquet> <cadvg glob> <synth glob> <real glob> <out json>

`tokenizers` is pinned below 1.0: 1.0.0 removed `Tokenizer.encode` (it has `compile()` instead).
"""
import copy
import glob
import json
import re
import sys
import xml.etree.ElementTree as ET

import pyarrow.parquet as pq
import tokenizers

TOK, PARQUET, CADVG_GLOB, SYNTH_GLOB, REAL_GLOB, OUT = sys.argv[1:7]
tok = tokenizers.Tokenizer.from_file(TOK)


def n_tokens(text):
    return len(tok.encode(text, add_special_tokens=False).ids)


BUDGET = 3072 - 1 - 1057 - len(tok.encode(" SVG:", add_special_tokens=False).ids) - 1
NS = "{http://www.w3.org/2000/svg}"


def _rnd(m):
    v = f"{float(m.group()):.2f}".rstrip("0").rstrip(".")
    return "0" if v in ("-0", "") else v


def compact(svg):
    """Drop ids / data attributes / newlines and round path coordinates to 2 decimals."""
    s = re.sub(r'\s+(id|data-[a-z]+)="[^"]*"', "", svg)
    s = re.sub(r"\n\s*", "", s)
    return re.sub(r' d="([^"]*)"', lambda m: ' d="' + re.sub(r"-?\d+\.\d+", _rnd, m.group(1)) + '"', s)


def stat(xs):
    xs = sorted(xs)
    return {"n": len(xs), "min": xs[0], "median": xs[len(xs) // 2], "max": xs[-1],
            "n_over_budget": sum(x > BUDGET for x in xs)}


def glob_tokens(pattern):
    return [n_tokens(open(f, encoding="utf-8").read()) for f in sorted(glob.glob(pattern))]


def draftforge(path):
    full0, full1, view0, view1 = [], [], [], []
    for r in pq.read_table(path).to_pylist():
        svg = r["svg"]
        full0.append(n_tokens(svg))
        full1.append(n_tokens(compact(svg)))
        root = ET.fromstring(svg)
        vb = [float(x) for x in root.get("viewBox").split()]
        meta = json.loads(r["meta"])
        k = meta["drawing"]["image"]["width"] / vb[2]          # PNG pixels per SVG unit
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
            t = ET.tostring(out, encoding="unicode")
            view0.append(n_tokens(t))
            view1.append(n_tokens(compact(t)))
    return {"full_sheet": stat(full0), "full_sheet_compact": stat(full1),
            "single_view": stat(view0), "single_view_compact": stat(view1)}


result = {
    "schema": "exp002-tokens-v1",
    "tokenizer": "baidu/Unlimited-SVG tokenizer.json (public), sha256 prefix 1c48b414abc79b69, "
                 "tokenizers<1.0, add_special_tokens=False",
    "budget": {"max_seq_len": 3072, "bos_eos": 2, "image_tokens": 1057, "prompt_text_tokens": 2,
               "svg_target_budget": BUDGET},
    "cadvg_gt_heldout_local": stat(glob_tokens(CADVG_GLOB)),
    "exp002_synthetic_full_sheet": stat(glob_tokens(SYNTH_GLOB)),
    "exp002_real_full_sheet_pymupdf": stat(glob_tokens(REAL_GLOB)),
    "draftforge_disc_test": draftforge(PARQUET),
}
open(OUT, "w", encoding="utf-8").write(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
print(json.dumps(result, ensure_ascii=False, indent=1))
