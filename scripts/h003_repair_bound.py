#!/usr/bin/env python3
"""h003-D: zero-training upper bound for vector post-processing repair.

For the h002 baseline 50 parts, estimate:
  * A-parts: how much of the A signal is carried by a few isolated strokes
    (prunable) vs pervasive extra geometry (not safely prunable);
  * C-parts: whether the angle defect sits on matched long-edge pairs
    (snappable) and how large it is;
  * collateral: non-A/C parts whose A_frac/C_ang exceed thresholds and would
    be touched by the same operations.

Output: runs/h003/repair_bound.json + console summary.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import h003_vector_ac as v  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def part_stats(gt_svg, gen_svg):
    gt, gen = v.svg_segments(gt_svg), v.svg_segments(gen_svg)
    total = sum(s[2] for s in gen) or 1.0
    extra_segs = []
    for a, b, L in gen:
        _, gang = v.seg_dist_ang(a, (a, b, L))
        explained = False
        for s in gt:
            _, gang_gt = v.seg_dist_ang(s[0], s)
            if v.angle_diff(gang, gang_gt) > 10.0:
                continue
            worst = max(v.seg_dist_ang(
                (a[0] + (b[0]-a[0])*k, a[1] + (b[1]-a[1])*k), s)[0]
                for k in (0.0, 0.25, 0.5, 0.75, 1.0))
            if worst <= v.B_TOL:
                explained = True
                break
        if not explained:
            extra_segs.append(L)
    a_frac, c_ang = v.ac_metrics(gt_svg, gen_svg)
    return {"a_frac": round(a_frac, 4), "c_ang": round(c_ang, 2),
            "n_extra_strokes": len(extra_segs),
            "extra_len": round(sum(extra_segs), 1),
            "total_len": round(total, 1),
            "few_strokes": len(extra_segs) <= 3 and sum(extra_segs) > 0}


def main():
    heldout = ROOT / "_tmp/20261204-ac-overlays/data/heldout.jsonl"
    gen_dir = ROOT / "_tmp/20261204-ac-overlays/data"
    labels = json.loads(
        (ROOT / "runs/h002-baseline-full50/ac-labels.json").read_text())["labels"]
    gt = {}
    for line in heldout.read_text().splitlines():
        if line.strip():
            r = json.loads(line)
            gt[Path(r["image"]).stem.split("_")[0]] = r["target"]
    parts, collateral = [], []
    for part, gsvg in sorted(gt.items()):
        gf = gen_dir / f"{part}_gen.svg"
        if not gf.exists():
            continue
        st = part_stats(gsvg, gf.read_text())
        truth = labels.get(part, {}).get("tags", [])
        target = ("A" in truth) or ("C" in truth)
        st.update(part=part, truth=truth)
        parts.append(st)
        if not target and (st["a_frac"] > v.EXTRA_FRAC or st["c_ang"] > v.ANG_C):
            collateral.append(part)
    a_parts = [p for p in parts if "A" in p["truth"]]
    c_parts = [p for p in parts if "C" in p["truth"]]
    out = {
        "n_parts": len(parts),
        "A_parts": len(a_parts),
        "A_prunable_few_strokes": sum(1 for p in a_parts if p["few_strokes"]),
        "C_parts": len(c_parts),
        "C_snappable_matched_pairs": sum(1 for p in c_parts if p["c_ang"] > 0),
        "C_angle_defects": {p["part"]: p["c_ang"] for p in c_parts},
        "collateral_non_target_parts": collateral,
        "parts": parts,
    }
    out_path = ROOT / "runs/h003/repair_bound.json"
    out_path.write_text(json.dumps(out, indent=2, ensure_ascii=False))
    print(json.dumps({k: out[k] for k in (
        "n_parts", "A_parts", "A_prunable_few_strokes", "C_parts",
        "C_snappable_matched_pairs", "collateral_non_target_parts")},
        ensure_ascii=False))


if __name__ == "__main__":
    main()
