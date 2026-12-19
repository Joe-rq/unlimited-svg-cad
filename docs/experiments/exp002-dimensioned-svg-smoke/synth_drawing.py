#!/usr/bin/env python3
"""exp002: synthetic dimensioned drawings from parametric parts — pure pip stack, no FreeCAD.

Projection: OCCT hidden-line removal called directly (the same calls cadquery's own SVG
exporter makes), but keeping true lines / circles / arcs instead of discretising every
edge to a polyline.

Run (ephemeral env; the project .venv is untouched):
  uv run --no-project --python 3.12 --with cadquery --with ezdxf python \
      docs/experiments/exp002-dimensioned-svg-smoke/synth_drawing.py --out <dir> --summary <json>

Per part: <part>.svg (layered) + <part>.json (structured annotations).

Dimensioning is deliberately naive (no collision avoidance): per view, overall width and
overall height outside the view, plus one leader callout per distinct circle diameter.
That is the smallest rule set that still produces real dimension furniture (extension
lines, arrowheads, dimension text) — it is a feasibility floor, not a layout solution.
"""
import argparse
import json
import math
import re
import time
from collections import Counter
from pathlib import Path

import cadquery as cq
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
from OCP.HLRAlgo import HLRAlgo_Projector
from OCP.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape

FONT = "osifont, ISOCPEUR, DejaVu Sans, Liberation Sans, Arial, sans-serif"
TEXT_H = 3.5            # letter height, mm (ISO 3098 size)
SHEET = (420.0, 297.0)  # A3 landscape, mm
ARROW_L, ARROW_W = 3.0, 0.5
DIM_OFF, EXT_GAP, EXT_OVER = 10.0, 1.0, 2.0
SCALES = [10, 5, 4, 2, 1, 0.5, 0.4, 0.2, 0.1, 0.05]
# first-angle layout cells on the A3 sheet (x0, y0, x1, y1), mm
CELLS = {"right": (15, 15, 145, 135), "front": (150, 15, 280, 135), "top": (150, 140, 280, 260)}
# usable drawing area inside a cell: room for a vertical dim on the left, a horizontal dim below
PAD_L, PAD_R, PAD_T, PAD_B = 20.0, 5.0, 8.0, 18.0
VIEWS = (("front", (1, 0, 0), (0, 0, 1)), ("top", (1, 0, 0), (0, 1, 0)), ("right", (0, 1, 0), (0, 0, 1)))


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def f(v):
    return f"{v:.4f}".rstrip("0").rstrip(".")


def dim_text(v):
    return f"{v:.3f}".rstrip("0").rstrip(".")


# ------------------------------------------------------------------ geometry

def build_parts():
    W = cq.Workplane
    parts = [
        ("plate4", W().box(80, 50, 8).faces(">Z").workplane()
         .pushPoints([(-30, -17.5), (30, -17.5), (-30, 17.5), (30, 17.5)]).hole(5)),
        ("lbracket", W().box(60, 40, 8).union(W().box(8, 40, 48).translate((-26, 0, 20)))
         .faces("<X").workplane().hole(6)),
        ("shaft", W("YZ").circle(10).extrude(30).faces(">X").workplane().circle(7).extrude(30)
         .faces(">X").workplane().circle(5).extrude(20)),
        ("flange", W().circle(45).extrude(10).faces(">Z").workplane().hole(30)
         .faces(">Z").workplane().polarArray(35, 0, 360, 6).hole(8)),
        ("slot_block", W().box(60, 30, 10).faces(">Z").workplane().slot2D(30, 8).cutThruAll()
         .faces(">Z").workplane().pushPoints([(-22, 0), (22, 0)]).hole(5)),
        ("washer", W().circle(15).extrude(3).faces(">Z").workplane().hole(12)),
        ("boss_plate", W().box(50, 50, 6).faces(">Z").workplane().circle(10).extrude(12)
         .faces(">Z").workplane().hole(8)),
        ("uchannel", W().box(60, 40, 30).cut(W().box(50, 36, 25).translate((0, 0, 8)))),
        ("cbore_plate", W().box(70, 40, 10).faces(">Z").workplane()
         .pushPoints([(-20, 0), (20, 0)]).cboreHole(6.5, 11, 6)),
        ("hex_spacer", W("XY").polygon(6, 20).extrude(25).faces(">Z").workplane().hole(8)),
    ]
    return [(name, wp.val()) for name, wp in parts]


def project(shape, right, up):
    """Hidden-line-removed projection of `shape`; returns (visible, hidden) cq.Edge lists in the view plane."""
    normal = cross(right, up)
    algo = HLRBRep_Algo()
    algo.Add(shape.wrapped)
    algo.Projector(HLRAlgo_Projector(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(*normal), gp_Dir(*right))))
    algo.Update()
    algo.Hide()
    hs = HLRBRep_HLRToShape(algo)

    def take(*fns):
        out = []
        for fn in fns:
            s = fn()
            if not s.IsNull():
                out += cq.Shape.cast(s).Edges()
        return out

    return (take(hs.VCompound, hs.Rg1LineVCompound, hs.OutLineVCompound),
            take(hs.HCompound, hs.Rg1LineHCompound, hs.OutLineHCompound))


def primitives(edges):
    """Edges -> 2D primitives in model mm (y up).

    ("line", A, B) · ("circle", centre, r, A) · ("arc", A, M, B, samples) · ("poly", points)
    A full circle starts and ends at the same point, so it is stored by centre and radius —
    a three-point fit degenerates on it (first run of this experiment drew every hole as "Ø0").
    """
    out = []
    for e in edges:
        a, b = e.startPoint(), e.endPoint()
        A, B = (a.x, a.y), (b.x, b.y)
        kind = e.geomType()
        if kind == "LINE":
            out.append(("line", A, B))
        elif kind == "CIRCLE":
            m = e.positionAt(0.5)
            M = (m.x, m.y)
            if e.Closed() or math.hypot(A[0] - B[0], A[1] - B[1]) < 1e-6:
                C = ((A[0] + M[0]) / 2, (A[1] + M[1]) / 2)  # M is the antipode of A
                out.append(("circle", C, math.hypot(A[0] - C[0], A[1] - C[1]), A))
            else:
                pts = [(p.x, p.y) for p in (e.positionAt(i / 16) for i in range(17))]
                out.append(("arc", A, M, B, pts))
        else:
            n = max(8, math.ceil(e.Length() / 0.25))
            pts = [(p.x, p.y) for p in (e.positionAt(i / n) for i in range(n + 1))]
            if max(_dist_to_seg(p, (a.x, a.y), (b.x, b.y)) for p in pts) < 1e-6 * max(1.0, e.Length()):
                # cylinder silhouettes come out of HLR as degree-1 B-splines that are straight lines
                out.append(("line", (a.x, a.y), (b.x, b.y)))
            else:
                out.append(("poly", pts))
    return out


def _dist_to_seg(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2))
    return math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy))


def circumcircle(a, m, b):
    ax, ay = a[0] - b[0], a[1] - b[1]
    mx, my = m[0] - b[0], m[1] - b[1]
    den = 2 * (ax * my - mx * ay)
    if abs(den) < 1e-12:
        mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        return mid, math.hypot(a[0] - b[0], a[1] - b[1]) / 2
    a2, m2 = ax * ax + ay * ay, mx * mx + my * my
    cx = b[0] + (my * a2 - ay * m2) / den
    cy = b[1] + (ax * m2 - mx * a2) / den
    return (cx, cy), math.hypot(a[0] - cx, a[1] - cy)


def _key(pr):
    if pr[0] == "line":
        a, b = sorted((pr[1], pr[2]))
        return ("line",) + tuple(round(c, 6) for c in a + b)
    if pr[0] == "circle":
        return ("circle", round(pr[1][0], 6), round(pr[1][1], 6), round(pr[2], 6))
    if pr[0] == "arc":
        return ("arc",) + tuple(round(c, 6) for p in sorted((pr[1], pr[3])) for c in p)
    return ("poly",) + tuple(round(c, 6) for p in pr[1] for c in p)


def dedupe(vis, hid):
    """HLR reports an edge once per face: through-hole circles and far-side edges coincide exactly.
    Keep one copy, and drop hidden ink wherever visible ink lies on top of it (what a CAD drawing
    view does). Found by the repo's own structure checker on the first run of this experiment."""
    def uniq(prims):
        seen, out = set(), []
        for pr in prims:
            k = _key(pr)
            if k not in seen:
                seen.add(k)
                out.append(pr)
        return out, seen

    vis, vis_keys = uniq(vis)
    hid, _ = uniq([pr for pr in hid if _key(pr) not in vis_keys])
    return vis, hid


def extents(prims):
    """Axis-aligned bbox (x0, y0, x1, y1) in model mm; circles from centre ± r, not from sample points."""
    x0 = y0 = math.inf
    x1 = y1 = -math.inf
    for pr in prims:
        if pr[0] == "line":
            pts = pr[1:]
        elif pr[0] == "circle":
            (cx, cy), r = pr[1], pr[2]
            pts = ((cx - r, cy - r), (cx + r, cy + r))
        elif pr[0] == "arc":
            pts = pr[4]
        else:
            pts = pr[1]
        for px, py in pts:
            x0, y0, x1, y1 = min(x0, px), min(y0, py), max(x1, px), max(y1, py)
    return (x0, y0, x1, y1)


def to_path(prim, T):
    """Primitive -> SVG path data in sheet coordinates (y down)."""
    kind = prim[0]
    if kind == "line":
        (x1, y1), (x2, y2) = T(prim[1]), T(prim[2])
        return f"M{f(x1)} {f(y1)}L{f(x2)} {f(y2)}"
    if kind == "poly":
        return "M" + "L".join(f"{f(x)} {f(y)}" for x, y in map(T, prim[1]))
    if kind == "circle":
        (cx, cy), (sx, sy) = T(prim[1]), T(prim[3])
        r = math.hypot(sx - cx, sy - cy)
        return (f"M{f(sx)} {f(sy)}A{f(r)} {f(r)} 0 1 0 {f(2 * cx - sx)} {f(2 * cy - sy)}"
                f"A{f(r)} {f(r)} 0 1 0 {f(sx)} {f(sy)}Z")
    a, m, b = T(prim[1]), T(prim[2]), T(prim[3])
    (cx, cy), r = circumcircle(a, m, b)
    sweep = 1 if (a[0] - cx) * (m[1] - cy) - (a[1] - cy) * (m[0] - cx) > 0 else 0
    ta, tb = math.atan2(a[1] - cy, a[0] - cx), math.atan2(b[1] - cy, b[0] - cx)
    delta = ((tb - ta) if sweep else (ta - tb)) % (2 * math.pi)
    large = 1 if delta > math.pi else 0
    return f"M{f(a[0])} {f(a[1])}A{f(r)} {f(r)} 0 {large} {sweep} {f(b[0])} {f(b[1])}"


# ------------------------------------------------------------------ dimension furniture (sheet mm, y down)

def arrow(tip, inward):
    bx, by = tip[0] + inward[0] * ARROW_L, tip[1] + inward[1] * ARROW_L
    px, py = -inward[1] * ARROW_W, inward[0] * ARROW_W
    return f'<polygon points="{f(tip[0])},{f(tip[1])} {f(bx + px)},{f(by + py)} {f(bx - px)},{f(by - py)}"/>'


def lin_dim_h(x1, x2, y_ref):
    """Horizontal linear dimension below a view."""
    yd = y_ref + DIM_OFF
    lines = "".join(f'<line x1="{f(x)}" y1="{f(y_ref + EXT_GAP)}" x2="{f(x)}" y2="{f(yd + EXT_OVER)}"/>'
                    for x in (x1, x2))
    lines += f'<line x1="{f(x1)}" y1="{f(yd)}" x2="{f(x2)}" y2="{f(yd)}"/>'
    arrows = arrow((x1, yd), (1, 0)) + arrow((x2, yd), (-1, 0))
    return lines, arrows, (x1, yd), (x2, yd), (x1 + x2) / 2, yd - 0.8, None


def lin_dim_v(y1, y2, x_ref):
    """Vertical linear dimension left of a view (text rotated -90)."""
    xd = x_ref - DIM_OFF
    lines = "".join(f'<line x1="{f(x_ref - EXT_GAP)}" y1="{f(y)}" x2="{f(xd - EXT_OVER)}" y2="{f(y)}"/>'
                    for y in (y1, y2))
    lines += f'<line x1="{f(xd)}" y1="{f(y1)}" x2="{f(xd)}" y2="{f(y2)}"/>'
    arrows = arrow((xd, y1), (0, 1)) + arrow((xd, y2), (0, -1))
    tx, ty = xd - 0.8, (y1 + y2) / 2
    return lines, arrows, (xd, y1), (xd, y2), tx, ty, (-90, tx, ty)


def dia_callout(cx, cy, r, k=0):
    """Leader callout for a circle. `k` spreads callouts of one view over different angles
    (concentric circles would otherwise get identical leaders — seen on the first run)."""
    a = math.radians((45, 135, 20, 160, 70, 110)[k % 6])
    ux, uy = math.cos(a), -math.sin(a)
    p0 = (cx + r * ux, cy + r * uy)
    p1 = (p0[0] + 7 * ux, p0[1] + 7 * uy)
    p2 = (p1[0] + (6 if ux >= 0 else -6), p1[1])
    lines = f'<line x1="{f(p0[0])}" y1="{f(p0[1])}" x2="{f(p1[0])}" y2="{f(p1[1])}"/>'
    lines += f'<line x1="{f(p1[0])}" y1="{f(p1[1])}" x2="{f(p2[0])}" y2="{f(p2[1])}"/>'
    arrows = arrow(p0, (-ux, -uy))
    anchor = "start" if ux >= 0 else "end"
    tx = p2[0] + (0.8 if ux >= 0 else -0.8)
    return lines, arrows, p0, None, tx, p2[1] + 1.0, anchor


def center_mark(cx, cy, r):
    e = r + 2
    return (f'<line x1="{f(cx - e)}" y1="{f(cy)}" x2="{f(cx + e)}" y2="{f(cy)}"/>'
            f'<line x1="{f(cx)}" y1="{f(cy - e)}" x2="{f(cx)}" y2="{f(cy + e)}"/>')


# ------------------------------------------------------------------ one drawing

def make_drawing(name, shape):
    t0 = time.time()
    views = []
    for vid, right, up in VIEWS:
        vis, hid = project(shape, right, up)
        vis, hid = dedupe(primitives(vis), primitives(hid))
        views.append({"id": vid, "vis": vis, "hid": hid})
    for v in views:
        v["bb"] = extents(v["vis"] + v["hid"])
    uw = min(CELLS[v][2] - CELLS[v][0] for v in CELLS) - PAD_L - PAD_R
    uh = CELLS["front"][3] - CELLS["front"][1] - PAD_T - PAD_B
    scale = next(s for s in SCALES
                 if all((v["bb"][2] - v["bb"][0]) * s <= uw and (v["bb"][3] - v["bb"][1]) * s <= uh
                        for v in views))
    scale_label = f"SCALE 1:{1 / scale:g}" if scale < 1 else f"SCALE {scale:g}:1"

    groups = {"frame": [], "outline": [], "hidden": [], "centerline": [], "dim": [], "arrow": [], "text": []}
    dims, texts, view_meta = [], [], []
    w, h = SHEET
    groups["frame"] += [f'<rect x="5" y="5" width="{f(w - 10)}" height="{f(h - 10)}" stroke-width="0.7"/>',
                        f'<rect x="10" y="5" width="{f(w - 15)}" height="{f(h - 10)}" stroke-width="0.35"/>']

    def add_text(x, y, s, anchor="middle", rot=None):
        tr = f' transform="rotate({rot[0]} {f(rot[1])} {f(rot[2])})"' if rot else ""
        groups["text"].append(f'<text x="{f(x)}" y="{f(y)}" text-anchor="{anchor}"{tr}>{s}</text>')
        texts.append({"content": s, "x": round(x, 4), "y": round(y, 4), "height_mm": TEXT_H,
                      "rot_deg": rot[0] if rot else 0})

    for v in views:
        x0, y0, x1, y1 = v["bb"]
        cx0, cy0, cx1, cy1 = CELLS[v["id"]]
        # centre the view's bbox in the usable box (room for dims on the left / below)
        bw, bh = (x1 - x0) * scale, (y1 - y0) * scale
        ox = cx0 + PAD_L + (cx1 - cx0 - PAD_L - PAD_R - bw) / 2
        oy = cy0 + PAD_T + (cy1 - cy0 - PAD_T - PAD_B - bh) / 2

        def T(p, ox=ox, oy=oy, x0=x0, y1=y1, scale=scale):
            return (ox + (p[0] - x0) * scale, oy + (y1 - p[1]) * scale)

        sb = (ox, oy, ox + bw, oy + bh)
        view_meta.append({"id": v["id"], "bbox_sheet_mm": [round(c, 4) for c in sb],
                          "bbox_model_mm": [round(c, 4) for c in v["bb"]]})
        groups["outline"] += [f'<path d="{to_path(pr, T)}"/>' for pr in v["vis"]]
        groups["hidden"] += [f'<path d="{to_path(pr, T)}"/>' for pr in v["hid"]]
        # --- dims: overall width (below), overall height (left)
        lines, arrows, p1, p2, tx, ty, rot = lin_dim_h(sb[0], sb[2], sb[3])
        groups["dim"].append(lines)
        groups["arrow"].append(arrows)
        val = x1 - x0
        add_text(tx, ty, dim_text(val))
        dims.append({"id": f"{v['id']}_w", "type": "linear", "axis": "x", "value_mm": round(val, 4),
                     "text": dim_text(val), "p1": p1, "p2": p2, "view": v["id"],
                     "linked": {"kind": "bbox-extent", "axis": "x"}})
        lines, arrows, p1, p2, tx, ty, rot = lin_dim_v(sb[1], sb[3], sb[0])
        groups["dim"].append(lines)
        groups["arrow"].append(arrows)
        val = y1 - y0
        add_text(tx, ty, dim_text(val), rot=rot)
        dims.append({"id": f"{v['id']}_h", "type": "linear", "axis": "y", "value_mm": round(val, 4),
                     "text": dim_text(val), "p1": p1, "p2": p2, "view": v["id"],
                     "linked": {"kind": "bbox-extent", "axis": "y"}})
        # --- circles: centre mark on every circle; one leader callout per distinct inner diameter
        seen = {}
        for pr in v["vis"]:
            if pr[0] != "circle":
                continue
            (mcx, mcy), mr = pr[1], pr[2]
            c = T((mcx, mcy))
            groups["centerline"].append(center_mark(c[0], c[1], mr * scale))
            if (abs(mcx - (x0 + x1) / 2) < 1e-6 and abs((x1 - x0) - 2 * mr) < 1e-6
                    and abs((y1 - y0) - 2 * mr) < 1e-6):
                continue  # the circle is the view's outer boundary, not a callout
            seen.setdefault(round(2 * mr, 4), (mcx, mcy, mr))
        for k, (d, (mcx, mcy, mr)) in enumerate(sorted(seen.items())):
            c = T((mcx, mcy))
            sr = mr * scale
            lines, arrows, a0, _, tx, ty, anchor = dia_callout(c[0], c[1], sr, k)
            groups["dim"].append(lines)
            groups["arrow"].append(arrows)
            add_text(tx, ty, f"Ø{dim_text(d)}", anchor=anchor)
            dims.append({"id": f"{v['id']}_d{dim_text(d)}", "type": "diameter", "value_mm": d,
                         "text": f"Ø{dim_text(d)}", "p1": a0, "p2": None, "view": v["id"],
                         "linked": {"kind": "circle", "center_model_mm": [round(mcx, 4), round(mcy, 4)]}})

    # --- title block (bottom-right) and general notes
    bx, by, bw2, bh2 = 280.0, 240.0, 135.0, 52.0
    groups["frame"].append(f'<rect x="{f(bx)}" y="{f(by)}" width="{f(bw2)}" height="{f(bh2)}" stroke-width="0.7"/>')
    groups["frame"].append(f'<line x1="{f(bx)}" y1="{f(by + 13)}" x2="{f(bx + bw2)}" y2="{f(by + 13)}"/>')
    add_text(bx + 4, by + 9, name.replace("_", " ").upper(), anchor="start")
    for i, s in enumerate((scale_label, "UNITS mm", "FIRST ANGLE", "A3")):
        add_text(bx + 4, by + 22 + 9 * i, s, anchor="start")
    for i, s in enumerate(("NOTES:", "1. ALL DIMENSIONS IN mm", "2. TOLERANCE ±0.1")):
        add_text(290, 30 + 6 * i, s, anchor="start")

    g = groups
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{f(w)}mm" height="{f(h)}mm" viewBox="0 0 {f(w)} {f(h)}">\n'
        '<g id="frame" fill="none" stroke="#000" stroke-width="0.35">' + "".join(g["frame"]) + "</g>\n"
        '<g id="outline" fill="none" stroke="#000" stroke-width="0.5">' + "".join(g["outline"]) + "</g>\n"
        '<g id="hidden" fill="none" stroke="#000" stroke-width="0.25" stroke-dasharray="2.5 1.25">'
        + "".join(g["hidden"]) + "</g>\n"
        '<g id="centerline" fill="none" stroke="#000" stroke-width="0.25" stroke-dasharray="12 1.5 1.5 1.5">'
        + "".join(g["centerline"]) + "</g>\n"
        '<g id="dimension" fill="none" stroke="#000" stroke-width="0.25">' + "".join(g["dim"]) + "</g>\n"
        '<g id="arrowheads" fill="#000" stroke="none">' + "".join(g["arrow"]) + "</g>\n"
        f'<g id="text" fill="#000" font-family="{FONT}" font-size="{TEXT_H}">' + "".join(g["text"]) + "</g>\n"
        "</svg>\n")

    kinds = Counter(pr[0] for v in views for pr in v["vis"] + v["hid"])
    meta = {
        "schema": "exp002-synth-v1", "part": name, "units": "mm", "scale": scale, "scale_label": scale_label,
        "projection": "first-angle", "sheet": "A3", "views": view_meta, "dimensions": dims, "texts": texts,
        "counts": {"views": len(views), "dimensions": len(dims), "texts": len(texts),
                   "primitives": dict(kinds),
                   "hidden_primitives": sum(len(v["hid"]) for v in views)},
        "seconds": round(time.time() - t0, 3),
        "svg_chars": len(svg), "svg_path_elements": len(re.findall(r"<path\b", svg)),
        "svg_line_elements": len(re.findall(r"<line\b", svg)),
        "svg_text_elements": len(re.findall(r"<text\b", svg)),
    }
    return svg, meta


def ezdxf_probe():
    """What standard dimension furniture ezdxf renders for free (entity types of the geometry block)."""
    try:
        import ezdxf
        doc = ezdxf.new("R2010", setup=True)
        msp = doc.modelspace()
        ov = {"dimtxt": 3.5, "dimasz": 3.0, "dimlfac": 1.0}
        made = {
            "linear": msp.add_linear_dim(base=(0, 12), p1=(0, 0), p2=(80, 0), dimstyle="EZDXF", override=ov),
            "diameter": msp.add_diameter_dim(center=(20, 20), radius=2.5, angle=45, dimstyle="EZ_RADIUS",
                                             override=ov),
        }
        out = {}
        for key, d in made.items():
            d.render()
            ents = list(d.dimension.virtual_entities())
            out[key] = {"entity_types": dict(Counter(e.dxftype() for e in ents)),
                        "texts": [getattr(e, "text", None) for e in ents if e.dxftype() in ("TEXT", "MTEXT")]}
        return out
    except Exception as exc:  # the probe is evidence, not a requirement
        return {"error": f"{type(exc).__name__}: {exc}"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--summary", required=True)
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    rows = []
    for name, shape in build_parts():
        svg, meta = make_drawing(name, shape)
        (out / f"{name}.svg").write_text(svg, encoding="utf-8")
        (out / f"{name}.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        assert len(re.findall(r"<text\b", svg)) == meta["counts"]["texts"]
        assert len(meta["dimensions"]) >= 3
        rows.append({k: meta[k] for k in ("part", "scale", "seconds", "svg_chars", "svg_path_elements",
                                          "svg_line_elements", "svg_text_elements")}
                    | {"n_dims": meta["counts"]["dimensions"], "n_primitives": meta["counts"]["primitives"],
                       "n_hidden": meta["counts"]["hidden_primitives"],
                       "json_bytes": len(json.dumps(meta, ensure_ascii=False))})
        print(f"{name:12s} scale {meta['scale_label']:8s} dims {meta['counts']['dimensions']:2d}  "
              f"texts {meta['counts']['texts']:2d}  paths {meta['svg_path_elements']:3d}  "
              f"chars {meta['svg_chars']:6d}  {meta['seconds']:.2f}s")

    chars = sorted(r["svg_chars"] for r in rows)
    secs = sorted(r["seconds"] for r in rows)
    summary = {
        "schema": "exp002-synth-summary-v1",
        "n_parts": len(rows),
        "cadquery": cq.__version__,
        "stack": "uv ephemeral env: cadquery + OCP (no FreeCAD)",
        "svg_chars": {"min": chars[0], "median": chars[len(chars) // 2], "max": chars[-1]},
        "seconds_per_part": {"min": secs[0], "median": secs[len(secs) // 2], "max": secs[-1]},
        "total_svg_chars": sum(chars), "total_dims": sum(r["n_dims"] for r in rows),
        "total_texts": sum(r["svg_text_elements"] for r in rows),
        "primitive_kinds": dict(sum((Counter(r["n_primitives"]) for r in rows), Counter())),
        "ezdxf_dimension_probe": ezdxf_probe(),
        "parts": rows,
    }
    Path(args.summary).write_text(json.dumps(summary, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ("n_parts", "svg_chars", "seconds_per_part", "total_dims",
                                              "total_texts", "primitive_kinds")}, ensure_ascii=False))
    print("ezdxf probe:", json.dumps(summary["ezdxf_dimension_probe"], ensure_ascii=False))


if __name__ == "__main__":
    main()
