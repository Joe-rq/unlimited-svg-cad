#!/usr/bin/env python3
"""h008 (#29): SVG -> DXF exporter with mapping table, units and risk report.

Mapping (see MAPPING_TABLE; DXF R2010, layers USVG_GEOMETRY / USVG_TEXT):
  line        -> LINE
  polyline/polygon/rect -> LWPOLYLINE (closed flag for polygon/rect)
  straight path subpath -> LINE (single segment) / LWPOLYLINE
  circle      -> CIRCLE (similarity transform) / ELLIPSE (anisotropic)
  ellipse     -> ELLIPSE / CIRCLE (when singular values equal)
  path arc A  -> ARC (similarity transform) / LWPOLYLINE (degraded)
  curve C/Q/S/T -> LWPOLYLINE flattened within flatten-chord tolerance
  text        -> TEXT (height/rotation/insertion transformed; anchor approx)
  use/symbol  -> expanded like the frozen eval_vector_metrics parser

Coordinates: 512-px normalised frame shared with eval_vector_metrics.
  origin = bottom-left of the 512x512 canvas
  DXF (x, y) = (svg_x * s, (512 - svg_y) * s)
  s = 1 (unitless; $INSUNITS=0) unless calibrated with
  --reference-px / --reference-mm (then s = mm/px, $INSUNITS=4 mm).

Unsupported / lossy features are listed in the report `risks`,
`degradations`, `unsupported` lists; `gate.passed` is false when a blocking
risk exists (visible <image>/<foreignObject>, empty geometry, audit error).

Read-only reuse of the frozen eval_vector_metrics helpers; that file is not
modified.
"""
import argparse
import hashlib
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from h003_vector_ac2 import mat_apply, mat_mul, numbers, parse_transform  # noqa: E402
import eval_vector_metrics as evm  # noqa: E402

SCHEMA = "usvg-dxf-export-v1"
DEFAULT_FLATTEN_TOL = evm.FLATTEN_TOL  # 0.5 px in 512 space
LAYER_GEOM = "USVG_GEOMETRY"
LAYER_TEXT = "USVG_TEXT"
EPS = 1e-7

MAPPING_TABLE = [
    {"feature": "line", "entity": "LINE",
     "notes": "endpoints after cumulative transform"},
    {"feature": "polyline", "entity": "LWPOLYLINE", "notes": "open"},
    {"feature": "polygon / rect", "entity": "LWPOLYLINE",
     "notes": "closed=True; rect -> 4 vertices"},
    {"feature": "path straight subpath", "entity": "LINE / LWPOLYLINE",
     "notes": "1 segment -> LINE; multi-segment -> LWPOLYLINE; Z -> closed"},
    {"feature": "circle", "entity": "CIRCLE / ELLIPSE",
     "notes": "similarity transform -> CIRCLE; anisotropic/skew -> ELLIPSE"},
    {"feature": "ellipse", "entity": "ELLIPSE / CIRCLE",
     "notes": "singular values equal -> CIRCLE"},
    {"feature": "path arc A/a", "entity": "ARC / LWPOLYLINE",
     "notes": "circular arc under similarity transform -> ARC; otherwise "
              "flattened within chord tolerance (degraded)"},
    {"feature": "curve C/Q/S/T", "entity": "LWPOLYLINE",
     "notes": "flattened at flatten-chord tolerance (512-px space)"},
    {"feature": "text", "entity": "TEXT",
     "notes": "insertion point transformed; height*scale; rotation from "
              "transformed x-axis; text-anchor approximated (0.6em/char); "
              "tspan positions ignored"},
    {"feature": "use / symbol", "entity": "expanded entities",
     "notes": "same expansion as frozen eval_vector_metrics parser"},
    {"feature": "hidden / zero-paint / white background", "entity": "skipped",
     "notes": "display:none, visibility hidden, fill=none+stroke=none, "
              "white fill without stroke"},
    {"feature": "image / foreignObject", "entity": "unsupported (blocking)",
     "notes": "not exported; export gate blocked"},
    {"feature": "clipPath / mask / filter / marker / dasharray",
     "entity": "not applied (warning)", "notes": "geometry exported unclipped"},
    {"feature": "fill / stroke-width / gradients", "entity": "not mapped",
     "notes": "DXF is wireframe; fills, widths and gradients are not written"},
]


# ------------------------------------------------------------------ helpers

def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _m_point(M, p):
    return mat_apply(M, p)


def _similarity(M):
    a, b, c, d = M[0], M[1], M[2], M[3]
    s1 = math.hypot(a, b)
    s2 = math.hypot(c, d)
    tol = 1e-6 * max(1.0, s1, s2)
    return abs(s1 - s2) <= tol and abs(a * c + b * d) <= tol, max(s1, s2)


def _edge(M, p, q):
    return evm._dist(M(p) if callable(M) else p, q)


def _arc_center_params(p0, rx, ry, phi_deg, large, sweep, p1):
    """SVG endpoint -> center parameterisation (F.6.5)."""
    rx, ry = abs(rx), abs(ry)
    phi = math.radians(phi_deg % 360.0)
    cosp, sinp = math.cos(phi), math.sin(phi)
    dx2 = (p0[0] - p1[0]) / 2.0
    dy2 = (p0[1] - p1[1]) / 2.0
    x1p = cosp * dx2 + sinp * dy2
    y1p = -sinp * dx2 + cosp * dy2
    lam = (x1p * x1p) / (rx * rx) + (y1p * y1p) / (ry * ry)
    if lam > 1.0:
        sq = math.sqrt(lam)
        rx *= sq
        ry *= sq
    num = rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p
    den = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    coef = math.sqrt(max(0.0, num / den)) if den > 0 else 0.0
    if large == sweep:
        coef = -coef
    cxp = coef * rx * y1p / ry
    cyp = -coef * ry * x1p / rx
    cx = cosp * cxp - sinp * cyp + (p0[0] + p1[0]) / 2.0
    cy = sinp * cxp + cosp * cyp + (p0[1] + p1[1]) / 2.0

    def angle(u, v):
        return math.atan2(u[0] * v[1] - u[1] * v[0],
                          u[0] * v[0] + u[1] * v[1])

    u = ((x1p - cxp) / rx, (y1p - cyp) / ry)
    v = ((-x1p - cxp) / rx, (-y1p - cyp) / ry)
    theta1 = angle((1.0, 0.0), u)
    dtheta = angle(u, v)
    if not sweep and dtheta > 0:
        dtheta -= 2 * math.pi
    elif sweep and dtheta < 0:
        dtheta += 2 * math.pi
    return (cx, cy), rx, ry, theta1, dtheta


# -------------------------------------------------------------- path parser

_TOKEN_RE = re.compile(r"[A-Za-z]|[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?")


def _parse_path(d, M, flatten_tol, degrades):
    """Return list of subpaths {items, closed}; items are line/curve/arc."""
    toks = _TOKEN_RE.findall(d)
    scale = evm._mat_scale(M)

    def P(p):
        return mat_apply(M, p)

    def add_piece(items, kind, pts_or_arc):
        if kind in ("line", "curve"):
            pts = pts_or_arc
            if len(pts) < 2:
                return
            if items and items[-1]["kind"] == kind and \
                    evm._dist(items[-1]["pts"][-1], pts[0]) <= 1e-6:
                items[-1]["pts"].extend(pts[1:])
            else:
                items.append({"kind": kind, "pts": list(pts)})
        else:
            items.append(pts_or_arc)

    subpaths = []
    items = []
    closed = False
    cur = start = (0.0, 0.0)
    prev_cubic = prev_quad = None
    i = 0
    cmd = None

    def num():
        nonlocal i
        v = float(toks[i])
        i += 1
        return v

    def flag():
        nonlocal i
        t = toks[i]
        if t[0] not in "01":
            raise ValueError(f"bad arc flag {t!r}")
        f = int(t[0])
        if len(t) > 1:
            toks[i] = t[1:]
        else:
            i += 1
        return f

    def finish(closed_flag):
        nonlocal items, closed
        if items:
            subpaths.append({"items": items, "closed": bool(closed_flag)})
        items = []
        closed = False

    def line_to(p):
        nonlocal cur
        if evm._dist(cur, p) > 1e-9:
            a, b = P(cur), P(p)
            if items and items[-1]["kind"] == "line" and \
                    evm._dist(items[-1]["pts"][-1], a) <= 1e-6:
                items[-1]["pts"].append(b)
            else:
                items.append({"kind": "line", "pts": [a, b]})
        cur = p

    while i < len(toks):
        t = toks[i]
        if t.isalpha():
            cmd = t
            i += 1
            if cmd in "Zz":
                if evm._dist(cur, start) > 1e-9:
                    line_to(start)
                finish(True)
                cur = start
                prev_cubic = prev_quad = None
            continue
        if cmd is None:
            i += 1
            continue
        rel = cmd.islower()
        c = cmd.upper()
        if c in "ML":
            x, y = num(), num()
            if rel:
                x, y = cur[0] + x, cur[1] + y
            if c == "M":
                finish(False)
                cur = start = (x, y)
                cmd = "l" if rel else "L"
            else:
                line_to((x, y))
            prev_cubic = prev_quad = None
        elif c == "H":
            x = num()
            x = cur[0] + x if rel else x
            line_to((x, cur[1]))
            prev_cubic = prev_quad = None
        elif c == "V":
            y = num()
            y = cur[1] + y if rel else y
            line_to((cur[0], y))
            prev_cubic = prev_quad = None
        elif c in "CQST":
            if c == "C":
                p1 = (num(), num())
                c2 = (num(), num())
                p3 = (num(), num())
                ctrl, c2v, fam = p1, c2, "cubic"
            elif c == "Q":
                p1 = (num(), num())
                p3 = (num(), num())
                ctrl, c2v, fam = p1, None, "quad"
            elif c == "S":
                p1 = (num(), num())
                p3 = (num(), num())
                ctrl = evm._reflect(prev_cubic, cur) if prev_cubic else cur
                c2v, fam = p1, "cubic"
            else:
                p3 = (num(), num())
                ctrl = evm._reflect(prev_quad, cur) if prev_quad else cur
                c2v, fam = None, "quad"
            if rel:
                p3 = (cur[0] + p3[0], cur[1] + p3[1])
                if c in ("C", "Q"):
                    ctrl = (cur[0] + ctrl[0], cur[1] + ctrl[1])
                if c2v is not None:
                    c2v = (cur[0] + c2v[0], cur[1] + c2v[1])
            p0t, ct = P(cur), P(ctrl)
            c2t = P(c2v) if c2v is not None else None
            p3t = P(p3)
            segs = []
            if fam == "cubic":
                evm._flatten_cubic(p0t, ct, c2t, p3t, segs)
                prev_cubic, prev_quad = (
                    (c2v if c2v is not None else ctrl), None)
            else:
                evm._flatten_quad(p0t, ct, p3t, segs)
                prev_quad, prev_cubic = ctrl, None
            pts = [segs[0][0]] + [b for _, b in segs] if segs else [p0t]
            # merge with a previous curve when continuous
            if items and items[-1]["kind"] == "curve" and \
                    evm._dist(items[-1]["pts"][-1], pts[0]) <= 1e-6:
                items[-1]["pts"].extend(pts[1:])
            else:
                items.append({"kind": "curve", "pts": pts})
            degrades.add("curve_to_polyline")
            cur = p3
        elif c in "Aa":
            rx, ry = num(), num()
            rot = num()
            large = flag()
            sweep = flag()
            x, y = num(), num()
            if rel:
                x, y = cur[0] + x, cur[1] + y
            p1 = (x, y)
            if rx == 0 or ry == 0 or evm._dist(cur, p1) <= 1e-9:
                line_to(p1)
                prev_cubic = prev_quad = None
                continue
            is_sim, s = _similarity(M)
            circular = abs(rx - ry) <= 1e-9 * max(rx, ry) and \
                abs((rot % 180.0)) <= 1e-9
            if is_sim and circular:
                center, rr, _, theta1, dtheta = _arc_center_params(
                    cur, rx, ry, rot, large, sweep, p1)
                mid_ang = theta1 + dtheta / 2.0
                mid_local = (center[0] + rr * math.cos(mid_ang),
                             center[1] + rr * math.sin(mid_ang))
                items.append({
                    "kind": "arc",
                    "center": P(center),
                    "radius": rr * s,
                    "start": P(cur), "end": P(p1),
                    "mid": P(mid_local),
                })
            else:
                raw = evm._arc_segments(cur, rx, ry, rot, large, sweep, p1,
                                        scale)
                pts = [P(a) for a, _ in raw] + [P(raw[-1][1])] if raw else []
                if len(pts) >= 2:
                    items.append({"kind": "curve", "pts": pts})
                degrades.add("arc_to_polyline")
            cur = p1
            prev_cubic = prev_quad = None
        else:
            i += 1
    finish(False)
    return subpaths


# -------------------------------------------------------------- path emit

def _finalize_subpath(sp, degrades):
    items, closed = sp["items"], sp["closed"]
    has_arc = any(it["kind"] == "arc" for it in items)
    has_curve = any(it["kind"] == "curve" for it in items)
    has_line = any(it["kind"] == "line" for it in items)
    out = []
    if has_arc:
        if len(items) > 1 or has_curve or has_line:
            degrades.add("mixed_subpath_split")
        for it in items:
            if it["kind"] == "arc":
                out.append({"type": "ARC", "center": it["center"],
                            "radius": it["radius"], "start": it["start"],
                            "end": it["end"], "mid": it["mid"]})
            elif it["kind"] == "curve":
                pts = it["pts"]
                is_closed = closed and len(items) == 1
                if is_closed and evm._dist(pts[0], pts[-1]) <= 1e-6:
                    pts = pts[:-1]
                out.append({"type": "LWPOLYLINE", "points": pts,
                            "closed": is_closed, "kind": "curve"})
            else:
                pts = it["pts"]
                if len(pts) == 2:
                    out.append({"type": "LINE", "start": pts[0],
                                "end": pts[1]})
                elif len(pts) > 2:
                    out.append({"type": "LWPOLYLINE", "points": pts,
                                "closed": False, "kind": "line"})
        return out
    # no arcs: merge continuous line/curve items into a single polyline
    pts = []
    for it in items:
        p = it["pts"]
        if not pts:
            pts = list(p)
        elif evm._dist(pts[-1], p[0]) <= 1e-6:
            pts.extend(p[1:])
        else:
            out.append({"type": "LWPOLYLINE", "points": list(pts),
                        "closed": False})
            pts = list(p)
    if pts:
        if closed and len(pts) > 2 and \
                evm._dist(pts[0], pts[-1]) <= 1e-6:
            pts = pts[:-1]
        if not closed and not has_curve and len(pts) == 2:
            out.append({"type": "LINE", "start": pts[0], "end": pts[1]})
        elif len(pts) >= 2:
            out.append({"type": "LWPOLYLINE", "points": pts,
                        "closed": bool(closed and len(pts) >= 3),
                        "kind": "curve" if has_curve else "line"})
    return out


# --------------------------------------------------------------- SVG walk

def _collect(svg_text):
    root = ET.fromstring(svg_text)
    base = evm._base_transform(root)
    if base is None:
        raise ValueError("invalid viewBox/width/height")
    ids = {}
    for el in root.iter():
        eid = el.get("id")
        if eid:
            ids[eid] = el
    all_nodes = list(root.iter())
    elem_index = {id(el): i for i, el in enumerate(all_nodes)}
    entities = []
    degrades = set()
    unsupported = []
    warnings = {}
    per_element = []
    tags_present = set()
    for el in all_nodes:
        tag = evm._svg_tag(el)
        if tag:
            tags_present.add(tag)
    risky_tags = {"clipPath": "clip_or_mask_not_applied",
                  "mask": "clip_or_mask_not_applied",
                  "filter": "filter_not_applied",
                  "marker": "marker_not_mapped",
                  "pattern": "pattern_not_mapped"}
    for tag, code in risky_tags.items():
        if tag in tags_present:
            warnings[code] = (f"<{tag}> present: geometry exported "
                              "without applying it")
    for el in all_nodes:
        attrs = el.attrib or {}
        if attrs.get("stroke-dasharray") or \
                "stroke-dasharray" in (attrs.get("style") or ""):
            warnings["dash_not_mapped"] = (
                "stroke-dasharray present: exported as continuous lines")

    def prov(node):
        return {"index": elem_index.get(id(node)), "id": node.get("id"),
                "tag": evm._svg_tag(node)}

    def emit(prov_ref, ents, notes):
        degrades.update(notes)
        for e in ents:
            e["element"] = prov_ref
            entities.append(e)
        if ents or notes:
            per_element.append({
                "element": prov_ref,
                "entities": [e["type"] for e in ents],
                "degradations": sorted(notes),
            })

    def from_element(node, tag, M2, hidden_vis):
        notes = set()
        ref = prov(node)
        if tag == "line":
            x1 = evm._px(node.get("x1"), 0.0) or 0.0
            y1 = evm._px(node.get("y1"), 0.0) or 0.0
            x2 = evm._px(node.get("x2"), 0.0) or 0.0
            y2 = evm._px(node.get("y2"), 0.0) or 0.0
            a, b = mat_apply(M2, (x1, y1)), mat_apply(M2, (x2, y2))
            if evm._dist(a, b) > 1e-9:
                emit(ref, [{"type": "LINE", "start": a, "end": b}], notes)
        elif tag in ("polyline", "polygon"):
            nums = numbers(node.get("points", ""))
            pts = [mat_apply(M2, (nums[k], nums[k + 1]))
                   for k in range(0, len(nums) - 1, 2)]
            if len(pts) >= 2:
                closed = tag == "polygon"
                if closed and len(pts) > 2 and \
                        evm._dist(pts[0], pts[-1]) <= 1e-6:
                    pts = pts[:-1]
                emit(ref, [{"type": "LWPOLYLINE", "points": pts,
                            "closed": closed, "kind": "line"}], notes)
        elif tag == "rect":
            x = evm._px(node.get("x"), 0.0) or 0.0
            y = evm._px(node.get("y"), 0.0) or 0.0
            w = evm._px(node.get("width"), 0.0) or 0.0
            h = evm._px(node.get("height"), 0.0) or 0.0
            if w > 0 and h > 0:
                lp = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
                pts = [mat_apply(M2, p) for p in lp]
                emit(ref, [{"type": "LWPOLYLINE", "points": pts,
                            "closed": True, "kind": "line"}], notes)
        elif tag in ("circle", "ellipse"):
            cx = evm._px(node.get("cx"), 0.0) or 0.0
            cy = evm._px(node.get("cy"), 0.0) or 0.0
            if tag == "circle":
                rx = ry = evm._px(node.get("r"), 0.0) or 0.0
            else:
                rx = evm._px(node.get("rx"))
                ry = evm._px(node.get("ry"))
                if rx is None:
                    rx = ry
                if ry is None:
                    ry = rx
                rx = rx or 0.0
                ry = ry or 0.0
            if rx <= 0 or ry <= 0:
                return
            center = mat_apply(M2, (cx, cy))
            a, b, c, d = M2[0], M2[1], M2[2], M2[3]
            B = np.array([[a * rx, c * ry], [b * rx, d * ry]], dtype=float)
            U, s, _ = np.linalg.svd(B)
            s1, s2 = float(s[0]), float(s[1])
            if s1 <= 1e-12:
                return
            ratio = s2 / s1
            if abs(1.0 - ratio) <= 1e-6:
                emit(ref, [{"type": "CIRCLE", "center": center,
                            "radius": s1}], notes)
            else:
                if tag == "circle":
                    notes.add("circle_to_ellipse")
                major = (float(U[0, 0]) * s1, float(U[1, 0]) * s1)
                emit(ref, [{"type": "ELLIPSE", "center": center,
                            "major": major, "ratio": ratio}], notes)
        elif tag == "path":
            try:
                subs = _parse_path(node.get("d", ""), M2,
                                   evm.FLATTEN_TOL, notes)
            except (ValueError, IndexError, ZeroDivisionError):
                return
            ents = []
            for sub in subs:
                ents.extend(_finalize_subpath(sub, notes))
            emit(ref, ents, notes)

    def walk(node, M, hidden_vis=False, stack=(), depth=0,
             expand_symbol=False):
        tag = evm._svg_tag(node)
        if tag is None or evm._display_none(node):
            return
        hidden_vis = evm._visibility_state(node, hidden_vis)
        if tag in evm.DEF_CONTAINER_TAGS:
            return
        if tag in evm.UNMAPPABLE_TAGS:
            if not hidden_vis:
                unsupported.append({
                    "tag": tag, **prov(node),
                    "reason": "unsupported element (not exported)"})
            return
        if tag in evm.GEOM_TAGS:
            if hidden_vis or evm._is_background(node) or \
                    evm._zero_paint(node):
                return
            M2 = mat_mul(M, parse_transform(node.get("transform")))
            from_element(node, tag, M2, hidden_vis)
            return
        if tag == "text":
            if hidden_vis:
                return
            content = "".join(evm._visible_text(node, hidden_vis)).strip()
            if not content:
                return
            M2 = mat_mul(M, parse_transform(node.get("transform")))
            x = evm._px(node.get("x"), 0.0) or 0.0
            y = evm._px(node.get("y"), 0.0) or 0.0
            fs = evm._px(node.get("font-size"), 16.0) or 16.0
            anchor = (node.get("text-anchor") or "").strip().lower()
            notes = set()
            if anchor in ("middle", "end"):
                width_em = 0.6 * fs * len(content)
                x -= width_em * (0.5 if anchor == "middle" else 1.0)
                notes.add("text_anchor_approx")
            if list(node):
                notes.add("tspan_positions_ignored")
            pos = mat_apply(M2, (x, y))
            a, b, c, d = M2[0], M2[1], M2[2], M2[3]
            scale_y = math.hypot(c, d)
            rotation = math.degrees(math.atan2(-b, a))
            height = fs * scale_y
            ref = prov(node)
            emit(ref, [{"type": "TEXT", "text": content, "insert": pos,
                        "height": height, "rotation": rotation}], notes)
            return
        if tag == "use":
            target = evm._use_target(ids, node)
            if target is None or target in stack or \
                    len(stack) >= evm.MAX_DEPTH:
                return
            M2 = mat_mul(M, parse_transform(node.get("transform")))
            M_use, renders = evm._use_viewport(M2, node, target)
            if not renders:
                return
            walk(target, M_use, hidden_vis, stack + (target,),
                 expand_symbol=True)
            return
        if tag in evm.SYMBOL_TAGS and not expand_symbol:
            return
        M2 = mat_mul(M, parse_transform(node.get("transform")))
        for ch in list(node):
            walk(ch, M2, hidden_vis, stack)

    walk(root, base)
    return {"entities": entities, "degrades": degrades,
            "unsupported": unsupported, "warnings": warnings,
            "per_element": per_element}


# ------------------------------------------------------------ DXF writing

def _dxf_pt(p, s):
    return (p[0] * s, (512.0 - p[1]) * s)


def _arc_dxf(center, radius, start, mid, end, s):
    dc = _dxf_pt(center, s)
    ds = _dxf_pt(start, s)
    dm = _dxf_pt(mid, s)
    de = _dxf_pt(end, s)

    def ang(p):
        return math.degrees(math.atan2(p[1] - dc[1], p[0] - dc[0])) % 360.0

    a_s, a_m, a_e = ang(ds), ang(dm), ang(de)
    span = (a_e - a_s) % 360.0
    mid_in = ((a_m - a_s) % 360.0) <= span + 1e-6
    if mid_in:
        return dc, radius * s, a_s, a_e
    return dc, radius * s, a_e, a_s


def export_svg_to_dxf(svg_text, out_path=None, reference_px=None,
                      reference_mm=None, flatten_tol=None):
    import ezdxf

    if flatten_tol is not None and flatten_tol != evm.FLATTEN_TOL:
        raise ValueError("flatten_tol is fixed to the frozen 0.5 px budget")
    calibrated = bool(reference_px and reference_mm)
    if calibrated:
        if reference_px <= 0 or reference_mm <= 0:
            raise ValueError("reference lengths must be positive")
        scale = float(reference_mm) / float(reference_px)
        insunits = 4
        units_name = "mm"
    else:
        scale = 1.0
        insunits = 0
        units_name = "unitless"

    doc = ezdxf.new("R2010")
    doc.units = insunits
    doc.header["$INSUNITS"] = insunits
    doc.layers.add(LAYER_GEOM, color=7)
    doc.layers.add(LAYER_TEXT, color=3)
    msp = doc.modelspace()

    try:
        collected = _collect(svg_text)
    except Exception as exc:
        return {
            "schema": SCHEMA, "svg_sha256": _sha(svg_text),
            "dxf_sha256": None, "dxf_bytes": 0,
            "error": f"{type(exc).__name__}: {exc}",
            "units": _units_block(calibrated, scale, insunits, units_name,
                                  reference_px, reference_mm),
            "tolerance": {"flatten_chord_px": evm.FLATTEN_TOL},
            "mapping_table": MAPPING_TABLE,
            "entity_counts": {}, "entity_total": 0,
            "degradations": [], "risks": [{
                "code": "svg_parse_error", "blocking": True,
                "message": f"SVG parse failed: {exc}"}],
            "unsupported": [], "audit_ok": False, "audit_errors": [],
            "gate": {"passed": False, "reasons": ["svg_parse_error"]},
        }

    counts = {}
    for ent in collected["entities"]:
        t = ent["type"]
        counts[t] = counts.get(t, 0) + 1
        if t == "LINE":
            msp.add_line(_dxf_pt(ent["start"], scale),
                         _dxf_pt(ent["end"], scale),
                         dxfattribs={"layer": LAYER_GEOM})
        elif t == "LWPOLYLINE":
            pts = [_dxf_pt(p, scale) for p in ent["points"]]
            msp.add_lwpolyline(pts, format="xy", close=bool(ent["closed"]),
                               dxfattribs={"layer": LAYER_GEOM})
        elif t == "CIRCLE":
            msp.add_circle(_dxf_pt(ent["center"], scale),
                           ent["radius"] * scale,
                           dxfattribs={"layer": LAYER_GEOM})
        elif t == "ARC":
            dc, r, a0, a1 = _arc_dxf(ent["center"], ent["radius"],
                                     ent["start"], ent["mid"], ent["end"],
                                     scale)
            if abs((a1 - a0) % 360.0) <= 1e-9:
                continue
            msp.add_arc(dc, r, a0, a1, dxfattribs={"layer": LAYER_GEOM})
        elif t == "ELLIPSE":
            major = (ent["major"][0] * scale, -ent["major"][1] * scale)
            msp.add_ellipse(_dxf_pt(ent["center"], scale),
                            major_axis=major, ratio=ent["ratio"],
                            start_param=0.0, end_param=2.0 * math.pi,
                            dxfattribs={"layer": LAYER_GEOM})
        elif t == "TEXT":
            txt = msp.add_text(
                ent["text"],
                dxfattribs={"layer": LAYER_TEXT,
                            "height": max(ent["height"] * scale, 1e-6),
                            "rotation": ent["rotation"]})
            txt.set_placement(_dxf_pt(ent["insert"], scale))

    auditor = doc.audit()
    audit_errors = [str(e) for e in auditor.errors]
    audit_ok = len(audit_errors) == 0

    if out_path is not None:
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        doc.saveas(str(out_path))
        dxf_bytes = out_path.read_bytes()
    else:
        root = ET.Element("dummy")
        import io
        stream = io.StringIO()
        doc.write(stream)
        dxf_bytes = stream.getvalue().encode("utf-8")
    dxf_sha = hashlib.sha256(dxf_bytes).hexdigest()

    degradations = []
    for code in sorted(collected["degrades"]):
        degradations.append({"code": code, "count": None})
    risks = []
    if not calibrated:
        risks.append({
            "code": "unit_uncalibrated", "blocking": False,
            "message": "单位未校准：坐标为 512px 归一化空间（$INSUNITS=0），"
                       "不能当毫米/英寸使用；可用 --reference-px 与 "
                       "--reference-mm 提供参考长度校准。"})
    for code, msg in sorted(collected["warnings"].items()):
        risks.append({"code": code, "blocking": False, "message": msg})
    for item in collected["unsupported"]:
        risks.append({
            "code": f"unsupported_element:{item['tag']}", "blocking": True,
            "message": f"不支持的可见元素 <{item['tag']}>（元素 #{item['index']}）"
                       "未导出；请改由矢量编辑器或先栅格化处理。"})
    for item in sorted(collected["degrades"]):
        risks.append({
            "code": item, "blocking": False,
            "message": {
                "curve_to_polyline": "Bezier/曲线已按 0.5 px 弦差容限转为多段线",
                "arc_to_polyline": "非相似变换下的弧已按弦差容限转为多段线",
                "mixed_subpath_split": "含弧/曲线的子路径拆分为多个独立实体",
                "circle_to_ellipse": "圆形经非均匀变换导出为 ELLIPSE",
                "text_anchor_approx": "文本对齐按 0.6em/字符近似偏移",
                "tspan_positions_ignored": "tspan 子元素按文本拼接，位置忽略",
            }.get(item, item)})
    total = sum(counts.values())
    reasons = [r["code"] for r in risks if r["blocking"]]
    if not audit_ok:
        reasons.append("dxf_audit_failed")
    if total == 0:
        reasons.append("no_entities")
    gate = {"passed": not reasons, "reasons": reasons}

    report = {
        "schema": SCHEMA,
        "svg_sha256": _sha(svg_text),
        "dxf_sha256": dxf_sha,
        "dxf_bytes": len(dxf_bytes),
        "units": _units_block(calibrated, scale, insunits, units_name,
                              reference_px, reference_mm),
        "tolerance": {
            "flatten_chord_px": evm.FLATTEN_TOL,
            "coordinate_units_per_px": scale,
            "text_anchor_em_per_char": 0.6,
        },
        "mapping_table": MAPPING_TABLE,
        "entity_counts": counts,
        "entity_total": total,
        "degradations": degradations,
        "risks": risks,
        "unsupported": collected["unsupported"],
        "audit_ok": audit_ok,
        "audit_errors": audit_errors,
        "gate": gate,
        "per_element": collected["per_element"],
    }
    return report


def _units_block(calibrated, scale, insunits, units_name, ref_px, ref_mm):
    return {
        "calibrated": calibrated,
        "scale_units_per_px": scale,
        "insunits": insunits,
        "insunits_name": units_name,
        "frame": "512px normalised (eval_vector_metrics)",
        "origin": "bottom-left of the 512x512 canvas",
        "y_axis": "DXF y up = 512 - svg_y (scaled)",
        "calibration": {
            "reference_px": ref_px, "reference_mm": ref_mm,
            "hint": "源图缺少物理比例时：量取已知长度（px，512 空间），"
                    "传 --reference-px PX --reference-mm MM 即可得到 mm 坐标"
                    "（$INSUNITS=4）。",
        },
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--svg", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--report", default=None)
    ap.add_argument("--reference-px", type=float, default=None)
    ap.add_argument("--reference-mm", type=float, default=None)
    args = ap.parse_args()
    text = Path(args.svg).read_text(encoding="utf-8")
    report = export_svg_to_dxf(text, args.out, args.reference_px,
                               args.reference_mm)
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(payload + "\n", encoding="utf-8")
    print(payload)
    if not report["gate"]["passed"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
