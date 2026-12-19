#!/usr/bin/env python3
"""exp002 validation: run the repo's existing evaluators over the exp002 outputs.

  uv run --no-project python docs/experiments/exp002-dimensioned-svg-smoke/validate_outputs.py \
      --synth _tmp/20261219-exp002/synth --real _tmp/20261219-exp002/real \
      --ood _tmp/20261209-issue18/ood --out _tmp/20261219-exp002/results_validate.json

Synthetic part (S1-S4):
  * XML parse + <text> count (S1)
  * eval_structure.evaluate_svg on the full sheet and on geometry only (S2) — the difference is
    how many "structure issues" are annotation furniture (dimension lines, leaders, arrowheads)
  * svg_to_dxf + verify_dxf_export with a real-unit calibration, then DXF lengths/circles vs the
    annotation values (S3)
  * dimension <-> geometry consistency: every bbox-extent dimension must equal the measured extent
    of the visible outline in its view, measured with the frozen eval_vector_metrics parser
  * cairosvg renderability via eval_render.score_one (S4)
Real part (S5):
  * line F1 of the PyMuPDF SVG against the repo's pdftocairo GT, full and geometry-only
  * eval_structure on the geometry layer
"""
import argparse
import json
import math
import re
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts"))
import eval_render  # noqa: E402
import eval_structure  # noqa: E402
import eval_vector_metrics as evm  # noqa: E402
from svg_to_dxf import export_svg_to_dxf  # noqa: E402
from verify_dxf_export import verify_dxf_export  # noqa: E402

SHEET_LONG_MM = 420.0   # A3 long side == the 512-px frame's reference length


def group(svg_text, gid):
    m = re.search(rf'<g id="{gid}"[^>]*>(.*?)</g>', svg_text, re.S)
    return m.group(1) if m else ""


def wrap(svg_text, body):
    root = re.search(r"<svg[^>]*>", svg_text).group(0)
    return root + body + "</svg>"


def structure(svg_text, name):
    rep = eval_structure.evaluate_svg(svg_text, name=name)
    return {"evaluable": rep["evaluable"], "n_issues": rep["summary"]["n_issues"],
            "by_type": rep["summary"]["by_type"]}


def consistency(svg_text, meta):
    """Rule check: annotation values must equal what the outline geometry measures."""
    s = 512.0 / SHEET_LONG_MM
    ty = (512.0 - 297.0 * s) / 2
    outline = group(svg_text, "outline")
    segs, _ = evm._parse_svg_safe(wrap(svg_text, outline))
    pts = [(p[0] / s, (p[1] - ty) / s) for a, b in segs for p in (a, b)]
    radii = {float(r) / meta["scale"] for r in re.findall(r"A([\d.]+) ", outline)}
    rows = []
    for v in meta["views"]:
        x0, y0, x1, y1 = v["bbox_sheet_mm"]
        inside = [(x, y) for x, y in pts if x0 - 0.05 <= x <= x1 + 0.05 and y0 - 0.05 <= y <= y1 + 0.05]
        ext = (max(p[0] for p in inside) - min(p[0] for p in inside),
               max(p[1] for p in inside) - min(p[1] for p in inside))
        for d in meta["dimensions"]:
            if d["view"] != v["id"]:
                continue
            if d["type"] == "linear":
                # sheet extents are in drawing mm; the dimension value is in model mm
                measured = (ext[0] if d["axis"] == "x" else ext[1]) / meta["scale"]
                ok = abs(measured - d["value_mm"]) < 0.02
            else:  # diameter: an outline arc with that radius must exist (model mm)
                measured, ok = None, any(abs(r - d["value_mm"] / 2) < 1e-3 for r in radii)
            rows.append({"dim": d["id"], "value_mm": d["value_mm"],
                         "measured_mm": None if measured is None else round(measured, 4), "ok": ok})
    return rows


def dxf_check(svg_text, meta, workdir):
    dxf = workdir / f"{meta['part']}.dxf"
    export_svg_to_dxf(svg_text, out_path=str(dxf), reference_px=512, reference_mm=SHEET_LONG_MM)
    ver = verify_dxf_export(dxf, reference_px=512, reference_mm=SHEET_LONG_MM, svg_text=svg_text)
    import ezdxf
    msp = ezdxf.readfile(str(dxf)).modelspace()
    lengths = []
    for e in msp:
        if e.dxftype() == "LINE":
            lengths.append(math.dist((e.dxf.start.x, e.dxf.start.y), (e.dxf.end.x, e.dxf.end.y)))
        elif e.dxftype() == "LWPOLYLINE":
            pts = [(p[0], p[1]) for p in e.get_points("xy")]
            if e.closed:
                pts.append(pts[0])
            lengths.append(sum(math.dist(a, b) for a, b in zip(pts, pts[1:])))
    circles = [2 * e.dxf.radius for e in msp if e.dxftype() in ("CIRCLE", "ARC")]
    hit = 0
    for d in meta["dimensions"]:
        # the DXF is in sheet mm (512 px == 420 mm); dimension values are model mm
        pool = lengths if d["type"] == "linear" else circles
        if any(abs(abs(x) / meta["scale"] - d["value_mm"]) < 0.05 for x in pool):
            hit += 1
    return {"verify_passed": ver["passed"], "n_dims": len(meta["dimensions"]),
            "dims_found_in_dxf": hit, "n_text_entities": sum(1 for e in msp if e.dxftype() == "TEXT")}


def synth_rows(d, workdir):
    rows = []
    for svg_path in sorted(Path(d).glob("*.svg")):
        svg = svg_path.read_text(encoding="utf-8")
        meta = json.loads(svg_path.with_suffix(".json").read_text(encoding="utf-8"))
        ET.fromstring(svg)
        geom = wrap(svg, group(svg, "outline") + group(svg, "hidden"))
        cons = consistency(svg, meta)
        row = {
            "part": meta["part"], "xml_valid": True,
            "n_text": len(re.findall(r"<text\b", svg)), "n_dims_expected": meta["counts"]["dimensions"],
            "n_dims_annotated": len(meta["dimensions"]), "consistency_ok": sum(r["ok"] for r in cons),
            "consistency_n": len(cons), "consistency_fail": [r for r in cons if not r["ok"]],
            "structure_full": structure(svg, meta["part"]),
            "structure_geometry_only": structure(geom, meta["part"] + ":geom"),
            "renderable": eval_render.score_one(svg, svg, 512, 2.0, 200)["renderable"],
            "svg_chars": len(svg), "seconds": meta["seconds"],
            "path_commands": sum(len(re.findall(r"[MLACQZ]", x)) for x in re.findall(r'<path d="([^"]*)"/>', svg)),
            "dxf": dxf_check(svg, meta, workdir),
        }
        rows.append(row)
    return rows


def real_rows(real_dir, ood_dir):
    rows = []
    for svg_path in sorted(Path(real_dir).glob("*.svg")):
        svg = svg_path.read_text(encoding="utf-8")
        gt_path = Path(ood_dir) / "svg" / svg_path.name
        if not gt_path.exists():
            continue
        gt = gt_path.read_text(encoding="utf-8")
        geom_only = re.sub(r'<g id="text".*?</g>', "", svg, flags=re.S)
        gt_geom_only = re.sub(r"<use [^>]*/>", "", gt)
        row = {
            "file": svg_path.name, "n_text": len(re.findall(r"<text\b", svg)),
            "gt_text": len(re.findall(r"<text\b", gt)), "gt_use": len(re.findall(r"<use\b", gt)),
            "line_f1_full": eval_render.score_one(svg, gt, 512, 2.0, 200)["line_f1"],
            "line_f1_geometry_only": eval_render.score_one(geom_only, gt_geom_only, 512, 2.0, 200)["line_f1"],
            "structure_geometry_only": structure(geom_only, svg_path.name),
        }
        rows.append(row)
    return rows


def _med(xs):
    xs = sorted(x for x in xs if x is not None)
    return xs[len(xs) // 2] if xs else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--synth", required=True)
    ap.add_argument("--real", required=True)
    ap.add_argument("--ood", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    synth = synth_rows(args.synth, Path(tempfile.mkdtemp(prefix="exp002-dxf-")))
    real = real_rows(args.real, args.ood)

    def issues(r, key):
        return r[key]["n_issues"]

    summary = {
        "schema": "exp002-validate-summary-v1",
        "synth": {
            "n": len(synth), "all_xml_valid": all(r["xml_valid"] for r in synth),
            "all_renderable": all(r["renderable"] for r in synth),
            "text_count_matches_annotation": all(r["n_text"] == r["n_dims_annotated"] + 8 for r in synth),
            "dims_total": sum(r["n_dims_annotated"] for r in synth),
            "consistency_ok": sum(r["consistency_ok"] for r in synth),
            "consistency_n": sum(r["consistency_n"] for r in synth),
            "structure_issues_full": sum(issues(r, "structure_full") for r in synth),
            "structure_issues_geometry_only": sum(issues(r, "structure_geometry_only") for r in synth),
            "structure_all_evaluable": all(r["structure_full"]["evaluable"] and r["structure_geometry_only"]["evaluable"]
                                           for r in synth),
            "dxf_verify_passed": sum(1 for r in synth if r["dxf"]["verify_passed"]),
            "dxf_dims_found": sum(r["dxf"]["dims_found_in_dxf"] for r in synth),
            "path_commands": {"min": min(r["path_commands"] for r in synth),
                              "median": _med([r["path_commands"] for r in synth]),
                              "max": max(r["path_commands"] for r in synth)},
            "svg_chars": {"min": min(r["svg_chars"] for r in synth),
                          "median": _med([r["svg_chars"] for r in synth]), "max": max(r["svg_chars"] for r in synth)},
        },
        "real": {
            "n": len(real), "files_with_text": sum(1 for r in real if r["n_text"] > 0),
            "line_f1_full_median": _med([r["line_f1_full"] for r in real]),
            "line_f1_full_min": min((r["line_f1_full"] or 0) for r in real),
            "line_f1_geometry_only_median": _med([r["line_f1_geometry_only"] for r in real]),
            "line_f1_geometry_only_min": min((r["line_f1_geometry_only"] or 0) for r in real),
            "structure_issues_geometry_only": sum(issues(r, "structure_geometry_only") for r in real),
        },
        "synth_rows": synth, "real_rows": real,
    }
    Path(args.out).write_text(json.dumps(summary, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"synth": summary["synth"], "real": summary["real"]}, ensure_ascii=False, indent=1))
    for r in synth:
        print(f"{r['part']:12s} issues full {r['structure_full']['n_issues']:3d} {r['structure_full']['by_type']} | "
              f"geom-only {r['structure_geometry_only']['n_issues']:2d} | consistency "
              f"{r['consistency_ok']}/{r['consistency_n']} | dxf verify {r['dxf']['verify_passed']} "
              f"dims-found {r['dxf']['dims_found_in_dxf']}/{r['dxf']['n_dims']} text {r['dxf']['n_text_entities']}")


if __name__ == "__main__":
    main()
