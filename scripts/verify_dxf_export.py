#!/usr/bin/env python3
"""h008 (#29): independent DXF readback verifier.

Re-opens an exported DXF with ezdxf (never trusting exporter memory), audits
it, samples every entity back into the 512-px SVG frame and compares against
the source SVG geometry parsed by the frozen eval_vector_metrics parser.

Pre-agreed tolerances (also written into the report):
  unit_entity_tol_px   = 0.01   exact entity coordinates / dimensions
  curve_chord_tol_px   = 0.5    Bezier/arc flattening chord budget
  geometry_tol_px      = 0.51   max sampled point deviation (curve budget
                                + rounding)
  length_ratio_tol     = 0.02   total sampled length vs source
  text_count_tol       = 0      exact TEXT entity count vs visible <text>

Usage:
  python scripts/verify_dxf_export.py --svg in.svg --dxf out.dxf \
      [--reference-px 512 --reference-mm 100] [--out report.json]
"""
import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import eval_vector_metrics as evm  # noqa: E402

SCHEMA = "usvg-dxf-verify-v1"
UNIT_ENTITY_TOL_PX = 0.01
CURVE_CHORD_TOL_PX = 0.5
GEOMETRY_TOL_PX = 0.51
LENGTH_RATIO_TOL = 0.02


def _sample_arc(cx, cy, r, a0_deg, a1_deg, max_step_deg=1.0):
    span = (a1_deg - a0_deg) % 360.0
    if span <= 1e-9:
        return []
    n = max(8, int(math.ceil(span / max_step_deg)))
    pts = []
    for k in range(n + 1):
        a = math.radians(a0_deg + span * k / n)
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def _sample_ellipse(center, major, ratio, start, end):
    import math as _m
    n = 180
    pts = []
    mx, my = major[0], major[1]
    nx, ny = -my * ratio, mx * ratio
    for k in range(n + 1):
        t = start + (end - start) * k / n
        pts.append((center[0] + mx * _m.cos(t) + nx * _m.sin(t),
                    center[1] + my * _m.cos(t) + ny * _m.sin(t)))
    return pts


def _pts_to_segs(pts, closed=False):
    segs = [(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    if closed and len(pts) > 2:
        segs.append((pts[-1], pts[0]))
    return segs


def _read_entities(doc, scale):
    """Read modelspace entities; returns geometry segments in SVG space."""
    segs = []
    summary = {
        "counts": {}, "lines": [], "circles": [], "arcs": [],
        "ellipses": [], "polylines": [], "texts": [],
        "unsupported_entities": [],
    }

    def to_svg(p):
        return (p[0] / scale, 512.0 - p[1] / scale)

    for e in doc.modelspace():
        t = e.dxftype()
        summary["counts"][t] = summary["counts"].get(t, 0) + 1
        if t == "LINE":
            a, b = e.dxf.start, e.dxf.end
            summary["lines"].append({
                "start": [round(v, 6) for v in to_svg(a)],
                "end": [round(v, 6) for v in to_svg(b)]})
            segs.append((to_svg(a), to_svg(b)))
        elif t == "LWPOLYLINE":
            pts = [(p[0], p[1]) for p in e.get_points("xy")]
            closed = bool(e.closed)
            svg_pts = [to_svg(p) for p in pts]
            summary["polylines"].append({
                "closed": closed, "n_vertices": len(svg_pts),
                "points": [[round(v, 6) for v in p] for p in svg_pts]})
            segs.extend(_pts_to_segs(svg_pts, closed))
        elif t == "CIRCLE":
            c = e.dxf.center
            r = float(e.dxf.radius)
            summary["circles"].append({
                "center": [round(v, 6) for v in to_svg(c)],
                "radius": round(r / scale, 6)})
            pts = []
            for k in range(181):
                a = 2 * math.pi * k / 180
                pts.append((c[0] + r * math.cos(a), c[1] + r * math.sin(a)))
            segs.extend(_pts_to_segs([to_svg(p) for p in pts]))
        elif t == "ARC":
            c = e.dxf.center
            r = float(e.dxf.radius)
            a0, a1 = float(e.dxf.start_angle), float(e.dxf.end_angle)
            summary["arcs"].append({
                "center": [round(v, 6) for v in to_svg(c)],
                "radius": round(r / scale, 6),
                "start_angle": round(a0, 4),
                "end_angle": round(a1, 4)})
            pts = _sample_arc(c[0], c[1], r, a0, a1)
            segs.extend(_pts_to_segs([to_svg(p) for p in pts]))
        elif t == "ELLIPSE":
            c = e.dxf.center
            major = e.dxf.major_axis
            ratio = float(e.dxf.ratio)
            sp, ep = float(e.dxf.start_param), float(e.dxf.end_param)
            summary["ellipses"].append({
                "center": [round(v, 6) for v in to_svg(c)],
                "major": [round(major[0] / scale, 6),
                          round(-major[1] / scale, 6)],
                "ratio": round(ratio, 6)})
            pts = _sample_ellipse((c[0], c[1]), (major[0], major[1]),
                                  ratio, sp, ep)
            segs.extend(_pts_to_segs([to_svg(p) for p in pts]))
        elif t == "TEXT":
            ins = e.dxf.insert
            summary["texts"].append({
                "text": e.dxf.text,
                "insert": [round(v, 6) for v in to_svg(ins)],
                "height": round(float(e.dxf.height) / scale, 6),
                "rotation": round(float(e.dxf.rotation), 4)})
        else:
            summary["unsupported_entities"].append(t)
    return segs, summary


def _pt_seg_dist(p, a, b):
    d, _ = evm._point_seg_dist_t(p, a, b)
    return d


def _dist_to_segs(p, segs):
    if not segs:
        return math.inf
    return min(_pt_seg_dist(p, a, b) for a, b in segs)


def _sample_segs(segs):
    pts = []
    for a, b in segs:
        pts.append(a)
        pts.append(((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0))
        pts.append(b)
    return pts


def verify_dxf_export(dxf_path, svg_text, reference_px=None,
                      reference_mm=None):
    import ezdxf
    calibrated = bool(reference_px and reference_mm)
    if calibrated:
        scale = float(reference_mm) / float(reference_px)
        expected_insunits = 4
    else:
        scale = 1.0
        expected_insunits = 0
    doc = ezdxf.readfile(str(dxf_path))
    auditor = doc.audit()
    audit_errors = [str(e) for e in auditor.errors]
    audit_ok = len(audit_errors) == 0
    insunits = int(doc.header.get("$INSUNITS", 0))
    units_ok = insunits == expected_insunits
    dxf_segs, summary = _read_entities(doc, scale)

    expected = {"n_segs": 0, "segs": []}
    try:
        exp_segs, _ = evm._parse_svg_safe(svg_text)
        expected["segs"] = [(a, b) for a, b in exp_segs
                            if evm._dist(a, b) > 1e-9]
        expected["n_segs"] = len(expected["segs"])
    except Exception as exc:
        expected["error"] = f"{type(exc).__name__}: {exc}"
    try:
        exp_dxf = evm.dxf_completeness(svg_text)
        expected["n_text_visible"] = exp_dxf.get("dxf_n_text", 0)
    except Exception:
        expected["n_text_visible"] = None

    exp_segs = expected["segs"]
    max_dxf_to_exp = None
    max_exp_to_dxf = None
    if exp_segs and dxf_segs:
        max_dxf_to_exp = max(
            _dist_to_segs(p, exp_segs) for p in _sample_segs(dxf_segs))
        max_exp_to_dxf = max(
            _dist_to_segs(p, dxf_segs) for p in _sample_segs(exp_segs))

    def bbox(segs):
        if not segs:
            return None
        xs = [p[0] for seg in segs for p in seg]
        ys = [p[1] for seg in segs for p in seg]
        return [min(xs), min(ys), max(xs), max(ys)]

    bb_exp = bbox(exp_segs)
    bb_dxf = bbox(dxf_segs)
    bbox_error = None
    if bb_exp and bb_dxf:
        bbox_error = max(abs(a - b) for a, b in zip(bb_exp, bb_dxf))
    len_exp = sum(evm._dist(a, b) for a, b in exp_segs)
    len_dxf = sum(evm._dist(a, b) for a, b in dxf_segs)
    length_ratio = (len_dxf / len_exp) if len_exp > 1e-9 else None

    geom_ok = True
    reasons = []
    if not audit_ok:
        geom_ok = False
        reasons.append("dxf_audit_failed")
    if not units_ok:
        geom_ok = False
        reasons.append(f"insunits_{insunits}_expected_{expected_insunits}")
    if expected.get("error"):
        geom_ok = False
        reasons.append("svg_parse_failed")
    if exp_segs:
        if not dxf_segs:
            geom_ok = False
            reasons.append("geometry_missing")
        else:
            if max_dxf_to_exp is not None and \
                    max_dxf_to_exp > GEOMETRY_TOL_PX:
                geom_ok = False
                reasons.append("dxf_to_svg_deviation_exceeds_tolerance")
            if max_exp_to_dxf is not None and \
                    max_exp_to_dxf > GEOMETRY_TOL_PX:
                geom_ok = False
                reasons.append("svg_to_dxf_deviation_exceeds_tolerance")
            if bbox_error is not None and \
                    bbox_error > GEOMETRY_TOL_PX:
                geom_ok = False
                reasons.append("bbox_error_exceeds_tolerance")
            if length_ratio is not None and \
                    abs(length_ratio - 1.0) > LENGTH_RATIO_TOL:
                geom_ok = False
                reasons.append("length_ratio_exceeds_tolerance")
    exp_text = expected.get("n_text_visible")
    n_text = len(summary["texts"])
    text_ok = exp_text is None or n_text == exp_text
    if not text_ok:
        reasons.append(f"text_count_{n_text}_expected_{exp_text}")
    if summary["unsupported_entities"]:
        geom_ok = False
        reasons.append("unsupported_dxf_entities")
    passed = geom_ok and text_ok
    return {
        "schema": SCHEMA,
        "dxf": str(dxf_path),
        "audit_ok": audit_ok,
        "audit_errors": audit_errors,
        "units": {"insunits": insunits, "expected_insunits":
                  expected_insunits, "calibrated": calibrated,
                  "scale_units_per_px": scale, "ok": units_ok},
        "entity_counts": summary["counts"],
        "n_geometry_segments": len(dxf_segs),
        "expected_n_segments": expected["n_segs"],
        "texts_ok": text_ok,
        "expected_n_text": exp_text,
        "n_text": n_text,
        "max_dxf_to_svg_px": (round(max_dxf_to_exp, 6)
                              if max_dxf_to_exp is not None else None),
        "max_svg_to_dxf_px": (round(max_exp_to_dxf, 6)
                              if max_exp_to_dxf is not None else None),
        "bbox_svg": ([round(v, 4) for v in bb_exp] if bb_exp else None),
        "bbox_dxf": ([round(v, 4) for v in bb_dxf] if bb_dxf else None),
        "bbox_error_px": (round(bbox_error, 6)
                          if bbox_error is not None else None),
        "length_ratio": (round(length_ratio, 6)
                         if length_ratio is not None else None),
        "tolerances": {
            "unit_entity_tol_px": UNIT_ENTITY_TOL_PX,
            "curve_chord_tol_px": CURVE_CHORD_TOL_PX,
            "geometry_tol_px": GEOMETRY_TOL_PX,
            "length_ratio_tol": LENGTH_RATIO_TOL,
        },
        "passed": passed,
        "failures": reasons,
        "entities": {
            "lines": summary["lines"],
            "circles": summary["circles"],
            "arcs": summary["arcs"],
            "ellipses": summary["ellipses"],
            "polylines": summary["polylines"],
            "texts": summary["texts"],
        },
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--svg", required=True)
    ap.add_argument("--dxf", required=True)
    ap.add_argument("--reference-px", type=float, default=None)
    ap.add_argument("--reference-mm", type=float, default=None)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    svg_text = Path(args.svg).read_text(encoding="utf-8")
    report = verify_dxf_export(args.dxf, svg_text, args.reference_px,
                               args.reference_mm)
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(payload + "\n", encoding="utf-8")
    print(payload)
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
