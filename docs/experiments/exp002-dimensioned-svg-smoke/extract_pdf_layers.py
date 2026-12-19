#!/usr/bin/env python3
"""exp002 (H-real): real drawing PDF -> layered SVG with a real <text> layer (PyMuPDF).

The repo's existing h006 route (`pdftocairo -svg`) turns text into glyph outlines
(<use> of glyph paths; zero <text>). This route keeps text as <text> with position,
size and font next to a geometry layer, plus a span list in JSON.

  uv run --no-project python docs/experiments/exp002-dimensioned-svg-smoke/extract_pdf_layers.py \
      --pdf-dir _tmp/20261209-issue18/ood/pdf --out _tmp/20261219-exp002/real --summary <json>
"""
import argparse
import json
import math
import re
import time
from collections import Counter
from pathlib import Path

import pymupdf

DIAM = "Ø⌀∅ϕφΦ"  # Ø ⌀ ∅ ϕ φ Φ
NUM = r"\(?-?\d+(?:\.\d+)?\)?"
RE_NUMERIC = re.compile(rf"^\s*{NUM}\s*$")
RE_DIAM = re.compile(rf"[{DIAM}]\s*{NUM}")
RE_THREAD = re.compile(r"[Mm]\d+(?:\.\d+)?\s*[xX×]\s*\d")
RE_KEYWORD = re.compile(r"\b(THRU|TYP|PLCS?|PCS|DEEP|CBORE|CSINK|EQ\s*SP)\b", re.I)
RE_GLYPH_GLITCH = re.compile(r"^\s*[nNqQ]\s*$")  # h006: pdftotext maps Ø to n/q on these files


def classify(t):
    tags = []
    if RE_NUMERIC.match(t):
        tags.append("numeric")
    if RE_DIAM.search(t):
        tags.append("diameter")
    if RE_THREAD.search(t):
        tags.append("thread")
    if RE_KEYWORD.search(t):
        tags.append("keyword")
    return tags or ["other"]


def _col(c):
    if not c:
        return None
    return "#" + "".join(f"{max(0, min(255, round(v * 255))):02x}" for v in c[:3])


def _esc(s):
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def path_of(p):
    """One PyMuPDF path dict -> SVG path data (page points, y down, same as SVG)."""
    d, cur = [], None

    def mv(pt):
        nonlocal cur
        if cur is None or abs(cur[0] - pt.x) > 1e-3 or abs(cur[1] - pt.y) > 1e-3:
            d.append(f"M{pt.x:.3f} {pt.y:.3f}")
        cur = (pt.x, pt.y)

    for it in p["items"]:
        k = it[0]
        if k == "l":
            mv(it[1])
            d.append(f"L{it[2].x:.3f} {it[2].y:.3f}")
            cur = (it[2].x, it[2].y)
        elif k == "c":
            p1, p2, p3, p4 = it[1:5]
            mv(p1)
            d.append(f"C{p2.x:.3f} {p2.y:.3f} {p3.x:.3f} {p3.y:.3f} {p4.x:.3f} {p4.y:.3f}")
            cur = (p4.x, p4.y)
        elif k == "re":
            r = it[1]
            d.append(f"M{r.x0:.3f} {r.y0:.3f}L{r.x1:.3f} {r.y0:.3f}L{r.x1:.3f} {r.y1:.3f}"
                     f"L{r.x0:.3f} {r.y1:.3f}Z")
            cur = None
        elif k == "qu":
            q = it[1]
            d.append("M" + "L".join(f"{pt.x:.3f} {pt.y:.3f}" for pt in (q.ul, q.ur, q.lr, q.ll)) + "Z")
            cur = None
    if p.get("closePath"):
        d.append("Z")
    return "".join(d)


def attrs_of(p):
    a = [f'fill="{_col(p.get("fill")) or "none"}"', f'stroke="{_col(p.get("color")) or "none"}"',
         f'stroke-width="{max(p.get("width") or 0.0, 0.05):.3f}"']  # PDF width 0 = thinnest line
    dash = re.findall(r"[\d.]+", (p.get("dashes") or "").split("]")[0])  # PyMuPDF: "[3 3] 0" string
    if dash:
        a.append('stroke-dasharray="' + " ".join(f"{float(x):.3f}" for x in dash) + '"')
    if p.get("even_odd"):
        a.append('fill-rule="evenodd"')
    for key, name in (("stroke_opacity", "stroke-opacity"), ("fill_opacity", "fill-opacity")):
        if p.get(key) is not None and p[key] < 1:
            a.append(f'{name}="{p[key]:.3f}"')
    return " ".join(a)


def extract(pdf_path):
    t0 = time.time()
    doc = pymupdf.open(str(pdf_path))
    page = doc[0]  # all h006 OOD sheets are single-page
    w, h = page.rect.width, page.rect.height

    geom, n_items = [], Counter()
    for p in page.get_drawings():
        geom.append(f'<path d="{path_of(p)}" {attrs_of(p)}/>')
        n_items.update(it[0] for it in p["items"])

    texts, spans, fonts = [], [], Counter()
    for blk in page.get_text("dict")["blocks"]:
        if blk.get("type") != 0:
            continue
        for ln in blk["lines"]:
            dx, dy = ln.get("dir", (1.0, 0.0))
            ang = math.degrees(math.atan2(dy, dx))
            for sp in ln["spans"]:
                t = sp["text"]
                if not t.strip():
                    continue
                x0, y0 = sp["origin"]
                font = re.sub(r"^[A-Z]{6}\+", "", sp["font"])  # drop the embedded-subset prefix
                fonts[font] += 1
                tr = f' transform="rotate({ang:.1f} {x0:.3f} {y0:.3f})"' if abs(ang) > 0.5 else ""
                texts.append(f'<text x="{x0:.3f}" y="{y0:.3f}" font-size="{sp["size"]:.3f}" '
                             f'font-family="{_esc(font)}"{tr}>{_esc(t)}</text>')
                tags = classify(t)
                spans.append({"text": t, "bbox": [round(c, 2) for c in sp["bbox"]],
                              "size": round(sp["size"], 3), "font": font, "rot_deg": round(ang, 1),
                              "tags": tags, "glyph_glitch": bool(RE_GLYPH_GLITCH.match(t))})

    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.2f}pt" height="{h:.2f}pt" '
           f'viewBox="0 0 {w:.2f} {h:.2f}">\n'
           f'<g id="geometry" xml:space="preserve">' + "".join(geom) + "</g>\n"
           '<g id="text" fill="#000" xml:space="preserve">' + "".join(texts) + "</g>\n</svg>\n")

    tagc = Counter(tag for sp in spans for tag in sp["tags"])
    dim_like = sum(1 for sp in spans if set(sp["tags"]) & {"numeric", "diameter", "thread", "keyword"})
    meta = {
        "schema": "exp002-real-v1", "file": pdf_path.name, "pages": len(doc), "page_pt": [round(w, 2), round(h, 2)],
        "n_paths": len(geom), "n_items": dict(n_items), "n_text_spans": len(spans),
        "n_dimension_like": dim_like,
        "share_dimension_like": round(dim_like / len(spans), 4) if spans else None,
        "tag_counts": dict(tagc), "n_glyph_glitch_spans": sum(sp["glyph_glitch"] for sp in spans),
        "fonts": dict(fonts.most_common()),
        "examples_dimension_like": [sp["text"].strip() for sp in spans
                                    if set(sp["tags"]) & {"diameter", "thread", "keyword"}][:12],
        "svg_chars": len(svg), "seconds": round(time.time() - t0, 3), "spans": spans,
    }
    return svg, meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf-dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--summary", required=True)
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    rows = []
    for pdf in sorted(Path(args.pdf_dir).glob("*.pdf")):
        svg, meta = extract(pdf)
        (out / f"{pdf.stem}.svg").write_text(svg, encoding="utf-8")
        (out / f"{pdf.stem}.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        rows.append({k: meta[k] for k in ("file", "n_paths", "n_text_spans", "n_dimension_like",
                                          "share_dimension_like", "n_glyph_glitch_spans", "svg_chars", "seconds")}
                    | {"fonts": list(meta["fonts"])[:3]})
        print(f"{pdf.stem:28s} paths {meta['n_paths']:5d}  spans {meta['n_text_spans']:4d}  "
              f"dim-like {meta['n_dimension_like']:4d} ({(meta['share_dimension_like'] or 0):.0%})  "
              f"chars {meta['svg_chars']:7d}  {meta['seconds']:.2f}s")

    spans_total = sum(r["n_text_spans"] for r in rows)
    fonts = Counter()
    tagc = Counter()
    for r in rows:
        m = json.loads((out / (Path(r["file"]).stem + ".json")).read_text(encoding="utf-8"))
        fonts.update(m["fonts"])
        tagc.update(m["tag_counts"])
    shares = sorted(r["share_dimension_like"] or 0 for r in rows)
    summary = {
        "schema": "exp002-real-summary-v1", "pymupdf": pymupdf.__version__, "n_files": len(rows),
        "files_with_text": sum(1 for r in rows if r["n_text_spans"] > 0),
        "n_text_spans_total": spans_total,
        "tag_counts_over_all_spans": dict(tagc),
        "share_dimension_like": {"min": shares[0], "median": shares[len(shares) // 2], "max": shares[-1]},
        "n_glyph_glitch_spans_total": sum(r["n_glyph_glitch_spans"] for r in rows),
        "top_fonts": dict(fonts.most_common(8)), "files": rows,
    }
    Path(args.summary).write_text(json.dumps(summary, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ("n_files", "files_with_text", "n_text_spans_total",
                                              "tag_counts_over_all_spans", "share_dimension_like",
                                              "n_glyph_glitch_spans_total", "top_fonts")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
