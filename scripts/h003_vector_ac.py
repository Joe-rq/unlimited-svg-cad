#!/usr/bin/env python3
"""h003 step A: vector-level A/C metrics from SVG geometry (CPU, no GPU).

A (hallucinated extra structure): fraction of generated stroke length with no
GT counterpart within TOL (in viewBox units).

C (wedge / parallelism loss): for each GT pair of long, near-parallel edges,
match generated edges and measure the angle between the matched pair; C if the
largest such angle exceeds ANG_C.

Curves are flattened; coordinates are viewBox units (200x200 for CAD-VGDrawing).
Validation on the h002 50-part baseline against ac-labels.json (A/C presence).

Usage:
  python3 scripts/h003_vector_ac.py --heldout _tmp/.../heldout.jsonl \
      --gen-dir _tmp/20261204-ac-overlays/data --labels runs/h002-baseline-full50/ac-labels.json
"""
import argparse
import json
import math
import re
from pathlib import Path

NUM = re.compile(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?")
CMD = re.compile(r"[MmLlCcQqSsTtHhVvZz]")
TOL = 2.0          # viewBox units (~5px at 512)
ANG_C = 10.0       # degrees between matched long-edge pair => C
MIN_LEN = 30.0     # GT long edge (viewBox units)
PAR_TOL = 3.0      # GT pair considered parallel
MATCH_DIST = 8.0   # gen match distance
EXTRA_FRAC = 0.01  # A threshold
B_TOL = 8.0        # parallel-but-offset still B (drift)


def path_points(d):
    toks = re.findall(r"[A-Za-z]|[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", d)
    pts, cur, start = [], (0.0, 0.0), (0.0, 0.0)
    i, cmd = 0, None

    def num():
        nonlocal i
        v = float(toks[i]); i += 1
        return v

    while i < len(toks):
        t = toks[i]
        if t.isalpha():
            cmd = t; i += 1
            if cmd in "Zz":
                if cur != start:
                    pts.append((cur, start))
                cur = start
            continue
        rel = cmd.islower(); c = cmd.upper()
        if c in "ML":
            x, y = num(), num()
            if rel: x, y = cur[0] + x, cur[1] + y
            if c == "M":
                start = (x, y); cur = (x, y)
                cmd = "l" if rel else "L"  # implicit lineto for following pairs
            else:
                pts.append((cur, (x, y))); cur = (x, y)
        elif c == "H":
            x = num(); x = cur[0] + x if rel else x
            pts.append((cur, (x, cur[1]))); cur = (x, cur[1])
        elif c == "V":
            y = num(); y = cur[1] + y if rel else y
            pts.append((cur, (cur[0], y))); cur = (cur[0], y)
        elif c in "CQST":
            if c == "C":
                p1 = (num(), num()); p2 = (num(), num()); p3 = (num(), num())
                ctrl = [p1, p2]
            elif c == "Q":
                p1 = (num(), num()); p3 = (num(), num()); ctrl = [p1]
            elif c == "S":
                p1 = (num(), num()); p3 = (num(), num()); ctrl = [cur, p1]
            else:  # T
                p3 = (num(), num()); ctrl = [cur]
            if rel:
                p3 = (cur[0] + p3[0], cur[1] + p3[1])
                ctrl = [(cur[0] + a, cur[1] + b) for a, b in ctrl]
            p0 = cur
            n = 16 if len(ctrl) == 2 else 8
            for k in range(1, n + 1):
                u = k / n
                if len(ctrl) == 2:
                    p1, p2 = ctrl
                    q = ((1-u)**3*p0[0] + 3*(1-u)**2*u*p1[0]
                         + 3*(1-u)*u*u*p2[0] + u**3*p3[0],
                         (1-u)**3*p0[1] + 3*(1-u)**2*u*p1[1]
                         + 3*(1-u)*u*u*p2[1] + u**3*p3[1])
                else:
                    cp = ctrl[0]
                    q = ((1-u)**2*p0[0] + 2*(1-u)*u*cp[0] + u*u*p3[0],
                         (1-u)**2*p0[1] + 2*(1-u)*u*cp[1] + u*u*p3[1])
                pts.append((p0, q))
                p0 = q
            cur = p3
        else:
            i += 1
    return pts


def svg_segments(text):
    m = re.search(r'viewBox="0 0 ([0-9.]+) ([0-9.]+)"', text)
    scale = 200.0 / float(m.group(1)) if m else 1.0
    segs = []
    for tag in re.findall(r"<path\b[^>]*>", text):
        if re.search(r'fill="(?:#ffffff|white|#fff)"', tag):
            continue
        dm = re.search(r'\sd="([^"]+)"', tag)
        if not dm:
            continue
        for a, b in path_points(dm.group(1)):
            a = (a[0] * scale, a[1] * scale)
            b = (b[0] * scale, b[1] * scale)
            L = math.dist(a, b)
            if L > 1e-6:
                segs.append((a, b, L))
    return segs


def seg_dist_ang(p, s):
    (x0, y0), (x1, y1), _ = s
    dx, dy = x1-x0, y1-y0
    L2 = dx*dx + dy*dy
    t = max(0.0, min(1.0, ((p[0]-x0)*dx + (p[1]-y0)*dy) / L2))
    d = math.dist(p, (x0+t*dx, y0+t*dy))
    ang = math.degrees(math.atan2(dy, dx))
    return d, ang


def angle_diff(a, b):
    d = abs((a - b + 180) % 360 - 180)
    return min(d, 180 - d)  # undirected lines: parallel == anti-parallel


def ac_metrics(gt_svg, gen_svg):
    gt, gen = svg_segments(gt_svg), svg_segments(gen_svg)
    total = sum(s[2] for s in gen) or 1.0
    extra = 0.0
    for a, b, L in gen:
        # A stroke is "explained" only by a PARALLEL GT edge (<=10 deg) that
        # stays close along the whole stroke (<= B_TOL). Parallel-but-offset
        # is B (drift), not A; non-parallel/far strokes are extra structure.
        _, gang = seg_dist_ang(a, (a, b, L))
        explained = False
        for s in gt:
            _, gang_gt = seg_dist_ang(s[0], s)
            if angle_diff(gang, gang_gt) > 10.0:
                continue
            worst = 0.0
            for k in (0.0, 0.25, 0.5, 0.75, 1.0):
                pt = (a[0] + (b[0]-a[0])*k, a[1] + (b[1]-a[1])*k)
                worst = max(worst, seg_dist_ang(pt, s)[0])
            if worst <= B_TOL:
                explained = True
                break
        if not explained:
            extra += L
    a_frac = extra / total
    # long parallel GT pairs -> match gen edges -> angle between matches
    longs = [s for s in gt if s[2] >= MIN_LEN]
    max_ang = 0.0
    for i in range(len(longs)):
        for j in range(i+1, len(longs)):
            _, a1 = seg_dist_ang(longs[i][0], longs[i])
            _, b1 = seg_dist_ang(longs[j][0], longs[j])
            if angle_diff(a1, b1) > PAR_TOL:
                continue
            m = []
            for s in (longs[i], longs[j]):
                best, bang = None, None
                for gs in gen:
                    if gs[2] < 15.0:
                        continue
                    d, ga = seg_dist_ang(s[0], gs)
                    if angle_diff(ga, a1) > 15:
                        continue
                    if d <= MATCH_DIST and (best is None or d < best):
                        best, bang = d, ga
                m.append(bang)
            if all(v is not None for v in m):
                max_ang = max(max_ang, angle_diff(m[0], m[1]))
    return a_frac, max_ang


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--heldout", required=True)
    ap.add_argument("--gen-dir", required=True)
    ap.add_argument("--labels", required=True)
    a = ap.parse_args()
    gt = {}
    for line in open(a.heldout):
        if line.strip():
            r = json.loads(line)
            gt[Path(r["image"]).stem.split("_")[0]] = r["target"]
    labels = json.load(open(a.labels))["labels"]
    rows, agree, n = [], 0, 0
    for part, gt_svg in sorted(gt.items()):
        gf = Path(a.gen_dir) / f"{part}_gen.svg"
        if not gf.exists():
            rows.append({"part": part, "skip": "no gen svg"})
            continue
        af, ca = ac_metrics(gt_svg, gf.read_text())
        a_flag, c_flag = af > EXTRA_FRAC, ca > ANG_C
        truth = labels.get(part, {}).get("tags", [])
        t_ac = ("A" in truth) or ("C" in truth)
        v_ac = a_flag or c_flag
        n += 1
        agree += int(t_ac == v_ac)
        rows.append({"part": part, "A_frac": round(af, 4), "C_ang": round(ca, 2),
                     "vector": "A" if a_flag else ("C" if c_flag else "none"),
                     "truth": truth, "match": t_ac == v_ac})
    out = {"n": n, "agree": agree, "rate": round(agree / n, 4),
           "threshold": 0.8, "passed": agree / n >= 0.8, "rows": rows}
    print(json.dumps({k: out[k] for k in ("n", "agree", "rate", "passed")}))
    print(json.dumps([r for r in rows if not r.get("match")], ensure_ascii=False))
    out_path = Path(__file__).resolve().parent.parent / "runs/h003/vector_ac_validation.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
