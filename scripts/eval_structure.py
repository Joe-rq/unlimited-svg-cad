#!/usr/bin/env python3
"""h008 (#26): structure anomaly detector on top of eval_vector_metrics.

Read-only reuse of the frozen eval_vector_metrics parser (that file is bound
by the h005 freeze manifest and is never edited). Emits per-image JSON with
locatable issues for the h007 overlay: issue type, element id / document
index, position, measured value, threshold, and not-evaluable states.

Checks (all tolerances in 512-px normalised space, same frame as
eval_vector_metrics):
  * duplicate_segments — same duplicate-ink definition as the frozen metric
    (collinear clustering, GROUP_OFF_EPS / ANG_EPS / OVERLAP_EPS); localized
    to overlap regions with element provenance. Ratio denominator = total
    segment length.
  * contour closure — an open subpath whose endpoints coincide within PT_EPS
    but lack a structural close marker is `open_contour_not_closed`; an open
    subpath whose endpoints are within (PT_EPS, GAP_WINDOW_PX] of each other
    is a `contour_gap` (likely accidental gap). Endpoints farther apart are
    an intentional open contour (no issue). Denominator = subpaths.
  * endpoint connectivity — an open endpoint whose own outward direction
    continues to another open endpoint within (PT_EPS, GAP_WINDOW_PX] is a
    broken collinear join (`endpoint_gap`; endpoints are clustered within
    PT_EPS into join nodes first; unrelated nearby endpoints are ignored);
    an open endpoint whose outward extension (<= GAP_WINDOW_PX) hits another
    segment's interior is `endpoint_off_segment` (wrong join / short
    T-junction). Denominator = open endpoints.
  * circle / arc — contiguous runs of >= ARC_MIN_SEGMENTS segments that fit
    a circle (Kasa least squares) within max(ARC_DETECT_ABS_PX,
    ARC_DETECT_REL * radius) and sweep >= ARC_MIN_SPAN_DEG are recognised as
    arcs/circles; max radial deviation of the flattened chord geometry above
    max(ARC_RADIAL_TOL_PX, ARC_RADIAL_TOL_REL * radius) flags
    `arc_distorted`. A `<circle>` whose cumulative transform is anisotropic
    beyond CIRCLE_ANISOTROPY_TOL also flags it. Explicit `<circle>` /
    `<ellipse>` elements are evaluated as primitives, not as segment runs.

Usage:
  python scripts/eval_structure.py --svg file.svg
  python scripts/eval_structure.py --svg-dir dir --out report.json
  python scripts/eval_structure.py --data confirm36.jsonl --out report.json
"""
import argparse
import hashlib
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from h003_vector_ac2 import mat_apply, mat_mul, parse_transform  # noqa: E402
import eval_vector_metrics as evm  # noqa: E402

SCHEMA = "usvg-structure-v1"
GAP_WINDOW_PX = 4.0
JOIN_ALIGN_DEG = 20.0
ARC_MIN_SEGMENTS = 4
ARC_MIN_SPAN_DEG = 30.0
ARC_RADIAL_TOL_PX = 1.0
ARC_RADIAL_TOL_REL = 0.02
ARC_VERTEX_TOL_PX = 0.5
ARC_VERTEX_TOL_REL = 0.0  # vertices must sit on the circle within flatten noise
ARC_DETECT_ABS_PX = 1.0
ARC_DETECT_REL = 0.10
ARC_MIN_RADIUS_PX = 2.0
ARC_MAX_RADIUS_PX = 5000.0
ARC_MAX_WINDOW_SEGS = 96
CIRCLE_ANISOTROPY_TOL = 1.02
METRIC_NAMES = ("duplicate_segments", "contour_closure",
                "endpoint_connectivity", "circle_arc")


def _sha_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _r(value, nd=4):
    return None if value is None else round(float(value), nd)


def _issue(itype, message, position, measure, threshold, element=None,
           elements=None, subpaths=None, severity="warning"):
    return {
        "type": itype,
        "severity": severity,
        "message": message,
        "element": element,
        "elements": elements if elements is not None else (
            [element] if element else []),
        "subpaths": subpaths or [],
        "position": [_r(position[0]), _r(position[1])],
        "measure": measure,
        "threshold": threshold,
    }


# ------------------------------------------------------------------ parsing

def _parse_document(text):
    """Provenance-aware walk mirroring eval_vector_metrics._parse_svg_safe."""
    root = ET.fromstring(text)
    base = evm._base_transform(root)
    if base is None:
        raise ValueError("invalid viewBox/width/height")
    ids = {}
    for el in root.iter():
        eid = el.get("id")
        if eid:
            ids[eid] = el
    geom_nodes = [el for el in root.iter() if evm._svg_tag(el) in evm.GEOM_TAGS]
    geom_index = {id(el): i for i, el in enumerate(geom_nodes)}
    subpaths = []
    primitives = {"circle": 0, "ellipse": 0, "arc_cmd": 0}
    circle_prims = []
    parse_failed = 0

    def add(prov, segs, closed):
        subpaths.append({"element": prov, "subpath_index": len(subpaths),
                         "closed": bool(closed), "segs": list(segs)})

    def walk(node, M, hidden_vis=False, stack=(), depth=0,
             expand_symbol=False):
        nonlocal parse_failed
        tag = evm._svg_tag(node)
        if tag is None or evm._display_none(node):
            return
        hidden_vis = evm._visibility_state(node, hidden_vis)
        if tag in evm.DEF_CONTAINER_TAGS:
            return
        if tag in evm.UNMAPPABLE_TAGS:
            return
        if tag in evm.GEOM_TAGS:
            if hidden_vis or evm._is_background(node) or evm._zero_paint(node):
                return
            M2 = mat_mul(M, parse_transform(node.get("transform")))
            prov = {"index": geom_index.get(id(node)),
                    "id": node.get("id"), "tag": tag}
            try:
                if tag == "path":
                    _, subs = evm._path_struct(node.get("d", ""), M2)
                    primitives["arc_cmd"] += len(
                        re.findall(r"[Aa]", node.get("d", "")))
                    for sp in subs:
                        add(prov, sp["segs"], sp["closed"])
                else:
                    ss = evm._shape_segments(node, tag, M2)
                    if tag in ("circle", "ellipse"):
                        primitives[tag] += 1
                    if tag == "circle":
                        cx = evm._px(node.get("cx"), 0.0) or 0.0
                        cy = evm._px(node.get("cy"), 0.0) or 0.0
                        r = evm._px(node.get("r"), 0.0) or 0.0
                        if r > 0:
                            circle_prims.append(
                                (prov, mat_apply(M2, (cx, cy)), r, M2))
                    if ss:
                        add(prov, ss, tag in ("polygon", "rect",
                                              "circle", "ellipse"))
            except (ValueError, IndexError):
                parse_failed += 1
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
    return {"subpaths": subpaths, "primitives": primitives,
            "circle_prims": circle_prims, "parse_failed": parse_failed,
            "n_geom_elements": len(geom_nodes)}


def _clean_segs(sp):
    return [(a, b) for a, b in sp["segs"] if evm._dist(a, b) > 1e-9]


# --------------------------------------------------------------- duplicates

def _duplicate_details(subpaths):
    items = []
    total_all = 0.0
    for sp_i, sp in enumerate(subpaths):
        for si, (a, b) in enumerate(sp["segs"]):
            length = evm._dist(a, b)
            if length <= 1e-9:
                continue
            total_all += length
            ux = (b[0] - a[0]) / length
            uy = (b[1] - a[1]) / length
            if ux < -1e-12 or (abs(ux) <= 1e-12 and uy < 0):
                ux, uy = -ux, -uy
            theta = math.degrees(math.atan2(uy, ux))
            off = -uy * a[0] + ux * a[1]
            ta = ux * a[0] + uy * a[1]
            tb = ux * b[0] + uy * b[1]
            items.append({"a": a, "b": b, "theta": theta, "off": off,
                          "lo": min(ta, tb), "hi": max(ta, tb),
                          "len": length, "ux": ux, "uy": uy,
                          "subpath": sp_i, "seg": si})
    items.sort(key=lambda it: (it["theta"], it["off"], it["lo"], it["hi"],
                               it["len"]))
    clusters = []
    for it in items:
        for g in clusters:
            ref = g["ref"]
            if (evm._angle_diff(it["theta"], ref["theta"]) <= evm.ANG_EPS
                    and evm._same_line_pair(it, ref)):
                g["members"].append(it)
                break
        else:
            clusters.append({"ref": it, "members": [it]})

    dup_total = 0.0
    groups = []
    for g in clusters:
        members = g["members"]
        ux, uy = g["ref"]["ux"], g["ref"]["uy"]
        off = g["ref"]["off"]
        ivs = []
        for m in members:
            ta = ux * m["a"][0] + uy * m["a"][1]
            tb = ux * m["b"][0] + uy * m["b"][1]
            ivs.append((min(ta, tb), max(ta, tb), m))
        bounds = sorted({x for lo, hi, _ in ivs for x in (lo, hi)})
        cluster_dup = 0.0
        covered = []
        for k in range(len(bounds) - 1):
            lo, hi = bounds[k], bounds[k + 1]
            span = hi - lo
            if span <= 1e-12:
                continue
            mid = (lo + hi) / 2.0
            covering = [m for l, h, m in ivs if l <= mid <= h]
            if len(covering) < 2:
                continue
            clique = evm._max_clique_size(covering)
            if clique >= 2:
                cluster_dup += (clique - 1) * span
                covered.append((lo, hi))
        if cluster_dup < evm.OVERLAP_EPS:
            continue
        dup_total += cluster_dup
        # merge covered intervals into contiguous overlap regions
        regions = []
        for lo, hi in sorted(covered):
            if regions and lo <= regions[-1][1] + 1e-9:
                regions[-1][1] = max(regions[-1][1], hi)
            else:
                regions.append([lo, hi])
        qx, qy = -uy * off, ux * off  # closest point on line to origin
        positions = []
        for lo, hi in regions:
            t = (lo + hi) / 2.0
            positions.append([qx + t * ux, qy + t * uy])
        members_el = []
        seen_el = set()
        for m in members:
            ref = subpaths[m["subpath"]]["element"]
            key = ref["index"]
            if key not in seen_el:
                seen_el.add(key)
                members_el.append(ref)
        groups.append({
            "dup_len": cluster_dup, "positions": positions,
            "elements": members_el,
            "subpaths": sorted({m["subpath"] for m in members}),
            "n_segments": len(members),
        })
    return dup_total, total_all, groups


# ------------------------------------------------------------- connectivity

def _closure_and_connectivity(subpaths):
    issues = []
    open_endpoints = []  # dict(point, outward unit dir, subpath, seg, element)
    n_closed = n_open = n_intentional = n_gap = n_unclosed = 0
    all_segs = []  # (sp_i, seg_i, a, b, element)
    for sp in subpaths:
        segs = _clean_segs(sp)
        if not segs:
            continue
        sp_i = sp["subpath_index"]
        el = sp["element"]
        for si, (a, b) in enumerate(segs):
            all_segs.append((sp_i, si, a, b, el))
        if sp["closed"]:
            n_closed += 1
            continue
        n_open += 1
        start, end = segs[0][0], segs[-1][1]
        gap = evm._dist(start, end)
        midpoint = ((start[0] + end[0]) / 2.0, (start[1] + end[1]) / 2.0)
        if gap <= evm.PT_EPS:
            n_unclosed += 1
            issues.append(_issue(
                "open_contour_not_closed",
                f"open contour endpoints coincide (gap {gap:.3f} px) "
                f"without a close marker",
                midpoint, {"gap_px": _r(gap)},
                {"pt_eps_px": evm.PT_EPS}, element=el, subpaths=[sp_i],
                severity="info"))
        elif gap <= GAP_WINDOW_PX:
            n_gap += 1
            issues.append(_issue(
                "contour_gap",
                f"open contour nearly closes (gap {gap:.3f} px <= "
                f"{GAP_WINDOW_PX} px)",
                midpoint, {"gap_px": _r(gap)},
                {"gap_window_px": GAP_WINDOW_PX, "pt_eps_px": evm.PT_EPS},
                element=el, subpaths=[sp_i]))
        else:
            n_intentional += 1

        def outward(p, adj):
            d = evm._dist(p, adj)
            return ((p[0] - adj[0]) / d, (p[1] - adj[1]) / d)

        open_endpoints.append({
            "p": start, "dir": outward(start, segs[0][1]),
            "sp": sp_i, "seg": 0, "el": el})
        open_endpoints.append({
            "p": end, "dir": outward(end, segs[-1][0]),
            "sp": sp_i, "seg": len(segs) - 1, "el": el})

    # cluster open endpoints within PT_EPS into single join nodes
    nodes = []
    for ep in open_endpoints:
        node = None
        for nd in nodes:
            if evm._dist(nd["p"], ep["p"]) <= evm.PT_EPS:
                node = nd
                break
        if node is None:
            node = {"pts": [], "members": [], "p": ep["p"]}
            nodes.append(node)
        node["pts"].append(ep["p"])
        node["members"].append(ep)
        n = len(node["pts"])
        node["p"] = (sum(p[0] for p in node["pts"]) / n,
                     sum(p[1] for p in node["pts"]) / n)

    cos_align = math.cos(math.radians(JOIN_ALIGN_DEG))

    def points_to(dirs, target, source):
        d = evm._dist(source, target)
        if d <= 1e-12:
            return True
        gx, gy = (target[0] - source[0]) / d, (target[1] - source[1]) / d
        return any(ux * gx + uy * gy >= cos_align for ux, uy in dirs)

    # endpoint-to-endpoint gap: broken collinear continuation only (both
    # sides' outward direction must point at the other node), which keeps
    # dense drawings (e.g. text outlines) from pairing unrelated endpoints
    cell = max(GAP_WINDOW_PX, 1e-6)
    grid = {}
    for idx, nd in enumerate(nodes):
        key = (math.floor(nd["p"][0] / cell),
               math.floor(nd["p"][1] / cell))
        grid.setdefault(key, []).append(idx)
    n_endpoint_gap = 0
    for i, A in enumerate(nodes):
        kx, ky = math.floor(A["p"][0] / cell), math.floor(A["p"][1] / cell)
        dirs_a = [m["dir"] for m in A["members"]]
        sps_a = {m["sp"] for m in A["members"]}
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for j in grid.get((kx + dx, ky + dy), []):
                    if j <= i:
                        continue
                    B = nodes[j]
                    gap = evm._dist(A["p"], B["p"])
                    if not (evm.PT_EPS < gap <= GAP_WINDOW_PX):
                        continue
                    sps_b = {m["sp"] for m in B["members"]}
                    if len(sps_a | sps_b) == 1:
                        continue  # same subpath pair: closure check owns it
                    dirs_b = [m["dir"] for m in B["members"]]
                    if not (points_to(dirs_a, B["p"], A["p"])
                            and points_to(dirs_b, A["p"], B["p"])):
                        continue
                    n_endpoint_gap += 1
                    els = []
                    seen = set()
                    for m in A["members"] + B["members"]:
                        key = m["el"]["index"]
                        if key not in seen:
                            seen.add(key)
                            els.append(m["el"])
                    issues.append(_issue(
                        "endpoint_gap",
                        f"collinear open endpoints are {gap:.3f} px apart "
                        f"(<= {GAP_WINDOW_PX} px)",
                        ((A["p"][0] + B["p"][0]) / 2.0,
                         (A["p"][1] + B["p"][1]) / 2.0),
                        {"gap_px": _r(gap)},
                        {"gap_window_px": GAP_WINDOW_PX,
                         "pt_eps_px": evm.PT_EPS,
                         "join_align_deg": JOIN_ALIGN_DEG},
                        element=els[0], elements=els,
                        subpaths=sorted(sps_a | sps_b)))

    # endpoint stopping short of another segment: extend the endpoint's own
    # outward direction up to GAP_WINDOW_PX; hitting a segment interior means
    # the join should have landed on that segment (T-junction gap)
    def ray_hit(p, u, a, b, max_t):
        vx, vy = b[0] - a[0], b[1] - a[1]
        den = u[0] * vy - u[1] * vx
        if abs(den) < 1e-12:
            return None
        wx, wy = a[0] - p[0], a[1] - p[1]
        t = (wx * vy - wy * vx) / den
        s = (wx * u[1] - wy * u[0]) / den
        if 0.0 < t <= max_t and 0.0 <= s <= 1.0:
            return t
        return None

    n_off_segment = 0
    for nd in nodes:
        best = None
        for ep in nd["members"]:
            p, u = ep["p"], ep["dir"]
            for sp_j, si, a, b, el2 in all_segs:
                if sp_j == ep["sp"] and si == ep["seg"]:
                    continue
                t = ray_hit(p, u, a, b, GAP_WINDOW_PX)
                if t is None or t <= evm.PT_EPS:
                    continue
                hitp = (p[0] + t * u[0], p[1] + t * u[1])
                if evm._dist(hitp, a) <= evm.PT_EPS or \
                        evm._dist(hitp, b) <= evm.PT_EPS:
                    continue  # lands on a segment endpoint: endpoint pair
                if best is None or t < best[0]:
                    best = (t, hitp, ep, sp_j, el2)
        if best is not None:
            t, hitp, ep, sp_j, el2 = best
            n_off_segment += 1
            issues.append(_issue(
                "endpoint_off_segment",
                f"open endpoint extension of {t:.3f} px hits another "
                f"segment interior (<= {GAP_WINDOW_PX} px)",
                hitp, {"extension_px": _r(t)},
                {"gap_window_px": GAP_WINDOW_PX, "pt_eps_px": evm.PT_EPS},
                element=ep["el"], elements=[ep["el"], el2],
                subpaths=sorted({ep["sp"], sp_j})))

    closure_metric = {
        "status": "ok",
        "denominator": len([sp for sp in subpaths if _clean_segs(sp)]),
        "n_closed": n_closed, "n_open": n_open,
        "n_intentional_open": n_intentional,
        "n_contour_gap": n_gap, "n_open_not_closed": n_unclosed,
    }
    if len(open_endpoints) == 0:
        conn_metric = {"status": "not_applicable",
                       "reason": "no_open_endpoints",
                       "denominator": 0, "n_endpoint_gap": 0,
                       "n_off_segment": 0}
    else:
        conn_metric = {
            "status": "ok", "denominator": len(open_endpoints),
            "n_join_nodes": len(nodes),
            "n_endpoint_gap": n_endpoint_gap,
            "n_off_segment": n_off_segment}
    return issues, closure_metric, conn_metric


# ------------------------------------------------------------- circle / arc

def _fit_circle(points):
    import numpy as np
    pts = np.asarray(points, dtype=float)
    x, y = pts[:, 0], pts[:, 1]
    A = np.column_stack([x, y, np.ones_like(x)])
    b = -(x * x + y * y)
    try:
        sol, *_ = np.linalg.lstsq(A, b, rcond=None)
    except Exception:
        return None
    d, e, f = float(sol[0]), float(sol[1]), float(sol[2])
    cx, cy = -d / 2.0, -e / 2.0
    r2 = cx * cx + cy * cy - f
    if not math.isfinite(r2) or r2 <= 0:
        return None
    return (cx, cy), math.sqrt(r2)


def _angle_wrap(rad):
    while rad <= -math.pi:
        rad += 2 * math.pi
    while rad > math.pi:
        rad -= 2 * math.pi
    return rad


def _check_arc_run(verts, segs):
    """Fit a circle to a vertex run and measure chord deviation."""
    n = len(verts)
    if n < ARC_MIN_SEGMENTS + 1:
        return None
    if n > 33:
        step = (n - 1) / 32.0
        sample = [verts[int(round(k * step))] for k in range(33)]
    else:
        sample = verts
    fit = _fit_circle(sample)
    if fit is None:
        return None
    (cx, cy), radius = fit
    if not (ARC_MIN_RADIUS_PX <= radius <= ARC_MAX_RADIUS_PX):
        return None
    angles = [math.atan2(p[1] - cy, p[0] - cx) for p in verts]
    sweep = 0.0
    sum_abs = 0.0
    for a, b in zip(angles, angles[1:]):
        d = _angle_wrap(b - a)
        sweep += d
        sum_abs += abs(d)
    if sum_abs <= 1e-9:
        return None
    consistency = abs(sweep) / sum_abs
    if consistency < 0.95:
        return None
    sweep_deg = abs(math.degrees(sweep))
    vertex_dev = max(abs(evm._dist(p, (cx, cy)) - radius) for p in verts)
    max_dev = 0.0
    for a, b in segs:
        for t in (0.0, 0.25, 0.5, 0.75, 1.0):
            if t == 0.0:
                p = a
            elif t == 1.0:
                p = b
            else:
                p = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
            max_dev = max(max_dev, abs(evm._dist(p, (cx, cy)) - radius))
    return {"center": (cx, cy), "radius": radius, "sweep_deg": sweep_deg,
            "vertex_dev": vertex_dev, "max_dev": max_dev,
            "vertex_tol": max(ARC_VERTEX_TOL_PX,
                              ARC_VERTEX_TOL_REL * radius),
            "detect_tol": max(ARC_DETECT_ABS_PX,
                              ARC_DETECT_REL * radius),
            "n_segments": len(segs),
            "closed_loop": evm._dist(verts[0], verts[-1]) <= evm.PT_EPS}


def _subpath_arcs(sp):
    segs_all = sp["segs"]
    kept_idx = [i for i, (a, b) in enumerate(segs_all)
                if evm._dist(a, b) > 1e-9]
    if len(kept_idx) < ARC_MIN_SEGMENTS:
        return []
    segs = [segs_all[i] for i in kept_idx]
    n = len(segs)
    verts = [segs[0][0]]
    for a, b in segs:
        if evm._dist(verts[-1], a) > 1e-9:
            verts.append(a)  # disconnected piece inside a subpath
        verts.append(b)
    # work on the contiguous chain only if counts match; otherwise per chain
    chains = []
    cur = [segs[0]]
    for a, b in segs[1:]:
        if evm._dist(cur[-1][1], a) <= 1e-9:
            cur.append((a, b))
        else:
            chains.append(cur)
            cur = [(a, b)]
    chains.append(cur)
    found = []
    for chain in chains:
        if len(chain) < ARC_MIN_SEGMENTS:
            continue
        cverts = [chain[0][0]] + [b for _, b in chain]
        m = len(chain)
        # local curvature pre-gate: a straight run cannot start an arc
        dirs = [((b[0] - a[0]) / max(evm._dist(a, b), 1e-9),
                 (b[1] - a[1]) / max(evm._dist(a, b), 1e-9))
                for a, b in chain]

        def turn(i):
            # angle between segment i and i+1 in degrees
            ax, ay = dirs[i]
            bx, by = dirs[i + 1]
            dot = max(-1.0, min(1.0, ax * bx + ay * by))
            return math.degrees(math.acos(dot))

        i = 0
        while i <= m - ARC_MIN_SEGMENTS:
            if i + 2 < m and turn(i) < 0.5 and turn(i + 1) < 0.5:
                i += 1
                continue
            best = None
            max_j = min(m, i + ARC_MAX_WINDOW_SEGS)
            j = i + ARC_MIN_SEGMENTS - 1
            while j < max_j:
                res = _check_arc_run(cverts[i:j + 2], chain[i:j + 1])
                if res is not None and \
                        res["vertex_dev"] <= res["vertex_tol"] and \
                        res["max_dev"] <= res["detect_tol"] and \
                        res["sweep_deg"] >= ARC_MIN_SPAN_DEG:
                    best = (j, res)
                    j += 1
                    continue
                if best is not None:
                    break
                j += 1
            if best is not None:
                j, res = best
                res["verts"] = cverts[i:j + 2]
                found.append(res)
                i = j + 1
            else:
                i += 1
    return found


def _anisotropy(M):
    a, b, c, d = M[0], M[1], M[2], M[3]
    trace = a * a + b * b + c * c + d * d
    det = abs(a * d - b * c)
    disc = max(trace * trace - 4.0 * det * det, 0.0)
    s1 = math.sqrt(max((trace + math.sqrt(disc)) / 2.0, 0.0))
    s2 = math.sqrt(max((trace - math.sqrt(disc)) / 2.0, 0.0))
    if s2 <= 1e-12:
        return None
    return s1 / s2


def _circle_arc(subpaths, primitives, circle_prims):
    issues = []
    recognized = []
    n_distorted = 0
    for sp in subpaths:
        # explicit <circle>/<ellipse> are evaluated as primitives below;
        # local slices of an ellipse can fit a circle by accident
        if sp["element"]["tag"] in ("circle", "ellipse"):
            continue
        for run in _subpath_arcs(sp):
            run["element"] = sp["element"]
            run["subpath"] = sp["subpath_index"]
            recognized.append(run)
            radial_tol = max(ARC_RADIAL_TOL_PX,
                             ARC_RADIAL_TOL_REL * run["radius"])
            if run["max_dev"] > radial_tol:
                n_distorted += 1
                verts = run["verts"]
                pos = verts[len(verts) // 2]
                issues.append(_issue(
                    "arc_distorted",
                    f"arc/circle run of {run['n_segments']} segments "
                    f"(radius {run['radius']:.2f} px, sweep "
                    f"{run['sweep_deg']:.1f} deg) deviates "
                    f"{run['max_dev']:.3f} px from the fitted circle",
                    pos,
                    {"max_radial_deviation_px": _r(run["max_dev"]),
                     "vertex_deviation_px": _r(run["vertex_dev"]),
                     "radius_px": _r(run["radius"]),
                     "sweep_deg": _r(run["sweep_deg"], 2),
                     "n_segments": run["n_segments"]},
                    {"radial_tol_px": _r(radial_tol),
                     "radial_tol_floor_px": ARC_RADIAL_TOL_PX,
                     "radial_tol_rel": ARC_RADIAL_TOL_REL,
                     "vertex_tol_px": _r(run["vertex_tol"]),
                     "detect_tol_px": _r(run["detect_tol"])},
                    element=sp["element"], subpaths=[sp["subpath_index"]]))
    for prov, center, radius, M2 in circle_prims:
        aniso = _anisotropy(M2)
        if aniso is not None and aniso > CIRCLE_ANISOTROPY_TOL:
            n_distorted += 1
            issues.append(_issue(
                "arc_distorted",
                f"circle radius {radius:.2f} px is transformed with "
                f"anisotropy {aniso:.4f} (rendered as an ellipse)",
                center,
                {"anisotropy": _r(aniso, 6),
                 "radius_px": _r(radius)},
                {"anisotropy_tol": CIRCLE_ANISOTROPY_TOL},
                element=prov))
    max_dev = max((r["max_dev"] for r in recognized), default=None)
    n_arcs = sum(1 for r in recognized if not r["closed_loop"])
    n_loops = len(recognized) - n_arcs + len(circle_prims)
    has_circular = bool(recognized) or bool(circle_prims) or \
        primitives.get("circle", 0) + primitives.get("ellipse", 0) + \
        primitives.get("arc_cmd", 0) > 0
    if has_circular:
        metric = {"status": "ok",
                  "n_recognized": len(recognized) + len(circle_prims),
                  "n_black_arcs": n_arcs, "n_closed_loops": n_loops,
                  "n_distorted": n_distorted,
                  "max_radial_deviation_px": _r(max_dev),
                  "primitives": dict(primitives)}
    else:
        metric = {"status": "not_evaluable",
                  "reason": "no_circular_geometry",
                  "n_recognized": 0, "n_distorted": 0,
                  "primitives": dict(primitives)}
    return issues, metric


# ------------------------------------------------------------------ top

def _sort_key(issue):
    pos = issue.get("position") or [0, 0]
    m = issue.get("measure") or {}
    return (issue["type"], pos[1], pos[0],
            json.dumps(m, sort_keys=True),
            json.dumps(issue.get("elements"), sort_keys=True))


def _thresholds():
    return {
        "point_px": evm.PT_EPS,
        "angle_deg": evm.ANG_EPS,
        "group_offset_px": evm.GROUP_OFF_EPS,
        "overlap_px": evm.OVERLAP_EPS,
        "gap_window_px": GAP_WINDOW_PX,
        "join_align_deg": JOIN_ALIGN_DEG,
        "arc_radial_tol_px": ARC_RADIAL_TOL_PX,
        "arc_radial_tol_rel": ARC_RADIAL_TOL_REL,
        "arc_vertex_tol_px": ARC_VERTEX_TOL_PX,
        "arc_vertex_tol_rel": ARC_VERTEX_TOL_REL,
        "arc_detect_abs_px": ARC_DETECT_ABS_PX,
        "arc_detect_rel": ARC_DETECT_REL,
        "arc_min_segments": ARC_MIN_SEGMENTS,
        "arc_min_span_deg": ARC_MIN_SPAN_DEG,
        "circle_anisotropy_tol": CIRCLE_ANISOTROPY_TOL,
    }


def _not_evaluable(report, reason):
    report["evaluable"] = False
    report["not_evaluable_reason"] = reason
    report["metrics"] = {name: {"status": "not_evaluable", "reason": reason}
                         for name in METRIC_NAMES}
    report["issues"] = []
    report["summary"] = {"n_issues": 0, "by_type": {}, "by_severity": {}}


def evaluate_svg(text, name=None):
    report = {
        "schema": SCHEMA,
        "coordinate_space": "512px normalised (eval_vector_metrics frame; "
                            "origin top-left, y down)",
        "input": {"name": name, "sha256": _sha_text(text)},
        "evaluable": True,
        "not_evaluable_reason": None,
        "parse_error": None,
        "thresholds": _thresholds(),
        "geometry": None,
        "metrics": {},
        "issues": [],
        "summary": {"n_issues": 0, "by_type": {}},
    }
    try:
        doc = _parse_document(text)
    except ET.ParseError as exc:
        report["parse_error"] = str(exc)
        _not_evaluable(report, "xml_parse_error")
        return report
    except ValueError as exc:
        report["parse_error"] = str(exc)
        _not_evaluable(report, "invalid_viewbox")
        return report

    subpaths = doc["subpaths"]
    if not any(_clean_segs(sp) for sp in subpaths):
        report["geometry"] = {"n_elements": doc["n_geom_elements"],
                              "n_subpaths": len(subpaths),
                              "n_segments": 0, "seg_total_len": 0.0,
                              "n_parse_failed": doc["parse_failed"]}
        _not_evaluable(report, "no_visible_geometry")
        return report

    issues = []
    dup_len, total_len, groups = _duplicate_details(subpaths)
    for g in groups:
        positions = g["positions"]
        pos = positions[0]
        issues.append(_issue(
            "duplicate_segments",
            f"duplicate ink: {g['dup_len']:.2f} px over {g['n_segments']} "
            f"segments",
            pos,
            {"duplicate_length_px": _r(g["dup_len"]),
             "total_length_px": _r(total_len),
             "ratio": _r(g["dup_len"] / total_len, 6)
             if total_len > 1e-9 else None,
             "n_segments": g["n_segments"],
             "positions": [[_r(p[0]), _r(p[1])] for p in positions]},
            {"overlap_px": evm.OVERLAP_EPS,
             "group_offset_px": evm.GROUP_OFF_EPS,
             "angle_deg": evm.ANG_EPS},
            element=g["elements"][0], elements=g["elements"],
            subpaths=g["subpaths"]))
    dup_metric = {
        "status": "ok",
        "dup_len": _r(dup_len), "total_len": _r(total_len),
        "ratio": _r(dup_len / total_len, 6) if total_len > 1e-9 else None,
        "denominator": "total segment length (512-px normalised)",
    }
    issues_c, closure_metric, conn_metric = _closure_and_connectivity(subpaths)
    issues.extend(issues_c)
    issues_a, arc_metric = _circle_arc(
        subpaths, doc["primitives"], doc["circle_prims"])
    issues.extend(issues_a)

    issues.sort(key=_sort_key)
    by_type = {}
    by_severity = {}
    for issue in issues:
        by_type[issue["type"]] = by_type.get(issue["type"], 0) + 1
        sev = issue.get("severity", "warning")
        by_severity[sev] = by_severity.get(sev, 0) + 1
    n_segments = sum(len(_clean_segs(sp)) for sp in subpaths)
    report["geometry"] = {
        "n_elements": doc["n_geom_elements"],
        "n_subpaths": len(subpaths),
        "n_segments": n_segments,
        "seg_total_len": _r(total_len),
        "n_parse_failed": doc["parse_failed"],
    }
    report["metrics"] = {
        "duplicate_segments": dup_metric,
        "contour_closure": closure_metric,
        "endpoint_connectivity": conn_metric,
        "circle_arc": arc_metric,
    }
    report["issues"] = issues
    report["summary"] = {"n_issues": len(issues), "by_type": by_type,
                         "by_severity": by_severity}
    return report


def _report_summary(rows):
    by_type = {}
    evaluable = 0
    for row in rows:
        if row["evaluable"]:
            evaluable += 1
        for key, value in row["summary"]["by_type"].items():
            by_type[key] = by_type.get(key, 0) + value
    return {"n_images": len(rows), "n_evaluable": evaluable,
            "n_not_evaluable": len(rows) - evaluable,
            "n_issues": sum(by_type.values()), "by_type": by_type}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--svg", default=None)
    ap.add_argument("--svg-dir", default=None)
    ap.add_argument("--data", default=None)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    if not any([args.svg, args.svg_dir, args.data]):
        ap.error("one of --svg / --svg-dir / --data is required")
    if args.svg:
        text = Path(args.svg).read_text(encoding="utf-8")
        report = evaluate_svg(text, name=Path(args.svg).name)
        payload = json.dumps(report, ensure_ascii=False, indent=2)
        if args.out:
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            Path(args.out).write_text(payload + "\n", encoding="utf-8")
        print(payload)
        return
    inputs = []
    if args.svg_dir:
        for path in sorted(Path(args.svg_dir).glob("*.svg")):
            inputs.append((path.stem, path.read_text(encoding="utf-8")))
    if args.data:
        for line in Path(args.data).read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            inputs.append((Path(row["image"]).stem, row["target"]))
    if args.limit:
        inputs = inputs[:args.limit]
    if not inputs:
        raise SystemExit("eval_structure: no inputs")
    rows = [evaluate_svg(text, name=name) for name, text in inputs]
    report = {"schema": SCHEMA, "thresholds": _thresholds(),
              "summary": _report_summary(rows), "rows": rows}
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(payload + "\n", encoding="utf-8")
        print(f"eval_structure: n={len(rows)} "
              f"issues={report['summary']['n_issues']} "
              f"by_type={report['summary']['by_type']} -> {args.out}")
    else:
        print(payload)


if __name__ == "__main__":
    main()
