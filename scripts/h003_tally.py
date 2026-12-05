#!/usr/bin/env python3
"""h003-B verdict tally: vector A/C counts + guards + frozen decision table.

Vector instrument: scripts/h003_vector_ac.py (A_frac > 0.01 or C_ang > 10 deg).
A/C union over renderable parts; E parts excluded from counts (guard punishes).

Usage:
  python3 scripts/h003_tally.py --lora-eval LORA.json --base-eval BASE_RETEST.json \
      --lora-gen-dir GEN --base-gen-dir BASE_GEN --heldout HELDOUT.jsonl \
      --labels runs/h002-baseline-full50/ac-labels.json \
      --manifest research/h003-structural/freeze-manifest.json --out runs/h003/tally.json
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import h003_vector_ac as v  # noqa: E402

F1_MIN = 0.8564653866435797
RENDER_MIN = 0.980


def vector_flags(gt, gen_dir, renderable_ids):
    flags = {}
    for part, gsvg in gt.items():
        if part not in renderable_ids:
            flags[part] = "E"
            continue
        gf = Path(gen_dir) / f"{part}_gen.svg"
        if not gf.exists():
            flags[part] = "E"
            continue
        af, ca = v.ac_metrics(gsvg, gf.read_text())
        flags[part] = "A" if af > v.EXTRA_FRAC else ("C" if ca > v.ANG_C else "none")
    return flags


def ac_count(flags):
    return sum(1 for t in flags.values() if t in ("A", "C"))


def main():
    ap = argparse.ArgumentParser()
    for name in ("lora-eval", "base-eval", "lora-gen-dir", "base-gen-dir",
                 "heldout", "labels", "manifest", "out"):
        ap.add_argument(f"--{name}", required=True)
    a = ap.parse_args()
    man = json.loads(Path(a.manifest).read_text())
    le = json.loads(Path(a.lora_eval).read_text())
    be = json.loads(Path(a.base_eval).read_text())
    gt = {}
    for line in Path(a.heldout).read_text().splitlines():
        if line.strip():
            r = json.loads(line)
            gt[Path(r["image"]).stem.split("_")[0]] = r["target"]
    l_rend = {r["part_id"] for r in le["rows"] if r["renderable"]}
    b_rend = {r["part_id"] for r in be["rows"] if r["renderable"]}
    lf = vector_flags(gt, a.lora_gen_dir, l_rend)
    bf = vector_flags(gt, a.base_gen_dir, b_rend)
    N, L = ac_count(bf), ac_count(lf)
    out = {"N_blind_vector": N, "L_vector": L,
           "base_flags": bf, "lora_flags": lf,
           "guards": {"renderable": le["renderable_rate"],
                      "f1_all": le["line_f1_mean_all"]}}
    import math
    thr = math.ceil(N / 2) - 1
    out["success_threshold"] = thr
    if le["renderable_rate"] < RENDER_MIN or le["line_f1_mean_all"] < F1_MIN:
        out.update(verdict="failure", reason="guard breached")
    elif abs(N - 17) > 3:
        out.update(verdict="uncertain", reason="N far from vector baseline 17")
    elif L <= thr:
        out.update(verdict="success")
    elif L >= N:
        out.update(verdict="failure", reason="A+C not reduced")
    else:
        out.update(verdict="uncertain")
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(out, indent=2, ensure_ascii=False))
    print(json.dumps({k: out[k] for k in (
        "N_blind_vector", "L_vector", "verdict", "reason") if k in out},
        ensure_ascii=False))


if __name__ == "__main__":
    main()
