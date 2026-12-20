#!/usr/bin/env python3
"""h009 (#33): dimension-level metrics — per-annotation text hit rate and value–geometry consistency.

Independent ruler; does not modify eval_render.py / h006_ood_score.py / h009_score.py /
eval_vector_metrics.py.  The frozen definition lives in
docs/experiments/exp004-dimension-metrics/README.md; the constants below must match it.

What is measured (on the frozen DraftForge single-view subset)
  Reference set = the annotations actually DRAWN in a frozen target SVG: every `<g data-kind>`
  inside `<g id="view-…">`.  meta.annotations supplies each annotation's declared value and the
  geometry anchors (break flag, view px_per_mm).  No equivalence classes: only the annotation
  scheme drawn on this target is compared.  `label` (cutting-plane letters / view titles) is not
  a dimension: it is reported as a separate diagnostic stratum.  Four `note` annotations tagged
  to a view in meta live in the sheet-level `<g id="notes">`, outside the view crop, so the note
  stratum is empty on this subset and is recorded as N/A.

  A · dimension hit rate (尺寸命中率), denominator = drawn dimension annotations
      (linear / aligned / diameter / radius / fillet / angle / chamfer; label reported apart)
      An annotation is HIT iff every one of its text lines matches a distinct evaluated <text>
      element one-to-one, with
        - fields equal: numeric values (numeric equality), prefix symbols (Ø R SØ SR C M),
          tolerance tokens (ISO fits like H7 / ± deviations), units (° and DEG are the same);
          qualifier words (THRU, TYP, CSK, …) are not part of the four compared fields;
          normalization: case, whitespace, ×/x, dash variants, spaces around a decimal point;
        - visual text centre within tolerance: max(2 × reference font size on the 512 canvas, 8 px).
  B · value–geometry consistency (数值—几何一致性), denominator = applicable drawn dimension
      annotations (N/A: 3 radius texts without the declared number — listed by item/spec id
      in ruler_selftest.json consistency_na_ids; 1 linear spanning a drawing break — the
      broken drawing is not to scale; label/note are never in this denominator)
      The evaluated annotation's numeric value (same numeric slot as the reference value: first
      located by equal fields, else the nearest evaluated text within position tolerance) must
      equal the geometry DRAWN IN THE EVALUATED SVG, converted back to real mm with the view's
      px_per_mm (and model scale), within
        - length / diameter / radius / fillet / chamfer: max(2% x value, 1 canvas px in mm)
        - angle: max(2% x value, 0.5 deg)
      Per-kind measurement rules (deterministic, reference-anchored):
        linear / aligned  distance between the two extension lines perpendicular to the
                          dimension direction nearest the reference endpoints (projection is
                          taken where the line crosses the reference dimension line); fallback
                          arrow-marker endpoints; fallback collinear dimension-line cluster.
        diameter          two-arrow: circle family concentric with the feature through both
                          reference tips if such a target circle exists, else the span (as
                          linear); one-arrow: circle/arc family concentric with the generated
                          feature selected near the reference feature (centre + radius cost).
        radius / fillet   radius of the generated circle/arc/curve selected near the reference
                          feature; Q/C Bezier arcs use their tangent-intersection radius (a
                          quarter-circle quadratic yields its design radius, unlike a least
                          squares fit which underestimates).
        chamfer           generated geometry segment near the reference chamfer edge, direction
                          within 12°, length / sqrt(2) compared with the leg value.
        angle             angle between the generated line pair aligned with the reference rays
                          near the reference vertex.
      Unparseable or missing output text/geometry counts as NOT passed (not N/A).

Modes
  default --gen-dir     score base-model outputs on the frozen subset, join exp003 line F1 and
                        text recalls by item_id (optional --baseline-scores), write scores.json
  --selftest            truth self-check (must be full marks) + 5 perturbations of the target
                        SVGs + two constructed blind-spot examples, write ruler_selftest.json
  --exp002              consistency check on the exp002 synthetic drawings (73 dimensions),
                        write exp002_check.json

Run
  DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib uv run --no-project \
      --with numpy --with scipy --with pyarrow python -I scripts/h009_dim_metrics.py \
      --selftest --subset data/draftforge-subset --data data/draftforge \
      --out docs/experiments/exp004-dimension-metrics/ruler_selftest.json
"""
import argparse
import hashlib
import json
import math
import os
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import eval_render  # noqa: E402  (frozen line F1, only for the constructed blind-spot examples)
import h006_ood_score as h6  # noqa: E402  (frozen h006 text recall, for the same examples)
import h009_score as sc  # noqa: E402  (frozen #32 scoring helpers; read-only import)
import h009_make_subset as ms  # noqa: E402  (sha256_bytes only)

# ---- frozen constants (must match docs/experiments/exp004-dimension-metrics/README.md)
FROZEN_ITEMS_SHA256 = sc.FROZEN_ITEMS_SHA256        # frozen #32 subset hash (single source)
SIZE, TOL, INK = sc.SIZE, sc.TOL, sc.INK             # eval_render line F1 canvas (same as #32)
LAYERS = sc.LAYERS
DIMENSION_KINDS = ("linear", "aligned", "diameter", "radius", "fillet", "angle", "chamfer")
EXTRA_KINDS = ("label",)                              # diagnostic stratum, not in the main rate
POS_TEXT_MULT = 2.0                                   # position tolerance: 2 × font size on canvas
POS_MIN_PX = 8.0                                      # ... with a floor of 8 canvas px
LEN_REL_TOL = 0.02                                    # 2% of the annotated value
LEN_ABS_CANVAS_PX = 1.0                               # ... with a floor of 1 canvas px in mm
ANGLE_REL_TOL = 0.02
ANGLE_ABS_DEG = 0.5
VALUE_MATCH_REL = 1e-4
VALUE_MATCH_ABS = 1e-6
TEXT_CHAR_W = 0.58
TEXT_CENTER_Y = 0.35
LINEAR_FEATURE_RADIUS_MM = 6.0
EXP002_LINEAR_RADIUS_MM = 50.0
FURNITURE_RE = re.compile(
    r"(?:^|[-_\s])(?:dimension|dimensions|dim|ext|extension|extensions|arrow|arrows|"
    r"leader|leaders|label|labels|callout|callouts|indicator|indicators|arrowheads)(?:$|[-_\s])", re.I)
CANVAS = float(SIZE)
FROZEN_RULES = {
    "dimension_kinds": list(DIMENSION_KINDS),
    "position_tolerance": f"max({POS_TEXT_MULT:g} x reference font size on 512 canvas, "
                          f"{POS_MIN_PX:g} canvas px)",
    "length_tolerance": f"max({LEN_REL_TOL:.0%} x annotated value, "
                        f"{LEN_ABS_CANVAS_PX:g} canvas px in mm)",
    "angle_tolerance": f"max({ANGLE_REL_TOL:.0%} x annotated value, {ANGLE_ABS_DEG:g} deg)",
    "text_estimate": {"char_width_em": TEXT_CHAR_W, "centre_above_baseline_em": TEXT_CENTER_Y},
    "value_match_rel": VALUE_MATCH_REL,
    "value_match_abs": VALUE_MATCH_ABS,
    "value_match_rule": "abs(n - value) <= max(value_match_abs, value_match_rel x abs(value))",
    "consistency_na": ["label (non-dimension)", "note (not drawn in view crop)",
                       "3 texts without any numeric token (see consistency_na_ids)",
                       "1 linear spanning a drawing break"],
    "linear_measurement": "part-geometry feature span: anchors from extension-line feet / marker / "
                          "reference arrows, then a <=6 mm perpendicular ray accepting parallel/collinear "
                          "boundaries, vertices, circle/arc tangents and centerline crossings (or parallel "
                          "nearest point); all kinds measured on part geometry (g[data-kind], furniture "
                          "classes, frame/title/border excluded); exp002 K4 uses a 50 mm search radius",
    "paint_visibility": "display:none and opacity<=0 block subtree; visibility/fill/stroke/fill-opacity/"
                        "stroke-opacity inherited; inline style > CSS .class rules in <style> > attributes; "
                        "line and zero-area open paths require stroke; <use> shadow inherits use state",
    "nonuniform_transform": "circle/arc/curve candidates and polyline circle fits only under similarity transforms",
    "value_role": "declared value located by prefix role: Ø/R/SØ/SR share a role; missing or ambiguous -> no_value",
    "label_one_to_one": "dimension and label matches share one global ownership of evaluated texts (dimension first)",
}
BLIND_SPOT_F1_HIGH_ITEM = "conrod-2800076-d1__top"
BLIND_SPOT_F1_LOW_ITEM = "shaft-800114-d1__section_A"
GEOMETRY_SHIFT_FRAC = 0.20
BLIND_SHIFT_ALL_FRAC = 0.02
BLIND_F1_HIGH_MIN = 0.90
BLIND_F1_LOW_MAX = 0.75
EXP002_DIMS = 73
EXP002_PARTS = 10
EXP002_BY_TYPE = {"linear": 60, "diameter": 13}
EXP003_SCORES_SHA256 = "69320c1a53d64dcc548ea47309a99fcc950f8468d57a3d769d7fbd3694f7709e"
EXP003_SOURCE_ZIP_SHA256 = "00935cd97d92fb13ff651c4808ba326b731cde19d8eee0b20cad9a5a83a10214"
FROZEN_TRUTH = {"n_items": 123, "n_dims": 393, "dim_hit": 393, "n_labels": 59,
                "label_hit": 59, "consistency_applicable": 389, "consistency_pass": 389,
                "consistency_na": 4, "parse_error_items": 0}
MAX_DEPTH = 200
MAX_NODES = 10000
MAX_SEGMENTS = 5000
MAX_POINTS = 50000
MAX_TEXTS = 1000
MAX_USE_DEPTH = 8
NO_DRAW_TAGS = ("defs", "marker", "pattern", "clipPath", "mask", "symbol")


class SvgParseError(Exception):
    """Malformed geometry/text in an evaluated SVG (counted as parse_error for that item)."""


def _flt(v, default=0.0):
    if v is None:
        return default
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise SvgParseError(f"bad number {v!r}")
    if not math.isfinite(x):
        raise SvgParseError(f"non-finite number {v!r}")
    return x

NS = "{http://www.w3.org/2000/svg}"
NUM = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
CMD_RE = re.compile(r"([MmLlHhVvAaCcQqSsTtZz])|(" + NUM + ")")
PREFIX_RE = re.compile(r"(SØ|SR|Ø|R|C|M)")
FIT_RE = re.compile(r"(?:JS|JJ|H|h|G|g|F|f|K|k|N|n|P|p)\d{1,2}")


# =====================================================================  SVG geometry
def tokenize_path(d):
    out, cmd, cur = [], None, []
    for m in CMD_RE.finditer(d):
        if m.group(1):
            if cmd is not None:
                out.append((cmd, cur))
            cmd, cur = m.group(1), []
        else:
            cur.append(_flt(m.group(2)))
    if cmd is not None:
        out.append((cmd, cur))
    return out


def arc_from_endpoints(x1, y1, x2, y2, rx, ry, phi, fa, fs):
    """SVG arc endpoint parameterisation -> centre + radii (SVG spec F.6.5)."""
    if rx == 0 or ry == 0:
        return None
    phi = math.radians(phi)
    cp, sp = math.cos(phi), math.sin(phi)
    dx2, dy2 = (x1 - x2) / 2, (y1 - y2) / 2
    x1p = cp * dx2 + sp * dy2
    y1p = -sp * dx2 + cp * dy2
    lam = x1p * x1p / (rx * rx) + y1p * y1p / (ry * ry)
    if lam > 1:
        s = math.sqrt(lam)
        rx *= s
        ry *= s
    num = rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p
    den = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    if den == 0:
        return None
    co = math.sqrt(max(0.0, num / den))
    if fa == fs:
        co = -co
    cxp = co * (rx * y1p / ry)
    cyp = co * (-ry * x1p / rx)
    cx = cp * cxp - sp * cyp + (x1 + x2) / 2
    cy = sp * cxp + cp * cyp + (y1 + y2) / 2
    return cx, cy, rx, ry


def sample_quad(p0, p1, p2, n=12):
    return [((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0],
             (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1])
            for t in (i / n for i in range(n + 1))]


def sample_cubic(p0, p1, p2, p3, n=16):
    out = []
    for i in range(n + 1):
        t = i / n
        mt = 1 - t
        a, b, c, d = mt ** 3, 3 * mt * mt * t, 3 * mt * t * t, t ** 3
        out.append((a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0],
                    a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1]))
    return out


def fit_circle(pts):
    """Algebraic (Kasa) circle fit -> (cx, cy, r, rms) or None."""
    n = len(pts)
    if n < 4:
        return None
    mx = sum(p[0] for p in pts) / n
    my = sum(p[1] for p in pts) / n
    Sxx = Sxy = Syy = Sxz = Syz = Sz = 0.0
    for x, y in pts:
        x -= mx
        y -= my
        z = x * x + y * y
        Sxx += x * x
        Sxy += x * y
        Syy += y * y
        Sxz += x * z
        Syz += y * z
        Sz += z
    det = Sxx * Syy - Sxy * Sxy
    if abs(det) < 1e-12:
        return None
    u = (Sxz * Syy - Syz * Sxy) / (2 * det)
    v = (Syz * Sxx - Sxz * Sxy) / (2 * det)
    r = math.sqrt(max(0.0, Sz / n + u * u + v * v))
    cx, cy = u + mx, v + my
    rms = math.sqrt(sum((math.hypot(x - cx, y - cy) - r) ** 2 for x, y in pts) / n)
    return cx, cy, r, rms


def arc_from_bezier_control(p0, p1, p2, p3=None):
    """Tangent-intersection radius of the circular arc a Q/C Bezier encodes.

    A quarter-circle quadratic puts its control at the tangent corner -> R = leg length.
    A cubic's handles are shorter than the corner, so intersect the end tangents.  Returns
    (cx, cy, R) or None when the curve is not arc-like (turn angle or tangent lengths)."""
    if p3 is None:
        ta = (p1[0] - p0[0], p1[1] - p0[1])
        tb = (p2[0] - p1[0], p2[1] - p1[1])
        L1, L2, end = math.hypot(*ta), math.hypot(*tb), p2
    else:
        ta = (p1[0] - p0[0], p1[1] - p0[1])
        tb = (p3[0] - p2[0], p3[1] - p2[1])
        den = ta[0] * tb[1] - ta[1] * tb[0]
        if abs(den) < 1e-12:
            return None
        t = ((p3[0] - p0[0]) * tb[1] - (p3[1] - p0[1]) * tb[0]) / den
        Q = (p0[0] + t * ta[0], p0[1] + t * ta[1])
        L1 = math.hypot(Q[0] - p0[0], Q[1] - p0[1])
        L2 = math.hypot(p3[0] - Q[0], p3[1] - Q[1])
        end = p3
    n1, n2 = math.hypot(*ta), math.hypot(*tb)
    if n1 < 1e-9 or n2 < 1e-9:
        return None
    cosang = max(-1.0, min(1.0, (ta[0] * tb[0] + ta[1] * tb[1]) / (n1 * n2)))
    theta = math.acos(cosang)
    if theta < math.radians(5) or theta > math.radians(170):
        return None
    if min(L1, L2) / max(L1, L2) < 0.5:
        return None
    R = ((L1 + L2) / 2) / math.tan(theta / 2)
    if R <= 0 or R > 1e6:
        return None
    nx, ny = -ta[1] / n1, ta[0] / n1
    cands = [(p0[0] + R * nx, p0[1] + R * ny), (p0[0] - R * nx, p0[1] - R * ny)]
    centre = min(cands, key=lambda c: abs(math.hypot(end[0] - c[0], end[1] - c[1]) - R))
    return centre[0], centre[1], R


def parse_path(d):
    """Path -> segs (line chords), arcs (cx,cy,r,points), curves (cx,cy,r,points), samples."""
    segs, arcs, curves, subpaths = [], [], [], []
    cx = cy = sx = sy = 0.0
    for cmd, args in tokenize_path(d):
        C, rel = cmd.upper(), cmd.islower()
        j = 0
        if C == "Z":
            if (cx, cy) != (sx, sy):
                segs.append(((cx, cy), (sx, sy)))
            cx, cy = sx, sy
            continue
        while True:
            need = {"M": 2, "L": 2, "H": 1, "V": 1, "A": 7, "C": 6, "Q": 4, "S": 4, "T": 2}[C]
            if j + need > len(args):
                break
            a = args[j:j + need]
            j += need
            if C == "M":
                nx, ny = a
                if rel:
                    nx += cx
                    ny += cy
                cx, cy = nx, ny
                sx, sy = cx, cy
                subpaths.append([(cx, cy)])
                while j + 2 <= len(args):            # implicit lineto after M
                    nx, ny = args[j:j + 2]
                    j += 2
                    if rel:
                        nx += cx
                        ny += cy
                    segs.append(((cx, cy), (nx, ny)))
                    cx, cy = nx, ny
                    subpaths[-1].append((cx, cy))
                break
            if C == "L":
                nx, ny = a
                if rel:
                    nx += cx
                    ny += cy
                segs.append(((cx, cy), (nx, ny)))
                cx, cy = nx, ny
                if subpaths:
                    subpaths[-1].append((cx, cy))
            elif C == "H":
                nx = a[0] + (cx if rel else 0)
                segs.append(((cx, cy), (nx, cy)))
                cx = nx
                if subpaths:
                    subpaths[-1].append((cx, cy))
            elif C == "V":
                ny = a[0] + (cy if rel else 0)
                segs.append(((cx, cy), (cx, ny)))
                cy = ny
                if subpaths:
                    subpaths[-1].append((cx, cy))
            elif C == "A":
                rx, ry, phi, fa, fs, x, y = a
                nx, ny = x, y
                if rel:
                    nx += cx
                    ny += cy
                res = arc_from_endpoints(cx, cy, nx, ny, abs(rx), abs(ry), phi, int(fa), int(fs))
                if res:
                    ccx, ccy, rx2, ry2 = res
                    if abs(rx2 - ry2) <= 0.02 * max(rx2, ry2, 1e-9):
                        r = (rx2 + ry2) / 2
                        th1 = math.atan2(cy - ccy, cx - ccx)
                        th2 = math.atan2(ny - ccy, nx - ccx)
                        sweep = th2 - th1
                        if int(fs) == 1 and sweep < 0:
                            sweep += 2 * math.pi
                        if int(fs) == 0 and sweep > 0:
                            sweep -= 2 * math.pi
                        n = max(2, int(abs(sweep) / (math.pi / 16)))
                        apts = [(ccx + r * math.cos(th1 + sweep * i / n),
                                 ccy + r * math.sin(th1 + sweep * i / n)) for i in range(n + 1)]
                        arcs.append((ccx, ccy, r, apts))
                if subpaths:
                    subpaths[-1].append((nx, ny))
                cx, cy = nx, ny
            elif C == "Q":
                x1, y1, x2, y2 = a
                p0 = (cx, cy)
                p1 = (x1 + (cx if rel else 0), y1 + (cy if rel else 0))
                p2 = (x2 + (cx if rel else 0), y2 + (cy if rel else 0))
                pts = sample_quad(p0, p1, p2)
                _add_curve(curves, p0, p2, p1, False, pts)
                if subpaths:
                    subpaths[-1].extend(pts[1:])
                cx, cy = p2
            elif C == "C":
                x1, y1, x2, y2, x3, y3 = a
                p0 = (cx, cy)
                p1 = (x1 + (cx if rel else 0), y1 + (cy if rel else 0))
                p2 = (x2 + (cx if rel else 0), y2 + (cy if rel else 0))
                p3 = (x3 + (cx if rel else 0), y3 + (cy if rel else 0))
                pts = sample_cubic(p0, p1, p2, p3)
                _add_curve(curves, p0, p3, (p1, p2), True, pts)
                if subpaths:
                    subpaths[-1].extend(pts[1:])
                cx, cy = p3
            elif C in ("S", "T"):                         # shorthand curves: chord to endpoint only
                # S/s takes (x2 y2 x y); T/t takes (x y)
                x2, y2 = (a[2], a[3]) if C == "S" else (a[0], a[1])
                nx, ny = x2 + (cx if rel else 0), y2 + (cy if rel else 0)
                segs.append(((cx, cy), (nx, ny)))
                cx, cy = nx, ny
                if subpaths:
                    subpaths[-1].append((cx, cy))
    return {"segs": segs, "arcs": arcs, "curves": curves, "samples": subpaths}


def _add_curve(curves, p0, end, ctrl, cubic, pts):
    """Accept a Bezier as an arc candidate when it is arc-like; tangent radius preferred."""
    chord = math.hypot(end[0] - p0[0], end[1] - p0[1])
    dev = max(math.hypot(p[0] - (p0[0] + end[0]) / 2, p[1] - (p0[1] + end[1]) / 2) for p in pts)
    if len(pts) < 4 or chord <= 0 or dev <= 0.02 * chord:
        return
    ta = arc_from_bezier_control(p0, ctrl[0], ctrl[1], end) if cubic \
        else arc_from_bezier_control(p0, ctrl, end)
    if ta:
        cx, cy, r = ta
        rms = math.sqrt(sum((math.hypot(p[0] - cx, p[1] - cy) - r) ** 2 for p in pts) / len(pts))
        if rms <= 0.06 * r:
            curves.append((cx, cy, r, pts))
            return
    fc = fit_circle(pts)
    if fc and fc[3] <= 0.02 * fc[2] and fc[2] < 1e6:
        curves.append((fc[0], fc[1], fc[2], pts))


def parse_tr(tr):
    """SVG transform attribute -> 2x3 matrix (a,b,c,d,e,f); supports translate/scale/rotate/matrix."""
    m = (1, 0, 0, 1, 0, 0)
    if not tr:
        return m
    rest = tr
    for mm in re.finditer(r"(translate|scale|rotate|matrix)\s*\(([^)]*)\)", tr):
        op = mm.group(1)
        try:
            args = [_flt(x) for x in re.findall(NUM, mm.group(2))]
        except SvgParseError:
            raise
        if op == "translate" and len(args) in (1, 2):
            t = (1, 0, 0, 1, args[0], args[1] if len(args) > 1 else 0)
        elif op == "scale" and len(args) in (1, 2):
            t = (args[0], 0, 0, args[1] if len(args) > 1 else args[0], 0, 0)
        elif op == "rotate" and len(args) in (1, 3):
            a = math.radians(args[0])
            ca, sa = math.cos(a), math.sin(a)
            if len(args) == 3:
                cx, cy = args[1], args[2]
                t = mul_mat(mul_mat((1, 0, 0, 1, cx, cy), (ca, sa, -sa, ca, 0, 0)),
                            (1, 0, 0, 1, -cx, -cy))
            else:
                t = (ca, sa, -sa, ca, 0, 0)
        elif op == "matrix" and len(args) == 6:
            t = tuple(args)
        else:
            raise SvgParseError(f"bad {op} transform args: {mm.group(0)!r}")
        m = mul_mat(m, t)
        rest = rest.replace(mm.group(0), " ", 1)
    if rest.replace(",", " ").strip():
        raise SvgParseError(f"unsupported transform: {tr!r}")
    return m


def mul_mat(m1, m2):
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (a1 * a2 + c1 * b2, b1 * a2 + d1 * b2,
            a1 * c2 + c1 * d2, b1 * c2 + d1 * d2,
            a1 * e2 + c1 * f2 + e1, b1 * e2 + d1 * f2 + f1)


def ap(m, x, y):
    a, b, c, d, e, f = m
    return (a * x + c * y + e, b * x + d * y + f)


def canvas_root(vb):
    """viewBox -> 512x512 canvas with aspect-fit + centring (cairosvg default xMidYMid meet)."""
    if len(vb) != 4 or not all(math.isfinite(v) for v in vb):
        raise SvgParseError(f"bad viewBox: {vb!r}")
    vx, vy, vw, vh = vb
    if vw <= 0 or vh <= 0:
        raise SvgParseError(f"non-positive viewBox size: {vb!r}")
    s = CANVAS / max(vw, vh)
    ox = (CANVAS - vw * s) / 2 - vx * s
    oy = (CANVAS - vh * s) / 2 - vy * s
    return (s, 0, 0, s, ox, oy)


def _viewport_length(raw, default):
    """Root width/height in user units: plain numbers or px; otherwise the SVG viewport default."""
    if raw is None:
        return float(default)
    m = re.fullmatch(r"\s*([+-]?(?:\d+\.?\d*|\.\d+))(?:px)?\s*", raw)
    if not m:
        return float(default)
    v = _flt(m.group(1))
    return v if math.isfinite(v) and v > 0 else float(default)


def svg_viewbox(root_or_svg):
    """Parse viewBox from an Element or SVG text -> [minx, miny, w, h] (spaces and/or commas).

    Without a viewBox the viewport is the root width/height (px), else SVG's 300x150 default."""
    root = ET.fromstring(root_or_svg) if isinstance(root_or_svg, str) else root_or_svg
    raw = root.get("viewBox")
    if raw is None:
        w = _viewport_length(root.get("width"), 300.0)
        h = _viewport_length(root.get("height"), 150.0)
        return [0.0, 0.0, w, h]
    parts = re.findall(NUM, raw)
    if len(parts) != 4 or re.sub(NUM, "", raw).replace(",", "").strip():
        raise SvgParseError(f"bad viewBox: {raw!r}")
    return [_flt(x) for x in parts]


def _collect_css(root):
    """Tiny CSS subset: .class { prop: value; } rules found in <style> elements."""
    css = {}
    for st in root.iter(NS + "style"):
        text = "".join(st.itertext())
        for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", text):
            props = {}
            for part in body.split(";"):
                if ":" in part:
                    k, v = part.split(":", 1)
                    props[k.strip().lower()] = v.strip()
            for sel_one in sel.split(","):
                sel_one = sel_one.strip()
                if re.fullmatch(r"\.[A-Za-z_][\w-]*", sel_one):
                    css.setdefault(sel_one[1:], {}).update(props)
    return css


def _style_props(el):
    d = {}
    style = el.get("style")
    if style:
        for part in style.split(";"):
            if ":" in part:
                k, v = part.split(":", 1)
                d[k.strip().lower()] = v.strip()
    return d


def _el_prop(el, name, style, css):
    """Computed property precedence: inline style > CSS class rules > presentation attribute."""
    if name in style:
        return style[name]
    if css:
        val = None
        for cls in (el.get("class") or "").split():
            if cls in css and name in css[cls]:
                val = css[cls][name]
        if val is not None:
            return val
    return el.get(name)


def _initial_paint():
    return {"blocked": False, "visibility": "visible", "fill": "black", "stroke": "none",
            "fill_opacity": 1.0, "stroke_opacity": 1.0}


def _next_paint(parent, el, css):
    style = _style_props(el)
    blocked = parent["blocked"]
    vis = parent["visibility"]
    fill = parent["fill"]
    stroke = parent["stroke"]
    fo = parent["fill_opacity"]
    so = parent["stroke_opacity"]
    disp = _el_prop(el, "display", style, css)
    if disp is not None and disp.strip().lower() == "none":
        blocked = True
    op = _el_prop(el, "opacity", style, css)
    if op is not None:
        try:
            if float(op) <= 0:
                blocked = True
        except ValueError:
            pass
    v = _el_prop(el, "visibility", style, css)
    if v is not None:
        vis = v.strip().lower()
    f = _el_prop(el, "fill", style, css)
    if f is not None:
        fill = f.strip().lower()
    stk = _el_prop(el, "stroke", style, css)
    if stk is not None:
        stroke = stk.strip().lower()
    for key, cur in (("fill-opacity", fo), ("stroke-opacity", so)):
        raw = _el_prop(el, key, style, css)
        if raw is not None:
            try:
                val = float(raw)
                if val <= 0:
                    val = 0.0
                elif val > 1:
                    val = 1.0
                if key == "fill-opacity":
                    fo = val
                else:
                    so = val
            except ValueError:
                pass
    return {"blocked": blocked, "visibility": vis, "fill": fill, "stroke": stroke,
            "fill_opacity": fo, "stroke_opacity": so}


def _paint_states(root):
    """Paint state per element: display:none / opacity<=0 block the subtree; visibility,
    fill/stroke and their opacities are inherited and can be overridden by descendants.
    CSS .class rules from <style> are honored; other CSS selectors are not."""
    css = _collect_css(root)
    states = {}

    def walk(el, parent):
        st = _next_paint(parent, el, css)
        states[el] = st
        for ch in el:
            walk(ch, st)

    walk(root, _initial_paint())
    return states


def _paint_flags(st):
    if st["blocked"] or st["visibility"] in ("hidden", "collapse"):
        return False, False
    fill_on = st["fill"] not in ("none", "transparent") and st["fill_opacity"] > 0
    stroke_on = st["stroke"] not in ("none", "transparent") and st["stroke_opacity"] > 0
    return fill_on, stroke_on


def _is_painted(st, tag="text", has_area=True):
    """Whether an element of `tag` paints any ink under the simplified paint model."""
    fill_on, stroke_on = _paint_flags(st)
    if tag == "line":
        return stroke_on
    if tag in ("polyline", "polygon", "path"):
        return stroke_on or (fill_on and has_area)
    return fill_on or stroke_on


def _poly_area(pts):
    if len(pts) < 3:
        return 0.0
    s = 0.0
    for i in range(len(pts)):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % len(pts)]
        s += x1 * y2 - x2 * y1
    return abs(s) / 2.0


def _path_has_area(pp):
    if pp["arcs"] or pp["curves"]:
        return True
    return any(_poly_area(sp) > 1e-9 for sp in pp["samples"])


def _element_hidden(el):
    style = (el.get("style") or "").lower()
    style_hidden = bool(re.search(r"(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*hidden|"
                                  r"opacity\s*:\s*0(?:\.0+)?)\s*(?:;|$)", style))
    return style_hidden or el.get("display") == "none" or el.get("visibility") == "hidden" \
        or el.get("opacity") in ("0", "0.0")


def _is_similarity(m):
    """Linear part of a transform matrix is rotation/reflection/uniform-scale (a circle stays a circle)."""
    a, b, c, d, _, _ = m
    s1, s2 = math.hypot(a, b), math.hypot(c, d)
    if s1 < 1e-12 or s2 < 1e-12:
        return False
    return abs(s1 - s2) <= 1e-6 * max(s1, s2) and abs(a * c + b * d) <= 1e-6 * s1 * s2


def _check_svg_root(root):
    tag = root.tag.split("}")[-1]
    if tag != "svg":
        raise SvgParseError(f"root element is <{tag}>, expected <svg>")
    par = root.get("preserveAspectRatio")
    if par is not None and " ".join(par.split()) not in ("xMidYMid", "xMidYMid meet", ""):
        raise SvgParseError(f"unsupported preserveAspectRatio: {par!r}")


FURNITURE_CLASSES = {"dim", "ext", "arrow", "leader", "dimension", "extension",
                     "label", "callout", "indicator", "dims"}


def _is_furniture_el(el, tag):
    if tag == "g":
        if el.get("data-kind") is not None:
            return True
        if el.get("class") == "dims":
            return True
        for token in [el.get("id") or "", el.get("class") or ""]:
            if FURNITURE_RE.search(token):
                return True
        return bool(set((el.get("class") or "").split()) & FURNITURE_CLASSES)
    if tag not in ("title", "desc", "metadata"):
        return bool(set((el.get("class") or "").split()) & FURNITURE_CLASSES)
    return False


def parse_svg_geometry(svg_text, skip_dim=False, skip_furniture=False, skip_nonpart=False):
    """All geometry primitives of an SVG in 512-canvas coordinates.

    skip_furniture drops groups with data-kind, class=dims, or furniture id/class tokens
    (dimension/arrow/leader/extension/label/callout/indicator) and primitives whose own
    class is a furniture class.
    skip_nonpart also drops frame/title/border groups."""
    root = ET.fromstring(svg_text)
    _check_svg_root(root)
    vb = svg_viewbox(root)
    rm = canvas_root(vb)
    out = {"segments": [], "circles": [], "arcs": [], "curves": [], "subpaths": [],
           "subpath_uniform": [], "root": root, "vb": vb, "rm": rm}
    css = _collect_css(root)
    id_map = {el.get("id"): el for el in root.iter() if el.get("id")}
    XLINK = "{http://www.w3.org/1999/xlink}href"

    budget = {"nodes": 0, "points": 0}

    def _check_budget():
        if budget["nodes"] > MAX_NODES or len(out["segments"]) > MAX_SEGMENTS \
                or budget["points"] > MAX_POINTS:
            raise SvgParseError("geometry budget exceeded")

    def walk(el, m, skip, depth=0, use_depth=0, from_use=False, parent_state=None,
             center_ctx=False):
        tag = el.tag.split("}")[-1]
        if depth > MAX_DEPTH:
            raise SvgParseError("SVG nesting too deep")
        budget["nodes"] += 1
        _check_budget()
        st = _next_paint(parent_state if parent_state is not None else _initial_paint(), el, css)
        if st["blocked"]:
            return
        if tag in NO_DRAW_TAGS and not (from_use and tag == "symbol"):
            return
        furn = skip_furniture and _is_furniture_el(el, tag)
        if skip_nonpart and tag == "g" and (
                (el.get("id") or "").lower() in ("frame", "title", "title-block", "titleblock", "border") or
                (el.get("class") or "").lower() in ("frame", "title", "title-block", "titleblock", "border")):
            furn = True
        sk = skip or furn or (skip_dim and (el.get("data-kind") is not None or
                                            (tag == "g" and el.get("class") == "dims")))
        mm = mul_mat(m, parse_tr(el.get("transform")))
        sc = math.hypot(mm[0], mm[1])
        uniform = _is_similarity(mm)
        center_here = center_ctx or "center" in (el.get("class") or "").lower() or \
            (tag == "g" and "center" in (el.get("id") or "").lower())
        if tag == "use" and not sk:
            href = el.get("href") or el.get(XLINK) or ""
            if href.startswith("#") and href[1:] in id_map:
                if use_depth >= MAX_USE_DEPTH:
                    raise SvgParseError("use chain too deep (cycle?)")
                tx, ty = _flt(el.get("x"), 0.0), _flt(el.get("y"), 0.0)
                m_use = mul_mat(m, mul_mat(parse_tr(el.get("transform")), (1, 0, 0, 1, tx, ty)))
                walk(id_map[href[1:]], m_use, sk, depth + 1, use_depth + 1, from_use=True,
                     parent_state=st, center_ctx=center_here)
            return
        if not sk:
            if tag == "line":
                if _is_painted(st, "line"):
                    p1 = ap(mm, _flt(el.get("x1")), _flt(el.get("y1")))
                    p2 = ap(mm, _flt(el.get("x2")), _flt(el.get("y2")))
                    out["segments"].append({"p1": p1, "p2": p2, "el": el, "center": center_here})
            elif tag in ("polyline", "polygon"):
                vals = [_flt(x) for x in re.findall(NUM, el.get("points") or "")]
                pts = [ap(mm, *vals[i:i + 2]) for i in range(0, len(vals) - 1, 2)]
                has_area = _poly_area(pts) > 1e-9
                if _is_painted(st, tag, has_area):
                    budget["points"] += len(pts)
                    for k in range(len(pts) - 1):
                        out["segments"].append({"p1": pts[k], "p2": pts[k + 1], "el": el,
                                                "center": center_here})
                    if tag == "polygon" and len(pts) > 2:
                        out["segments"].append({"p1": pts[-1], "p2": pts[0], "el": el,
                                                "center": center_here})
                    out["subpaths"].append(pts)
                    out["subpath_uniform"].append(uniform)
            elif tag == "path":
                pp = parse_path(el.get("d") or "")
                if _is_painted(st, "path", _path_has_area(pp)):
                    for (p1, p2) in pp["segs"]:
                        out["segments"].append({"p1": ap(mm, *p1), "p2": ap(mm, *p2), "el": el,
                                                "center": center_here})
                    for (cx, cy, r, apts) in pp["arcs"]:
                        c = ap(mm, cx, cy)
                        budget["points"] += len(apts)
                        if uniform:
                            out["arcs"].append((c[0], c[1], r * sc, [ap(mm, *p) for p in apts]))
                    for (cx, cy, r, pts) in pp["curves"]:
                        c = ap(mm, cx, cy)
                        budget["points"] += len(pts)
                        if uniform:
                            out["curves"].append((c[0], c[1], r * sc, [ap(mm, *p) for p in pts]))
                    for sp in pp["samples"]:
                        budget["points"] += len(sp)
                        out["subpaths"].append([ap(mm, *p) for p in sp])
                        out["subpath_uniform"].append(uniform)
            elif tag == "circle":
                if uniform and _is_painted(st, "circle"):
                    c = ap(mm, _flt(el.get("cx")), _flt(el.get("cy")))
                    out["circles"].append((c[0], c[1], _flt(el.get("r")) * sc))
            elif tag == "ellipse":
                rx, ry = _flt(el.get("rx")), _flt(el.get("ry"))
                if uniform and _is_painted(st, "ellipse") and \
                        abs(rx - ry) <= 0.02 * max(rx, ry, 1e-9):
                    c = ap(mm, _flt(el.get("cx")), _flt(el.get("cy")))
                    out["circles"].append((c[0], c[1], (rx + ry) / 2 * sc))
            _check_budget()
        for ch in el:
            walk(ch, mm, sk, depth + 1, use_depth, False, parent_state=st,
                 center_ctx=center_here)

    walk(root, rm, False, parent_state=_initial_paint())
    return out


def seg_dist(p, a, b):
    vx, vy = b[0] - a[0], b[1] - a[1]
    L2 = vx * vx + vy * vy
    if L2 == 0:
        return math.hypot(p[0] - a[0], p[1] - a[1])
    t = max(0.0, min(1.0, ((p[0] - a[0]) * vx + (p[1] - a[1]) * vy) / L2))
    return math.hypot(p[0] - (a[0] + t * vx), p[1] - (a[1] + t * vy))


def pt_poly_dist(p, pts):
    if not pts:
        return 1e9
    if len(pts) == 1:
        return math.hypot(p[0] - pts[0][0], p[1] - pts[0][1])
    return min(seg_dist(p, pts[i], pts[i + 1]) for i in range(len(pts) - 1))


def polyline_circle_cands(geom, mm):
    """Fit local circles to dense polyline runs (arcs discretised into line segments)."""
    out = []
    unis = geom.get("subpath_uniform") or [True] * len(geom["subpaths"])
    for sub, uni in zip(geom["subpaths"], unis):
        if not uni:
            continue
        n = len(sub)
        if n < 8:
            continue
        for i in range(0, n - 7, 4):
            win = sub[i:i + 10]
            chord = math.hypot(win[-1][0] - win[0][0], win[-1][1] - win[0][1])
            if chord < 1e-6:
                continue
            mx = (win[0][0] + win[-1][0]) / 2
            my = (win[0][1] + win[-1][1]) / 2
            if max(math.hypot(p[0] - mx, p[1] - my) for p in win) < 0.03 * chord:
                continue
            f = fit_circle(win)
            if not f:
                continue
            cx, cy, r, rms = f
            if rms > 0.03 * r + 0.3 or r * mm > 500:
                continue
            out.append((cx, cy, r, win))
    ded = []
    for c in out:
        if not any(math.hypot(c[0] - d[0], c[1] - d[1]) * mm <= 0.5 and
                   abs(c[2] - d[2]) * mm <= 0.2 for d in ded):
            ded.append(c)
    return ded


def all_circle_cands(geom, mm):
    """(cx, cy, r) circle/arc/curve candidates in canvas coordinates."""
    cands = [(cx, cy, r) for (cx, cy, r) in geom["circles"]]
    cands += [(cx, cy, r) for (cx, cy, r, pts) in geom["arcs"]]
    cands += [(cx, cy, r) for (cx, cy, r, pts) in geom["curves"]]
    cands += [(cx, cy, r) for (cx, cy, r, pts) in polyline_circle_cands(geom, mm)]
    return cands


# =====================================================================  text fields & positions
def _norm_numeric(text):
    """Upper-case, ×->X and collapse spaces around a decimal point (shared by canon/numbers/perturb)."""
    # micro sign / Greek mu are normalized to ASCII u before upper-casing (otherwise μ -> Greek Μ)
    s = text.replace("µ", "u").replace("μ", "u").upper().replace("×", "X")
    return re.sub(r"(?<=\d)\s*\.\s*(?=\d)", ".", s)


def text_numbers(text):
    return [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", _norm_numeric(text))]


UNIT_WORDS = {
    "mm": "MM", "cm": "CM", "m": "M", "um": "UM", "µm": "UM", "μm": "UM",
    "in": "IN", "inch": "IN", "deg": "DEG",
}


def _consume_unit(s, i, units):
    """Consume a degree sign or a known unit word after a numeric token."""
    n = len(s)
    if i < n and s[i] == "°":
        units.append("DEG")
        return i + 1
    m = re.match(r"\s*([A-Za-zµμ]+)", s[i:])
    if m:
        raw = m.group(1)
        if raw in UNIT_WORDS:
            units.append(UNIT_WORDS[raw])
            return i + m.end()
        if raw.lower() in UNIT_WORDS:
            units.append(UNIT_WORDS[raw.lower()])
            return i + m.end()
    return i


def _dec_str(d):
    s = format(d.normalize(), "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


def canon_fields(text):
    """Text -> the four compared fields (numbers, prefixes, units, tolerances).

    Numbers are exact Decimal tokens (no binary-float rounding).  Units use a small
    vocabulary (mm/cm/m/um/in/inch/deg/°); unknown qualifier words are ignored.  Count
    prefixes such as 2× / 2X are kept as unit-like tokens so 2×R2 == 2X R2 but != R2.
    Standalone prefixes (R FULL) are preserved as PFX tokens.  Prefs stay aligned 1:1
    with numeric tokens."""
    s = _norm_numeric(text).replace("–", "-").replace("—", "-").replace("−", "-")
    s = s.replace("⌀", "Ø")
    s = " ".join(s.split())
    nums, prefs, units, tols = [], [], [], []
    i, n = 0, len(s)
    while i < n:
        ch = s[i]
        if ch.isspace():
            i += 1
            continue
        if ch == "°":
            units.append("DEG")
            i += 1
            continue
        m = re.match(r"±\s?\d+(?:\.\d+)?", s[i:])
        if m:
            tols.append("±" + m.group(0).replace("±", "").replace(" ", ""))
            i += m.end()
            continue
        m = FIT_RE.match(s, i)
        if m and (m.end() >= n or not s[m.end()].isdigit()):
            tols.append(m.group(0))
            i = m.end()
            continue
        # count prefix: 2X / 2× followed by a prefix/letter (but 1.0X45° is two numbers)
        m = re.match(r"(\d+(?:\.\d+)?)\s*X\s*(?=[A-ZØ⌀])", s[i:])
        if m:
            num = Decimal(m.group(1))
            units.append(f"COUNT:{_dec_str(num)}X")
            i += m.end()
            continue
        m = PREFIX_RE.match(s, i)
        if m:
            pfx = m.group(1)
            j = m.end()
            k = j
            while k < n and s[k].isspace():
                k += 1
            m2 = re.match(r"[-+]?\d+(?:\.\d+)?", s[k:])
            if m2:
                nums.append(Decimal(m2.group(0)))
                prefs.append(pfx)
                i = _consume_unit(s, k + m2.end(), units)
                continue
            if pfx in ("Ø", "R", "SØ", "SR") and not (j < n and s[j].isalpha()):
                units.append("PFX:" + pfx)
                i = j
                continue
        m = re.match(r"[-+]?\d+(?:\.\d+)?", s[i:])
        if m:
            nums.append(Decimal(m.group(0)))
            prefs.append(None)
            i = _consume_unit(s, i + m.end(), units)
            continue
        m = re.match(r"[A-Z]+(?:'[A-Z]+)?", s[i:])
        if m:
            w = m.group(0)
            if w == "DEG":
                units.append("DEG")
            i += m.end()
            continue
        i += 1
    return (tuple(nums), tuple(prefs), tuple(units), tuple(tols))


def label_key(text):
    """Normalized full-text key for pure-text labels (A-A / SECTION A-A / SCALE 2:1)."""
    s = _norm_numeric(text).replace("–", "-").replace("—", "-").replace("−", "-").replace("⌀", "Ø")
    s = re.sub(r"\s*([:\-/])\s*", r"\1", s)
    return " ".join(s.split())


def text_visual_center(text, x, y, fs, anchor, tr):
    """Estimated visual centre of a single-line text in SVG user coords (same estimator on both sides)."""
    w = TEXT_CHAR_W * fs * len(text)
    dx = 0.0 if anchor == "middle" else (w / 2 if anchor == "start" else -w / 2)
    dy = -TEXT_CENTER_Y * fs
    return ap(parse_tr(tr), x + dx, y + dy)


def _text_line(el, rm, fs, anchor):
    """One <text> element -> text/canon/visual-centre/fs_canvas (same estimator on both sides)."""
    txt = "".join(el.itertext())
    x, y = _flt(el.get("x")), _flt(el.get("y"))
    c = ap(rm, *text_visual_center(txt, x, y, fs, anchor, el.get("transform")))
    return {"text": txt, "canon": canon_fields(txt), "label_key": label_key(txt),
            "cx": c[0], "cy": c[1], "fs_canvas": fs * rm[0], "el": el}


def _el_font_size(raw, default):
    try:
        fs = float(default if raw is None else raw)
    except (TypeError, ValueError):
        return float(default)
    return fs if fs >= 1 else float(default)


def parse_texts(root, rm):
    """All visible <text> elements in document order with inherited font-size / text-anchor."""
    out = []
    states = _paint_states(root)

    def walk(el, inh, parent, depth=0):
        tag = el.tag.split("}")[-1]
        if depth > MAX_DEPTH:
            raise SvgParseError("SVG nesting too deep")
        if tag in NO_DRAW_TAGS:
            return
        st = states.get(el)
        if st is not None and st["blocked"]:
            return
        inh2 = dict(inh)
        for k in ("font-size", "text-anchor"):
            if el.get(k) is not None:
                inh2[k] = el.get(k)
        if tag == "text":
            txt = "".join(el.itertext())
            if st is not None and _is_painted(st) and txt.strip():
                if len(out) >= MAX_TEXTS:
                    raise SvgParseError("text budget exceeded")
                fs = _el_font_size(inh2.get("font-size"), 16)
                line = _text_line(el, rm, fs, inh2.get("text-anchor", "start"))
                line["parent"] = parent
                out.append(line)
        for ch in el:
            walk(ch, inh2, el if tag == "text" else parent, depth + 1)

    walk(root, {}, None)
    return out


def _inherited_text_attr(el, get_parent, name):
    cur = el
    while cur is not None:
        if cur.get(name) is not None:
            return cur.get(name)
        cur = get_parent(cur)
    return None


def reference_annotations(target_svg):
    """Drawn annotations in the target view group: list of {kind, id, el, lines:[{...}]}."""
    root = ET.fromstring(target_svg)
    vb = svg_viewbox(root)
    rm = canvas_root(vb)
    states = _paint_states(root)
    parent_of = {ch: par for par in root.iter() for ch in par}
    out = []
    views = [g for g in root.iter(NS + "g") if (g.get("id") or "").startswith("view-")]
    container = views[0] if views else root
    for g in container.iter(NS + "g"):
        kind = g.get("data-kind")
        if not kind:
            continue
        lines = []
        for t in g.iter(NS + "text"):
            st = states.get(t)
            if st is not None and not _is_painted(st):
                continue
            if "".join(t.itertext()).strip():
                fs_raw = _inherited_text_attr(t, parent_of.get, "font-size")
                anchor = _inherited_text_attr(t, parent_of.get, "text-anchor") or "start"
                lines.append(_text_line(t, rm, _el_font_size(fs_raw, 16), anchor))
        out.append({"kind": kind, "id": g.get("id"), "lines": lines, "el": g})
    return out, rm, vb


def _linear_sum_assignment(cost):
    try:
        from scipy.optimize import linear_sum_assignment
    except Exception as exc:                              # pragma: no cover
        raise SystemExit(f"scipy is required for exact one-to-one matching: {exc}")
    return linear_sum_assignment(cost)


def match_texts(ref_lines, eval_texts, mode="fields"):
    """One-to-one matching of reference text lines to evaluated <text> elements.

    Edge: equal key (four fields for dimensions, normalized full text for labels) and
    visual-centre distance <= max(2 x font size, 8 canvas px).
    Returns {ref_line_index: eval_text_index}."""
    if not ref_lines or not eval_texts:
        return {}
    big = 1e6
    cost = [[big] * len(eval_texts) for _ in ref_lines]
    for i, rl in enumerate(ref_lines):
        tol = pos_tol(rl["fs_canvas"])
        for j, gt in enumerate(eval_texts):
            same = (gt.get("label_key") == rl.get("label_key")) if mode == "label" \
                else (gt["canon"] == rl["canon"])
            if not same:
                continue
            d = math.hypot(gt["cx"] - rl["cx"], gt["cy"] - rl["cy"])
            if d <= tol:
                cost[i][j] = d
    rows, cols = _linear_sum_assignment(cost)
    return {int(i): int(j) for i, j in zip(rows, cols) if cost[i][j] < big}


# =====================================================================  reference specs
def load_metas(data_dir, manifest_path, items):
    import pyarrow.parquet as pq
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    need = defaultdict(set)
    for it in items:
        need[it["family"]].add(it["drawing_id"])
    metas = {}
    for fam, ids in sorted(need.items()):
        info = manifest["families"][fam]
        shard = Path(data_dir) / info["local_path"]
        if not shard.is_file():
            raise SystemExit(f"missing DraftForge shard: {shard}")
        if shard.stat().st_size != info["bytes"] or sha256_file(shard) != info["sha256"]:
            raise SystemExit(f"{shard}: bytes/sha256 differ from the manifest")
        for batch in pq.ParquetFile(shard).iter_batches(batch_size=1024, columns=["id", "meta"]):
            for did, raw in zip(batch.column("id").to_pylist(), batch.column("meta").to_pylist()):
                if did in ids:
                    metas[did] = json.loads(raw)
    missing = sorted({did for ids in need.values() for did in ids if did not in metas})
    if missing:
        raise SystemExit(f"meta not found for {len(missing)} drawings, e.g. {missing[:3]}")
    return metas


def item_scale(it, meta, vb, rm):
    """(mm per canvas px, sc, kx, ky, ppm) for a subset item."""
    sc = rm[0]
    cw, ch = it["crop_wh"]
    if cw <= 0 or ch <= 0:
        raise SystemExit(f"{it.get('item_id')}: non-positive crop_wh {it['crop_wh']!r}")
    kx, ky = cw / vb[2], ch / vb[3]
    views = [v for v in (meta.get("views") or []) if v.get("name") == it["view"]]
    if not views:
        raise SystemExit(f"{it.get('item_id')}: view {it['view']!r} not in meta.views")
    ppm = views[0].get("px_per_mm")
    if not isinstance(ppm, (int, float)) or isinstance(ppm, bool) or not math.isfinite(ppm) or ppm <= 0:
        raise SystemExit(f"{it.get('item_id')}: bad px_per_mm {ppm!r}")
    return math.sqrt((kx / (ppm * sc)) * (ky / (ppm * sc))), sc, kx, ky, ppm


def arrow_tips(group, rm):
    """First point of each arrow subpath = the arrow tip (parse_path handles relative m too)."""
    tips = []
    for p in group.iter(NS + "path"):
        if (p.get("class") or "") == "arrow":
            for sub in parse_path(p.get("d") or "")["samples"]:
                if sub:
                    tips.append(ap(rm, *sub[0]))
    return tips


def _target_linear_signs(grp, rm, p1, p2, mm):
    """Per-endpoint interior signs along n = perpendicular to u, from the target extension lines."""
    dx, dy = p2[0] - p1[0], p2[1] - p1[1]
    L = math.hypot(dx, dy)
    if L < 1e-6:
        return None
    ux, uy = dx / L, dy / L
    nx, ny = -uy, ux
    exts = []
    for path in grp.iter(NS + "path"):
        if (path.get("class") or "") != "ext":
            continue
        for q1, q2 in parse_path(path.get("d") or "")["segs"]:
            c1, c2 = ap(rm, *q1), ap(rm, *q2)
            vx, vy = c2[0] - c1[0], c2[1] - c1[1]
            sl = math.hypot(vx, vy)
            if sl < 1e-6 or abs(vx * ux + vy * uy) / sl > math.sin(math.radians(8)):
                continue
            exts.append((c1, c2))
    signs = []
    for ref in (p1, p2):
        best = None
        for c1, c2 in exts:
            t1 = (c1[0] - ref[0]) * ux + (c1[1] - ref[1]) * uy
            t2 = (c2[0] - ref[0]) * ux + (c2[1] - ref[1]) * uy
            err = max(abs(t1), abs(t2)) * mm
            if err > 2.0:
                continue
            o1 = (c1[0] - ref[0]) * nx + (c1[1] - ref[1]) * ny
            o2 = (c2[0] - ref[0]) * nx + (c2[1] - ref[1]) * ny
            if abs(o1) >= abs(o2):
                cand = (err, 1 if o1 >= 0 else -1)
            else:
                cand = (err, 1 if o2 >= 0 else -1)
            if best is None or cand[0] < best[0]:
                best = cand
        if best is None:
            return None
        signs.append(best[1])
    return tuple(signs)


def feature_cands(T, mm, tip=None, tips=None, poly_cands=None):
    """Geometry circle/arc/curve candidates in target geometry with boundary distance (mm)."""
    probes = tips if tips is not None else [tip]
    if poly_cands is None:
        poly_cands = polyline_circle_cands(T, mm)

    def bd_circ(cx, cy, r):
        return max(abs(math.hypot(p[0] - cx, p[1] - cy) - r) * mm for p in probes)

    def bd_poly(pts):
        return max(pt_poly_dist(p, pts) * mm for p in probes)

    cands = [(bd_circ(cx, cy, r), cx, cy, r, None, True) for (cx, cy, r) in T["circles"]]
    cands += [(bd_circ(cx, cy, r), cx, cy, r, pts, False) for (cx, cy, r, pts) in T["arcs"]]
    cands += [(bd_poly(pts), cx, cy, r, pts, False) for (cx, cy, r, pts) in T["curves"]]
    cands += [(bd_circ(cx, cy, r), cx, cy, r, pts, False) for (cx, cy, r, pts) in poly_cands]
    return cands


def build_specs(item, meta, target_svg):
    """Reference specs for all drawn annotations of one item (in target SVG group order)."""
    anns, rm, vb = reference_annotations(target_svg)
    mm, sc, kx, ky, ppm = item_scale(item, meta, vb, rm)
    T = parse_svg_geometry(target_svg, skip_dim=True)
    poly_T = polyline_circle_cands(T, mm)
    meta_by_id = {a["id"]: a for a in (meta.get("annotations") or [])
                  if a.get("view") == item["view"] and "id" in a}
    specs = []
    for ann in anns:
        kind, gid = ann["kind"], ann["id"]
        if kind not in DIMENSION_KINDS and kind not in EXTRA_KINDS:
            raise SystemExit(f"{item['item_id']}: unknown data-kind {kind!r} ({gid})")
        a = meta_by_id.get(gid)
        if a is None:
            raise SystemExit(f"{item['item_id']}: drawn annotation {gid!r} not in meta.annotations")
        val = a.get("value")
        grp = ann["el"]
        tips = arrow_tips(grp, rm)
        gnums = [n for ln in ann["lines"] for n in ln["canon"][0]]
        has_num = isinstance(val, (int, float)) and not isinstance(val, bool) and \
            any(value_matches(n, val) for n in gnums)
        if kind in DIMENSION_KINDS and ann["lines"] and gnums and not has_num:
            raise ValueError(f"{item['item_id']}/{gid}: reference text numbers {gnums} "
                             f"do not match meta value {val!r}")
        # zero-line annotations are NOT N/A (missing text -> fail); drawn text with NO
        # numeric token at all is N/A; a present number that disagrees is a reference error.
        dim_na = (not gnums) and bool(ann["lines"])
        spec = {"kind": kind, "id": gid, "value": val, "mm": mm, "lines": ann["lines"],
                "consistency_na": (kind not in DIMENSION_KINDS) or dim_na,
                "value_line": None, "value_index": None}
        if kind not in DIMENSION_KINDS:
            spec["na_reason"] = "non_dimension" if kind == "label" else "non_numeric_text"
            specs.append(spec)
            continue
        if not has_num:
            spec["na_reason"] = "non_numeric_text"
        else:
            # first text line carrying the declared value; its numeric index in that line
            for li, ln in enumerate(ann["lines"]):
                for ni, x in enumerate(ln["canon"][0]):
                    if value_matches(x, val):
                        spec["value_line"], spec["value_index"] = li, ni
                        pr = ln["canon"][1]
                        spec["value_prefix"] = pr[ni] if ni < len(pr) else None
                        break
                if spec["value_line"] is not None:
                    break
            if spec["value_line"] is None and ann["lines"]:
                spec["value_line"], spec["value_index"] = 0, 0
                spec["value_prefix"] = None
        if spec["consistency_na"]:
            specs.append(spec)
            continue

        if kind in ("linear", "aligned") and len(tips) == 2:
            spec["p1"], spec["p2"] = tips
            signs = _target_linear_signs(grp, rm, tips[0], tips[1], mm)
            if signs is not None:
                spec["ref_ext_signs"] = signs
            brk = (meta.get("drawing") or {}).get("break")
            if brk:
                pts_px = []
                for tpt in tips:
                    sx = (tpt[0] - rm[4]) / sc
                    sy = (tpt[1] - rm[5]) / sc
                    pts_px.append(((sx - vb[0]) * kx + item["crop_box"][0],
                                   (sy - vb[1]) * ky + item["crop_box"][1]))
                xp = brk.get("x_px")
                if xp and abs(pts_px[0][1] - pts_px[1][1]) < abs(pts_px[0][0] - pts_px[1][0]):
                    lo, hi = sorted([pts_px[0][0], pts_px[1][0]])
                    if lo < min(xp) and hi > max(xp):
                        spec["consistency_na"] = True
                        spec["na_reason"] = "broken_span"
        elif kind == "chamfer":
            if len(tips) == 1:
                tip = tips[0]
                best = None
                for sg in T["segments"]:
                    d = seg_dist(tip, sg["p1"], sg["p2"]) * mm
                    L = math.hypot(sg["p2"][0] - sg["p1"][0], sg["p2"][1] - sg["p1"][1]) * mm
                    if best is None or d < best[0] - 1e-9 or (abs(d - best[0]) < 1e-9 and L > best[1]):
                        best = (d, sg["p1"], sg["p2"], L)
                if best:
                    spec["ref_edge"] = best[1:3]
        elif kind == "diameter" and len(tips) == 2:
            cands = feature_cands(T, mm, tips=tips, poly_cands=poly_T)
            near = [c for c in cands if c[0] <= max(0.02 * float(val), 0.5)]
            if near:
                match = [c for c in near if abs(2 * c[3] * mm - float(val)) <= max(0.05 * float(val), 1.0)]
                pick = min(match or near, key=lambda c: c[0])
                spec["mode"] = "circle"
                spec["ref_center"] = (pick[1], pick[2])
                spec["ref_radius"] = pick[3]
            else:
                spec["mode"] = "span"
                spec["p1"], spec["p2"] = tips[0], tips[1]
        elif kind in ("diameter", "radius", "fillet") and len(tips) == 1:
            cands = feature_cands(T, mm, tip=tips[0], poly_cands=poly_T)
            spec["mode"] = "circle"
            if cands:
                nearc = [c for c in cands if c[0] <= max(1.0, 0.1 * float(val))]
                mult = 2 if kind == "diameter" else 1
                def dim_match(c):
                    return abs(mult * c[3] * mm - float(val)) <= max(0.05 * float(val), 1.0)
                anchor = min(cands, key=lambda c: c[0])
                concentric = [c for c in cands
                              if math.hypot(c[1] - anchor[1], c[2] - anchor[2]) * mm <= 1.0
                              and dim_match(c)]
                match = [c for c in nearc if dim_match(c)]
                if concentric:
                    pick = min(concentric, key=lambda c: c[0])
                elif match:
                    pick = min(match, key=lambda c: c[0])
                elif nearc:
                    pick = min(nearc, key=lambda c: c[0])
                else:
                    pick = anchor
                spec["ref_center"] = (pick[1], pick[2])
                spec["ref_radius"] = pick[3]
        elif kind == "angle":
            arcs = []
            for p in grp.iter(NS + "path"):
                if (p.get("class") or "") == "dim":
                    arcs += parse_path(p.get("d") or "")["arcs"]
            if arcs and len(tips) == 2:
                cx, cy, r = arcs[0][0], arcs[0][1], arcs[0][2]
                vv = ap(rm, cx, cy)
                v1 = (tips[0][0] - vv[0], tips[0][1] - vv[1])
                v2 = (tips[1][0] - vv[0], tips[1][1] - vv[1])
                n1, n2 = math.hypot(*v1), math.hypot(*v2)
                if n1 > 1e-9 and n2 > 1e-9:
                    spec["vertex"] = vv
                    spec["u1"] = (v1[0] / n1, v1[1] / n1)
                    spec["u2"] = (v2[0] / n2, v2[1] / n2)
        specs.append(spec)
    return specs


# =====================================================================  measurement
def len_tol(value, mm):
    return max(LEN_REL_TOL * abs(value), LEN_ABS_CANVAS_PX * mm)


def angle_tol(value):
    return max(ANGLE_REL_TOL * abs(value), ANGLE_ABS_DEG)


def pos_tol(fs_canvas):
    return max(POS_TEXT_MULT * fs_canvas, POS_MIN_PX)


def value_matches(n, value):
    try:
        nf, vf = float(n), float(value)
    except (TypeError, ValueError):
        return False
    return abs(nf - vf) <= max(VALUE_MATCH_ABS, VALUE_MATCH_REL * abs(vf))


def measure_circle_feature_info(spec, geom, mm, kind, cands=None):
    """(family/radius, why, best) for the generated feature corresponding to spec.

    best = (score, dc, dr, cx, cy, r_mm) of the selected measured candidate."""
    ref_center = spec.get("ref_center")
    ref_r = spec.get("ref_radius")
    if not ref_center or ref_r is None:
        return None, "no_ref", None
    ref_r_mm = ref_r * mm
    if cands is None:
        cands = all_circle_cands(geom, mm)
    if not cands:
        return None, "no_gen", None
    window = max(12.0, 0.5 * ref_r_mm)
    scored = []
    for (cx, cy, r) in cands:
        dc = math.hypot(cx - ref_center[0], cy - ref_center[1]) * mm
        if dc > window:
            continue
        rmm = r * mm
        dr = abs(rmm - ref_r_mm)
        scored.append((dr + 0.2 * dc, dc, dr, cx, cy, rmm))
    if not scored:
        return None, "no_nearby", None
    scored.sort(key=lambda z: z[0])
    best = scored[0]
    if kind == "diameter":
        bx, by, br = best[3], best[4], best[5]
        fam = [2 * r * mm for (cx, cy, r) in cands
               if math.hypot(cx - bx, cy - by) * mm <= 1.0 and
               abs(r * mm - br) <= max(0.02 * br, 0.5)]
        return fam, f"dr={best[2]:.2f}", best
    return best[5], f"dr={best[2]:.2f}", best


def measure_circle_feature(spec, geom, mm, kind, cands=None):
    """Radius (or family of diameters) of the generated feature corresponding to spec."""
    val, why, _ = measure_circle_feature_info(spec, geom, mm, kind, cands=cands)
    return val, why


def measure_chamfer(spec, geom, mm):
    if "ref_edge" not in spec:
        return None, "no_ref"
    rp1, rp2 = spec["ref_edge"]
    rmid = ((rp1[0] + rp2[0]) / 2, (rp1[1] + rp2[1]) / 2)
    rv = (rp2[0] - rp1[0], rp2[1] - rp1[1])
    rlen = math.hypot(*rv)
    if rlen < 1e-9:
        return None, "degenerate_ref"
    rux, ruy = rv[0] / rlen, rv[1] / rlen
    cand = []
    for s in geom["segments"]:
        q1, q2 = s["p1"], s["p2"]
        vx, vy = q2[0] - q1[0], q2[1] - q1[1]
        sl = math.hypot(vx, vy)
        if sl * mm < 0.05:
            continue
        if abs((vx * rux + vy * ruy) / sl) < math.cos(math.radians(12)):
            continue
        dm = seg_dist(rmid, q1, q2) * mm
        if dm <= 6.0:
            cand.append((dm, sl * mm))
    if not cand:
        return None, "no_geom"
    cand.sort()
    return cand[0][1] / math.sqrt(2), "seg"


def measure_angle(spec, geom, mm):
    if "vertex" not in spec:
        return None, "no_ref"
    v, u1, u2 = spec["vertex"], spec["u1"], spec["u2"]
    segs = []
    pa = (v[0] + u1[0] * 20 / mm, v[1] + u1[1] * 20 / mm)
    pb = (v[0] + u2[0] * 20 / mm, v[1] + u2[1] * 20 / mm)
    for s in geom["segments"]:
        q1, q2 = s["p1"], s["p2"]
        vx, vy = q2[0] - q1[0], q2[1] - q1[1]
        sl = math.hypot(vx, vy)
        if sl < 1e-6:
            continue
        dmin = min(seg_dist(v, q1, q2), seg_dist(pa, q1, q2), seg_dist(pb, q1, q2))
        if dmin * mm <= 4.0:
            segs.append(math.atan2(vy, vx))
    au1, au2 = math.atan2(u1[1], u1[0]), math.atan2(u2[1], u2[0])

    def ang_diff_deg(a, b):
        d = abs(math.degrees(a - b)) % 180
        return 180 - d if d > 90 else d

    best = None
    for i in range(len(segs)):
        for j in range(i + 1, len(segs)):
            a1, a2 = segs[i], segs[j]
            s_dir = ang_diff_deg(a1, au1) + ang_diff_deg(a2, au2)
            s_swp = ang_diff_deg(a1, au2) + ang_diff_deg(a2, au1)
            score, ra, rb = (s_dir, u1, u2) if s_dir <= s_swp else (s_swp, u2, u1)
            if best is None or score < best[0]:
                # orient each line along the matched reference ray, then measure 0..180 deg
                d1 = (math.cos(a1), math.sin(a1))
                d2 = (math.cos(a2), math.sin(a2))
                if d1[0] * ra[0] + d1[1] * ra[1] < 0:
                    d1 = (-d1[0], -d1[1])
                if d2[0] * rb[0] + d2[1] * rb[1] < 0:
                    d2 = (-d2[0], -d2[1])
                ang = math.degrees(math.acos(max(-1.0, min(1.0, d1[0] * d2[0] + d1[1] * d2[1]))))
                best = (score, ang)
    if best is None:
        return None, "no_geom"
    return best[1], "seg"


# =====================================================================  annotation scoring
def _find_ext_pair(spec, geom, mm):
    """The two extension-line segments nearest the reference dimension endpoints."""
    if "p1" not in spec or "p2" not in spec:
        return None
    p1, p2 = spec["p1"], spec["p2"]
    dx, dy = p2[0] - p1[0], p2[1] - p1[1]
    L = math.hypot(dx, dy)
    if L < 1e-6:
        return None
    ux, uy = dx / L, dy / L
    perp = []
    for seg in geom["segments"]:
        q1, q2 = seg["p1"], seg["p2"]
        vx, vy = q2[0] - q1[0], q2[1] - q1[1]
        sl = math.hypot(vx, vy)
        if sl < 1e-6:
            continue
        if abs((vx * ux + vy * uy) / sl) > math.sin(math.radians(8)):
            continue
        o1 = (q1[0] - p1[0]) * (-uy) + (q1[1] - p1[1]) * ux
        o2 = (q2[0] - p1[0]) * (-uy) + (q2[1] - p1[1]) * ux
        if min(o1, o2) > 3 / mm or max(o1, o2) < -3 / mm:
            continue
        if (o1 <= 0 <= o2) or (o2 <= 0 <= o1):
            if abs(o2 - o1) > 1e-12:
                f = -o1 / (o2 - o1)
                qx, qy = q1[0] + f * (q2[0] - q1[0]), q1[1] + f * (q2[1] - q1[1])
            else:
                qx, qy = 0.5 * (q1[0] + q2[0]), 0.5 * (q1[1] + q2[1])
        else:
            qx, qy = (q1 if abs(o1) < abs(o2) else q2)
        t = (qx - p1[0]) * ux + (qy - p1[1]) * uy
        perp.append((t, sl, q1, q2))
    best = None
    for i, (t0, _, a1, a2) in enumerate(perp):
        for j, (t1, _, b1, b2) in enumerate(perp):
            if i == j or t1 <= t0 or (t1 - t0) < 0.15 * L:
                continue
            score = abs(t0) * mm + abs(t1 - L) * mm
            if best is None or score < best[0]:
                best = (score, (a1, a2), (b1, b2))
    if best and best[0] <= max(0.25 * L * mm, 8.0):
        return best[1], best[2]
    return None


def _ray_intersections(geom, origin, direction, radius, parallel_only=False):
    """First intersections of a ray (caller probes both directions) with geometry primitives.

    parallel_only accepts only feature boundaries locally parallel to the ray (collinear
    line/curve segments, tangent circle/arc points): a ray crossing an unrelated outline
    edge transversally (e.g. a horizontal edge under a vertical measurement ray) is not
    a feature endpoint."""
    ox, oy = origin
    dx, dy = direction
    dl = math.hypot(dx, dy)
    if dl < 1e-12:
        return []
    dx, dy = dx / dl, dy / dl
    tan_tol = math.sin(math.radians(8))
    perp = lambda p: abs((p[0] - ox) * dy - (p[1] - oy) * dx)
    proj = lambda p: (p[0] - ox) * dx + (p[1] - oy) * dy
    hits = []
    for seg in geom["segments"]:
        p1, p2 = seg["p1"], seg["p2"]
        vx, vy = p2[0] - p1[0], p2[1] - p1[1]
        den = dx * vy - dy * vx
        if abs(den) < 1e-9:
            if perp(p1) > 1e-6:
                continue
            s1, s2 = proj(p1), proj(p2)
            lo, hi = min(s1, s2), max(s1, s2)
            if hi >= 0 and lo <= radius:
                s = max(0.0, lo)
                hits.append((s, (ox + s * dx, oy + s * dy)))
            continue
        s = ((p1[0] - ox) * vy - (p1[1] - oy) * vx) / den
        tt = ((p1[0] - ox) * dy - (p1[1] - oy) * dx) / den
        if parallel_only and not seg.get("center"):
            # only a segment endpoint (a feature vertex, e.g. hexagon corner) is a valid
            # feature point for a ray crossing a non-parallel outline edge; centerlines
            # (hole/axis crosshairs) are valid construction features
            if not (-1e-6 <= tt <= 1e-6 or 1 - 1e-6 <= tt <= 1 + 1e-6):
                continue
        if 0 <= s <= radius and -1e-9 <= tt <= 1 + 1e-9:
            hits.append((s, (ox + s * dx, oy + s * dy)))
    def circle_hits(cx, cy, r):
        fx, fy = ox - cx, oy - cy
        b = 2 * (fx * dx + fy * dy)
        c = fx * fx + fy * fy - r * r
        disc = b * b - 4 * c
        if disc < 0:
            if -disc > 1e-6 * max(1.0, r * r):
                return
            disc = 0.0
        for s in ((-b - math.sqrt(disc)) / 2, (-b + math.sqrt(disc)) / 2):
            if 0 <= s <= radius:
                px, py = ox + s * dx, oy + s * dy
                if parallel_only:
                    # tangent parallel to ray <=> radius perpendicular to ray
                    if abs((px - cx) * dx + (py - cy) * dy) > tan_tol * r + 1e-9:
                        continue
                hits.append((s, (px, py)))
    for (cx, cy, r) in geom["circles"]:
        circle_hits(cx, cy, r)
    for (cx, cy, r, pts) in geom["arcs"]:
        if parallel_only:
            circle_hits(cx, cy, r)
        else:
            for i in range(len(pts) - 1):
                p1, p2 = pts[i], pts[i + 1]
                vx, vy = p2[0] - p1[0], p2[1] - p1[1]
                den = dx * vy - dy * vx
                if abs(den) < 1e-9:
                    continue
                s = ((p1[0] - ox) * vy - (p1[1] - oy) * vx) / den
                tt = ((p1[0] - ox) * dy - (p1[1] - oy) * dx) / den
                if 0 <= s <= radius and -1e-9 <= tt <= 1 + 1e-9:
                    hits.append((s, (ox + s * dx, oy + s * dy)))
    for (cx, cy, r, pts) in geom["curves"]:
        for i in range(len(pts) - 1):
            p1, p2 = pts[i], pts[i + 1]
            vx, vy = p2[0] - p1[0], p2[1] - p1[1]
            den = dx * vy - dy * vx
            if abs(den) < 1e-9:
                if perp(p1) > 1e-6:
                    continue
                s1, s2 = proj(p1), proj(p2)
                lo, hi = min(s1, s2), max(s1, s2)
                if hi >= 0 and lo <= radius:
                    s = max(0.0, lo)
                    hits.append((s, (ox + s * dx, oy + s * dy)))
                continue
            if parallel_only:
                continue
            s = ((p1[0] - ox) * vy - (p1[1] - oy) * vx) / den
            tt = ((p1[0] - ox) * dy - (p1[1] - oy) * dx) / den
            if 0 <= s <= radius and -1e-9 <= tt <= 1 + 1e-9:
                hits.append((s, (ox + s * dx, oy + s * dy)))
    hits.sort(key=lambda z: z[0])
    return hits


def _nearest_feature_point(geom, p, ray_dir, radius):
    """Nearest part-geometry point on a boundary locally parallel to ray_dir (within radius)."""
    dx, dy = ray_dir
    dl = math.hypot(dx, dy)
    if dl < 1e-12:
        return None
    dx, dy = dx / dl, dy / dl
    cos_tol = math.cos(math.radians(8))
    best = None
    for seg in geom["segments"]:
        q1, q2 = seg["p1"], seg["p2"]
        vx, vy = q2[0] - q1[0], q2[1] - q1[1]
        sl = math.hypot(vx, vy)
        if sl < 1e-6 or abs((vx * dx + vy * dy) / sl) < cos_tol:
            continue
        L2 = vx * vx + vy * vy
        tt = max(0.0, min(1.0, ((p[0] - q1[0]) * vx + (p[1] - q1[1]) * vy) / L2))
        q = (q1[0] + tt * vx, q1[1] + tt * vy)
        d = math.hypot(p[0] - q[0], p[1] - q[1])
        if d <= radius and (best is None or d < best[0]):
            best = (d, q)
    tangent_pts = []
    for (cx, cy, r) in geom["circles"]:
        for sgn in (1.0, -1.0):
            tangent_pts.append((cx - dy * r * sgn, cy + dx * r * sgn))
    for (cx, cy, r, pts) in geom["arcs"]:
        for sgn in (1.0, -1.0):
            tangent_pts.append((cx - dy * r * sgn, cy + dx * r * sgn))
    for q in tangent_pts:
        d = math.hypot(p[0] - q[0], p[1] - q[1])
        if d <= radius and (best is None or d < best[0]):
            best = (d, q)
    return best


def _nearest_geom_point(geom, p, radius):
    best = None
    for seg in geom["segments"]:
        q1, q2 = seg["p1"], seg["p2"]
        vx, vy = q2[0] - q1[0], q2[1] - q1[1]
        L2 = vx * vx + vy * vy
        if L2 == 0:
            continue
        tt = max(0.0, min(1.0, ((p[0] - q1[0]) * vx + (p[1] - q1[1]) * vy) / L2))
        q = (q1[0] + tt * vx, q1[1] + tt * vy)
        d = math.hypot(p[0] - q[0], p[1] - q[1])
        if d <= radius and (best is None or d < best[0]):
            best = (d, q)
    for (cx, cy, r) in geom["circles"]:
        ang = math.atan2(p[1] - cy, p[0] - cx)
        q = (cx + r * math.cos(ang), cy + r * math.sin(ang))
        d = abs(math.hypot(p[0] - cx, p[1] - cy) - r)
        if d <= radius and (best is None or d < best[0]):
            best = (d, q)
    for (cx, cy, r, pts) in list(geom["arcs"]) + list(geom["curves"]):
        for i in range(len(pts) - 1):
            q1, q2 = pts[i], pts[i + 1]
            vx, vy = q2[0] - q1[0], q2[1] - q1[1]
            L2 = vx * vx + vy * vy
            if L2 == 0:
                continue
            tt = max(0.0, min(1.0, ((p[0] - q1[0]) * vx + (p[1] - q1[1]) * vy) / L2))
            q = (q1[0] + tt * vx, q1[1] + tt * vy)
            d = math.hypot(p[0] - q[0], p[1] - q[1])
            if d <= radius and (best is None or d < best[0]):
                best = (d, q)
    return best


def _linear_anchors(spec, full_geom, p1, p2, mm, part_geom=None):
    """Extension-line feet (preferred) or arrow-marker endpoints near the reference endpoints.

    Foot = the endpoint on the interior side of the dimension line (per-endpoint sign from
    the target extension lines; fallback: endpoint farther from the reference line; if the
    part geometry centroid gives a side, prefer that)."""
    pair = _find_ext_pair(spec, full_geom, mm)
    if pair:
        ux, uy = (p2[0] - p1[0]), (p2[1] - p1[1])
        L = math.hypot(ux, uy)
        nx, ny = -uy / L, ux / L
        signs = list(spec.get("ref_ext_signs") or ())
        anchors = []
        for idx, (q1, q2) in enumerate(pair):
            ref = p1 if idx == 0 else p2
            if len(signs) == 2:
                dot1 = ((q1[0] - ref[0]) * nx + (q1[1] - ref[1]) * ny) * signs[idx]
                dot2 = ((q2[0] - ref[0]) * nx + (q2[1] - ref[1]) * ny) * signs[idx]
                anchors.append(q1 if dot1 >= dot2 else q2)
            else:
                o1 = (q1[0] - ref[0]) * nx + (q1[1] - ref[1]) * ny
                o2 = (q2[0] - ref[0]) * nx + (q2[1] - ref[1]) * ny
                anchors.append(q1 if abs(o1) >= abs(o2) else q2)
        return anchors, "ext"
    marked = []
    for s in full_geom["segments"]:
        el = s["el"]
        if el.tag.split("}")[-1] != "line":
            continue
        for attr, pt in (("marker-start", s["p1"]), ("marker-end", s["p2"])):
            val = (el.get(attr) or "").strip()
            if val.startswith("url("):
                marked.append(pt)
    if marked:
        def nearest_marker(ref):
            if not marked:
                return None
            pt = min(marked, key=lambda q: math.hypot(q[0] - ref[0], q[1] - ref[1]))
            return pt if math.hypot(pt[0] - ref[0], pt[1] - ref[1]) * mm <= 12.0 else None
        a1, a2 = nearest_marker(p1), nearest_marker(p2)
        if a1 is not None and a2 is not None and a1 != a2:
            return [a1, a2], "marker"
    return [p1, p2], "ref"


def measure_linear_geometry(spec, part_geom, full_geom, mm, allow_ext=True,
                            radius_mm=LINEAR_FEATURE_RADIUS_MM):
    """Measured span (mm) from the evaluated PART GEOMETRY (not dimension furniture).

    Anchors come from the evaluated extension-line feet (or marker endpoints / reference
    arrows); from each anchor a short ray along the extension direction finds the part
    feature (fallback: nearest part-geometry point within the radius).  Requires a real
    part-geometry feature near both anchors, so a drawing whose outline is missing or moved
    cannot pass on furniture alone."""
    if "p1" not in spec or "p2" not in spec:
        return None, "no_ref"
    p1, p2 = spec["p1"], spec["p2"]
    dx, dy = p2[0] - p1[0], p2[1] - p1[1]
    L = math.hypot(dx, dy)
    if L < 1e-6:
        return None, "degenerate"
    ux, uy = dx / L, dy / L
    nx, ny = -uy, ux
    radius = radius_mm / mm
    if part_geom is None:
        return None, "no_part_geom"
    if allow_ext:
        anchors, how = _linear_anchors(spec, full_geom, p1, p2, mm, part_geom=part_geom)
    else:
        anchors, how = [p1, p2], "ref"
    ts = []
    for anchor in anchors:
        pt = None
        if how == "ext":
            for sgn in (1.0, -1.0):
                hits = _ray_intersections(part_geom, anchor, (nx * sgn, ny * sgn), radius,
                                          parallel_only=True)
                if hits:
                    pt = hits[0][1]
                    break
            if pt is None:
                near = _nearest_feature_point(part_geom, anchor, (nx, ny), radius)
                if near is not None:
                    pt = near[1]
        else:
            near = _nearest_geom_point(part_geom, anchor, radius)
            if near is not None:
                pt = near[1]
        if pt is None:
            return None, f"no_part_feature({how})"
        ts.append((pt[0] - p1[0]) * ux + (pt[1] - p1[1]) * uy)
    return abs(ts[1] - ts[0]) * mm, f"geometry:{how}"


def _value_role(pfx):
    """Prefix role for locating the declared value token: Ø/R/SØ/SR share one role;
    other prefixes (M, C, ...) and bare numbers keep their own role."""
    if pfx in ("Ø", "SØ", "R", "SR"):
        return "ØR"
    return pfx


def assign_values(specs, eval_texts, hit_owner):
    """Global one-to-one numeric value lookup for applicable dimension annotations.

    Pass 1 matches same-field evaluated texts (unbounded distance, so a moved text keeps its
    value), excluding texts owned by hit matching of another annotation.  Pass 2 falls back
    to the nearest remaining text within position tolerance (so a changed digit/prefix is
    still read), also one-to-one.  A missing declared numeric slot is `no_value` (never borrow
    the last number)."""
    big = 1e9
    out, assigned = {}, {}
    active = [s for s in specs if s["kind"] in DIMENSION_KINDS and not s.get("consistency_na")]
    for s in active:
        if s["value_line"] is None:
            out[s["id"]] = (None, "no_value")
    active = [s for s in active if s["value_line"] is not None]
    if active and eval_texts:
        cost = [[big] * len(eval_texts) for _ in active]
        for i, sp in enumerate(active):
            rl = sp["lines"][sp["value_line"]]
            for j, gt in enumerate(eval_texts):
                if gt["canon"] != rl["canon"]:
                    continue
                owner = hit_owner.get(j)
                if owner is not None and owner != sp["id"]:
                    continue
                cost[i][j] = math.hypot(gt["cx"] - rl["cx"], gt["cy"] - rl["cy"])
        rows, cols = _linear_sum_assignment(cost)
        for i, j in zip(rows, cols):
            if cost[i][j] < big:
                assigned[active[i]["id"]] = int(j)
    used = set(assigned.values())
    remaining = [sp for sp in active if sp["id"] not in assigned]
    avail = [j for j in range(len(eval_texts))
             if j not in used and j not in hit_owner] if remaining else []
    if remaining and avail:
        cost = [[big] * len(avail) for _ in remaining]
        for i, sp in enumerate(remaining):
            rl = sp["lines"][sp["value_line"]]
            tol = pos_tol(rl["fs_canvas"])
            for k, j in enumerate(avail):
                d = math.hypot(eval_texts[j]["cx"] - rl["cx"], eval_texts[j]["cy"] - rl["cy"])
                if d <= tol:
                    cost[i][k] = d
        rows, cols = _linear_sum_assignment(cost)
        for i, k in zip(rows, cols):
            if cost[i][k] < big:
                assigned[remaining[i]["id"]] = int(avail[k])
    for sp in active:
        if sp["id"] not in assigned:
            out[sp["id"]] = (None, "no_text")
            continue
        canon = eval_texts[assigned[sp["id"]]]["canon"]
        nums, prefs = canon[0], canon[1]
        idx = sp["value_index"]
        role = _value_role(sp.get("value_prefix"))
        chosen = None
        if not nums or idx is None or idx >= len(nums):
            out[sp["id"]] = (None, "no_value")
            continue
        if idx < len(prefs) and _value_role(prefs[idx]) == role:
            chosen = nums[idx]
        else:
            cand = [i for i in range(min(len(nums), len(prefs)))
                    if _value_role(prefs[i]) == role]
            if len(cand) == 1:
                chosen = nums[cand[0]]
            else:
                out[sp["id"]] = (None, "no_value")
                continue
        out[sp["id"]] = (chosen, "ok")
    return out


def score_consistency_one(spec, eval_geom, mm, cands=None, value=None, part_geom=None):
    """-> (status, measured, value). status in pass/fail_geom/no_text/no_value/no_geom/na."""
    if spec.get("consistency_na"):
        return "na", None, None
    gv, why = value if value is not None else (None, "no_value")
    if gv is None:
        return ("no_text" if why == "no_text" else "no_value"), None, None
    gv = float(gv)
    kind = spec["kind"]
    if kind in ("linear", "aligned"):
        measured, _ = measure_linear_geometry(spec, part_geom, eval_geom, mm)
        ok = measured is not None and abs(measured - gv) <= len_tol(gv, mm)
    elif kind == "diameter" and spec.get("mode") == "span":
        measured, _ = measure_linear_geometry(spec, part_geom, eval_geom, mm, allow_ext=False)
        ok = measured is not None and abs(measured - gv) <= len_tol(gv, mm)
    elif kind == "diameter":
        fam, _ = measure_circle_feature(spec, part_geom if part_geom is not None else eval_geom,
                                        mm, "diameter", cands=cands)
        measured = min(fam, key=lambda x: abs(x - gv)) if fam else None
        ok = fam is not None and any(abs(x - gv) <= len_tol(gv, mm) for x in fam)
    elif kind in ("radius", "fillet"):
        measured, _ = measure_circle_feature(spec, part_geom if part_geom is not None else eval_geom,
                                             mm, kind, cands=cands)
        ok = measured is not None and abs(measured - gv) <= len_tol(gv, mm)
    elif kind == "chamfer":
        measured, _ = measure_chamfer(spec, part_geom if part_geom is not None else eval_geom, mm)
        ok = measured is not None and abs(measured - gv) <= len_tol(gv, mm)
    elif kind == "angle":
        measured, _ = measure_angle(spec, part_geom if part_geom is not None else eval_geom, mm)
        ok = measured is not None and abs(measured - gv) <= angle_tol(gv)
    else:
        return "na", None, None
    if measured is None:
        return "no_geom", None, gv
    return ("pass" if ok else "fail_geom"), measured, gv


def score_item_dimensions(it, meta, target_svg, eval_svg, scale_mult=1.0, specs=None):
    """Score one item's drawn annotations against an evaluated SVG.

    `specs` may be prebuilt from (it, meta, target_svg) to avoid re-parsing the target when
    scoring several perturbations of the same item."""
    if specs is None:
        specs = build_specs(it, meta, target_svg)
    mm = specs[0]["mm"] * scale_mult if specs else 1.0
    eval_texts = []
    eval_geom = None
    parse_error = False
    circle_cands = []
    part_geom = None
    try:
        eval_geom = parse_svg_geometry(eval_svg)
        eval_texts = parse_texts(eval_geom["root"], eval_geom["rm"])
        part_geom = parse_svg_geometry(eval_svg, skip_furniture=True, skip_nonpart=True)
        if any(s["kind"] in ("diameter", "radius", "fillet") for s in specs):
            circle_cands = all_circle_cands(part_geom, mm)
    except (ET.ParseError, SvgParseError, RecursionError, OverflowError):
        parse_error = True

    # hit rate: one-to-one matching over all reference text lines (dimension + label)
    dim_refs = [s for s in specs if s["kind"] in DIMENSION_KINDS]
    label_refs = [s for s in specs if s["kind"] in EXTRA_KINDS]
    hits, label_hits, blocked_by = {}, {}, {}
    if parse_error:
        hits = {s["id"]: False for s in dim_refs}
        label_hits = {s["id"]: False for s in label_refs}
    else:
        for refs, dest, mode in ((dim_refs, hits, "fields"), (label_refs, label_hits, "label")):
            flat = [(s["id"], li, ln) for s in refs for li, ln in enumerate(s["lines"])]
            mapping = match_texts([x[2] for x in flat], eval_texts, mode=mode)
            if mode == "label":
                mapping = {i: j for i, j in mapping.items() if j not in blocked_by}
            for ridx, eidx in mapping.items():
                blocked_by[eidx] = flat[ridx][0]
            hit_lines = {flat[i][:2] for i in mapping}
            for s in refs:
                dest[s["id"]] = bool(s["lines"]) and all(
                    (s["id"], li) in hit_lines for li in range(len(s["lines"])))

    # consistency
    cons = {}
    if parse_error:
        for s in specs:
            if s["kind"] in DIMENSION_KINDS:
                cons[s["id"]] = ("na" if s.get("consistency_na") else "no_text", None, None)
    else:
        values = assign_values(specs, eval_texts, blocked_by)
        for s in specs:
            if s["kind"] not in DIMENSION_KINDS:
                continue
            cons[s["id"]] = score_consistency_one(s, eval_geom, mm,
                                                  cands=circle_cands, value=values.get(s["id"]),
                                                  part_geom=part_geom)

    # per-kind counters (the serialized nested dicts are the single source of truth)
    hit_by_kind, cons_by_kind = {}, {}
    status_k = Counter()
    for s in dim_refs:
        k = s["kind"]
        hb = hit_by_kind.setdefault(k, {"n": 0, "hit": 0})
        hb["n"] += 1
        hb["hit"] += 1 if hits[s["id"]] else 0
        cb = cons_by_kind.setdefault(k, {"n": 0, "applicable": 0, "pass": 0, "na": 0})
        st = cons[s["id"]][0]
        cb["n"] += 1
        if st == "na":
            cb["na"] += 1
        else:
            cb["applicable"] += 1
            cb["pass"] += 1 if st == "pass" else 0
        status_k[st] += 1
    lab_n = len(label_refs)
    lab_h = sum(1 for s in label_refs if label_hits[s["id"]])
    return {
        "n_dims": len(dim_refs), "dim_hit": sum(v["hit"] for v in hit_by_kind.values()),
        "n_labels": lab_n, "label_hit": lab_h,
        "consistency_applicable": sum(v["applicable"] for v in cons_by_kind.values()),
        "consistency_pass": sum(v["pass"] for v in cons_by_kind.values()),
        "consistency_na": sum(v["na"] for v in cons_by_kind.values()),
        "parse_error": parse_error,
        "hit_by_kind": {k: v for k, v in hit_by_kind.items() if k in DIMENSION_KINDS},
        "consistency_by_kind": {k: v for k, v in cons_by_kind.items() if k in DIMENSION_KINDS},
        "consistency_status": dict(status_k),
        "specs": specs, "hits": hits, "label_hits": label_hits, "cons": cons,
    }


ROW_SUMMARY_KEYS = ("n_dims", "dim_hit", "n_labels", "label_hit", "consistency_applicable",
                    "consistency_pass", "consistency_na", "parse_error",
                    "hit_by_kind", "consistency_by_kind", "consistency_status")


def row_summary(r):
    return {k: r[k] for k in ROW_SUMMARY_KEYS}


def aggregate_rows(rows):
    """Sum counters over item summary rows into one summary dict."""
    hit, cons = {}, {}
    status = Counter()
    for r in rows:
        for k, v in r["hit_by_kind"].items():
            dst = hit.setdefault(k, {"n": 0, "hit": 0})
            dst["n"] += v["n"]
            dst["hit"] += v["hit"]
        for k, v in r["consistency_by_kind"].items():
            dst = cons.setdefault(k, {"n": 0, "applicable": 0, "pass": 0, "na": 0})
            for f in ("n", "applicable", "pass", "na"):
                dst[f] += v[f]
        status.update(r["consistency_status"])
    n_dim = sum(v["n"] for v in hit.values())
    n_hit = sum(v["hit"] for v in hit.values())
    app = sum(v["applicable"] for v in cons.values())
    passed = sum(v["pass"] for v in cons.values())
    n_lab = sum(r["n_labels"] for r in rows)
    n_lab_hit = sum(r["label_hit"] for r in rows)
    return {
        "n_items": len(rows),
        "n_dims": n_dim, "dim_hit": n_hit,
        "dim_hit_rate": round(n_hit / n_dim, 6) if n_dim else None,
        "n_labels": n_lab, "label_hit": n_lab_hit,
        "label_hit_rate": round(n_lab_hit / n_lab, 6) if n_lab else None,
        "consistency_applicable": app, "consistency_pass": passed,
        "consistency_rate": round(passed / app, 6) if app else None,
        "consistency_na": sum(v["na"] for v in cons.values()),
        "consistency_status": dict(status),
        "parse_error_items": sum(1 for r in rows if r["parse_error"]),
        "hit_by_kind": {k: {"n": v["n"], "hit": v["hit"],
                            "rate": round(v["hit"] / v["n"], 6)}
                        for k, v in hit.items() if k in DIMENSION_KINDS},
        "consistency_by_kind": {
            k: {"n": v["n"], "applicable": v["applicable"], "pass": v["pass"],
                "na": v["na"],
                "rate": round(v["pass"] / v["applicable"], 6) if v["applicable"] else None}
            for k, v in cons.items() if k in DIMENSION_KINDS},
    }


# =====================================================================  perturbations & blind spots
def _canon_numeric_positions(text):
    """(start, end, float) spans of numeric tokens after the same decimal normalization."""
    norm = _norm_numeric(text)
    return [(m.start(), m.end(), float(m.group(0)))
            for m in re.finditer(r"-?\d+(?:\.\d+)?", norm)], norm


def _format_like(orig, value):
    if "." in orig:
        dec = len(orig.split(".")[1])
        return f"{value:.{dec}f}"
    return str(int(math.floor(value + 0.5)))


def _annotation_group(root, gid):
    return [g for g in root.iter(NS + "g") if g.get("id") == gid and g.get("data-kind")][0]


def _set_text(t, new):
    for ch in list(t):
        t.remove(ch)
    t.text = new


def _bump_numbers(text, match_value=None):
    """Rewrite numeric tokens (+max(1, 10%)): all of them, or the first token matching value."""
    spans, norm = _canon_numeric_positions(text)
    if not spans:
        return None
    delta = lambda v: v + max(1.0, 0.1 * abs(v))
    if match_value is not None:
        for a, b, val in spans:
            if re.match(r"\s*X\s*(?=[A-ZØ⌀])", norm[b:]):
                continue                                  # 8X is a count prefix, not the value
            if value_matches(val, match_value):
                return norm[:a] + _format_like(norm[a:b], delta(val)) + norm[b:]
        return None
    out, last = [], 0
    for a, b, val in spans:
        out.append(norm[last:a])
        out.append(_format_like(norm[a:b], delta(val)))
        last = b
    out.append(norm[last:])
    return "".join(out)


def perturb_change_digit(target_svg, spec):
    """Change the numeric token equal to the declared value by +max(1, 10%)."""
    root = ET.fromstring(target_svg)
    grp = _annotation_group(root, spec["id"])
    for t in grp.iter(NS + "text"):
        new = _bump_numbers("".join(t.itertext()), match_value=spec["value"])
        if new is not None:
            _set_text(t, new)
            return ET.tostring(root, encoding="unicode")
    return None


def perturb_move_text(target_svg, spec):
    """Translate all text elements of the annotation by 5 x position tolerance (+x)."""
    root = ET.fromstring(target_svg)
    rm = canvas_root(svg_viewbox(root))
    grp = _annotation_group(root, spec["id"])
    texts = list(grp.iter(NS + "text"))
    if not texts:
        return None
    tol_px = pos_tol(max(ln["fs_canvas"] for ln in spec["lines"]))
    dx = 5.0 * tol_px / rm[0]              # canvas px -> svg user units
    for t in texts:
        tr = t.get("transform")
        t.set("transform", f"translate({dx:.4f} 0)" + (f" {tr}" if tr else ""))
    return ET.tostring(root, encoding="unicode")


def perturb_swap_prefix(target_svg, spec):
    """Swap the first Ø <-> R prefix symbol in the annotation text."""
    root = ET.fromstring(target_svg)
    grp = _annotation_group(root, spec["id"])
    for t in grp.iter(NS + "text"):
        raw = "".join(t.itertext())
        new = None
        if "Ø" in raw:
            new = raw.replace("Ø", "R", 1)
        else:
            m = re.search(r"(?<![A-Z])R(?=\s?\d)", raw)
            if m:
                new = raw[:m.start()] + "Ø" + raw[m.end():]
        if new is not None and new != raw:
            _set_text(t, new)
            return ET.tostring(root, encoding="unicode")
    return None


def perturb_delete_dimension(target_svg, spec):
    root = ET.fromstring(target_svg)
    parent = {c: p for p in root.iter() for c in p}
    parent[_annotation_group(root, spec["id"])].remove(_annotation_group(root, spec["id"]))
    return ET.tostring(root, encoding="unicode")


def perturb_geometry_only(target_svg, frac=GEOMETRY_SHIFT_FRAC):
    """Translate the part-geometry layer (everything outside the dims group) by frac x view width.
    Dimension furniture (extension lines, arrows, labels) stays put."""
    root = ET.fromstring(target_svg)
    vb = svg_viewbox(root)
    dx = frac * vb[2]
    moved = ET.Element(NS + "g", {"transform": f"translate({dx:.4f} 0)"})
    view = None
    for g in root.iter(NS + "g"):
        if g.get("class") == "view":
            view = g
            break
    container = view if view is not None else root
    for child in list(container):
        tag = child.tag.split("}")[-1]
        if tag == "style" or (tag == "g" and child.get("class") == "dims"):
            continue
        container.remove(child)
        moved.append(child)
    container.append(moved)
    return ET.tostring(root, encoding="unicode")


def perturb_shift_view(target_svg, frac=BLIND_SHIFT_ALL_FRAC):
    """Translate the whole view (part geometry + dimension furniture + labels) by frac x view width."""
    root = ET.fromstring(target_svg)
    vb = svg_viewbox(root)
    moved = ET.Element(NS + "g", {"transform": f"translate({frac * vb[2]:.4f} 0)"})
    view = next((g for g in root.iter(NS + "g") if g.get("class") == "view"), None)
    container = view if view is not None else root
    for child in list(container):
        if child.tag.split("}")[-1] == "style":
            continue
        container.remove(child)
        moved.append(child)
    container.append(moved)
    return ET.tostring(root, encoding="unicode")


def perturb_all_dimension_numbers(target_svg):
    """Apply the change_digit bump to every number inside every dimension annotation."""
    root = ET.fromstring(target_svg)
    for g in root.iter(NS + "g"):
        if not g.get("data-kind") or g.get("data-kind") == "label":
            continue
        for t in g.iter(NS + "text"):
            new = _bump_numbers("".join(t.itertext()))
            if new is not None:
                _set_text(t, new)
    return ET.tostring(root, encoding="unicode")


def _existing_metrics(gen_svg, target_svg):
    """Frozen #32 line F1 and h006/h009 text recalls (same functions, same wording;
    unrenderable output zeroes every recall, as in h009_score.score_item)."""
    f1, renderable = None, False
    if gen_svg is not None:
        try:
            res = eval_render.score_one(gen_svg, target_svg, SIZE, TOL, INK)
            f1, renderable = res["line_f1"], res["renderable"]
        except Exception:
            f1, renderable = None, False
    dim_pieces = sc.dimension_pieces(target_svg)
    ref_dim = " ".join(dim_pieces)
    tm = h6.text_metrics(gen_svg or "", ref_dim)
    ex = sc.exact_text_recall(gen_svg or "", dim_pieces)
    if not renderable:
        tm = {k: (0.0 if v is not None else None) for k, v in tm.items()}
        ex = 0.0 if ex is not None else None
    return {
        "line_f1": None if f1 is None else round(f1, 6),
        "dim_numeric_recall_h006": tm["numeric_recall"],
        "dim_token_recall_h006": tm["token_recall"],
        "dim_exact_recall": ex,
    }


# =====================================================================  modes
def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_target(subset_dir, it):
    """Read a frozen target SVG and verify its SHA-256 against items.jsonl."""
    p = Path(subset_dir) / it["target_file"]
    raw = p.read_bytes()
    if ms.sha256_bytes(raw) != it["target_sha256"]:
        raise SystemExit(f"{p}: target sha256 differs from items.jsonl")
    return raw.decode("utf-8")


def verify_baseline_scores(raw_bytes):
    """Bind exp003 scores.json to the frozen sha256 credential and schema/subset."""
    actual = ms.sha256_bytes(raw_bytes)
    if actual != EXP003_SCORES_SHA256:
        raise SystemExit(f"baseline scores SHA-256 differs from the frozen exp003 credential "
                         f"({actual[:16]} != {EXP003_SCORES_SHA256[:16]}); "
                         f"pass --baseline-scores '' to score independently")
    baseline = json.loads(raw_bytes.decode("utf-8"))
    if baseline.get("schema") != "h009-scores-v1" or \
            (baseline.get("subset") or {}).get("items_sha256") != FROZEN_ITEMS_SHA256:
        raise SystemExit("baseline scores are not the frozen #32 scores.json "
                         "(schema/subset hash mismatch)")
    return baseline


def verify_baseline_output_manifest(raw_bytes):
    """Bind the #32 output manifest to the fixed scores/zip credentials."""
    manifest = json.loads(raw_bytes.decode("utf-8"))
    if manifest.get("schema") != "h009-dim-baseline-outputs-v1":
        raise SystemExit("bad baseline output manifest schema")
    if manifest.get("baseline_scores_sha256") != EXP003_SCORES_SHA256:
        raise SystemExit("baseline output manifest does not bind the frozen exp003 scores hash")
    if manifest.get("source_zip_sha256") != EXP003_SOURCE_ZIP_SHA256:
        raise SystemExit("baseline output manifest does not bind the frozen #32 zip hash")
    return manifest


def verify_baseline_output(item_id, raw_bytes, manifest):
    """Bind a scored SVG byte-for-byte to the #32 baseline output manifest."""
    expected = (manifest.get("svg_sha256") or {}).get(item_id)
    if expected is None:
        raise SystemExit(f"{item_id}: not in the #32 baseline output manifest")
    actual = ms.sha256_bytes(raw_bytes) if raw_bytes is not None else None
    if actual != expected:
        raise SystemExit(f"{item_id}: output SVG differs from the #32 baseline manifest "
                         f"(pass --baseline-scores '' to score this directory independently)")


def _write_json_atomic(path, report):
    """Serialize first, then write tmp + fsync + os.replace (never truncate a good old file)."""
    text = json.dumps(report, indent=1, ensure_ascii=False, allow_nan=False) + "\n"
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp.{os.getpid()}")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except Exception:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def _gate_perturbations(table):
    """K2: all five perturbation directions must hold, else the selftest fails loudly."""
    expected = {"change_digit", "move_text", "swap_prefix", "delete_dimension", "scale_change"}
    missing = sorted(expected - set(table))
    if missing:
        raise SystemExit(f"perturbation check FAILED: missing {missing}")
    failed = sorted(k for k in expected if not table[k].get("passed"))
    if failed:
        raise SystemExit(f"perturbation check FAILED: {failed}: "
                         f"{ {k: table[k].get('reasons') for k in failed} }")


def _display_path(path):
    """Repo-relative path for committed reports (no local absolute path / user name)."""
    try:
        return str(Path(path).resolve().relative_to(ROOT))
    except ValueError:
        return Path(path).name


def load_items_and_check(subset_dir):
    items_bytes = (Path(subset_dir) / "items.jsonl").read_bytes()
    sha = ms.sha256_bytes(items_bytes)
    if sha != FROZEN_ITEMS_SHA256:
        raise SystemExit(f"{subset_dir}/items.jsonl is not the frozen subset "
                         f"(sha256 {sha[:16]} != {FROZEN_ITEMS_SHA256[:16]})")
    items = [json.loads(l) for l in items_bytes.decode("utf-8").splitlines() if l.strip()]
    return items


def mode_score(args, items, metas):
    gen_dir = Path(args.gen_dir)
    if not gen_dir.is_dir():
        raise SystemExit(f"--gen-dir not found: {gen_dir}")
    want = set(args.layers.split(","))
    unknown = want - set(LAYERS)
    if unknown or not want:
        raise SystemExit(f"--layers must be a non-empty subset of {LAYERS}")
    baseline = None
    baseline_scores_sha = None
    baseline_manifest_sha = None
    if args.baseline_scores:
        bp = Path(args.baseline_scores)
        if not bp.is_file():
            raise SystemExit(f"--baseline-scores not found: {bp}")
        bp_bytes = bp.read_bytes()
        baseline_scores_sha = ms.sha256_bytes(bp_bytes)
        baseline = verify_baseline_scores(bp_bytes)
    base_rows, base_layers, baseline_manifest = {}, set(), None
    if baseline is not None:
        mp = Path(args.baseline_outputs)
        if not mp.is_file():
            raise SystemExit(f"baseline output manifest not found: {mp} "
                             f"(pass --baseline-scores '' to score independently)")
        mp_bytes = mp.read_bytes()
        baseline_manifest_sha = ms.sha256_bytes(mp_bytes)
        baseline_manifest = verify_baseline_output_manifest(mp_bytes)
        base_layers = set(baseline.get("layers", {}))
        for r in baseline.get("rows", []):
            base_rows[r["item_id"]] = r
    rows, n_verified = [], 0
    for it in items:
        if it["layer"] not in want:
            continue
        target_svg = read_target(args.subset, it)
        out_path = gen_dir / f"{it['item_id']}.svg"
        raw = None
        try:
            raw = out_path.read_bytes()
        except FileNotFoundError:
            raw = None
        except OSError as exc:
            raise SystemExit(f"cannot read output {out_path}: {exc}")
        if baseline is not None and it["layer"] in base_layers:
            verify_baseline_output(it["item_id"], raw, baseline_manifest)
            n_verified += 1
        try:
            ev = "" if raw is None else raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise SystemExit(f"output is not valid UTF-8: {out_path}: {exc}")
        r = score_item_dimensions(it, metas[it["drawing_id"]], target_svg, ev)
        row = {"item_id": it["item_id"], "layer": it["layer"], "family": it["family"],
               "view": it["view"], "projection": it["projection"], "view_kind": it["view_kind"]}
        row.update(row_summary(r))
        if baseline is not None and it["layer"] in base_layers:
            br = base_rows.get(it["item_id"])
            if br is None:
                raise SystemExit(f"baseline scores missing item {it['item_id']}")
            row["line_f1"] = br.get("line_f1")
            row["dim_numeric_recall_h006"] = br.get("dim_numeric_recall")
            row["dim_exact_recall"] = br.get("dim_exact_recall")
            row["renderable"] = br.get("renderable")
        rows.append(row)
    layers = {}
    for layer in sorted(want):
        sub = [r for r in rows if r["layer"] == layer]
        layers[layer] = aggregate_rows(sub)
        if baseline is not None:
            bs = baseline.get("layers", {}).get(layer, {})
            layers[layer]["exp003"] = {
                "line_f1_all_mean": bs.get("line_f1_all_mean"),
                "line_f1_renderable_mean": bs.get("line_f1_renderable_mean"),
                "renderable_rate": bs.get("renderable_rate"),
                "dim_numeric_recall_mean": bs.get("dim_numeric_recall_mean"),
                "dim_exact_recall_mean": bs.get("dim_exact_recall_mean"),
            }
    report = {
        "schema": "h009-dim-metrics-scores-v1",
        "subset": {"items_sha256": FROZEN_ITEMS_SHA256, "n_items": len(items),
                   "layers": sorted(want)},
        "gen_dir": _display_path(gen_dir),
        "frozen_rules": FROZEN_RULES,
        "baseline_scores": _display_path(args.baseline_scores) if baseline is not None else None,
        "baseline_binding": {
            "baseline_scores": _display_path(args.baseline_scores),
            "baseline_scores_sha256": baseline_scores_sha,
            "output_manifest": _display_path(args.baseline_outputs),
            "output_manifest_sha256": baseline_manifest_sha,
            "source_zip_sha256": (baseline_manifest or {}).get("source_zip_sha256"),
            "n_outputs_verified": n_verified,
        } if baseline is not None else None,
        "layers": layers,
        "rows": rows,
    }
    return report


def mode_selftest(args, items, metas):
    # 1) truth self-check over ALL items: hit must be 1.0, consistency applicable all pass
    id_rows, id_details, na_ids = [], [], []
    truth_by_id, specs_by_id, svg_by_id = {}, {}, {}
    for it in items:
        iid = it["item_id"]
        meta = metas[it["drawing_id"]]
        target_svg = read_target(args.subset, it)
        specs = build_specs(it, meta, target_svg)
        r = score_item_dimensions(it, meta, target_svg, target_svg, specs=specs)
        truth_by_id[iid] = r
        specs_by_id[iid] = specs
        svg_by_id[iid] = target_svg
        id_rows.append(row_summary(r))
        for s in r["specs"]:
            if s["kind"] in DIMENSION_KINDS and s.get("consistency_na"):
                na_ids.append({"item_id": iid, "spec_id": s["id"], "kind": s["kind"],
                               "reason": s.get("na_reason", "na")})
        fails = []
        for s in r["specs"]:
            if s["kind"] in DIMENSION_KINDS:
                if not r["hits"][s["id"]]:
                    fails.append(f"hit:{s['kind']}:{s['id']}")
                st = r["cons"][s["id"]][0]
                if st not in ("pass", "na"):
                    fails.append(f"cons:{s['kind']}:{s['id']}:{st}")
            elif s["kind"] in EXTRA_KINDS and not r["label_hits"][s["id"]]:
                fails.append(f"hit:{s['kind']}:{s['id']}")
        if fails:
            id_details.append({"item_id": iid, "fails": fails})
    identity = aggregate_rows(id_rows)
    identity["all_items"] = True
    counts_ok = all(identity.get(k) == v for k, v in FROZEN_TRUTH.items())
    if not counts_ok or identity["dim_hit"] != identity["n_dims"] \
            or identity["label_hit"] != identity["n_labels"] \
            or identity["consistency_pass"] != identity["consistency_applicable"] or id_details:
        raise SystemExit(f"truth self-check FAILED: "
                         f"{json.dumps({'identity': identity, 'expected': FROZEN_TRUTH, 'details': id_details[:5]})}")

    # 2) perturbations on L1+L2 (one annotation per item per kind; scale acts on the whole item)
    test_items = [it for it in items if it["layer"] in ("L1", "L2")]
    base_agg = aggregate_rows([truth_by_id[it["item_id"]] for it in test_items])
    table = {}

    def before_after(kind, det, agg, expect_hit, expect_cons, expect_cons_after=None):
        ok, reasons = True, []
        if expect_hit == "down":
            if det is not None:
                bad = [d for d in det if not (d["hit_before"] and not d["hit_after"])]
                if bad:
                    ok = False
                    reasons.append(f"hit not dropped for {len(bad)}")
            if not agg["dim_hit"] < base_agg["dim_hit"]:
                ok = False
                reasons.append("hit rate did not drop")
        elif agg["dim_hit"] != base_agg["dim_hit"]:
            ok = False
            reasons.append("hit count changed unexpectedly")
        if expect_cons == "down":
            if det is not None:
                bad = [d for d in det
                       if not (d["cons_before"] == "pass" and d["cons_after"] != "pass")]
                if bad:
                    ok = False
                    reasons.append(f"consistency not dropped for {len(bad)}: "
                                   f"{[(d['item_id'], d['spec_id'], d['cons_after']) for d in bad[:3]]}")
            if not (agg["consistency_rate"] is not None and base_agg["consistency_rate"] is not None
                    and agg["consistency_rate"] < base_agg["consistency_rate"]):
                ok = False
                reasons.append("consistency rate did not drop")
        elif agg["consistency_rate"] != base_agg["consistency_rate"]:
            ok = False
            reasons.append("consistency rate changed unexpectedly")
        if det is not None and expect_cons_after is not None:
            bad_st = [d for d in det if d["cons_after"] != expect_cons_after]
            if bad_st:
                ok = False
                reasons.append(f"consistency status != {expect_cons_after} for {len(bad_st)}: "
                               f"{[(d['item_id'], d['spec_id'], d['cons_after']) for d in bad_st[:3]]}")
        if det is not None and not det:
            ok = False
            reasons.append("no annotations were perturbed")
        return {
            "n_items": len(test_items), "annotations_targeted": len(det) if det is not None else None,
            "aggregate_before": {k: base_agg[k] for k in
                                 ("dim_hit_rate", "consistency_rate", "dim_hit",
                                  "consistency_pass", "consistency_applicable")},
            "aggregate_after": {k: agg[k] for k in
                                ("dim_hit_rate", "consistency_rate", "dim_hit",
                                 "consistency_pass", "consistency_applicable")},
            "detections": det,
            "expected": {"hit": expect_hit, "consistency": expect_cons},
            "passed": ok, "reasons": reasons,
        }

    def pick_spec(specs, pred):
        return next((x for x in specs if x["kind"] in DIMENSION_KINDS
                     and not x.get("consistency_na") and pred(x)), None)

    single_defs = [
        ("change_digit", lambda x: x["value_line"] is not None,
         lambda svg, s: perturb_change_digit(svg, s), "down", "down", "fail_geom"),
        ("move_text", lambda x: True,
         lambda svg, s: perturb_move_text(svg, s), "down", "unchanged", "pass"),
        ("swap_prefix",
         lambda x: x["value_line"] is not None and
         any(p in ("Ø", "R") for p in x["lines"][x["value_line"]]["canon"][1]),
         lambda svg, s: perturb_swap_prefix(svg, s), "down", "unchanged", "pass"),
        ("delete_dimension", lambda x: True,
         lambda svg, s: perturb_delete_dimension(svg, s), "down", "down", "no_text"),
    ]
    for kind, pred, fn, exp_hit, exp_cons, exp_after in single_defs:
        perturbed, det = {}, []
        for it in test_items:
            iid = it["item_id"]
            s = pick_spec(specs_by_id[iid], pred)
            if s is None:
                continue
            ps = fn(svg_by_id[iid], s)
            if ps is None:
                raise SystemExit(f"{kind}: perturbation could not be applied to {iid}/{s['id']}")
            r = score_item_dimensions(it, metas[it["drawing_id"]], svg_by_id[iid], ps,
                                      specs=specs_by_id[iid])
            perturbed[iid] = r
            b = truth_by_id[iid]
            det.append({"item_id": iid, "spec_id": s["id"],
                        "hit_before": b["hits"].get(s["id"]),
                        "hit_after": r["hits"].get(s["id"]),
                        "cons_before": b["cons"].get(s["id"], ("na",))[0],
                        "cons_after": r["cons"].get(s["id"], ("na",))[0]})
        rows = [perturbed.get(it["item_id"], truth_by_id[it["item_id"]]) for it in test_items]
        table[kind] = before_after(kind, det, aggregate_rows(rows), exp_hit, exp_cons, exp_after)

    # scale_change x2 on the whole item: hit unchanged, consistency drops (length/radius
    # kinds drop; the 6 angle annotations are scale-invariant and must stay pass)
    base_rows = [truth_by_id[it["item_id"]] for it in test_items]
    rows = [score_item_dimensions(it, metas[it["drawing_id"]], svg_by_id[it["item_id"]],
                                  svg_by_id[it["item_id"]], scale_mult=2.0,
                                  specs=specs_by_id[it["item_id"]]) for it in test_items]
    scale_entry = before_after("scale_change", None, aggregate_rows(rows), "unchanged", "down")
    by_kind = {}
    det = []
    for it, b, r in zip(test_items, base_rows, rows):
        iid = it["item_id"]
        if b["dim_hit"] != r["dim_hit"] or b["label_hit"] != r["label_hit"]:
            scale_entry["passed"] = False
            scale_entry["reasons"].append("scale_change altered hit count")
        for s in b["specs"]:
            if s["kind"] not in DIMENSION_KINDS or s.get("consistency_na"):
                continue
            cb = b["cons"].get(s["id"], ("na", None, None))
            ca = r["cons"].get(s["id"], ("na", None, None))
            det.append({"item_id": iid, "spec_id": s["id"], "kind": s["kind"], "value": s["value"],
                        "cons_before": cb[0], "cons_after": ca[0],
                        "measured_before": None if cb[1] is None else round(cb[1], 4),
                        "measured_after": None if ca[1] is None else round(ca[1], 4)})
        for k, v in b["consistency_by_kind"].items():
            w = r["consistency_by_kind"].get(k, {})
            dst = by_kind.setdefault(k, {"applicable": 0, "pass_before": 0, "pass_after": 0})
            dst["applicable"] += v["applicable"]
            dst["pass_before"] += v["pass"]
            dst["pass_after"] += w.get("pass", 0)
    bad_before = [d for d in det if d["cons_before"] != "pass"]
    bad_len = [d for d in det if d["kind"] != "angle" and d["cons_after"] == "pass"]
    bad_angle = [d for d in det if d["kind"] == "angle" and d["cons_after"] != "pass"]
    if bad_before:
        scale_entry["passed"] = False
        scale_entry["reasons"].append(f"{len(bad_before)} annotations not pass before scale")
    if bad_len:
        scale_entry["passed"] = False
        scale_entry["reasons"].append(f"{len(bad_len)} non-angle annotations still pass after scale: "
                                      f"{[(d['item_id'], d['spec_id'], d['kind'], d['measured_before'], d['measured_after']) for d in bad_len[:5]]}")
    if bad_angle:
        scale_entry["passed"] = False
        scale_entry["reasons"].append(f"{len(bad_angle)} angle annotations changed after scale")
    if not det:
        scale_entry["passed"] = False
        scale_entry["reasons"].append("no annotations were perturbed")
    scale_entry["annotations_targeted"] = len(det)
    scale_entry["detections"] = det
    scale_entry["by_kind"] = by_kind
    table["scale_change"] = scale_entry
    _gate_perturbations(table)

    # 3) constructed blind-spot examples (fixed L1 items, fixed shifts)
    def example_entry(it, construction, eval_svg):
        r = score_item_dimensions(it, metas[it["drawing_id"]], svg_by_id[it["item_id"]],
                                  eval_svg, specs=specs_by_id[it["item_id"]])
        return {
            "item_id": it["item_id"], "construction": construction,
            "existing": _existing_metrics(eval_svg, svg_by_id[it["item_id"]]),
            "dim_hit_rate": round(r["dim_hit"] / r["n_dims"], 6) if r["n_dims"] else None,
            "consistency_rate": round(r["consistency_pass"] / r["consistency_applicable"], 6)
            if r["consistency_applicable"] else None,
            "n_dims": r["n_dims"], "consistency_applicable": r["consistency_applicable"],
            "consistency_status": r["consistency_status"],
        }

    ex1 = _find_item(test_items, BLIND_SPOT_F1_HIGH_ITEM)
    e1 = example_entry(ex1, "every number in every dimension annotation += max(1, 10%)",
                       perturb_all_dimension_numbers(svg_by_id[ex1["item_id"]]))
    ex2 = _find_item(test_items, BLIND_SPOT_F1_LOW_ITEM)
    e2 = example_entry(
        ex2,
        f"whole view (part geometry + dimension furniture + labels) translated by "
        f"{BLIND_SHIFT_ALL_FRAC:.0%} of viewBox width",
        perturb_shift_view(svg_by_id[ex2["item_id"]], frac=BLIND_SHIFT_ALL_FRAC))
    examples = {"f1_high_dims_wrong": e1, "f1_low_dims_right": e2}
    f1_1, f1_2 = e1["existing"]["line_f1"], e2["existing"]["line_f1"]
    if not (f1_1 is not None and f1_1 >= BLIND_F1_HIGH_MIN and
            e1["dim_hit_rate"] == 0.0 and e1["consistency_rate"] == 0.0):
        raise SystemExit(f"blind-spot example (a) failed its purpose: {e1}")
    if not (f1_2 is not None and f1_2 <= BLIND_F1_LOW_MAX and
            e2["dim_hit_rate"] == 1.0 and e2["consistency_rate"] == 1.0):
        raise SystemExit(f"blind-spot example (b) failed its purpose: {e2}")

    return {
        "schema": "h009-dim-ruler-selftest-v1",
        "frozen_rules": FROZEN_RULES,
        "truth_self_check": identity,
        "consistency_na_ids": sorted(na_ids, key=lambda x: (x["item_id"], x["spec_id"])),
        "perturbations": table,
        "blind_spots": examples,
    }


def _find_item(items, item_id):
    for it in items:
        if it["item_id"] == item_id:
            return it
    raise SystemExit(f"fixed blind-spot item not in subset: {item_id}")


def score_exp002_drawing(meta, svg):
    """Consistency check on one exp002 synthetic drawing (JSON annotations + layered SVG)."""
    geom = parse_svg_geometry(svg)
    part_geom = parse_svg_geometry(svg, skip_furniture=True, skip_nonpart=True)
    rm = geom["rm"]
    scale = meta.get("scale")
    if not isinstance(scale, (int, float)) or isinstance(scale, bool) or not math.isfinite(scale) \
            or scale <= 0:
        raise SystemExit(f"exp002 bad scale: {scale!r}")
    scale = float(scale)
    mm = (max(geom["vb"][2], geom["vb"][3]) / CANVAS) / scale   # actual mm per canvas px
    cands = all_circle_cands(part_geom, mm)
    views = {v["id"]: v for v in meta["views"]}
    ok = 0
    by_type = Counter()
    for dim in meta["dimensions"]:
        if dim["type"] == "linear":
            p1, p2 = ap(rm, *dim["p1"]), ap(rm, *dim["p2"])
            spec = {"kind": "linear", "id": dim["id"], "value": dim["value_mm"],
                    "p1": p1, "p2": p2, "mm": mm}
            m, _ = measure_linear_geometry(spec, part_geom, geom, mm,
                                           radius_mm=EXP002_LINEAR_RADIUS_MM)
            good = m is not None and abs(m - dim["value_mm"]) <= len_tol(dim["value_mm"], mm)
            by_type["linear"] += 1
        elif dim["type"] == "diameter":
            v = views[dim["view"]]
            ox, oy, sx, sy = v["bbox_sheet_mm"]
            x0, y0, x1, y1 = v["bbox_model_mm"]
            cm = dim["linked"]["center_model_mm"]
            cs = (ox + (cm[0] - x0) * scale, oy + (y1 - cm[1]) * scale)
            rc = ap(rm, *cs)
            tip = ap(rm, *dim["p1"])
            rad = (dim["value_mm"] / 2) * scale * rm[0]
            spec = {"kind": "diameter", "id": dim["id"], "value": dim["value_mm"],
                    "mode": "circle", "ref_center": rc, "ref_radius": rad, "mm": mm}
            fam, _, best = measure_circle_feature_info(spec, part_geom, mm, "diameter", cands=cands)
            good = fam is not None and any(abs(x - dim["value_mm"]) <= len_tol(dim["value_mm"], mm)
                                           for x in fam)
            # JSON consistency: the declared leader tip must touch the SELECTED measured circle
            if best is not None and dim.get("p1") is not None:
                tip_err = abs(math.hypot(tip[0] - best[3], tip[1] - best[4]) * mm - best[5])
                if tip_err > max(0.05 * dim["value_mm"], 1.0):
                    good = False
            by_type["diameter"] += 1
        else:
            good = False
            by_type["unhandled:" + dim["type"]] += 1
        ok += 1 if good else 0
    return ok, len(meta["dimensions"]), by_type


def mode_exp002(args):
    synth = Path(args.synth_dir)
    if not synth.is_dir():
        raise SystemExit(f"--synth-dir not found: {synth}")
    bundle_svgs = {}
    if getattr(args, "synth_bundle", None):
        bp = Path(args.synth_bundle)
        if bp.is_file():
            bundle = json.loads(bp.read_text(encoding="utf-8"))
            if bundle.get("schema") != "exp004-exp002-synth-svgs-v1":
                raise SystemExit(f"bad exp002 SVG bundle schema in {bp}")
            bundle_svgs = bundle.get("svgs") or {}
    ok = total = 0
    by_type = Counter()
    rows = []
    for jp in sorted(synth.glob("*.json")):
        raw_json = jp.read_bytes()
        meta = json.loads(raw_json.decode("utf-8"))
        if meta.get("schema") != "exp002-synth-v1":
            continue
        svg_path = jp.with_suffix(".svg")
        if svg_path.is_file():
            raw_svg = svg_path.read_bytes()
        elif svg_path.name in bundle_svgs:
            raw_svg = bundle_svgs[svg_path.name]["svg"].encode("utf-8")
            if ms.sha256_bytes(raw_svg) != bundle_svgs[svg_path.name].get("sha256"):
                raise SystemExit(f"exp002 bundle sha256 mismatch for {svg_path.name}")
        else:
            raise SystemExit(f"exp002 missing SVG for {jp.name} "
                             f"(provide --synth-bundle or an unpacked SVG)")
        svg = raw_svg.decode("utf-8")
        part_ok, part_n, part_types = score_exp002_drawing(meta, svg)
        ok += part_ok
        total += part_n
        by_type.update(part_types)
        rows.append({"part": meta.get("part"), "n_dims": part_n, "pass": part_ok,
                     "json_sha256": ms.sha256_bytes(raw_json),
                     "svg_sha256": ms.sha256_bytes(raw_svg)})
    if total != EXP002_DIMS or len(rows) != EXP002_PARTS or dict(by_type) != EXP002_BY_TYPE:
        raise SystemExit(f"exp002 composition differs from the frozen 10 parts / 73 dims "
                         f"(linear 60, diameter 13): parts={len(rows)} total={total} "
                         f"by_type={dict(by_type)}")
    if ok != total:
        raise SystemExit(f"exp002 consistency FAILED: {ok}/{total}; rows={rows}")
    return {"schema": "h009-dim-exp002-check-v1", "n_parts": len(rows), "n_dims": total,
            "pass": ok, "by_type": dict(by_type),
            "tolerance": "max(2% x value, 1 canvas px in mm)", "rows": rows}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--subset", default=str(ROOT / "data/draftforge-subset"))
    ap.add_argument("--data", default=str(ROOT / "data/draftforge"))
    ap.add_argument("--manifest",
                    default=str(ROOT / "research/h009-dimensioned-svg/draftforge-test-manifest.json"))
    ap.add_argument("--gen-dir", default=None)
    ap.add_argument("--layers", default="L1,L2")
    ap.add_argument("--baseline-scores",
                    default=str(ROOT / "docs/experiments/exp003-dimensioned-baseline/scores.json"),
                    help="exp003 scores.json to join line F1 / recalls by item_id; pass '' to disable")
    ap.add_argument("--baseline-outputs",
                    default=str(ROOT / "docs/experiments/exp004-dimension-metrics/baseline-outputs.json"),
                    help="manifest of #32 baseline output SVG hashes (required when joining)")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--exp002", action="store_true")
    ap.add_argument("--synth-dir",
                    default=str(ROOT / "docs/experiments/exp004-dimension-metrics/fixtures/exp002_synth"))
    ap.add_argument("--synth-bundle",
                    default=str(ROOT / "docs/experiments/exp004-dimension-metrics/fixtures/exp002_synth_svgs.json"))
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    out = Path(args.out)
    if args.exp002:
        report = mode_exp002(args)
    else:
        items = load_items_and_check(args.subset)
        metas = load_metas(args.data, args.manifest, items)
        if args.selftest:
            report = mode_selftest(args, items, metas)
        else:
            if not args.gen_dir:
                raise SystemExit("--gen-dir is required for scoring (or pass --selftest / --exp002)")
            report = mode_score(args, items, metas)
    _write_json_atomic(out, report)
    print(f"wrote {out}")
    if args.exp002:
        print(json.dumps({k: report[k] for k in ("n_parts", "n_dims", "pass", "by_type")},
                         ensure_ascii=False))
    elif args.selftest:
        print(json.dumps({"truth": {k: report["truth_self_check"][k] for k in
                                    ("n_dims", "dim_hit", "n_labels", "label_hit",
                                     "consistency_applicable", "consistency_pass")},
                          "perturbations": {k: (v["passed"], v["reasons"])
                                            for k, v in report["perturbations"].items()},
                          "blind_spots": {k: (v["existing"]["line_f1"], v["dim_hit_rate"],
                                              v["consistency_rate"])
                                          for k, v in report["blind_spots"].items()}},
                         ensure_ascii=False, indent=1))
    else:
        print(json.dumps({layer: {k: s[k] for k in
                                  ("n_dims", "dim_hit_rate", "consistency_applicable",
                                   "consistency_pass", "consistency_rate")}
                          for layer, s in report["layers"].items()}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
