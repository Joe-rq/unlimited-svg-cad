#!/usr/bin/env python3
"""h006: vector topology health metrics for generated SVGs (CPU only).

Metrics (per SVG, 512-px normalised):
  * node_redundancy   — redundant nodes / total nodes. Subpaths come from the
    parser's M/Z structure (never from coordinate proximity); a node is
    redundant when it duplicates its predecessor or is a collinear middle
    point that lies BETWEEN its two neighbours, and only a structural Z
    makes a contour closed (a near-coincident open endpoint is not closed).
  * dup_seg_len_ratio — ink drawn twice. Segments are single-link clustered
    by (direction, offset) with a shared axis, then per cluster each
    segment's overlap with EARLIER same-line segments (pairwise endpoint
    distance check) is accumulated; the cluster total counts when it is at
    least OVERLAP_EPS, so sub-pixel noise is ignored but a many-segment
    copy is still counted.
  * dxf_*             — SVG -> DXF element completeness via ezdxf. <use>
    references are resolved (cycle stack, symbol containers expanded,
    depth capped and over-cap recorded as unmapped); empty geometry and
    empty text are counted as empty, not mappable; audit_ok requires at
    least one written entity.

Parsing: Bezier curves and arcs are flattened by length-driven sampling
(n = control-polygon or arc length / FLATTEN_TOL, capped), which fixes the
degenerate-flatness and coarse-arc cases; S/T reflect only within their own
curve family; relative operands follow the SVG 2 rules; style="display:none"
and visibility are honoured (visible children can override an inherited
hidden); missing shape attributes default to 0; foreign namespaces are
ignored; text may carry multi-value x/y.

Read-only reuse: h003_vector_ac2's transform helpers only (its path/shape
parsers are not used: they crash on arcs, mis-reflect S/T and mis-handle
degenerate flatness). eval_render.py is NOT touched — its sha256 is bound
by the h004 freeze manifest and h004_gate.py code-sha.

Usage:
  python scripts/eval_vector_metrics.py \
      --data _tmp/20261206-confirm36/confirm36.jsonl \
      --out runs/h006/metrics_gt36.json
  python scripts/eval_vector_metrics.py --svg-dir runs/foo/gen --out report.json
"""
import argparse
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from h003_vector_ac2 import (  # noqa: E402
    mat_apply, mat_mul, numbers, parse_transform,
)

PT_EPS = 0.5        # px at 512: duplicate-point / collinear-distance tolerance
ANG_EPS = 0.5       # deg: collinearity / same-direction tolerance
GROUP_OFF_EPS = 0.5  # px at 512: end-to-line distance for same-line pairs
OVERLAP_EPS = 1.0   # px at 512: minimum per-cluster duplicate length
FLATTEN_TOL = 0.5   # px at 512: curve/arc sampling step
MAX_SEGS = 64       # cap on sampled chords per curve/arc
MAX_DEPTH = 64      # recursion cap for <use> expansion
SVG_NS = "http://www.w3.org/2000/svg"

GEOM_TAGS = ("path", "line", "polyline", "polygon", "rect", "circle", "ellipse")
SHAPE_CONTAINERS = ("g", "svg", "a")
DEF_CONTAINER_TAGS = ("defs", "clipPath", "mask", "pattern", "filter",
                      "marker", "linearGradient", "radialGradient")
SYMBOL_TAGS = ("symbol",)
UNMAPPABLE_TAGS = ("image", "foreignObject")
NON_RENDER_TAGS = ("svg", "g", "a", "metadata", "title", "desc", "style",
                   "symbol", "namedview", "sodipodi:namedview")


def _dist(a, b):
    return math.hypot(b[0] - a[0], b[1] - a[1])


def _angle_diff(x, y):
    d = abs((x - y + 180) % 360 - 180)
    return min(d, 180 - d)


def _point_line_dist(p, a, b):
    """Perpendicular distance from p to the INFINITE line through a-b."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    l = math.hypot(dx, dy)
    if l <= 1e-12:
        return _dist(p, a)
    return abs(dx * (a[1] - p[1]) - (a[0] - p[0]) * dy) / l


def _svg_tag(el):
    tag = el.tag
    if not isinstance(tag, str):
        return None
    if tag.startswith("{"):
        ns, local = tag[1:].split("}", 1)
        return local if ns == SVG_NS else None
    return tag


def _style_map(node):
    out = {}
    for part in (node.get("style") or "").split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            out[k.strip().lower()] = v.strip().lower()
    return out


def _display_none(node):
    return ((node.get("display") or "").strip().lower() == "none"
            or _style_map(node).get("display") == "none")


def _visibility_state(node, inherited):
    """Style wins over the presentation attribute (CSS precedence)."""
    vis = (_style_map(node).get("visibility")
           or node.get("visibility") or "").strip().lower()
    if vis in ("hidden", "collapse"):
        return True
    if vis == "visible":
        return False
    return inherited


def _href_of(node):
    return node.get("href") or node.get("{http://www.w3.org/1999/xlink}href")


def _px(value, fallback=None):
    if value is None:
        return fallback
    m = re.match(r"\s*([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)", str(value))
    return float(m.group(1)) if m else fallback


# ---------------------------------------------------------------- path parsing

def _mix(a, b):
    return ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)


def _point_seg_dist_t(p, a, b):
    """Distance to the SEGMENT plus the unclamped projection parameter."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    l2 = dx * dx + dy * dy
    if l2 <= 1e-18:
        return _dist(p, a), 0.0
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2
    tc = max(0.0, min(1.0, t))
    return math.hypot(p[0] - (a[0] + tc * dx), p[1] - (a[1] + tc * dy)), t


def _flat(p, a, b):
    d, t = _point_seg_dist_t(p, a, b)
    return d <= FLATTEN_TOL and 0.0 <= t <= 1.0


def _mat_scale(M):
    det = M[0] * M[3] - M[2] * M[1]
    return math.sqrt(abs(det)) if abs(det) > 1e-12 else 1.0


def _flatten_cubic(p0, p1, p2, p3, out, depth=0):
    """Adaptive subdivision; a control point outside the chord span or
    farther than FLATTEN_TOL keeps subdividing (fold-backs are kept)."""
    chord = _dist(p0, p3)
    if depth >= 12 or (chord > 1e-9 and _flat(p1, p0, p3)
                       and _flat(p2, p0, p3)):
        if chord > 1e-9:
            out.append((p0, p3))
        return
    a = _mix(p0, p1)
    b = _mix(p1, p2)
    c = _mix(p2, p3)
    d = _mix(a, b)
    e = _mix(b, c)
    m = _mix(d, e)
    _flatten_cubic(p0, a, d, m, out, depth + 1)
    _flatten_cubic(m, e, c, p3, out, depth + 1)


def _flatten_quad(p0, p1, p2, out, depth=0):
    chord = _dist(p0, p2)
    if depth >= 12 or (chord > 1e-9 and _flat(p1, p0, p2)):
        if chord > 1e-9:
            out.append((p0, p2))
        return
    a = _mix(p0, p1)
    b = _mix(p1, p2)
    m = _mix(a, b)
    _flatten_quad(p0, a, m, out, depth + 1)
    _flatten_quad(m, b, p2, out, depth + 1)


def _arc_segments(p0, rx, ry, phi_deg, large, sweep, p1, scale=1.0):
    """SVG 2 F.6.5 endpoint->center, sampled by OUTPUT-space arc length."""
    if rx == 0 or ry == 0 or _dist(p0, p1) < 1e-12:
        return [(p0, p1)] if _dist(p0, p1) > 1e-12 else []
    phi = math.radians(phi_deg)
    cosp, sinp = math.cos(phi), math.sin(phi)
    dx2, dy2 = (p0[0] - p1[0]) / 2.0, (p0[1] - p1[1]) / 2.0
    x1p = cosp * dx2 + sinp * dy2
    y1p = -sinp * dx2 + cosp * dy2
    lam = x1p * x1p / (rx * rx) + y1p * y1p / (ry * ry)
    if lam > 1:
        s = math.sqrt(lam)
        rx *= s
        ry *= s
    num = rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p
    den = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    if den <= 0:
        return [(p0, p1)]
    coef = math.sqrt(max(0.0, num / den))
    if large == sweep:
        coef = -coef
    cxp = coef * rx * y1p / ry
    cyp = -coef * ry * x1p / rx
    cx = cosp * cxp - sinp * cyp + (p0[0] + p1[0]) / 2.0
    cy = sinp * cxp + cosp * cyp + (p0[1] + p1[1]) / 2.0

    def ang(u, v):
        return math.atan2(u[0] * v[1] - u[1] * v[0],
                          u[0] * v[0] + u[1] * v[1])

    u = ((x1p - cxp) / rx, (y1p - cyp) / ry)
    v = ((-x1p - cxp) / rx, (-y1p - cyp) / ry)
    t1 = ang((1.0, 0.0), u)
    dt = ang(u, v)
    if not sweep and dt > 0:
        dt -= 2 * math.pi
    if sweep and dt < 0:
        dt += 2 * math.pi
    arc_len = abs(dt) * max(rx, ry)
    n = max(8, min(MAX_SEGS, int(math.ceil(arc_len * max(scale, 1e-9)
                                           / FLATTEN_TOL))))
    pts = []
    for k in range(n + 1):
        t = t1 + dt * k / n
        pts.append((cx + rx * math.cos(t) * cosp - ry * math.sin(t) * sinp,
                    cy + rx * math.cos(t) * sinp + ry * math.sin(t) * cosp))
    return [(pts[k], pts[k + 1]) for k in range(n)
            if _dist(pts[k], pts[k + 1]) > 1e-9]


def _reflect(ctrl, cur):
    return (2 * cur[0] - ctrl[0], 2 * cur[1] - ctrl[1])


def _path_struct(d, M=None):
    """Parse a path into (flat_segments, subpaths).

    subpaths: [{"segs": [(a,b)...], "closed": bool}] with M/Z structure
    preserved. Coordinates have M applied (512-px space).
    """
    toks = re.findall(r"[A-Za-z]|[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", d)
    segments = []
    subpaths = []
    cur_segs = []
    cur_closed = [False]
    cur = start = (0.0, 0.0)
    i, cmd = 0, None
    prev_cubic = prev_quad = None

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

    def P(p):
        return mat_apply(M, p) if M else p

    def add(a, b):
        cur_segs.append((P(a), P(b)))
        segments.append((P(a), P(b)))

    def flush(closed):
        nonlocal cur_segs
        if cur_segs:
            subpaths.append({"segs": cur_segs, "closed": closed})
        cur_segs = []

    while i < len(toks):
        t = toks[i]
        if t.isalpha():
            cmd = t
            i += 1
            if cmd in "Zz":
                if cur != start:
                    add(cur, start)
                flush(True)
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
                flush(False)
                start = cur = (x, y)
                cmd = "l" if rel else "L"
            else:
                add(cur, (x, y))
                cur = (x, y)
            prev_cubic = prev_quad = None
        elif c == "H":
            x = num()
            x = cur[0] + x if rel else x
            add(cur, (x, cur[1]))
            cur = (x, cur[1])
            prev_cubic = prev_quad = None
        elif c == "V":
            y = num()
            y = cur[1] + y if rel else y
            add(cur, (cur[0], y))
            cur = (cur[0], y)
            prev_cubic = prev_quad = None
        elif c in "CQST":
            if c == "C":
                p1 = (num(), num())
                c2 = (num(), num())
                p3 = (num(), num())
                ctrl, c2v = p1, c2
                fam = "cubic"
            elif c == "Q":
                p1 = (num(), num())
                p3 = (num(), num())
                ctrl, c2v = p1, None
                fam = "quad"
            elif c == "S":
                p1 = (num(), num())
                p3 = (num(), num())
                ctrl = _reflect(prev_cubic, cur) if prev_cubic else cur
                c2v = p1
                fam = "cubic"
            else:  # T
                p3 = (num(), num())
                ctrl = _reflect(prev_quad, cur) if prev_quad else cur
                c2v = None
                fam = "quad"
            if rel:
                p3 = (cur[0] + p3[0], cur[1] + p3[1])
                if c in ("C", "Q"):
                    ctrl = (cur[0] + ctrl[0], cur[1] + ctrl[1])
                if c2v is not None:
                    c2v = (cur[0] + c2v[0], cur[1] + c2v[1])
            if M:
                p0t, ct = mat_apply(M, cur), mat_apply(M, ctrl)
                c2t = mat_apply(M, c2v) if c2v else None
                p3t = mat_apply(M, p3)
            else:
                p0t, ct, c2t, p3t = cur, ctrl, c2v, p3
            segs = []
            if fam == "cubic":
                _flatten_cubic(p0t, ct, c2t, p3t, segs)
                prev_cubic, prev_quad = (c2v if c2v is not None else ctrl), None
            else:
                _flatten_quad(p0t, ct, p3t, segs)
                prev_quad, prev_cubic = ctrl, None
            for a, b in segs:
                cur_segs.append((a, b))
                segments.append((a, b))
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
            raw = _arc_segments(cur, rx, ry, rot, large, sweep, p1,
                                _mat_scale(M) if M else 1.0)
            for a, b in raw:
                cur_segs.append((P(a), P(b)))
                segments.append((P(a), P(b)))
            cur = p1
            prev_cubic = prev_quad = None
        else:
            i += 1
    flush(False)
    return segments, subpaths


def _shape_segments(el, tag, M):
    """Segments for one basic shape, with SVG default-attribute semantics."""
    g = el.attrib
    out = []
    if tag == "path":
        return _path_struct(el.get("d", ""), M)[0]
    if tag == "line":
        x1 = _px(g.get("x1"), 0.0)
        y1 = _px(g.get("y1"), 0.0)
        x2 = _px(g.get("x2"), 0.0)
        y2 = _px(g.get("y2"), 0.0)
        raw = [((x1, y1), (x2, y2))]
    elif tag in ("polyline", "polygon"):
        pts = numbers(g.get("points", ""))
        P = [(pts[k], pts[k + 1]) for k in range(0, len(pts) - 1, 2)]
        raw = [(P[k], P[k + 1]) for k in range(len(P) - 1)]
        if tag == "polygon" and len(P) > 2:
            raw.append((P[-1], P[0]))
    elif tag == "rect":
        x = _px(g.get("x"), 0.0)
        y = _px(g.get("y"), 0.0)
        w = _px(g.get("width"), 0.0)
        h = _px(g.get("height"), 0.0)
        if w > 0 and h > 0:
            raw = [((x, y), (x + w, y)), ((x + w, y), (x + w, y + h)),
                   ((x + w, y + h), (x, y + h)), ((x, y + h), (x, y))]
        else:
            raw = []  # SVG 2: zero/negative width or height renders nothing
    elif tag in ("circle", "ellipse"):
        cx = _px(g.get("cx"), 0.0)
        cy = _px(g.get("cy"), 0.0)
        rx = _px(g.get("r"), 0.0) if tag == "circle" else _px(g.get("rx"))
        ry = _px(g.get("r"), 0.0) if tag == "circle" else _px(g.get("ry"))
        if tag == "ellipse" and rx is None:
            rx = ry  # SVG 2: auto-inherited radius
        if tag == "ellipse" and ry is None:
            ry = rx
        rx, ry = rx or 0.0, ry or 0.0
        if rx <= 0 or ry <= 0:
            raw = []  # SVG 2: zero radius renders nothing
        else:
            pts = [(cx + rx * math.cos(2 * math.pi * k / 48),
                    cy + ry * math.sin(2 * math.pi * k / 48))
                   for k in range(49)]
            raw = [(pts[k], pts[k + 1]) for k in range(48)]
    else:
        raw = []
    for a, b in raw:
        if _dist(a, b) > 1e-9:
            out.append((mat_apply(M, a), mat_apply(M, b)) if M else (a, b))
    return out


def _base_transform(root):
    vb = root.get("viewBox")
    if vb:
        v = numbers(vb)
        if len(v) == 4:
            if v[2] <= 0 or v[3] <= 0:
                return None
            s = 512.0 / max(v[2], v[3])
            tx = -v[0] * s + (512.0 - v[2] * s) / 2
            ty = -v[1] * s + (512.0 - v[3] * s) / 2
            return (s, 0, 0, s, tx, ty)
    w, h = _px(root.get("width")), _px(root.get("height"))
    if w and h and w > 0 and h > 0:
        s = 512.0 / max(w, h)
        return (s, 0, 0, s, (512.0 - w * s) / 2, (512.0 - h * s) / 2)
    return (1, 0, 0, 1, 0, 0)


def _is_background(node):
    fill = (node.get("fill") or "").strip().lower()
    stroke = (node.get("stroke") or "").strip().lower()
    return fill in ("white", "#fff", "#ffffff") and stroke in ("", "none")


def _zero_paint(node):
    """fill:none + stroke:none draws nothing; such geometry must not
    enter ink denominators or DXF coverage."""
    fill = (node.get("fill") or "").strip().lower()
    stroke = (node.get("stroke") or "").strip().lower()
    return fill == "none" and stroke == "none"


def _use_target(ids, node):
    ref = _href_of(node)
    if not ref or not ref.startswith("#"):
        return None
    return ids.get(ref[1:])


def _use_offset(node):
    return (_px(node.get("x"), 0.0) or 0.0, _px(node.get("y"), 0.0) or 0.0)


def _use_viewport(M, node, target):
    """Return (matrix, renders) for expanding `node`'s <use> of `target`.

    symbol targets apply the SVG default xMidYMid meet viewBox mapping;
    zero/negative width or height renders nothing.
    """
    dx, dy = _use_offset(node)
    M_out = mat_mul(M, (1, 0, 0, 1, dx, dy))
    if _svg_tag(target) not in SYMBOL_TAGS:
        return M_out, True
    vb = numbers(target.get("viewBox") or "")
    if len(vb) != 4 or vb[2] <= 0 or vb[3] <= 0:
        return M_out, True
    w = _px(node.get("width"))
    h = _px(node.get("height"))
    if w is None or h is None:
        return M_out, True
    if w <= 0 or h <= 0:
        return None, False
    s = min(w / vb[2], h / vb[3])  # default preserveAspectRatio: meet
    tx = -vb[0] * s + (w - vb[2] * s) / 2
    ty = -vb[1] * s + (h - vb[3] * s) / 2
    return mat_mul(M_out, (s, 0, 0, s, tx, ty)), True


def _parse_svg_safe(text):
    """Transform-aware 512-normalised geometry: (segs, subpaths).

    <use> instances are expanded (with x/y translation) so topology and
    DXF share the same instances; cycles stop the expansion.
    """
    root = ET.fromstring(text)
    base = _base_transform(root)
    if base is None:
        raise ValueError("invalid viewBox/width/height")
    ids = {}
    for el in root.iter():
        eid = el.get("id")
        if eid:
            ids[eid] = el
    segs, subpaths = [], []

    def walk(node, M, hidden_vis=False, stack=(), depth=0,
             expand_symbol=False):
        tag = _svg_tag(node)
        if tag is None or _display_none(node):
            return
        hidden_vis = _visibility_state(node, hidden_vis)
        if tag in DEF_CONTAINER_TAGS:
            return
        if tag in UNMAPPABLE_TAGS:
            return
        if tag in GEOM_TAGS:
            if hidden_vis or _is_background(node) or _zero_paint(node):
                return
            M2 = mat_mul(M, parse_transform(node.get("transform")))
            try:
                if tag == "path":
                    flat, subs = _path_struct(node.get("d", ""), M2)
                    for sp in subs:
                        # keep zero-length segments for node analysis;
                        # only ink metrics drop them
                        subpaths.append(sp)
                    segs.extend((a, b) for a, b in flat
                                if _dist(a, b) > 1e-9)
                else:
                    ss = _shape_segments(node, tag, M2)
                    if ss:
                        subpaths.append(
                            {"segs": ss,
                             "closed": tag in ("polygon", "rect",
                                               "circle", "ellipse")})
                        segs.extend(ss)
            except (ValueError, IndexError):
                pass
            return
        if tag == "use":
            target = _use_target(ids, node)
            if target is None or target in stack or len(stack) >= MAX_DEPTH:
                return
            M2 = mat_mul(M, parse_transform(node.get("transform")))
            M_use, renders = _use_viewport(M2, node, target)
            if not renders:
                return
            walk(target, M_use, hidden_vis, stack + (target,),
                 expand_symbol=True)
            return
        if tag in SYMBOL_TAGS and not expand_symbol:
            return  # only expanded through <use>
        M2 = mat_mul(M, parse_transform(node.get("transform")))
        for ch in list(node):
            walk(ch, M2, hidden_vis, stack)

    walk(root, base)
    return segs, subpaths


# ---------------------------------------------------------------- metrics

def node_redundancy(subpaths):
    """(n_nodes, n_redundant) from structural subpaths (M/Z aware)."""
    n_total = 0
    n_red = 0
    for sp in subpaths:
        segs = sp["segs"]
        nodes = [segs[0][0]]
        for _, b in segs:
            nodes.append(b)
        n = len(nodes)
        if n < 2:
            continue
        closed = sp["closed"]
        if closed and _dist(nodes[0], nodes[-1]) <= PT_EPS:
            nodes = nodes[:-1]  # drop the duplicated Z seam node
            n = len(nodes)
        n_total += n
        for i in range(n):
            prev = nodes[i - 1] if (closed or i > 0) else None
            nxt = nodes[(i + 1) % n] if (closed or i < n - 1) else None
            cur = nodes[i]
            if prev is not None and _dist(prev, cur) <= PT_EPS:
                n_red += 1
                continue
            if prev is None or nxt is None:
                continue
            a1 = math.degrees(math.atan2(cur[1] - prev[1],
                                         cur[0] - prev[0]))
            a2 = math.degrees(math.atan2(nxt[1] - cur[1],
                                         nxt[0] - cur[0]))
            if _angle_diff(a1, a2) > ANG_EPS:
                continue
            bx, by = nxt[0] - prev[0], nxt[1] - prev[1]
            base2 = bx * bx + by * by
            if base2 <= PT_EPS * PT_EPS:
                continue
            t = ((cur[0] - prev[0]) * bx + (cur[1] - prev[1]) * by) / base2
            if not (1e-9 < t < 1 - 1e-9):
                continue
            base = math.sqrt(base2)
            cross = abs((cur[0] - prev[0]) * by - (cur[1] - prev[1]) * bx)
            if cross / base <= PT_EPS:
                n_red += 1
    return n_total, n_red


def _interval_union_len(intervals):
    if not intervals:
        return 0.0
    intervals = sorted(intervals)
    total = 0.0
    lo, hi = intervals[0]
    for a, b in intervals[1:]:
        if a > hi:
            total += hi - lo
            lo, hi = a, b
        else:
            hi = max(hi, b)
    total += hi - lo
    return total


def _same_line_pair(m, ref):
    """Bidirectional same-line test against a cluster reference.

    Both of m's endpoints must be near ref's line AND both of ref's
    endpoints near m's line; this rejects a long segment whose far end
    drifts away from a short reference line.
    """
    d1 = max(_point_line_dist(m["a"], ref["a"], ref["b"]),
             _point_line_dist(m["b"], ref["a"], ref["b"]))
    if d1 > GROUP_OFF_EPS:
        return False
    d2 = max(_point_line_dist(ref["a"], m["a"], m["b"]),
             _point_line_dist(ref["b"], m["a"], m["b"]))
    return d2 <= GROUP_OFF_EPS


def _max_clique_size(cands):
    """Greedy clique size in the pairwise same-line graph."""
    best = 1
    for start in cands:
        clique = [start]
        for m in cands:
            if m is start:
                continue
            if all(_same_line_pair(m, c) for c in clique):
                clique.append(m)
        best = max(best, len(clique))
    return best


def dup_segment_ratio(segs):
    """(dup_len, seg_total_len).

    Items are canonicalised (direction sign fixed, signed angle in
    [-90, 90] so parallel lines cannot straddle the 0/180 seam) and sorted
    by (theta, offset, span, length). A segment joins the FIRST cluster
    whose reference it is pairwise same-line with (both directions), so an
    unrelated line in between cannot split a line family. Duplicate ink is
    computed per cluster by a scanline over projected endpoints: each
    elementary interval contributes (clique size - 1) * length, where the
    clique is the largest set of mutually same-line members covering that
    interval — members that happen to share a reference but are farther
    than GROUP_OFF_EPS from each other do not count as duplicates.
    Intervals below OVERLAP_EPS in total are ignored as sub-pixel noise.
    """
    items = []
    for a, b in segs:
        length = _dist(a, b)
        if length <= 1e-9:
            continue
        ux = (b[0] - a[0]) / length
        uy = (b[1] - a[1]) / length
        if ux < -1e-12 or (abs(ux) <= 1e-12 and uy < 0):
            ux, uy = -ux, -uy
        theta = math.degrees(math.atan2(uy, ux))  # signed, (-90, 90]
        off = -uy * a[0] + ux * a[1]
        ta = ux * a[0] + uy * a[1]
        tb = ux * b[0] + uy * b[1]
        items.append({"a": a, "b": b, "theta": theta, "off": off,
                      "lo": min(ta, tb), "hi": max(ta, tb),
                      "len": length, "ux": ux, "uy": uy})
    items.sort(key=lambda it: (it["theta"], it["off"], it["lo"], it["hi"],
                               it["len"]))
    clusters = []
    for it in items:
        placed = False
        for g in clusters:
            ref = g["ref"]
            if (_angle_diff(it["theta"], ref["theta"]) <= ANG_EPS
                    and _same_line_pair(it, ref)):
                g["members"].append(it)
                placed = True
                break
        if not placed:
            clusters.append({"ref": it, "members": [it]})
    dup = 0.0
    total = 0.0
    for g in clusters:
        members = g["members"]
        total += sum(m["len"] for m in members)
        ux, uy = g["ref"]["ux"], g["ref"]["uy"]
        ivs = []
        for m in members:
            ta = ux * m["a"][0] + uy * m["a"][1]
            tb = ux * m["b"][0] + uy * m["b"][1]
            ivs.append((min(ta, tb), max(ta, tb), m))
        bounds = sorted({x for lo, hi, _ in ivs for x in (lo, hi)})
        cluster_dup = 0.0
        for k in range(len(bounds) - 1):
            lo, hi = bounds[k], bounds[k + 1]
            span = hi - lo
            if span <= 1e-12:
                continue
            mid = (lo + hi) / 2.0
            covering = [m for l, h, m in ivs if l <= mid <= h]
            if len(covering) < 2:
                continue
            clique = _max_clique_size(covering)
            if clique >= 2:
                cluster_dup += (clique - 1) * span
        # per-cluster threshold (OVERLAP_EPS is documented as
        # "minimum per-cluster duplicate length")
        if cluster_dup >= OVERLAP_EPS:
            dup += cluster_dup
    return dup, total


def _svg_root(text):
    return ET.fromstring(text)


def dxf_completeness(text):
    """Element-level SVG->DXF completeness and a real ezdxf audit.

    walk() returns whether the subtree produced mappable content; a <use>
    counts as mappable ONLY when its expansion produced something (a cycle
    or a raster target costs unmapped, never both). symbol targets apply
    their viewBox -> use(width,height) viewport mapping.
    """
    out = {"dxf_n_geom": 0, "dxf_n_text": 0, "dxf_n_unmapped": 0,
           "dxf_n_use": 0, "dxf_n_empty": 0, "dxf_n_entities": 0,
           "dxf_elem_coverage": None, "dxf_audit_ok": None,
           "dxf_arcs_approx": 0}
    try:
        root = _svg_root(text)
    except ET.ParseError:
        return out
    base = _base_transform(root)
    if base is None:
        return out
    ids = {}
    for el in root.iter():
        eid = el.get("id")
        if eid:
            ids[eid] = el
    seg_list = []
    texts = []

    def walk(node, M, hidden_vis=False, stack=(), expand_symbol=False):
        tag = _svg_tag(node)
        if tag is None or _display_none(node):
            return False
        hidden_vis = _visibility_state(node, hidden_vis)
        if tag in DEF_CONTAINER_TAGS:
            return False
        if tag in UNMAPPABLE_TAGS:
            out["dxf_n_unmapped"] += 1
            return False
        M2 = mat_mul(M, parse_transform(node.get("transform")))
        if tag in GEOM_TAGS:
            if hidden_vis or _is_background(node) or _zero_paint(node):
                return False
            try:
                segs = [(a, b) for a, b in _shape_segments(node, tag, M2)
                        if _dist(a, b) > 1e-9]
            except (ValueError, IndexError):
                out["dxf_n_unmapped"] += 1
                return False
            if segs:
                out["dxf_n_geom"] += 1
                seg_list.extend(segs)
            else:
                out["dxf_n_empty"] += 1
                return False
            if tag == "path":
                out["dxf_arcs_approx"] += len(re.findall(r"[Aa]",
                                                         node.get("d", "")))
            return True
        if tag == "use":
            target = _use_target(ids, node)
            if target is None or target in stack or len(stack) >= MAX_DEPTH:
                out["dxf_n_unmapped"] += 1
                return False
            M_use, renders = _use_viewport(M2, node, target)
            if not renders:
                out["dxf_n_empty"] += 1
                return False
            before = out["dxf_n_unmapped"]
            produced = walk(target, M_use, hidden_vis,
                            stack + (target,), expand_symbol=True)
            if produced:
                out["dxf_n_use"] += 1
                return True
            if len(list(target)) == 0 and not (target.text or "").strip():
                return False  # empty definition (pdftocairo space glyph):
                              # nothing drawn, nothing unmappable
            if out["dxf_n_unmapped"] == before:
                out["dxf_n_unmapped"] += 1  # no inner failure was counted
            return False
        if tag in SYMBOL_TAGS and not expand_symbol:
            return False
        if tag == "text":
            if hidden_vis:
                return False
            content = "".join(
                t for t in _visible_text(node, hidden_vis) if t).strip()
            if not content:
                out["dxf_n_empty"] += 1
                return False
            out["dxf_n_text"] += 1
            x = _px(node.get("x"), 0.0) or 0.0
            y = _px(node.get("y"), 0.0) or 0.0
            size = _px(node.get("font-size"), 3.0) or 3.0
            texts.append((mat_apply(M2, (x, y)), content, size))
            return True
        if tag not in NON_RENDER_TAGS:
            out["dxf_n_unmapped"] += 1
            return False
        produced = False
        for ch in list(node):
            produced = walk(ch, M2, hidden_vis, stack) or produced
        return produced

    walk(root, base)
    # leaf-unit coverage: geometry and text are leaves; <use> is a
    # wrapper whose expanded leaves are already counted
    mappable = out["dxf_n_geom"] + out["dxf_n_text"]
    total = mappable + out["dxf_n_unmapped"] + out["dxf_n_empty"]
    out["dxf_elem_coverage"] = (mappable / total) if total else None
    try:
        import ezdxf
        doc = ezdxf.new("R2010")
        msp = doc.modelspace()
        for a, b in seg_list:
            msp.add_line((a[0], 512.0 - a[1]), (b[0], 512.0 - b[1]))
        for (pt, content, size) in texts:
            msp.add_text(content, height=max(size, 0.5)).set_placement(
                (pt[0], 512.0 - pt[1]))
        out["dxf_n_entities"] = len(list(msp))
        auditor = doc.audit()
        out["dxf_audit_ok"] = (len(auditor.errors) == 0
                               and out["dxf_n_entities"] > 0)
    except Exception:
        out["dxf_audit_ok"] = None
    return out


def _visible_text(node, hidden_vis):
    """Text content of visible descendants (tspan may be hidden)."""
    pieces = []
    if _display_none(node):
        return pieces
    hidden = _visibility_state(node, hidden_vis)
    if not hidden:
        pieces.append(node.text or "")
    for ch in list(node):
        pieces.extend(_visible_text(ch, hidden))
        pieces.append(ch.tail or "")
    return pieces


def metrics_for_svg(text):
    row = {"vector_ok": False, "n_paths": 0, "n_nodes": 0,
           "n_redundant_nodes": 0, "node_redundancy": None,
           "seg_total_len": 0.0, "dup_seg_len": 0.0,
           "dup_seg_len_ratio": None}
    try:
        segs, subpaths = _parse_svg_safe(text)
    except Exception:
        row.update(dxf_completeness(text))
        return row
    row["vector_ok"] = bool(segs)
    row["n_paths"] = len(subpaths)
    n_total, n_red = node_redundancy(subpaths)
    row["n_nodes"] = n_total
    row["n_redundant_nodes"] = n_red
    row["node_redundancy"] = (n_red / n_total) if n_total else None
    dup, total = dup_segment_ratio(segs)
    row["seg_total_len"] = round(total, 6)
    row["dup_seg_len"] = round(dup, 6)
    row["dup_seg_len_ratio"] = (dup / total) if total > 1e-9 else None
    row.update(dxf_completeness(text))
    return row


def _load_rows(path):
    rows = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=None)
    ap.add_argument("--svg-dir", default=None)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    if not args.data and not args.svg_dir:
        ap.error("one of --data / --svg-dir is required")

    inputs = []
    if args.data:
        for row in _load_rows(args.data):
            stem = Path(row["image"]).stem
            inputs.append((stem, row["target"]))
    if args.svg_dir:
        for p in sorted(Path(args.svg_dir).glob("*.svg")):
            inputs.append((p.stem, p.read_text(encoding="utf-8")))
    if args.limit:
        inputs = inputs[:args.limit]
    if not inputs:
        raise SystemExit("eval_vector_metrics: no inputs")

    rows = []
    for name, svg in inputs:
        m = metrics_for_svg(svg)
        rows.append({"name": name, **m})

    def _mean(key, pred):
        vals = [r[key] for r in rows
                if r.get(key) is not None and pred(r)]
        return round(sum(vals) / len(vals), 6) if vals else None

    summary = {
        "n": len(rows),
        "n_vector_ok": sum(1 for r in rows if r["vector_ok"]),
        "node_redundancy_mean": _mean("node_redundancy",
                                      lambda r: r["vector_ok"]),
        "dup_seg_len_ratio_mean": _mean("dup_seg_len_ratio",
                                        lambda r: r["vector_ok"]),
        "dxf_elem_coverage_mean": _mean("dxf_elem_coverage", lambda r: True),
        "n_audit_ok": sum(1 for r in rows if r["dxf_audit_ok"] is True),
        "n_with_unmapped": sum(1 for r in rows if r["dxf_n_unmapped"] > 0),
        "n_with_empty": sum(1 for r in rows if r["dxf_n_empty"] > 0),
        "n_with_use": sum(1 for r in rows if r["dxf_n_use"] > 0),
        "n_with_arcs_approx": sum(1 for r in rows if r["dxf_arcs_approx"] > 0),
        "n_with_text": sum(1 for r in rows if r["dxf_n_text"] > 0),
    }
    report = {"config": {"data": args.data, "svg_dir": args.svg_dir,
                         "limit": args.limit,
                         "pt_eps": PT_EPS, "ang_eps": ANG_EPS,
                         "group_off_eps": GROUP_OFF_EPS,
                         "overlap_eps": OVERLAP_EPS,
                         "flatten_tol": FLATTEN_TOL,
                         "max_depth": MAX_DEPTH},
              "summary": summary, "rows": rows}
    payload = json.dumps(report, indent=2, ensure_ascii=False)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(payload, encoding="utf-8")
        print(f"eval_vector_metrics: n={len(rows)} "
              f"vector_ok={summary['n_vector_ok']} "
              f"node_redundancy_mean={summary['node_redundancy_mean']} "
              f"dup_ratio_mean={summary['dup_seg_len_ratio_mean']} "
              f"dxf_cov_mean={summary['dxf_elem_coverage_mean']} -> {args.out}")
    else:
        print(payload)


if __name__ == "__main__":
    main()
