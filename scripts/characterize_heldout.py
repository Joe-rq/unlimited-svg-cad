#!/usr/bin/env python3
"""Characterize the 50 held-out parts (GT SVG structure) to pick 20
manual-review IDs for the h002 baseline overlay inspection.

The 50 held-out IDs were reproduced deterministically from svg_raw.zip
(sha256 order, pilot excluded) and verified: the first 5 match the
probe-3 part IDs exactly. GT SVG = the <svg>...</svg> element, as
prepare_data.py builds the target.

Features per part:
  n_path   number of <path> elements
  n_circle / n_line / n_poly  other element counts
  has_curve  any path with C/Q/S/T/A commands (curved segments)
  n_closed   closed subpaths (Z) — proxy for holes / inner contours
  chars      SVG character count (complexity proxy)
"""
import zipfile, re, json, hashlib
from pathlib import Path

HELDOUT = ['00816764', '00593240', '00829088', '00041959', '00829692',
 '00937274', '00674538', '00980293', '00186798', '00285801', '00306516',
 '00252139', '00695096', '00444042', '00543397', '00779314', '00651311',
 '00822945', '00938699', '00145272', '00569576', '00754330', '00379581',
 '00440356', '00650767', '00285881', '00351870', '00894924', '00918629',
 '00157647', '00601371', '00416466', '00955664', '00737358', '00611940',
 '00573897', '00494164', '00341946', '00260471', '00329618', '00277525',
 '00138560', '00583441', '00820739', '00379809', '00986039', '00544431',
 '00788445', '00657618', '00668897']

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "runs" / "h002-baseline-probe3" / "heldout_chars.json"

def main():
    z = zipfile.ZipFile(ROOT / "data" / "cadvg" / "svg_raw.zip")
    # index FrontTopRight svgs by part id once
    pat = re.compile(r"svg_raw/\d{4}/(\d+)/\1_FrontTopRight\.svg$")
    by_id = {}
    for n in z.namelist():
        m = pat.match(n)
        if m:
            by_id[m.group(1)] = n
    rows = []
    for pid in HELDOUT:
        svg = z.read(by_id[pid]).decode("utf-8")
        m = re.search(r"<svg\b.*?</svg>", svg, re.DOTALL)
        clean = m.group(0) if m else ""
        paths = re.findall(r'<path\b[^>]*d="([^"]*)"', clean)
        has_curve = any(re.search(r"[CQSTA]", d) for d in paths)
        n_closed = sum(d.count("Z") + d.count("z") for d in paths)
        rows.append(dict(
            pid=pid,
            n_path=len(paths),
            n_circle=len(re.findall(r"<circle\b", clean)),
            n_line=len(re.findall(r"<line\b", clean)),
            n_poly=len(re.findall(r"<polyline|<polygon", clean)),
            n_text=len(re.findall(r"<text\b", clean)),
            has_curve=has_curve,
            n_closed=n_closed,
            chars=len(clean),
        ))
    OUT.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    for r in rows:
        print(f"{r['pid']} paths={r['n_path']:2d} circle={r['n_circle']} "
              f"line={r['n_line']} poly={r['n_poly']} text={r['n_text']} "
              f"curve={'Y' if r['has_curve'] else '-'} "
              f"closed={r['n_closed']:2d} chars={r['chars']}")
    print()
    print("curve parts:", sum(1 for r in rows if r["has_curve"]), "/50")
    print("parts with >=5 closed contours:",
          sum(1 for r in rows if r["n_closed"] >= 5), "/50")
    print("parts with >=15 paths:",
          sum(1 for r in rows if r["n_path"] >= 15), "/50")
    print("parts with circles:",
          sum(1 for r in rows if r["n_circle"] > 0), "/50")
    print("wrote", OUT)

if __name__ == "__main__":
    main()
