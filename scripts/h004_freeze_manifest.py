#!/usr/bin/env python3
"""Build the h004 freeze manifest.

Binds prereg, hypothesis, scripts, datasets, input image hashes, the pilot
calibration report and the frozen tau into one JSON file. A calibration that
legitimately produced no tau (`failure_no_tau`) is still sealed; the Gate
then returns failure instead of refusing to run.

Usage:
  python3 scripts/h004_freeze_manifest.py \
      --calibration runs/h004-bestofn/h004-gate/pilot_calibration.json \
      --calibration-report runs/h004-bestofn/h004-gate/pilot_base_report.json \
      --out research/h004-adaptive-bestofn/freeze-manifest.json \
      [--prereg-commit <sha>] [--smoke-on <json>] [--smoke-off <json>]
"""
import argparse
import hashlib
import json
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SCRIPTS = [
    "scripts/h004_early_stop.py",
    "scripts/h004_cost_bench.py",
    "scripts/h004_gate.py",
    "scripts/h004_freeze_manifest.py",
    "scripts/deploy_bestofn.py",
    "scripts/eval_render.py",
    "modal/h004_cost.py",
    "modal/h004_vllm_cost.py",
    "modal/h004_vllm_smoke.py",
    "modal/patch_vllm_processor.py",
]

DATASETS = {
    "pilot": {
        "jsonl": "_tmp/20261206-bestofn/fresh24.jsonl",
        "images": "_tmp/20261206-bestofn/images",
        "expected_parts": 24,
    },
    "confirm": {
        "jsonl": "_tmp/20261206-confirm36/confirm36.jsonl",
        "images": "_tmp/20261206-confirm36/images",
        "expected_parts": 36,
    },
}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def part_of(image_rel):
    return Path(image_rel).stem.split("_")[0]


def dataset_block(name, spec):
    jsonl = ROOT / spec["jsonl"]
    rows = [json.loads(line) for line in jsonl.read_text().splitlines()
            if line.strip()]
    parts = [part_of(r["image"]) for r in rows]
    if len(parts) != spec["expected_parts"] or len(set(parts)) != len(parts):
        raise SystemExit(
            f"{name}: expected {spec['expected_parts']} unique parts, "
            f"got {len(parts)} rows / {len(set(parts))} unique")
    images = {}
    for part in sorted(parts):
        path = ROOT / spec["images"] / f"{part}_FrontTopRight.png"
        if not path.exists():
            raise SystemExit(f"{name}: missing image {path}")
        images[part] = sha256(path)
    return {
        "jsonl": spec["jsonl"],
        "jsonl_sha256": sha256(jsonl),
        "images_dir": spec["images"],
        "parts_sha256": hashlib.sha256(
            "\n".join(sorted(parts)).encode()).hexdigest(),
        "parts": sorted(parts),
        "images": images,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--calibration", required=True)
    ap.add_argument("--calibration-report", required=True)
    ap.add_argument("--pilot-rows", required=True)
    ap.add_argument("--pilot-summary", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--prereg", default="research/h004-adaptive-bestofn/"
                                         "prereg.md")
    ap.add_argument("--hypothesis", default="research/h004-adaptive-bestofn/"
                                             "hypothesis.md")
    ap.add_argument("--prereg-commit", required=True)
    ap.add_argument("--smoke-on", default=None)
    ap.add_argument("--smoke-off", default=None)
    args = ap.parse_args()

    calibration_path = Path(args.calibration)
    calibration = json.loads(calibration_path.read_text())
    verdict = calibration.get("verdict")
    tau = calibration.get("tau")
    if verdict not in ("calibrated", "failure_no_tau"):
        raise SystemExit(f"unexpected calibration verdict: {verdict!r}")
    if verdict == "calibrated" and tau is None:
        raise SystemExit("calibrated verdict without tau")
    if not calibration.get("report_sha256"):
        raise SystemExit("calibration is not bound to a report hash")
    report_path = Path(args.calibration_report)
    if sha256(report_path) != calibration["report_sha256"]:
        raise SystemExit("calibration report hash does not match "
                         "calibration.report_sha256")

    prereg_path = ROOT / args.prereg
    import re
    text = prereg_path.read_text()
    m = re.search(r"^\s*human:\s*(\S+)", text, re.M)
    if not m or not re.fullmatch(r"[1-8]", m.group(1)):
        raise SystemExit("foreknowledge.human is not filled by Sato")
    prereg_hash = sha256(prereg_path)
    blob = subprocess.run(
        ["git", "show", f"{args.prereg_commit}:{args.prereg}"],
        cwd=ROOT, capture_output=True)
    if blob.returncode != 0:
        raise SystemExit("prereg_commit does not contain the prereg file")
    if hashlib.sha256(blob.stdout).hexdigest() != prereg_hash:
        raise SystemExit("prereg_commit blob does not match the current "
                         "prereg file")

    smoke = {}
    for name, path in (("on", args.smoke_on), ("off", args.smoke_off)):
        if path:
            smoke[name] = {"path": path, "sha256": sha256(path)}
        else:
            smoke[name] = None

    manifest = {
        "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "prereg_id": "20261208-adaptive-bestofn",
        "prereg": args.prereg,
        "prereg_sha256": sha256(ROOT / args.prereg),
        "prereg_commit": args.prereg_commit,
        "hypothesis": args.hypothesis,
        "hypothesis_sha256": sha256(ROOT / args.hypothesis),
        "scripts": {path: sha256(ROOT / path) for path in SCRIPTS},
        "datasets": {name: dataset_block(name, spec)
                     for name, spec in DATASETS.items()},
        "calibration": {
            "path": str(calibration_path),
            "sha256": sha256(calibration_path),
            "tau": tau,
            "verdict": verdict,
            "n_parts_used": calibration.get("n_parts_used"),
            "report_path": str(report_path),
            "report_sha256": calibration["report_sha256"],
            "pilot_rows_path": args.pilot_rows,
            "pilot_rows_sha256": sha256(args.pilot_rows),
            "pilot_summary_path": args.pilot_summary,
            "pilot_summary_sha256": sha256(args.pilot_summary),
        },
        "smoke": smoke,
        "deployment": {
            "revision": "b639846504cd82058351bd2db65da17c4a848b6c",
            "vllm": "0.33.0",
            "torch_vllm": "2.14.0",
            "hf": "torch 2.6.0 / transformers 4.46.3",
            "prefix_caching": True,
            "max_num_seqs": 8,
            "flashinfer_sampler": False,
            "extra": {
                "vllm_flashinfer_sampler": "0",
                "cudnn": "nvidia-cudnn-cu13==9.24.0.43",
            },
        },
        "quality_gate": {
            "dataset": "confirm",
            "mean_f1_min": 0.960,
            "severe_max": 0,
        },
        "cost_gate": {
            "baseline": "HF serial N=8 on pilot 24",
            "treatment": "vLLM early stop on pilot 24",
            "max_ratio": 0.60,
            "min_saving": 0.40,
        },
        "budget": {"currency": "USD", "cap": 3.0},
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({k: manifest[k] for k in (
        "prereg_sha256", "prereg_commit", "calibration", "smoke")},
        ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
