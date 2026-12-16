#!/usr/bin/env python3
"""h007 (#25): offline replay — verify infer_service.decide reproduces the
h004 frozen early-stop evidence (selection, stop, fallback, tie-break).

Reads the h004 gate rows (frozen evidence; not modified) and re-runs the
decision purely from the recorded per-choice selectors.

Usage:
  .venv/bin/python scripts/h007_policy_replay.py \
      --out runs/h007/policy_replay.json
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from infer_service import TAU, decide  # noqa: E402

DEFAULT_FILES = [
    "runs/h004-bestofn/h004-gate/final/quality_confirm_early_rows.jsonl",
    "runs/h004-bestofn/h004-gate/final/cost_pilot_early_rows.jsonl",
]


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _choices(req):
    return [{"sample": c["sample"], "selector": c.get("selector"),
             "has_svg": c.get("has_svg"), "f1": c.get("f1")}
            for c in req["choices"]]


def replay_row(row):
    reqs = row["requests"]
    first_req = next(r for r in reqs if r["n"] == 4 and r["seed"] == 42)
    supp_req = next((r for r in reqs if r["n"] == 4 and r["seed"] == 47),
                    None)
    greedy_req = next((r for r in reqs if r["n"] == 1 and
                       r.get("temperature") == 0.0), None)
    greedy = None
    if greedy_req:
        choice = next(c for c in greedy_req["choices"] if c["sample"] == 99)
        greedy = {"sample": 99, "selector": choice.get("selector"),
                  "has_svg": choice.get("has_svg"), "f1": choice.get("f1")}
    decision = decide(
        _choices(first_req),
        _choices(supp_req) if supp_req is not None else None,
        greedy, tau=row.get("tau", TAU))
    expected = {
        "stopped_at_4": row["stopped_at_4"],
        "fallback_to_base": row["fallback_to_base"],
        "selected_sample": row["selected_sample"],
        "selected_selector": row["selected_selector"],
        "generated_candidates": row["generated_candidates"],
    }
    got = {
        "stopped_at_4": decision["stopped_at_4"],
        "fallback_to_base": decision["fallback_to_base"],
        "selected_sample": decision["selected_sample"],
        "selected_selector": decision["selected_selector"],
        "generated_candidates": decision["generated_candidates"],
    }
    mismatches = {}
    for key, want in expected.items():
        have = got[key]
        if isinstance(want, float) or isinstance(have, float):
            same = (want is not None and have is not None
                    and abs(float(want) - float(have)) <= 1e-9)
        else:
            same = want == have
        if not same:
            mismatches[key] = {"expected": want, "got": have}
    return {"part": row["part"], "match": not mismatches,
            "mismatches": mismatches, "expected": expected, "got": got,
            "basis": decision["basis"],
            "selected_f1": row.get("selected_f1"),
            "base_f1": row.get("base_f1"),
            "severe": row.get("severe")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--files", nargs="*", default=DEFAULT_FILES)
    ap.add_argument("--out", default="runs/h007/policy_replay.json")
    args = ap.parse_args()
    summary = {}
    out_rows = {}
    for rel in args.files:
        path = ROOT / rel
        rows = [json.loads(line) for line in
                path.read_text(encoding="utf-8").splitlines()
                if line.strip()]
        replayed = [replay_row(r) for r in rows]
        n_match = sum(1 for r in replayed if r["match"])
        summary[rel] = {"sha256": sha_file(path), "n": len(replayed),
                        "n_match": n_match,
                        "all_match": n_match == len(replayed),
                        "stopped_at_4": sum(1 for r in replayed
                                            if r["got"]["stopped_at_4"]),
                        "fallbacks": sum(1 for r in replayed
                                         if r["got"]["fallback_to_base"])}
        out_rows[rel] = replayed
    report = {"schema": "usvg-h007-policy-replay-v1",
              "policy": {"tau": TAU, "tie_break": "lowest_sample"},
              "summary": summary, "rows": out_rows}
    out = ROOT / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    print(json.dumps({"out": str(out.relative_to(ROOT)),
                      "sha256": sha_file(out),
                      "summary": summary}, ensure_ascii=False, indent=2))
    if not all(v["all_match"] for v in summary.values()):
        raise SystemExit("policy replay mismatch")


if __name__ == "__main__":
    main()
