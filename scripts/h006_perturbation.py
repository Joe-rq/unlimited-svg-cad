#!/usr/bin/env python3
"""h006: synthetic perturbation experiment for vector-topology metrics (CPU).

Question: do the vector metrics carry information beyond the deployment
selector when ranking Best-of-N candidates?

Protocol:
  * 36 confirm GT SVGs; 7 candidates each:
      clean        — the GT itself
      flatten_only — d rewritten after curve flattening (control)
      delete_lines — drop 2% of ALL segments (per part, rounded)
      add_lines    — duplicate 2% of ALL segments, 0.5 px offset
      translate    — shift every point by 2 px (512 scale)
      rotate       — rotate 1.5 deg about the viewBox centre
      split_dup    — duplicate 20% of ALL segments, 0.6 px offset
  * Per candidate: selector vs the input PNG, gt_f1 vs the GT, vector
    metrics. Every (part, kind) draws from its own RNG keyed by part stem,
    so --kinds order does not alter a variant. `changed`/`seg_delta` record
    the actual perturbation; a no-op variant counts as structure-healthy.

Stats (deterministic, no lottery):
  * selection inside the selector head group (gap <= TIE_GAP):
      - baseline_argmax_first / _last: argmax selector with candidate-order
        tie-breaking at each end; the split between them IS the order
        sensitivity, not a selector capability;
      - random_expect: expected healthy rate picking uniformly in the head;
      - per metric: expected healthy rate when the extreme value is chosen
        and exact value ties are lotteried uniformly inside that value
        class (analytic expectation, averaged over parts);
      - same numbers for the exact top group (selector ties only).
  * Spearman(metric, gt_f1) over all rows — mixed groups; descriptive only.

Limitations: synthetic perturbations centred on the GT; curves are
flattened before rewriting; F1 uses a 2 px tolerance that hides
sub-tolerance differences.

Usage:
  python scripts/h006_perturbation.py \
      --data _tmp/20261206-confirm36/confirm36.jsonl \
      --out runs/h006/perturbation_report.json
"""
import argparse
import hashlib
import json
import math
import random
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import deploy_bestofn as bestofn  # noqa: E402
import eval_render  # noqa: E402
from eval_vector_metrics import _path_struct, metrics_for_svg  # noqa: E402
from h003_vector_ac2 import mat_mul, numbers, parse_transform  # noqa: E402

KINDS = ("clean", "flatten_only", "delete_lines", "add_lines",
         "translate", "rotate", "split_dup")
DELETE_FRAC = 0.02
ADD_FRAC = 0.02
TRANSLATE_PX = 2.0
ROTATE_DEG = 1.5
SPLIT_DUP_FRAC = 0.20
SPLIT_DUP_OFFSET_PX = 0.4  # < GROUP_OFF_EPS: must be visible to the metric
TIE_GAP = 0.02
SEED = 42
HEALTHY_KINDS = ("clean", "flatten_only")
METRIC_DIR = {"node_redundancy": "low", "dup_seg_len_ratio": "low",
              "dxf_elem_coverage": "high", "dxf_audit_ok_num": "high"}

ET.register_namespace("", "http://www.w3.org/2000/svg")


def _svg_paths(root):
    return [el for el in root.iter() if el.tag.split("}")[-1] == "path"]


def _view_scale(root):
    vb = root.get("viewBox")
    if vb:
        v = numbers(vb)
        if len(v) == 4:
            return 512.0 / max(v[2], v[3]), v
    w = _px(root.get("width"))
    h = _px(root.get("height"))
    if w and h and w > 0 and h > 0:
        return 512.0 / max(w, h), None
    return 1.0, None


def _px(value, fallback=None):
    if value is None:
        return fallback
    m = re.match(r"\s*([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)", str(value))
    return float(m.group(1)) if m else fallback


def _mat_scale(M):
    det = M[0] * M[3] - M[2] * M[1]
    return math.sqrt(abs(det)) if abs(det) > 1e-12 else 1.0


def _rewrite_subpaths(subpaths):
    parts = []
    for sp in subpaths:
        segs = sp["segs"]
        if sp["closed"] and len(segs) > 1 \
                and math.dist(segs[-1][1], segs[0][0]) <= 1e-6:
            # the parser synthesized this closing segment from Z; Z will
            # synthesize it again after rewriting, so drop it here
            segs = segs[:-1]
        if not segs:
            continue
        prev = None
        for a, b in segs:
            if prev is None or math.dist(prev, a) > 1e-6:
                parts.append(f"M {a[0]:.8f},{a[1]:.8f}")
            parts.append(f"L {b[0]:.8f},{b[1]:.8f}")
            prev = b
        if sp["closed"]:
            parts.append("Z")
    return " ".join(parts)


def perturb_svg(text, kind, rng):
    """Geometry-only perturbation that PRESERVES subpath structure (M/Z).

    Transform-aware: offsets are scaled by the element's cumulative
    transform so the visual 2 px shift holds on nested gs. Only visible
    paths outside defs are sampled, matching the metric's geometry pool.
    """
    info = {"changed": False, "seg_delta": 0, "n_segs": 0}
    if kind == "clean":
        return text, info
    root = ET.fromstring(text)
    scale, vb = _view_scale(root)
    base = (scale, 0, 0, scale, 0.0, 0.0)
    parsed = []

    def collect(node, M, hidden_vis=False):
        raw_tag = node.tag
        if not isinstance(raw_tag, str):
            return
        if raw_tag.startswith("{"):
            ns, tag = raw_tag[1:].split("}", 1)
            if ns != "http://www.w3.org/2000/svg":
                return
        else:
            tag = raw_tag
        disp = (node.get("display") or "").strip().lower()
        style = {}
        for part in (node.get("style") or "").split(";"):
            if ":" in part:
                k, v = part.split(":", 1)
                style[k.strip()] = v.strip().lower()
        if disp == "none" or style.get("display") == "none":
            return
        vis = (style.get("visibility") or node.get("visibility") or "")
        hidden = hidden_vis
        if vis in ("hidden", "collapse"):
            hidden = True
        elif vis == "visible":
            hidden = False
        if hidden:
            return
        if tag in ("defs", "clipPath", "mask", "pattern", "filter", "marker",
                   "symbol", "linearGradient", "radialGradient"):
            return
        fill = (node.get("fill") or "").strip().lower()
        stroke = (node.get("stroke") or "").strip().lower()
        if fill in ("white", "#fff", "#ffffff") and stroke in ("", "none"):
            return  # pure background fill: not geometry
        M2 = mat_mul(M, parse_transform(node.get("transform")))
        if tag == "path":
            try:
                _, subs = _path_struct(node.get("d", ""))
            except (ValueError, IndexError):
                subs = []  # unparseable path: leave it untouched
            if subs:
                parsed.append({"el": node, "M": M2, "subs": subs})
        for ch in list(node):
            collect(ch, M2, hidden)

    collect(root, base)
    flat_idx = []
    for pi, p in enumerate(parsed):
        for si, sp in enumerate(p["subs"]):
            for gi in range(len(sp["segs"])):
                flat_idx.append((pi, si, gi))
    total = len(flat_idx)

    if kind in ("delete_lines", "add_lines", "split_dup"):
        frac = {"delete_lines": DELETE_FRAC, "add_lines": ADD_FRAC,
                "split_dup": SPLIT_DUP_FRAC}[kind]
        n = int(round(total * frac))
        picks = rng.sample(flat_idx, min(n, len(flat_idx))) if n else []
        per_path = {}
        for pi, si, gi in picks:
            per_path.setdefault(pi, {}).setdefault(si, []).append(gi)
        for pi, p in enumerate(parsed):
            ls = _mat_scale(p["M"])
            for si, sp in enumerate(p["subs"]):
                idxs = per_path.get(pi, {}).get(si, [])
                if kind == "delete_lines":
                    drop = set(idxs)
                    sp["segs"] = [s for gi, s in enumerate(sp["segs"])
                                  if gi not in drop]
                elif kind == "add_lines":
                    dx = (0.5 / ls) if ls else 0.5
                    for gi in idxs:
                        a, b = sp["segs"][gi]
                        sp["segs"].append(((a[0] + dx, a[1]),
                                           (b[0] + dx, b[1])))
                else:  # split_dup: offset must stay INSIDE the metric
                       # tolerance (GROUP_OFF_EPS=0.5) or it would be
                       # invisible to dup_seg_len_ratio by construction
                    off = (SPLIT_DUP_OFFSET_PX / ls) if ls else SPLIT_DUP_OFFSET_PX
                    for gi in idxs:
                        a, b = sp["segs"][gi]
                        sp["segs"].append(((a[0], a[1] + off),
                                           (b[0], b[1] + off)))
    elif kind == "translate":
        for p in parsed:
            ls = _mat_scale(p["M"])
            d = (TRANSLATE_PX / ls) if ls else TRANSLATE_PX
            for sp in p["subs"]:
                sp["segs"] = [((a[0] + d, a[1]), (b[0] + d, b[1]))
                              for a, b in sp["segs"]]
    elif kind == "rotate":
        cx = (vb[0] + vb[2] / 2) if vb else 256.0 / max(scale, 1e-9)
        cy = (vb[1] + vb[3] / 2) if vb else 256.0 / max(scale, 1e-9)
        ang = math.radians(ROTATE_DEG)
        ca, sa = math.cos(ang), math.sin(ang)
        for p in parsed:
            def rot(pt):
                x, y = pt[0] - cx, pt[1] - cy
                return (cx + ca * x - sa * y, cy + sa * x + ca * y)
            for sp in p["subs"]:
                sp["segs"] = [(rot(a), rot(b)) for a, b in sp["segs"]]

    n_before = 0
    n_after = 0
    changed = False
    for p in parsed:
        before = _path_struct(p["el"].get("d", ""))[1]
        p["el"].set("d", _rewrite_subpaths(p["subs"]))
        after = _path_struct(p["el"].get("d", ""))[1]
        n_before += sum(len(sp["segs"]) for sp in before)
        n_after += sum(len(sp["segs"]) for sp in after)
        if not _struct_close(before, after):
            changed = True
    info["changed"] = changed
    info["seg_delta"] = n_after - n_before
    info["n_segs"] = n_after
    return ET.tostring(root, encoding="unicode"), info


def _struct_close(a, b, tol=1e-6):
    """Tolerant structure comparison (1e-6 px absorbs rewrite rounding;
    any real perturbation is >= 0.4 px)."""
    if len(a) != len(b):
        return False
    for sp_a, sp_b in zip(a, b):
        if sp_a["closed"] != sp_b["closed"]:
            return False
        if len(sp_a["segs"]) != len(sp_b["segs"]):
            return False
        for (a1, b1), (a2, b2) in zip(sp_a["segs"], sp_b["segs"]):
            if (abs(a1[0] - a2[0]) > tol or abs(a1[1] - a2[1]) > tol
                    or abs(b1[0] - b2[0]) > tol
                    or abs(b1[1] - b2[1]) > tol):
                return False
    return True


def _mask_of(svg_text):
    try:
        return bestofn.render_mask(svg_text)
    except Exception:
        return None


def _selector(cand_mask, inp_mask):
    if cand_mask is None:
        return None
    return bestofn.selector_score(cand_mask, inp_mask)


def _f1(cand_mask, gt_mask):
    if cand_mask is None:
        return None
    return eval_render.line_f1(cand_mask, gt_mask, bestofn.TOL)


def _row_metrics(svg_text):
    m = metrics_for_svg(svg_text)
    m["dxf_audit_ok_num"] = (None if m.get("dxf_audit_ok") is None
                             else (1.0 if m["dxf_audit_ok"] else 0.0))
    return m


def spearman(xs, ys):
    from scipy.stats import spearmanr
    if len(xs) < 3:
        return None
    rho, p = spearmanr(xs, ys)
    if math.isnan(float(rho)):
        return None
    return {"rho": round(float(rho), 6), "p": round(float(p), 6), "n": len(xs)}


def _images_sha(base_dir, rows):
    h = hashlib.sha256()
    for row in sorted(rows, key=lambda r: r["image"]):
        p = base_dir / row["image"]
        if p.is_file():
            h.update(row["image"].encode())
            h.update(hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()


def _valid(rows):
    return [r for r in rows if r["selector"] is not None
            and r["gt_f1"] is not None]


def _healthy(r):
    return r["kind"] in HEALTHY_KINDS or not r.get("changed", True)


def select_baseline(rows, prefer="first"):
    v = _valid(rows)
    if not v:
        return None
    if prefer == "first":
        return max(v, key=lambda r: (r["selector"], -r["cand_idx"]))
    return max(v, key=lambda r: (r["selector"], r["cand_idx"]))


def _head(rows, gap=TIE_GAP):
    base = select_baseline(rows)
    if base is None:
        return []
    top = base["selector"]
    return [r for r in _valid(rows) if top - r["selector"] <= gap]


def _expected_healthy(rows, metric, direction, gap=TIE_GAP):
    head = _head(rows, gap)
    if len(head) < 2:
        return None
    vals = [r.get(metric) for r in head if r.get(metric) is not None]
    if not vals:
        return None
    best = min(vals) if direction == "low" else max(vals)
    top = [r for r in head
           if r.get(metric) is not None and abs(r[metric] - best) <= 1e-12]
    return sum(1 for r in top if _healthy(r)) / len(top)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="_tmp/20261206-confirm36/confirm36.jsonl")
    ap.add_argument("--out", default="runs/h006/perturbation_report.json")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--kinds", default=",".join(KINDS))
    args = ap.parse_args()
    kinds = [k for k in args.kinds.split(",") if k]
    unknown = [k for k in kinds if k not in KINDS]
    if unknown:
        raise SystemExit(f"unknown --kinds: {unknown}")
    if len(set(kinds)) != len(kinds):
        raise SystemExit("duplicate --kinds entries")
    for required in ("clean", "flatten_only"):
        if required not in kinds:
            raise SystemExit(f"--kinds must include {required}")

    data_path = Path(args.data)
    base_dir = data_path.parent
    rows_in = []
    for line in data_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows_in.append(json.loads(line))
    if args.limit:
        rows_in = rows_in[:args.limit]

    all_rows = []
    per_part = []
    for idx, row in enumerate(rows_in):
        stem = Path(row["image"]).stem
        img_path = base_dir / row["image"]
        if not img_path.is_file():
            print(f"[{idx+1}/{len(rows_in)}] {stem}: input image missing, skip",
                  flush=True)
            continue
        inp_mask = bestofn.input_mask(img_path)
        gt_mask = _mask_of(row["target"])
        if gt_mask is None:
            print(f"[{idx+1}/{len(rows_in)}] {stem}: GT not renderable, skip",
                  flush=True)
            continue
        part_rows = []
        for cand_idx, kind in enumerate(kinds):
            # per (part, kind) RNG keyed by the part stem: --kinds order
            # cannot change a variant, and adding parts cannot shift it
            rng = random.Random(f"{SEED}:{stem}:{kind}")
            try:
                cand_svg, info = perturb_svg(row["target"], kind, rng)
            except Exception as exc:
                print(f"  {stem}/{kind}: perturb failed: {exc}", flush=True)
                continue
            cand_mask = _mask_of(cand_svg)
            sel = _selector(cand_mask, inp_mask)
            f1 = _f1(cand_mask, gt_mask)
            m = _row_metrics(cand_svg)
            rec = {"part": stem, "cand_idx": cand_idx, "kind": kind,
                   "changed": info["changed"], "seg_delta": info["seg_delta"],
                   "n_segs": info["n_segs"],
                   "selector": sel, "gt_f1": f1,
                   **{k: m.get(k) for k in
                   ("vector_ok", "n_paths", "n_nodes", "n_redundant_nodes",
                    "node_redundancy", "seg_total_len", "dup_seg_len",
                    "dup_seg_len_ratio", "dxf_n_geom", "dxf_n_text",
                    "dxf_n_unmapped", "dxf_n_empty", "dxf_elem_coverage",
                    "dxf_audit_ok", "dxf_n_entities", "dxf_arcs_approx",
                    "dxf_audit_ok_num")}}
            part_rows.append(rec)
            all_rows.append(rec)
        if part_rows:
            true_best = max(_valid(part_rows), key=lambda r: r["gt_f1"])
            base_first = select_baseline(part_rows, "first")
            base_last = select_baseline(part_rows, "last")
            per_part.append({
                "part": stem, "n_candidates": len(part_rows),
                "best_gt_f1": round(true_best["gt_f1"], 6),
                "best_kind": true_best["kind"],
                "baseline_first_kind": base_first["kind"] if base_first else None,
                "baseline_first_healthy":
                    bool(base_first and _healthy(base_first)),
                "baseline_last_healthy":
                    bool(base_last and _healthy(base_last)),
                "head_size": len(_head(part_rows)),
                "exact_top_size": len(_head(part_rows, gap=0.0))})
        print(f"[{idx+1}/{len(rows_in)}] {stem}: {len(part_rows)} candidates",
              flush=True)

    parts = sorted({r["part"] for r in all_rows})
    part_rows_map = {p: [r for r in all_rows if r["part"] == p]
                     for p in parts}

    spearman_all = {}
    for metric in METRIC_DIR:
        pairs = [(r[metric], r["gt_f1"]) for r in all_rows
                 if r["gt_f1"] is not None and r.get(metric) is not None]
        spearman_all[metric] = spearman([p[0] for p in pairs],
                                        [p[1] for p in pairs])

    def selection_stats(gap):
        base_first = base_last = 0
        rand_expect = []
        metric_expects = {m: [] for m in METRIC_DIR}
        n_parts = 0
        for part in parts:
            rows_p = part_rows_map[part]
            if not _valid(rows_p):
                continue
            n_parts += 1
            bf = select_baseline(rows_p, "first")
            bl = select_baseline(rows_p, "last")
            base_first += int(_healthy(bf)) if bf else 0
            base_last += int(_healthy(bl)) if bl else 0
            head = _head(rows_p, gap)
            if len(head) >= 2:
                rand_expect.append(
                    sum(1 for r in head if _healthy(r)) / len(head))
            for metric, direction in METRIC_DIR.items():
                e = _expected_healthy(rows_p, metric, direction, gap)
                if e is not None:
                    metric_expects[metric].append(e)
        stats = {"n_parts": n_parts,
                 "baseline_argmax_first_healthy": base_first,
                 "baseline_argmax_last_healthy": base_last,
                 "random_expect_mean":
                     round(float(np.mean(rand_expect)), 4)
                     if rand_expect else None}
        for metric, vals in metric_expects.items():
            stats[metric] = {
                "expected_healthy_mean":
                    round(float(np.mean(vals)), 4) if vals else None,
                "n_parts": len(vals)}
        # expected GT F1 of the selected candidate (uniform inside the
        # metric's optimal value class) vs uniform over the whole head
        head_f1 = []
        metric_f1 = {m: [] for m in METRIC_DIR}
        for part in parts:
            rows_p = part_rows_map[part]
            head = _head(rows_p, gap)
            head_ok = [r for r in head if r["gt_f1"] is not None]
            if head_ok:
                head_f1.append(np.mean([r["gt_f1"] for r in head_ok]))
            for metric, direction in METRIC_DIR.items():
                if len(head) < 2:
                    continue
                vals = [r.get(metric) for r in head
                        if r.get(metric) is not None]
                if not vals:
                    continue
                best = min(vals) if direction == "low" else max(vals)
                top = [r for r in head
                       if r.get(metric) is not None
                       and abs(r[metric] - best) <= 1e-12
                       and r["gt_f1"] is not None]
                if top:
                    metric_f1[metric].append(np.mean(
                        [r["gt_f1"] for r in top]))
        stats["head_random_gt_f1_mean"] = (
            round(float(np.mean(head_f1)), 6) if head_f1 else None)
        for metric, vals in metric_f1.items():
            stats[metric]["expected_gt_f1_mean"] = (
                round(float(np.mean(vals)), 6) if vals else None)
        return stats

    selection = {"gap_002": selection_stats(TIE_GAP),
                 "exact_top": selection_stats(0.0),
                 "note": "argmax_first vs argmax_last shows the order "
                         "sensitivity of best-of-N tie-breaking; the "
                         "random and metric expectations are analytic "
                         "uniform pickers inside the tie class"}

    flat = [r["gt_f1"] for r in all_rows if r["kind"] == "flatten_only"
            and r["gt_f1"] is not None]
    clean = [r["gt_f1"] for r in all_rows if r["kind"] == "clean"
             and r["gt_f1"] is not None]
    flat_changed = sum(1 for r in all_rows
                       if r["kind"] == "flatten_only" and r.get("changed"))
    control = {"clean_gt_f1_mean":
               round(float(np.mean(clean)), 6) if clean else None,
               "flatten_only_gt_f1_mean":
                   round(float(np.mean(flat)), 6) if flat else None,
               "flatten_only_gt_f1_min":
                   round(float(np.min(flat)), 6) if flat else None,
               "flatten_only_changed_geometry": flat_changed,
               "note": "F1 has a 2 px tolerance; sub-tolerance rendering "
                       "differences are invisible to gt_f1"}

    per_kind = {}
    for kind in kinds:
        rs = [r for r in all_rows if r["kind"] == kind]

        def _m(key, pred):
            vals = [r[key] for r in rs if r.get(key) is not None and pred(r)]
            return round(float(np.mean(vals)), 6) if vals else None

        ok = lambda r: r["selector"] is not None and r["gt_f1"] is not None
        per_kind[kind] = {
            "n": len(rs), "n_changed": sum(1 for r in rs if r.get("changed")),
            "seg_delta_mean": round(float(np.mean(
                [r.get("seg_delta", 0) for r in rs])), 3) if rs else None,
            "selector_mean": _m("selector", ok),
            "gt_f1_mean": _m("gt_f1", ok),
            "dup_ratio_mean": _m("dup_seg_len_ratio", ok),
            "node_redundancy_mean": _m("node_redundancy", ok),
            "dxf_coverage_mean": _m("dxf_elem_coverage", lambda r: True)}

    report = {"config": {
        "data": str(data_path),
        "data_sha256": hashlib.sha256(data_path.read_bytes()).hexdigest(),
        "kinds": kinds, "n_parts": len(per_part), "seed": SEED,
        "tie_gap": TIE_GAP, "metric_dir": METRIC_DIR,
        "code_sha256": {
            "eval_render": hashlib.sha256(
                (ROOT / "scripts/eval_render.py").read_bytes()).hexdigest(),
            "deploy_bestofn": hashlib.sha256(
                (ROOT / "scripts/deploy_bestofn.py").read_bytes()).hexdigest(),
            "eval_vector_metrics": hashlib.sha256(
                (ROOT / "scripts/eval_vector_metrics.py").read_bytes()).hexdigest(),
            "h006_perturbation": hashlib.sha256(
                (ROOT / "scripts/h006_perturbation.py").read_bytes()).hexdigest(),
            "h003_vector_ac2": hashlib.sha256(
                (ROOT / "scripts/h003_vector_ac2.py").read_bytes()).hexdigest()},
        "input_images_sha256": _images_sha(base_dir, rows_in)},
        "control": control,
        "spearman_all": spearman_all,
        "selection": selection,
        "per_kind": per_kind,
        "per_part": per_part,
        "rows": all_rows}
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False),
                   encoding="utf-8")
    print(json.dumps({"control": control, "selection": selection,
                      "per_kind": per_kind}, ensure_ascii=False))
    print(f"h006_perturbation: {len(all_rows)} rows -> {out}")


if __name__ == "__main__":
    main()
