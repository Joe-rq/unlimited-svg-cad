#!/usr/bin/env python3
"""h006 Phase 2 local scoring for the OOD blind evaluation.

Inputs:
  --gen-dir  generated SVGs (from modal/h006_ood_eval.py, one <stem>.svg each)
  --ood-dir  prepared OOD directory (svg/ = GT, txt/ = pdftotext reference)
  --out      report path

Outputs per part:
  * geometry: renderable / line_f1 vs the pdftocairo GT (eval_render.score_one,
    512 px / 2 px / ink 200)
  * vector:   node redundancy / duplicate-ink ratio / SVG->DXF coverage
    (eval_vector_metrics.metrics_for_svg)
  * text:     visible <text> in the generated SVG vs the pdftotext reference:
    text_present_rate, unique-token recall, numeric-token recall

Text normalisation: pdftotext maps  Ø→n/q  and similar glyphs unreliably, so
matching is case-insensitive substring against the normalised token list; the
raw reference and generated strings are kept in the report for audit.

Usage:
  DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib \
  .venv/bin/python scripts/h006_ood_score.py \
      --gen-dir _tmp/20261209-issue18/ood-eval/gen \
      --ood-dir _tmp/20261209-issue18/ood \
      --out runs/h006/ood_report.json
"""
import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import eval_render  # noqa: E402
import eval_vector_metrics as evm  # noqa: E402

NUM_RE = re.compile(r"^\d+(?:\.\d+)?$")
TOKEN_SPLIT = re.compile(r"\s+")


def _norm(tok):
    return tok.strip().strip(",.;:()[]{}").upper()


def ref_tokens(txt):
    toks = [t for t in TOKEN_SPLIT.split(txt or "") if t.strip()]
    return [t for t in (_norm(t) for t in toks) if t]


def gen_text_pieces(svg_text):
    """Visible, non-empty <text> contents (display/visibility respected)."""
    try:
        root = ET.fromstring(svg_text)
    except ET.ParseError:
        return []
    out = []

    def walk(node, hidden=False):
        tag = node.tag.split("}")[-1]
        style = {}
        for part in (node.get("style") or "").split(";"):
            if ":" in part:
                k, v = part.split(":", 1)
                style[k.strip()] = v.strip().lower()
        if (node.get("display") or "").strip().lower() == "none" \
                or style.get("display") == "none":
            return
        vis = (style.get("visibility") or node.get("visibility") or "").lower()
        if vis in ("hidden", "collapse"):
            hidden = True
        elif vis == "visible":
            hidden = False
        if tag == "text" and not hidden:
            content = "".join(node.itertext()).strip()
            if content:
                out.append(content)
        for ch in list(node):
            walk(ch, hidden)

    walk(root)
    return out


def text_metrics(gen_svg, ref_txt):
    pieces = gen_text_pieces(gen_svg)
    generated = " ".join(pieces).upper()
    ref = ref_tokens(ref_txt)
    uniq = sorted(set(ref))
    num_uniq = sorted({t for t in uniq if NUM_RE.match(t)})
    hit = [t for t in uniq if t in generated]
    num_hit = [t for t in num_uniq if t in generated]
    return {
        "text_present": bool(pieces),
        "n_text_elems": len(pieces),
        "ref_tokens": len(ref),
        "ref_unique": len(uniq),
        "token_recall": round(len(hit) / len(uniq), 4) if uniq else None,
        "ref_numeric_unique": len(num_uniq),
        "numeric_recall":
            round(len(num_hit) / len(num_uniq), 4) if num_uniq else None,
        "text_preview": pieces[:8],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gen-dir", required=True)
    ap.add_argument("--ood-dir", required=True)
    ap.add_argument("--out", default="runs/h006/ood_report.json")
    args = ap.parse_args()

    gen_dir = Path(args.gen_dir)
    ood = Path(args.ood_dir)
    rows = []
    for gen_path in sorted(gen_dir.glob("*.svg")):
        stem = gen_path.stem
        gen_svg = gen_path.read_text(encoding="utf-8")
        gt_path = ood / "svg" / f"{stem}.svg"
        txt_path = ood / "txt" / f"{stem}.txt"
        gt_svg = gt_path.read_text(encoding="utf-8") if gt_path.is_file() else ""
        ref_txt = txt_path.read_text(encoding="utf-8") if txt_path.is_file() else ""
        geom = eval_render.score_one(gen_svg, gt_svg, 512, 2.0, 200)
        vec = evm.metrics_for_svg(gen_svg)
        txt = text_metrics(gen_svg, ref_txt)
        rows.append({"part": stem,
                     "geometry": {k: geom.get(k) for k in
                                  ("renderable", "line_f1", "ink_gt",
                                   "ink_gen")},
                     "vector": {k: vec.get(k) for k in
                                ("vector_ok", "n_nodes", "node_redundancy",
                                 "dup_seg_len_ratio", "dxf_elem_coverage",
                                 "dxf_audit_ok", "dxf_n_text")},
                     "text": txt})

    def _mean(sel):
        vals = [sel(r) for r in rows]
        vals = [v for v in vals if v is not None]
        return round(sum(vals) / len(vals), 4) if vals else None

    summary = {
        "n": len(rows),
        "renderable_rate": _mean(
            lambda r: 1.0 if r["geometry"]["renderable"] else 0.0),
        "line_f1_renderable_mean": _mean(
            lambda r: r["geometry"]["line_f1"]),
        "line_f1_all_mean": None,
        "text_present_rate": _mean(
            lambda r: 1.0 if r["text"]["text_present"] else 0.0),
        "token_recall_mean": _mean(lambda r: r["text"]["token_recall"]),
        "numeric_recall_mean": _mean(
            lambda r: r["text"]["numeric_recall"]),
        "dup_ratio_mean": _mean(lambda r: r["vector"]["dup_seg_len_ratio"]),
        "node_redundancy_mean": _mean(
            lambda r: r["vector"]["node_redundancy"]),
        "dxf_coverage_mean": _mean(
            lambda r: r["vector"]["dxf_elem_coverage"]),
    }
    f1s_all = [r["geometry"]["line_f1"] if r["geometry"]["line_f1"]
               is not None else 0.0 for r in rows]
    summary["line_f1_all_mean"] = round(sum(f1s_all) / len(f1s_all), 4) \
        if f1s_all else None

    report = {"config": {"gen_dir": str(gen_dir), "ood_dir": str(ood),
                         "eval": "512px tol=2 ink=200"},
              "summary": summary, "rows": rows}
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False),
                   encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))
    print(f"h006_ood_score: {len(rows)} parts -> {out}")


if __name__ == "__main__":
    main()
