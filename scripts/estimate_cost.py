#!/usr/bin/env python3
"""Modal cost estimator for the Unlimited-SVG CAD LoRA runs.

GPU $/h are Modal's published per-second rates x 3600 (Aug-Oct 2026
rate cards, all agreeing). CPU+mem overhead: 4 cores ($0.047/core-h)
+ 32 GiB ($0.008/GiB-h) = $0.45/h. sec/sample is an ESTIMATE —
replace it with the pilot's measured value (runs/pilot/cost.json).

Usage:
    python scripts/estimate_cost.py --gpu L4 --n 20000
    python scripts/estimate_cost.py --gpu A100-40GB --n 157591
    python scripts/estimate_cost.py --list
"""
import argparse

GPU = {  # $/h GPU only, VRAM GB, sec/sample (seq ~2500, LoRA)
    # L4 MEASURED 2026-12-01 (exp001 smoke: 0.202 samples/s = 4.95 s/sample,
    # 8 samples x 10 steps, checkpointing on, max_seq_len 3072).
    # Others are still estimates — the L4 measurement came in ~10x the
    # original 0.50 estimate, so do NOT budget other GPUs from these.
    "T4": (0.59, 16, None),
    "L4": (0.80, 24, 4.95),
    "A10": (1.10, 24, 0.45),
    "L40S": (1.95, 48, 0.30),
    "A100-40GB": (2.10, 40, 0.25),
    "A100-80GB": (2.50, 80, 0.22),
    "H100": (3.95, 80, 0.15),
}
OVERHEAD_PER_H = 4 * 0.047 + 32 * 0.008  # $0.45/h


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gpu", default="L4")
    ap.add_argument("--n", type=int, default=20000)
    ap.add_argument("--sec-per-sample", type=float, default=None)
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()
    if args.list:
        for k, (p, v, s) in GPU.items():
            print(f"{k:12s} ${p:.2f}/h  {v}GB  {30/p:.1f}h per $30"
                  + (f"  ~{s}s/sample" if s else "  (training: do not use)"))
        return
    price, vram, default_s = GPU[args.gpu]
    s = args.sec_per_sample or default_s
    if s is None:
        raise SystemExit(f"{args.gpu} has no sec/sample estimate (T4: do not train).")
    hrs = args.n * s / 3600
    gpu_cost = hrs * price
    total = hrs * (price + OVERHEAD_PER_H)
    print(f"gpu={args.gpu} ({vram}GB) n={args.n} sec/sample={s}")
    print(f"  hours={hrs:.1f}  gpu=${gpu_cost:.2f}  "
          f"total incl CPU+mem=${total:.2f}  (of $30/mo)")
    print(f"  remaining=${30-total:.2f}" if total <= 30 else
          f"  OVER BUDGET by ${total-30:.2f} — split across months or use A100/L4")


if __name__ == "__main__":
    main()
