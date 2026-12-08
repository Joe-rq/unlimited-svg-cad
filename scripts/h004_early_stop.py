#!/usr/bin/env python3
"""h004 adaptive early-stop: calibration on deployment-consistent samples.

The main Gate no longer uses the historical ModelScope candidate report: it is
measured on Modal L4 with the deployment implementation (input padding, pinned
HF revision, same selector). This script consumes the GPU-generated pilot
report (shape: {"parts": [{"part", "base_f1", "candidates": [
{"sample", "f1", "exists", "selector"}]}]}) and picks the single frozen tau.

Calibration chooses the lowest tau in [0.900, 0.990] step 0.005 such that:
  (a) mean line_f1 >= pilot N=8 selection - 0.005
  (b) severe regressions (chosen < base - 0.10) == 0
  (c) stop@4 rate >= 0.50

`explore` replays the historical confirm report for reference only. It is NOT
the Gate and its output must not be used to pick tau.

Usage:
  python3 scripts/h004_early_stop.py calibrate --report <pilot_report.json> \
      --out <calibration.json>
  python3 scripts/h004_early_stop.py explore --tau 0.93 \
      --out <historical_explore.json>
"""
import argparse
import hashlib
import json
import math
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HIST_CONFIRM = ROOT / "runs/h004-bestofn/confirm_score_report.json"
HIST_CONFIRM_SHA = (
    "440505e46658572af94578c1428b7e6262af5041f4ca6c83a850539a50928a2c")

TAU_GRID = [round(0.900 + 0.005 * i, 3) for i in range(19)]
F1_TOLERANCE = 0.005
STOP_RATE_FLOOR = 0.50
SEVERE_DROP = 0.10
BASELINE_GENS = 9  # 1 greedy base + 8 samples
MAX_MISSING_PARTS = 2


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def parts_sha(parts):
    ids = [p["part"] for p in parts]
    return hashlib.sha256("\n".join(ids).encode()).hexdigest()


def _finite_number(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(float(value)))


def validate_part(part, n_expected=8):
    """Return a list of data problems for one part."""
    issues = []
    if not _finite_number(part.get("base_f1")):
        issues.append("base_f1 missing or non-finite")
    elif not (0.0 <= float(part["base_f1"]) <= 1.0):
        issues.append("base_f1 outside [0, 1]")
    cands = part.get("candidates")
    if not isinstance(cands, list):
        return issues + ["candidates missing"]
    seen = set()
    for cand in cands:
        sample = cand.get("sample")
        if not isinstance(sample, int) or not (0 <= sample < n_expected):
            issues.append(f"bad sample index {sample!r}")
            continue
        if sample in seen:
            issues.append(f"duplicate sample {sample}")
        seen.add(sample)
        if cand.get("exists") is not True:
            issues.append(f"sample {sample} not exists")
        if not _finite_number(cand.get("selector")):
            issues.append(f"sample {sample} selector non-finite")
        elif not (-1.5 <= float(cand["selector"]) <= 1.5):
            issues.append(f"sample {sample} selector outside [-1.5, 1.5]")
        if not _finite_number(cand.get("f1")):
            issues.append(f"sample {sample} f1 non-finite")
        elif not (0.0 <= float(cand["f1"]) <= 1.0):
            issues.append(f"sample {sample} f1 outside [0, 1]")
    if seen != set(range(n_expected)):
        issues.append(f"slot set {sorted(seen)} != 0..{n_expected - 1}")
    return issues


def validate_parts(parts, n_expected=8, expected_parts=None):
    problems = {}
    if expected_parts is not None and len(parts) != expected_parts:
        problems["__n_parts__"] = [
            f"n_parts {len(parts)} != expected {expected_parts}"]
    seen_parts = set()
    for part in parts:
        pid = part.get("part")
        if pid in seen_parts:
            problems.setdefault(pid, []).append("duplicate part id")
        seen_parts.add(pid)
        issues = validate_part(part, n_expected)
        if issues:
            problems.setdefault(pid, []).extend(issues)
    return problems


def simulate_part(part, tau):
    base_f1 = float(part["base_f1"])
    usable = []
    for cand in part.get("candidates", []):
        if (cand.get("exists") is True
                and _finite_number(cand.get("selector"))
                and _finite_number(cand.get("f1"))):
            usable.append(cand)
    # deterministic tie-break: lower sample index wins
    usable.sort(key=lambda c: (float(c["selector"]), -int(c["sample"])))
    first4 = [c for c in usable if c["sample"] < 4]
    best4 = first4[-1] if first4 else None
    if best4 is not None and best4["selector"] >= tau:
        chosen = best4
        n_samples = 4
        stopped = True
    else:
        chosen = usable[-1] if usable else None
        n_samples = 8
        stopped = False
    if chosen is None:
        return {
            "part": part["part"], "tau": tau, "chosen_sample": None,
            "chosen_f1": base_f1, "base_f1": base_f1, "n_samples": n_samples,
            "generations": n_samples + 1, "stopped": stopped,
            "fallback": True, "severe": False, "selector": None,
        }
    return {
        "part": part["part"], "tau": tau,
        "chosen_sample": int(chosen["sample"]),
        "chosen_f1": float(chosen["f1"]), "base_f1": base_f1,
        "n_samples": n_samples, "generations": n_samples,
        "stopped": stopped, "fallback": False,
        "severe": bool(base_f1 - float(chosen["f1"]) > SEVERE_DROP),
        "selector": float(chosen["selector"]),
    }


def selection8_f1(part):
    usable = [c for c in part.get("candidates", [])
              if (c.get("exists") is True
                  and _finite_number(c.get("selector"))
                  and _finite_number(c.get("f1")))]
    if not usable:
        return 0.0
    best = max(usable, key=lambda c: (float(c["selector"]), -int(c["sample"])))
    return float(best["f1"])


def summarize(rows, n_parts):
    f1s = [r["chosen_f1"] for r in rows]
    gens = [r["generations"] for r in rows]
    return {
        "n": n_parts,
        "mean_f1": statistics.mean(f1s) if f1s else None,
        "mean_f1_display": round(statistics.mean(f1s), 4) if f1s else None,
        "severe": sum(1 for r in rows if r["severe"]),
        "stop_rate": (sum(1 for r in rows if r["stopped"]) / n_parts
                      if n_parts else 0.0),
        "mean_generations": (statistics.mean(gens) if gens else None),
        "saving_vs_baseline": (
            (BASELINE_GENS - statistics.mean(gens)) / BASELINE_GENS
            if gens else None),
        "fallbacks": sum(1 for r in rows if r["fallback"]),
    }


def calibrate(parts, report_sha=None, expected_parts=24):
    problems = validate_parts(parts, expected_parts=expected_parts)
    if problems:
        return {
            "verdict": "uncertain",
            "reason": "data problems in pilot report",
            "problems": problems,
            "tau": None,
            "report_sha256": report_sha,
        }
    baseline_selection = (statistics.mean([selection8_f1(p) for p in parts])
                          if parts else None)
    if baseline_selection is None:
        return {"verdict": "uncertain", "reason": "no usable pilot parts",
                "tau": None, "report_sha256": report_sha}
    f1_floor = baseline_selection - F1_TOLERANCE
    table = []
    for tau in TAU_GRID:
        rows = [simulate_part(p, tau) for p in parts]
        s = summarize(rows, len(parts))
        s["tau"] = tau
        s["meets_f1"] = s["mean_f1"] >= f1_floor
        s["meets_severe"] = s["severe"] == 0
        s["meets_stop"] = s["stop_rate"] >= STOP_RATE_FLOOR
        s["passes"] = s["meets_f1"] and s["meets_severe"] and s["meets_stop"]
        table.append(s)
    passing = [r for r in table if r["passes"]]
    chosen = passing[0] if passing else None
    return {
        "policy": "early_stop_4_8_lazy_base",
        "calibration": {
            "grid": [TAU_GRID[0], TAU_GRID[-1], 0.005],
            "baseline_selection_f1": baseline_selection,
            "f1_tolerance": F1_TOLERANCE,
            "f1_floor": f1_floor,
            "stop_rate_floor": STOP_RATE_FLOOR,
            "severe_drop": SEVERE_DROP,
            "baseline_generations": BASELINE_GENS,
            "max_missing_parts": MAX_MISSING_PARTS,
        },
        "n_parts_used": len(parts),
        "excluded_parts": problems,
        "tau": chosen["tau"] if chosen else None,
        "verdict": "calibrated" if chosen else "failure_no_tau",
        "chosen_metrics": chosen,
        "report_sha256": report_sha,
        "table": table,
    }


def rows_to_parts(rows):
    """Rebuild a calibration report from vLLM per-part rows.

    Gate uses this to recompute tau from the frozen rows instead of trusting
    the derived report.
    """
    parts = []
    for row in rows:
        base_choice = None
        cands = []
        for req in row.get("requests", []):
            for cand in req.get("choices", []):
                if cand.get("sample") == 99:
                    base_choice = cand
                else:
                    cands.append({
                        "sample": cand.get("sample"),
                        "f1": cand.get("f1"),
                        "exists": cand.get("has_svg"),
                        "selector": cand.get("selector"),
                    })
        parts.append({
            "part": row["part"],
            "base_f1": base_choice.get("f1") if base_choice else None,
            "candidates": cands,
        })
    return parts


def explore(parts, tau, report_sha=None):
    problems = validate_parts(parts)
    rows = [simulate_part(p, tau) for p in parts]
    s = summarize(rows, len(parts))
    return {
        "mode": "historical_explore_not_gate",
        "tau": tau,
        "report_sha256": report_sha,
        "metrics": s,
        "problems": problems,
        "per_part": rows,
    }


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("calibrate")
    c.add_argument("--report", required=True)
    c.add_argument("--report-sha", required=True,
                   help="sha256 of the GPU-generated pilot report")
    c.add_argument("--expected-parts", type=int, default=24)
    c.add_argument("--out", default=None)

    e = sub.add_parser("explore")
    e.add_argument("--tau", type=float, required=True)
    e.add_argument("--report", default=str(HIST_CONFIRM))
    e.add_argument("--report-sha", default=HIST_CONFIRM_SHA)
    e.add_argument("--out", default=None)

    args = ap.parse_args()
    path = Path(args.report)
    digest = sha256(path)
    if args.report_sha and digest != args.report_sha:
        raise SystemExit(f"report hash mismatch: {digest}")
    parts = json.loads(path.read_text())["parts"]

    if args.cmd == "calibrate":
        result = calibrate(parts, digest, args.expected_parts)
    else:
        result = explore(parts, float(args.tau), digest)

    text = json.dumps(result, ensure_ascii=False, indent=2)
    print(text)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text + "\n")


if __name__ == "__main__":
    sys.exit(main())
