#!/usr/bin/env python3
"""h008 (#26): replay the h006 perturbation set + real drawings through the
structure detector (scripts/eval_structure.py).

Perturbed SVGs are deterministically regenerated from the confirm36 ground
truth with the same per-(part, kind) RNG as scripts/h006_perturbation.py, so
the replay is reproducible without storing 252 SVG files.

Outputs runs/h008/structure_replay.json:
  * per-kind detection table vs the h006 perturbation semantics, keeping the
    h006 render line-F1 (gt_f1) to show where F1 is blind;
  * consistency check against h006's frozen dup_seg_len_ratio column;
  * structure detections on clean confirm36 GT and the 20 OOD Voron GT SVGs;
  * a deterministic manual-review sample list (pending_human).

Usage:
  python scripts/h006_structure_replay.py \
      --data _tmp/20261206-confirm36/confirm36.jsonl \
      --perturbation runs/h006/perturbation_report.json \
      --ood-svg-dir _tmp/20261209-issue18/ood/svg \
      --out runs/h008/structure_replay.json
"""
import argparse
import hashlib
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from eval_structure import evaluate_svg  # noqa: E402
from h006_perturbation import SEED, perturb_svg  # noqa: E402

GAP_TYPES = {"contour_gap", "open_contour_not_closed", "endpoint_gap",
             "endpoint_off_segment"}


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def signals(report):
    types = report["summary"]["by_type"]
    return {
        "duplicate": types.get("duplicate_segments", 0),
        "gap": sum(types.get(k, 0) for k in GAP_TYPES),
        "arc_distorted": types.get("arc_distorted", 0),
        "by_type": dict(types),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data",
                    default="_tmp/20261206-confirm36/confirm36.jsonl")
    ap.add_argument("--perturbation",
                    default="runs/h006/perturbation_report.json")
    ap.add_argument("--ood-svg-dir",
                    default="_tmp/20261209-issue18/ood/svg")
    ap.add_argument("--out", default="runs/h008/structure_replay.json")
    ap.add_argument("--limit-parts", type=int, default=None)
    args = ap.parse_args()

    data_path = Path(args.data)
    confirm = [json.loads(line) for line in
               data_path.read_text(encoding="utf-8").splitlines()
               if line.strip()]
    if args.limit_parts:
        confirm = confirm[:args.limit_parts]
    gt_by_part = {Path(r["image"]).stem: r["target"] for r in confirm}
    h006 = json.loads(Path(args.perturbation).read_text(encoding="utf-8"))

    t0 = time.time()
    clean_reports = {stem: evaluate_svg(target, name=stem + ".svg")
                     for stem, target in gt_by_part.items()}
    clean_sig = {stem: signals(report)
                 for stem, report in clean_reports.items()}
    print(f"clean confirm36 evaluated in {time.time() - t0:.1f}s",
          flush=True)

    rows = []
    for rec in h006["rows"]:
        stem, kind = rec["part"], rec["kind"]
        target = gt_by_part.get(stem)
        if target is None:
            continue
        rng = random.Random(f"{SEED}:{stem}:{kind}")
        cand_svg, info = perturb_svg(target, kind, rng)
        report = evaluate_svg(cand_svg, name=f"{stem}:{kind}")
        sig = signals(report)
        clean = clean_sig[stem]
        new = {k: max(0, sig[k] - clean[k])
               for k in ("duplicate", "gap", "arc_distorted")}
        rows.append({
            "part": stem, "kind": kind, "changed": rec["changed"],
            "gt_f1": rec.get("gt_f1"), "selector": rec.get("selector"),
            "h006_dup_seg_len_ratio": rec.get("dup_seg_len_ratio"),
            "detected": sig,
            "new_vs_clean": new,
            "detector_dup_len":
                report["metrics"]["duplicate_segments"].get("dup_len")
                if report["evaluable"] else None,
            "detector_dup_ratio":
                report["metrics"]["duplicate_segments"].get("ratio")
                if report["evaluable"] else None,
            "evaluable": report["evaluable"],
        })

    kinds = []
    for r in rows:
        if r["kind"] not in kinds:
            kinds.append(r["kind"])
    per_kind = {}
    for kind in kinds:
        kr = [r for r in rows if r["kind"] == kind]
        per_kind[kind] = {
            "n": len(kr),
            "n_new_duplicate": sum(1 for r in kr
                                   if r["new_vs_clean"]["duplicate"] > 0),
            "n_new_gap": sum(1 for r in kr
                             if r["new_vs_clean"]["gap"] > 0),
            "n_new_arc_distorted": sum(
                1 for r in kr if r["new_vs_clean"]["arc_distorted"] > 0),
            "gt_f1_mean": round(sum(r["gt_f1"] for r in kr
                                    if r["gt_f1"] is not None) / max(len(kr), 1),
                                6),
            "n_gt_f1_eq_1": sum(1 for r in kr if r["gt_f1"] == 1.0),
            "n_dup_with_gt_f1_eq_1": sum(
                1 for r in kr if r["gt_f1"] == 1.0
                and r["new_vs_clean"]["duplicate"] > 0),
            "n_changed": sum(1 for r in kr if r["changed"]),
            "n_changed_with_duplicate": sum(
                1 for r in kr if r["changed"]
                and r["detected"]["duplicate"] > 0),
        }

    dup_ratio_diffs = []
    for r in rows:
        a, b = r["detector_dup_ratio"], r["h006_dup_seg_len_ratio"]
        if a is not None and b is not None:
            dup_ratio_diffs.append(abs(a - b))
    consistency = {
        "n_compared": len(dup_ratio_diffs),
        "max_abs_diff_dup_ratio": round(max(dup_ratio_diffs), 6)
        if dup_ratio_diffs else None,
    }

    # clean confirm36 GT structure detections
    def run_real(items, keep_issues=True, issue_sample=10):
        out_rows = []
        for name, text in items:
            report = evaluate_svg(text, name=name)
            row = {
                "name": name, "evaluable": report["evaluable"],
                "not_evaluable_reason": report["not_evaluable_reason"],
                "summary": report["summary"],
                "metrics": report["metrics"],
            }
            if keep_issues:
                row["issues"] = report["issues"]
            else:
                # dense PDF-glyph drawings: keep the report compact and
                # keep a sample showing the per-issue shape
                row["issues_sample"] = report["issues"][:issue_sample]
                row["issues_omitted"] = len(report["issues"])
            out_rows.append(row)
        by_type = {}
        for r in out_rows:
            for k, v in r["summary"]["by_type"].items():
                by_type[k] = by_type.get(k, 0) + v
        return {"n": len(out_rows), "by_type": by_type,
                "issues_included": keep_issues,
                "n_with_issues": sum(1 for r in out_rows
                                     if r["summary"]["n_issues"] > 0),
                "rows": out_rows}

    confirm_clean = run_real(
        (stem, target) for stem, target in gt_by_part.items())
    ood = {"n": 0, "by_type": {}, "issues_included": False,
           "n_with_issues": 0, "rows": []}
    ood_dir = Path(args.ood_svg_dir)
    if ood_dir.is_dir():
        items = [(p.stem, p.read_text(encoding="utf-8"))
                 for p in sorted(ood_dir.glob("*.svg"))]
        t1 = time.time()
        ood = run_real(items, keep_issues=False)
        print(f"ood20 evaluated in {time.time() - t1:.1f}s", flush=True)

    # deterministic manual-review sample (up to 6 items, flagged rows if any)
    flagged = [r["name"] for r in confirm_clean["rows"]
               if r["summary"]["n_issues"] > 0]
    flagged_ood = [r["name"] for r in ood["rows"]
                   if r["summary"]["n_issues"] > 0]
    pool = [("confirm36", n) for n in flagged] + \
           [("ood20", n) for n in flagged_ood]
    rng = random.Random(42)
    sample = (rng.sample(pool, min(6, len(pool))) if pool else [])
    manual_review = {
        "status": "pending_human",
        "sampling": "random.Random(42) over drawings with detected issues",
        "sample": [{"set": s, "name": n} for s, n in sample],
        "instruction": "overlay each SVG in h007 and confirm whether each "
                       "reported issue is a true structural defect or a "
                       "detector false positive; report misses separately",
    }

    report = {
        "schema": "usvg-structure-replay-v1",
        "inputs": {
            "confirm36": {"path": str(args.data),
                          "sha256": sha_file(data_path),
                          "n_rows": len(confirm)},
            "perturbation_report": {
                "path": args.perturbation,
                "sha256": sha_file(args.perturbation)},
            "ood_svg_dir": str(args.ood_svg_dir),
        },
        "perturbation_replay": {
            "summary": {
                "n_rows": len(rows),
                "per_kind": per_kind,
                "consistency_vs_h006_dup_ratio": consistency,
                "expectations": {
                    "add_lines": "duplicate_segments expected",
                    "split_dup": "duplicate_segments expected",
                    "clean/flatten_only/translate/rotate":
                        "no new issue types expected (rigid / smooth control)",
                },
            },
            "rows": rows,
        },
        "real_drawings": {"confirm36_gt": confirm_clean, "ood20_gt": ood},
        "manual_review": manual_review,
    }
    out = ROOT / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    print(json.dumps({"out": str(out.relative_to(ROOT)),
                      "sha256": sha_file(out),
                      "per_kind": per_kind,
                      "consistency": consistency,
                      "confirm_clean": {
                          "n": confirm_clean["n"],
                          "by_type": confirm_clean["by_type"]},
                      "ood": {"n": ood["n"], "by_type": ood["by_type"]},
                      "manual_review": manual_review["sample"]},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
