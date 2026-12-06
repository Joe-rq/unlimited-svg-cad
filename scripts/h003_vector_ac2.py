#!/usr/bin/env python3
"""h003-A2: representation-independent vector A/C instrument (design v1).

Pipeline: XML parse (all basic shapes, nested transforms, viewBox) ->
512x512 normalized polylines (adaptive flatten) -> A (one-way coverage with
exclusive GT intervals) and C (long-edge pair, 2x2 distinct gen-edge match,
end-width ratio). A and C flags are independent.

Thresholds fixed from h002 rules at 512px: angle 10 deg, tube 10 px,
projection overlap 20%, spur 5 px, width ratio 1.2, C coverage 80%/gap 10 px.

Usage:
  python3 scripts/h003_vector_ac2.py validate \
      --heldout H.jsonl --gen-dir DIR --labels ac-labels.json
"""
import argparse
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ANG = 10.0
TUBE = 10.0
PROJ = 0.20
SPUR = 5.0
RATIO = 1.2
COVER = 0.80
GAP = 10.0
FLATTEN_TOL = 0.5
VIEW = 512.0


def mat_mul(a, b):
    return (a[0]*b[0]+a[2]*b[1], a[1]*b[0]+a[3]*b[1],
            a[0]*b[2]+a[2]*b[3], a[1]*b[2]+a[3]*b[3],
            a[0]*b[4]+a[2]*b[5]+a[4], a[1]*b[4]+a[3]*b[5]+a[5])


def mat_apply(m, p):
    return (m[0]*p[0]+m[2]*p[1]+m[4], m[1]*p[0]+m[3]*p[1]+m[5])


def parse_transform(s):
    m = (1, 0, 0, 1, 0, 0)
    for name, args in re.findall(r"(\w+)\s*\(([^)]*)\)", s or ""):
        v = [float(x) for x in re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", args)]
        if not v:
            continue
        if name == "matrix" and len(v) == 6:
            t = tuple(v)
        elif name == "translate":
            t = (1, 0, 0, 1, v[0], v[1] if len(v) > 1 else 0.0)
        elif name == "scale":
            t = (v[0], 0, 0, v[1] if len(v) > 1 else v[0], 0, 0)
        elif name == "rotate":
            a = math.radians(v[0]); c, s_ = math.cos(a), math.sin(a)
            t = (c, s_, -s_, c, 0, 0)
            if len(v) == 3:
                cx, cy = v[1], v[2]
                t = mat_mul((1, 0, 0, 1, cx, cy), mat_mul(t, (1, 0, 0, 1, -cx, -cy)))
        elif name == "skewX":
            t = (1, 0, math.tan(math.radians(v[0])), 1, 0, 0)
        elif name == "skewY":
            t = (1, math.tan(math.radians(v[0])), 0, 1, 0, 0)
        else:
            continue
        m = mat_mul(m, t)
    return m


def numbers(s):
    return [float(x) for x in re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", s)]


def cubic(p0, p1, p2, p3, tol, out):
    # flatness measure: max distance of control points to chord
    dx, dy = p3[0]-p0[0], p3[1]-p0[1]
    L = math.hypot(dx, dy) or 1e-9
    def d(pt):
        return abs((pt[0]-p0[0])*dy - (pt[1]-p0[1])*dx) / L
    if max(d(p1), d(p2)) <= tol:
        out.append((p0, p3)); return
    p01 = mix(p0, p1); p12 = mix(p1, p2); p23 = mix(p2, p3)
    p012 = mix(p01, p12); p123 = mix(p12, p23); p = mix(p012, p123)
    cubic(p0, p01, p012, p, tol, out)
    cubic(p, p123, p23, p3, tol, out)


def mix(a, b, t=0.5):
    return (a[0]+(b[0]-a[0])*t, a[1]+(b[1]-a[1])*t)


def quad(p0, p1, p2, tol, out):
    c1 = mix(p0, p1, 2/3); c2 = mix(p2, p1, 2/3)
    cubic(p0, c1, c2, p2, tol, out)


def path_segments(d):
    toks = re.findall(r"[A-Za-z]|[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", d)
    out, cur, start = [], (0.0, 0.0), (0.0, 0.0)
    i, cmd, prev_ctrl = 0, None, None
    def n():
        nonlocal i
        v = float(toks[i]); i += 1
        return v
    while i < len(toks):
        t = toks[i]
        if t.isalpha():
            cmd = t; i += 1
            if cmd in "Zz":
                if cur != start:
                    out.append((cur, start))
                cur = start
            continue
        rel = cmd.islower(); c = cmd.upper()
        if c in "ML":
            x, y = n(), n()
            if rel: x, y = cur[0]+x, cur[1]+y
            if c == "M":
                start = cur = (x, y); cmd = "l" if rel else "L"
            else:
                out.append((cur, (x, y))); cur = (x, y)
        elif c == "H":
            x = n(); x = cur[0]+x if rel else x
            out.append((cur, (x, cur[1]))); cur = (x, cur[1])
        elif c == "V":
            y = n(); y = cur[1]+y if rel else y
            out.append((cur, (cur[0], y))); cur = (cur[0], y)
        elif c in "CQST":
            if c == "C":
                p1 = (n(), n()); p2 = (n(), n()); p3 = (n(), n())
                ctrl, c2 = p1, p2
            elif c == "Q":
                p1 = (n(), n()); p3 = (n(), n()); ctrl = p1; c2 = None
            elif c == "S":
                p1 = (n(), n()); p3 = (n(), n())
                ctrl = (2*cur[0]-prev_ctrl[0], 2*cur[1]-prev_ctrl[1]) if prev_ctrl else cur
                c2 = p1
            else:  # T
                p3 = (n(), n())
                ctrl = (2*cur[0]-prev_ctrl[0], 2*cur[1]-prev_ctrl[1]) if prev_ctrl else cur
                c2 = None
            if rel:
                p3 = (cur[0]+p3[0], cur[1]+p3[1])
                ctrl = (cur[0]+ctrl[0], cur[1]+ctrl[1])
                if c2: c2 = (cur[0]+c2[0], cur[1]+c2[1])
            segs = []
            if c == "C": cubic(cur, ctrl, c2, p3, FLATTEN_TOL, segs)
            else: quad(cur, ctrl, p3, FLATTEN_TOL, segs)
            out.extend(segs); prev_ctrl = ctrl; cur = p3
        else:  # A/a approximated as a line (unsupported arcs flagged upstream)
            x, y = n(), n(); n(); n(); n(); n()
            p = (cur[0]+x, cur[1]+y) if rel else (x, y)
            out.append((cur, p)); cur = p
    return out


def shape_segments(el, tag):
    g = el.attrib
    if tag == "path":
        return path_segments(g.get("d", ""))
    if tag == "line":
        return [((float(g["x1"]), float(g["y1"])), (float(g["x2"]), float(g["y2"])))]
    if tag in ("polyline", "polygon"):
        pts = numbers(g.get("points", ""))
        P = [(pts[i], pts[i+1]) for i in range(0, len(pts)-1, 2)]
        seg = [(P[i], P[i+1]) for i in range(len(P)-1)]
        if tag == "polygon" and len(P) > 2:
            seg.append((P[-1], P[0]))
        return seg
    if tag == "rect":
        x, y, w, h = (float(g.get(k, 0)) for k in ("x", "y", "width", "height"))
        return [((x, y), (x+w, y)), ((x+w, y), (x+w, y+h)),
                ((x+w, y+h), (x, y+h)), ((x, y+h), (x, y))]
    if tag in ("circle", "ellipse"):
        cx, cy = float(g.get("cx", 0)), float(g.get("cy", 0))
        rx = float(g.get("r", g.get("rx", 0))) if tag == "circle" else float(g.get("rx", 0))
        ry = float(g.get("r", g.get("ry", 0))) if tag == "circle" else float(g.get("ry", 0))
        pts = [(cx+rx*math.cos(2*math.pi*k/48), cy+ry*math.sin(2*math.pi*k/48))
               for k in range(49)]
        return [(pts[k], pts[k+1]) for k in range(48)]
    return []


def parse_svg(text):
    root = ET.fromstring(text)
    vb = root.get("viewBox")
    if vb:
        v = numbers(vb)
        s = VIEW / max(v[2], v[3]) if len(v) == 4 else 1.0
        tx = -v[0]*s + (VIEW - v[2]*s)/2
        ty = -v[1]*s + (VIEW - v[3]*s)/2
        base = (s, 0, 0, s, tx, ty)
    else:
        base = (1, 0, 0, 1, 0, 0)
    segs, paths = [], []

    def walk(node, M):
        tag = node.tag.split("}")[-1]
        fill = (node.get("fill") or "").strip().lower()
        stroke = (node.get("stroke") or "").strip().lower()
        if fill in ("white", "#fff", "#ffffff") and stroke in ("", "none"):
            return  # pure background fill (no stroke): not geometry
        M2 = mat_mul(M, parse_transform(node.get("transform")))
        if tag in ("path", "line", "polyline", "polygon", "rect", "circle", "ellipse"):
            ss = [(mat_apply(M2, a), mat_apply(M2, b)) for a, b in shape_segments(node, tag)]
            ss = [(a, b) for a, b in ss if math.dist(a, b) > 1e-6]
            if ss:
                paths.append(ss); segs.extend(ss)
        for ch in list(node):
            walk(ch, M2)

    walk(root, base)
    return segs, paths


# ---------- geometry helpers ----------
def seg_angle(a, b):
    return math.degrees(math.atan2(b[1]-a[1], b[0]-a[0]))


def ang_diff(x, y):
    d = abs((x-y+180) % 360 - 180)
    return min(d, 180-d)


def point_line_dist(p, a, b):
    dx, dy = b[0]-a[0], b[1]-a[1]
    L2 = dx*dx + dy*dy or 1e-9
    t = max(0.0, min(1.0, ((p[0]-a[0])*dx + (p[1]-a[1])*dy)/L2))
    return math.dist(p, (a[0]+t*dx, a[1]+t*dy)), t


def overlap_frac(g, t):
    # projection of g onto t's direction: interval overlap / |t|
    ta, tb = t
    dx, dy = tb[0]-ta[0], tb[1]-ta[1]
    L = math.hypot(dx, dy) or 1e-9
    def proj(p): return ((p[0]-ta[0])*dx + (p[1]-ta[1])*dy)/L
    i0, i1 = sorted((proj(g[0]), proj(g[1])))
    return max(0.0, min(i1, L) - max(i0, 0.0)) / L


def tube_max(g, t):
    return max(point_line_dist(g[0], *t)[0], point_line_dist(g[1], *t)[0],
               point_line_dist(mix(g[0], g[1]), *t)[0])


def _samples(g, k=5):
    return [mix(g[0], g[1], i/(k-1)) for i in range(k)]


def _explained(g, gt):
    ga = seg_angle(*g)
    pts = _samples(g)
    for t in gt:
        if ang_diff(ga, seg_angle(*t)) > ANG:
            continue
        if max(point_line_dist(p, *t)[0] for p in pts) <= TUBE:
            return True
    return False


def _runs(segs):
    """Merge connected near-collinear segments into straight runs."""
    # cluster endpoints (round to 2 units)
    def key(p): return (round(p[0]/2), round(p[1]/2))
    adj = {}
    for i, (a, b) in enumerate(segs):
        adj.setdefault(key(a), []).append((i, 0))
        adj.setdefault(key(b), []).append((i, 1))
    used = [False]*len(segs)
    runs = []
    for i, (a, b) in enumerate(segs):
        if used[i]:
            continue
        used[i] = True
        pts = [a, b]
        # extend forward/backward
        changed = True
        while changed:
            changed = False
            for k in (key(pts[-1]), key(pts[0])):
                for j, end in adj.get(k, []):
                    if used[j]:
                        continue
                    p, q = segs[j]
                    q = q if end == 1 else p
                    newp = q if k == key(pts[-1]) else q
                    # only accept nearly collinear extension
                    base = pts[-1] if k == key(pts[-1]) else pts[0]
                    other = pts[-2] if k == key(pts[-1]) else pts[1]
                    if ang_diff(seg_angle(other, base), seg_angle(base, newp)) > 2.0:
                        continue
                    used[j] = True
                    if k == key(pts[-1]): pts.append(newp)
                    else: pts.insert(0, newp)
                    changed = True
                    break
        runs.append(pts)
    out = []
    for pts in runs:
        # split at direction changes > 2 deg
        cur = [pts[0], pts[1]]
        for k in range(2, len(pts)):
            if ang_diff(seg_angle(cur[-2], cur[-1]), seg_angle(cur[-1], pts[k])) > 2.0:
                out.append((cur[0], cur[-1])); cur = [cur[-1], pts[k]]
            else:
                cur.append(pts[k])
        out.append((cur[0], cur[-1]))
    return out


def _line_at(p, line):
    (x0, y0), (x1, y1) = line
    dx, dy = x1-x0, y1-y0
    L = math.hypot(dx, dy) or 1e-9
    return (x0 + dx*((p[0]-x0)*dx + (p[1]-y0)*dy)/L**2,
            y0 + dy*((p[0]-x0)*dx + (p[1]-y0)*dy)/L**2)


def _dist_to_line(p, line):
    a, b = line
    dx, dy = b[0]-a[0], b[1]-a[1]
    L = math.hypot(dx, dy) or 1e-9
    return abs((p[0]-a[0])*dy - (p[1]-a[1])*dx)/L


def _align_translation(gt, gen):
    """Estimate a global translation (median nearest-point offset) and apply it.
    Absorbs B-class drift without tuning thresholds."""
    import statistics
    offs = []
    for a, b in gen:
        mid = mix(a, b)
        best = None
        for t in gt:
            d, _ = point_line_dist(mid, *t)
            if best is None or d < best[0]:
                best = (d, t)
        if best is None:
            continue
        d, t = best
        # nearest point on t
        dx, dy = t[1][0]-t[0][0], t[1][1]-t[0][1]
        L2 = dx*dx + dy*dy or 1e-9
        u = max(0.0, min(1.0, ((mid[0]-t[0][0])*dx + (mid[1]-t[0][1])*dy)/L2))
        q = (t[0][0]+u*dx, t[0][1]+u*dy)
        if d <= 15.0:
            offs.append((q[0]-mid[0], q[1]-mid[1]))
    if len(offs) < 3:
        return 0.0, 0.0
    return (statistics.median(o[0] for o in offs),
            statistics.median(o[1] for o in offs))


def ac_flags(gt_svg, gen_svg):
    gt, _ = parse_svg(gt_svg)
    gen, gpaths = parse_svg(gen_svg)
    dx, dy = _align_translation(gt, gen)

    def shift(seg):
        return ((seg[0][0]+dx, seg[0][1]+dy), (seg[1][0]+dx, seg[1][1]+dy))
    gen = [shift(g) for g in gen]
    gpaths = [[shift(g) for g in path] for path in gpaths]

    gt_runs = _runs(gt)
    gen_runs = _runs(gen)
    # ---- C: any long near-parallel GT run pair; two distinct gen runs ----
    diag = 724.0
    longs = [r for r in gt_runs if math.dist(*r) >= max(5.0, 0.1*diag)]

    def cov(gt_, g_):
        ta, tb = gt_; ga, gb = g_
        dx, dy = tb[0]-ta[0], tb[1]-ta[1]
        L = math.hypot(dx, dy) or 1e-9
        def pr(q): return ((q[0]-ta[0])*dx + (q[1]-ta[1])*dy)/L
        lo, hi = sorted((pr(ga), pr(gb)))
        return max(0.0, min(hi, L)-max(lo, 0.0))/L

    c_flag = False
    max_ratio = 0.0
    for i in range(len(longs)):
        for j in range(i+1, len(longs)):
            t1, t2 = longs[i], longs[j]
            if ang_diff(seg_angle(*t1), seg_angle(*t2)) > 3.0:
                continue
            c1 = [g for g in gen_runs
                  if ang_diff(seg_angle(*g), seg_angle(*t1)) <= ANG
                  and cov(t1, g) >= COVER]
            c2 = [g for g in gen_runs
                  if ang_diff(seg_angle(*g), seg_angle(*t2)) <= ANG
                  and cov(t2, g) >= COVER]
            for g1 in c1:
                for g2 in c2:
                    if g1 == g2:
                        continue
                    # the two matched gen edges must themselves be near-parallel;
                    # intersecting lines are a wrong pair, not a wedge
                    if ang_diff(seg_angle(*g1), seg_angle(*g2)) > ANG:
                        continue
                    ws = []
                    ok = True
                    for p in (t1[0], t1[1]):
                        if _dist_to_line(p, g1) > 100 or _dist_to_line(p, g2) > 100:
                            ok = False; break
                        q = _line_at(p, g1)
                        ws.append(_dist_to_line(q, g2))
                    if not ok:
                        continue
                    lo, hi = sorted(ws)
                    r = hi / max(lo, 1e-6) if lo > 0 else float("inf")
                    max_ratio = max(max_ratio, r if r != float("inf") else 99.0)
                    if lo <= 1e-6 or hi >= RATIO * max(lo, 1e-6):
                        c_flag = True
    # ---- A: gen segments explained iff a GT segment stays within TUBE ----
    extra_by_path = []
    for path in gpaths:
        extra = sum(math.dist(*g) for g in path
                    if math.dist(*g) >= SPUR and not _explained(g, gt))
        extra_by_path.append(extra)
    a_flag = bool(extra_by_path) and max(extra_by_path) >= SPUR
    return {"A": a_flag, "C": c_flag,
            "extra_max": round(max(extra_by_path or [0]), 1),
            "C_ratio": round(max_ratio, 2)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["validate"])
    ap.add_argument("--heldout", required=True)
    ap.add_argument("--gen-dir", required=True)
    ap.add_argument("--labels", required=True)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    gt = {}
    for line in open(a.heldout):
        if line.strip():
            r = json.loads(line)
            gt[Path(r["image"]).stem.split("_")[0]] = r["target"]
    labels = json.load(open(a.labels))["labels"]
    rows, agree, n, c_recall, c_total = [], 0, 0, 0, 0
    for part, gsvg in sorted(gt.items()):
        gf = Path(a.gen_dir) / f"{part}_gen.svg"
        if not gf.exists():
            continue
        f = ac_flags(gsvg, gf.read_text())
        truth = labels.get(part, {}).get("tags", [])
        t_ac = ("A" in truth) or ("C" in truth)
        v_ac = f["A"] or f["C"]
        n += 1
        agree += int(t_ac == v_ac)
        if "C" in truth:
            c_total += 1
            c_recall += int(f["C"])
        rows.append({"part": part, **f, "truth": truth, "match": t_ac == v_ac})
    out = {"n": n, "agree": agree, "rate": round(agree/n, 4),
           "c_recall": f"{c_recall}/{c_total}", "rows": rows}
    print(json.dumps({k: out[k] for k in ("n", "agree", "rate", "c_recall")}))
    if a.out:
        Path(a.out).write_text(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
