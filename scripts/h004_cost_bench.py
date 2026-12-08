#!/usr/bin/env python3
"""h004 deployment-consistent bench: N=8 baseline, adaptive early stop, F1.

Runs on a GPU machine and measures the actual deployment implementation:
padded 512px selector input, pinned model revision, the same run_one path.

  base : 1 greedy base + 8 sampled candidates (current deployment)
  early: sample 4; stop if best selector >= tau; else sample 4 more;
         greedy base lazily only when no candidate is usable.

With --jsonl the inputs and ground-truth SVG targets come from the dataset
file; each candidate is rendered at 512px and scored against the GT mask with
line_f1 (same implementation as step1_score.py). Input PNG sha256 is recorded.

Outputs:
  --report  pilot report for h004_early_stop.py calibrate
  --rows    append-only per-part JSONL (resume after interruption)

Usage:
  python scripts/h004_cost_bench.py --jsonl _tmp/.../fresh24.jsonl \
      --image-root /data/cadvg/images --mode base \
      --report /data/runs/h004/pilot_base_report.json \
      --rows /data/runs/h004/pilot_base_rows.jsonl --resume
"""
import argparse
import hashlib
import io
import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from deploy_bestofn import (  # noqa: E402
    GEN, input_mask, load_model, render_mask, run_one, selector_score,
    wrap_generate,
)
from eval_render import line_f1  # noqa: E402

SIZE = 512
INK = 200
TOL = 2.0
SEVERE_DROP = 0.10
BASELINE_GENS = 9


def part_from_image(rel):
    return Path(rel).stem.split("_")[0]


def code_sha256():
    h = hashlib.sha256()
    for rel in ("scripts/deploy_bestofn.py", "scripts/eval_render.py",
                "scripts/h004_cost_bench.py"):
        h.update((ROOT / rel).read_bytes())
    return h.hexdigest()


def load_jsonl(path, parts_filter=None):
    rows = [json.loads(line) for line in Path(path).read_text().splitlines()
            if line.strip()]
    parts, gt = [], {}
    for row in rows:
        part = part_from_image(row["image"])
        if parts_filter and part not in parts_filter:
            continue
        parts.append(part)
        if row.get("target"):
            gt[part] = row["target"]
    if not parts:
        raise SystemExit("no parts selected")
    return parts, gt


def svg_mask(svg):
    import cairosvg
    png = cairosvg.svg2png(bytestring=svg.encode("utf-8"),
                           output_width=SIZE, output_height=SIZE,
                           background_color="white")
    with Image.open(io.BytesIO(png)) as im:
        grey = np.asarray(im.convert("L"))
    return grey < INK


def gt_mask_from_svg(svg):
    return svg_mask(svg)


def f1_of(rec, gt_mask):
    if not rec.get("svg") or gt_mask is None:
        return None
    try:
        return float(line_f1(svg_mask(rec["svg"]), gt_mask, TOL))
    except Exception:
        return None


def score_of(rec, inp):
    if not rec.get("svg"):
        return None
    try:
        return selector_score(render_mask(rec["svg"]), inp)
    except Exception:
        return None


def load_done(path):
    done = set()
    path = Path(path)
    if not path.exists():
        return done
    for line in path.read_text().splitlines():
        try:
            done.add(json.loads(line)["part"])
        except Exception:
            continue
    return done


def run_part(model, tokenizer, part, image_path, args, inp, gt_mask):
    t_wall = time.monotonic()
    base = None
    base_score = None
    base_f1 = None
    base_seconds = 0.0

    def gen_base():
        nonlocal base, base_score, base_f1, base_seconds
        if base is not None:
            return
        base = run_one(model, tokenizer, image_path, args.max_new_tokens,
                       args.max_seconds, "base", args.seed,
                       args.temperature, args.top_p)
        base_seconds = base.get("seconds_raw", base["seconds"])
        base_score = score_of(base, inp)
        base_f1 = f1_of(base, gt_mask)

    cands = []

    def gen_range(start, end):
        for i in range(start, end):
            rec = run_one(model, tokenizer, image_path, args.max_new_tokens,
                          args.max_seconds, "sample", args.seed + 1 + i,
                          args.temperature, args.top_p)
            rec.update({"sample": i, "selector": score_of(rec, inp),
                        "f1": f1_of(rec, gt_mask)})
            cands.append(rec)

    if args.mode == "base":
        gen_base()
        gen_range(0, args.n)
        stopped = False
    else:
        if args.tau is None:
            raise SystemExit("--mode early requires --tau")
        if args.eval_base:
            gen_base()
        gen_range(0, min(4, args.n))
        valid = [c for c in cands
                 if c["svg"] and c["selector"] is not None]
        best = max(valid, key=lambda c: (c["selector"], -c["sample"])) \
            if valid else None
        stopped = bool(best is not None and best["selector"] >= args.tau)
        if not stopped:
            gen_range(min(4, args.n), args.n)

    valid = [c for c in cands if c["svg"] and c["selector"] is not None]
    best = max(valid, key=lambda c: (c["selector"], -c["sample"])) \
        if valid else None
    fallback = False
    if best is None:
        fallback = True
        gen_base()
        selected = {"sample": None, "selector": base_score, "f1": base_f1,
                    "has_svg": bool(base and base["svg"])}
    else:
        selected = {"sample": best["sample"], "selector": best["selector"],
                    "f1": best["f1"], "has_svg": True}

    gpu_seconds = sum(c.get("seconds_raw", c["seconds"]) for c in cands)
    if args.mode == "base" or fallback:
        gpu_seconds += base_seconds

    severe = None
    if base_f1 is not None and selected["f1"] is not None:
        severe = bool(base_f1 - selected["f1"] > SEVERE_DROP)

    return {
        "part": part, "mode": args.mode, "tau": args.tau,
        "n_target": args.n, "generations": len(cands) + (1 if (
            args.mode == "base" or fallback) else 0),
        "generated_candidates": len(cands),
        "stopped_at_4": stopped, "fallback_to_base": fallback,
        "gpu_seconds": float(gpu_seconds),
        "wall_seconds": float(time.monotonic() - t_wall),
        "eval_base_seconds": float(base_seconds) if (
            args.mode == "early" and not fallback and args.eval_base) else 0.0,
        "base_seconds": float(base_seconds) if base is not None else None,
        "base_selector": base_score, "base_f1": base_f1,
        "selected_sample": selected["sample"],
        "selected_selector": selected["selector"],
        "selected_f1": selected["f1"],
        "selected_has_svg": selected["has_svg"],
        "severe": severe,
        "input_sha256": hashlib.sha256(
            Path(image_path).read_bytes()).hexdigest(),
        "candidates": [
            {"sample": c["sample"],
             "seconds": c.get("seconds_raw", c["seconds"]),
             "selector": c["selector"], "f1": c["f1"],
             "has_svg": bool(c["svg"]), "hit_limit": c["hit_limit"],
             "timeout": c["timeout"]}
            for c in cands],
        "base": None if base is None else {
            "seconds": base_seconds, "selector": base_score, "f1": base_f1,
            "has_svg": bool(base["svg"]), "hit_limit": base["hit_limit"],
            "timeout": base["timeout"]},
    }


def write_report(rows, path):
    parts = [{
        "part": r["part"], "base_f1": r["base_f1"],
        "candidates": [
            {"sample": c["sample"], "f1": c["f1"], "exists": c["has_svg"],
             "selector": c["selector"]}
            for c in r["candidates"]],
    } for r in rows]
    payload = {"parts": parts,
               "provenance": {
                   "n_parts": len(parts),
                   "env": rows[0].get("env") if rows else None,
                   "mode": rows[0].get("mode") if rows else None,
                   "tau": rows[0].get("tau") if rows else None}}
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(payload, ensure_ascii=False, indent=2)
                          + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jsonl", required=True,
                    help="dataset JSONL with image and target fields")
    ap.add_argument("--image-root", required=True)
    ap.add_argument("--parts", default=None, help="optional comma filter")
    ap.add_argument("--out", default=None)
    ap.add_argument("--report", required=True)
    ap.add_argument("--rows", default=None)
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--mode", choices=["base", "early"], required=True)
    ap.add_argument("--tau", type=float, default=None)
    ap.add_argument("--eval-base", action="store_true",
                    help="early mode: also run base for the severe-regression "
                         "reference (time reported separately)")
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--model", default="baidu/Unlimited-SVG")
    ap.add_argument("--revision", default=None)
    ap.add_argument("--temperature", type=float, default=0.7)
    ap.add_argument("--top-p", type=float, default=0.95)
    ap.add_argument("--max-new-tokens", type=int, default=12288)
    ap.add_argument("--max-seconds", type=float, default=90.0)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--expected-parts", type=int, default=24)
    args = ap.parse_args()

    parts_filter = None
    if args.parts:
        parts_filter = {p.strip() for p in args.parts.split(",") if p.strip()}
    parts, gt = load_jsonl(args.jsonl, parts_filter)
    out = Path(args.out) if args.out else Path(args.report).parent
    out.mkdir(parents=True, exist_ok=True)
    rows_path = Path(args.rows) if args.rows else out / f"{args.mode}_rows.jsonl"

    done = load_done(rows_path) if args.resume else set()
    existing = []
    if args.resume and rows_path.exists():
        for line in rows_path.read_text().splitlines():
            try:
                existing.append(json.loads(line))
            except Exception:
                continue

    import torch
    import transformers
    model, tokenizer, model_path = load_model(args.model, args.revision)
    wrap_generate(model)
    GEN["max_new_tokens"] = args.max_new_tokens
    env = {
        "python": sys.version.split()[0],
        "torch": torch.__version__,
        "transformers": transformers.__version__,
        "gpu": torch.cuda.get_device_name(0),
        "model_path": model_path,
        "revision": args.revision,
        "n": args.n, "temperature": args.temperature, "top_p": args.top_p,
        "max_new_tokens": args.max_new_tokens,
        "max_seconds": args.max_seconds, "seed": args.seed,
        "code_sha256": code_sha256(),
        "note": "max_seconds is a decode-step soft deadline; prefill is not "
                "hard-cancelled",
    }

    rows = existing
    with rows_path.open("a") as f_rows:
        for part in parts:
            if part in done:
                continue
            image_path = Path(args.image_root) / f"{part}_FrontTopRight.png"
            if not image_path.exists():
                print(f"SKIP {part}: missing {image_path}", flush=True)
                continue
            inp = input_mask(image_path)
            gt_mask = gt_mask_from_svg(gt[part]) if part in gt else None
            row = run_part(model, tokenizer, part, image_path, args, inp,
                           gt_mask)
            row["env"] = env
            rows.append(row)
            f_rows.write(json.dumps(row, ensure_ascii=False) + "\n")
            f_rows.flush()
            print(json.dumps({k: row[k] for k in (
                "part", "mode", "generations", "gpu_seconds",
                "stopped_at_4", "fallback_to_base", "base_f1",
                "selected_f1", "severe")}), flush=True)

    write_report(rows, args.report)

    n = len(rows)
    mean_gpu = sum(r["gpu_seconds"] for r in rows) / n if n else None
    summary = {
        "mode": args.mode, "tau": args.tau, "n": args.n,
        "n_parts": n,
        "n_parts_expected": args.expected_parts,
        "complete": n == args.expected_parts,
        "mean_gpu_seconds": mean_gpu,
        "mean_gpu_seconds_display": round(mean_gpu, 3) if mean_gpu else None,
        "mean_generations": (sum(r["generations"] for r in rows) / n
                             if n else None),
        "stop_rate": (sum(1 for r in rows if r["stopped_at_4"]) / n
                      if n else None),
        "fallbacks": sum(1 for r in rows if r["fallback_to_base"]),
        "mean_f1": (sum(r["selected_f1"] for r in rows
                        if r["selected_f1"] is not None)
                    / max(1, sum(1 for r in rows
                                 if r["selected_f1"] is not None))),
        "severe": sum(1 for r in rows if r["severe"] is True),
        "baseline_generations": BASELINE_GENS,
        "env": env,
    }
    if n:
        summary["saving_vs_baseline_generations"] = (
            (BASELINE_GENS - summary["mean_generations"]) / BASELINE_GENS)
    summary_path = out / f"{args.mode}_summary.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2)
                            + "\n")
    print("SUMMARY", json.dumps(summary, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
