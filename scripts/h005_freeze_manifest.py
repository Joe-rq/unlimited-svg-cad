#!/usr/bin/env python3
"""Seal the corrected h005 1000-part run after code is committed."""
import argparse
import hashlib
import json
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PREREG = "research/h005-distill/prereg.md"
CONFIG = "configs/h005_rft.yaml"
SCRIPTS = [
    "modal/h005_sample.py",
    "modal/patch_vllm_processor.py",
    "scripts/h005_calibrate.py",
    "scripts/h005_prepare_train.py",
    "scripts/h005_train.py",
    "scripts/h005_eval.py",
    "scripts/h005_common.py",
    "scripts/h005_freeze_manifest.py",
    "scripts/test_h005_pipeline.py",
    "scripts/eval_render.py",
    "scripts/eval_vector_metrics.py",
    "scripts/deploy_bestofn.py",
    "scripts/h003_vector_ac2.py",
]


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines()
            if line.strip()]


def split_block(relative, images_dir, count):
    rows = read_jsonl(ROOT / relative)[:count]
    if len(rows) != count:
        raise SystemExit(f"{relative}: expected {count} rows")
    stems = [Path(row["image"]).stem for row in rows]
    if len(set(stems)) != count:
        raise SystemExit(f"{relative}: duplicate image stems")
    images = {}
    for stem in stems:
        path = ROOT / images_dir / f"{stem}.png"
        if not path.is_file():
            raise SystemExit(f"missing split image: {path}")
        images[stem] = sha256(path)
    return {"jsonl": relative, "jsonl_sha256": sha256(ROOT / relative),
            "n_rows": count, "stems": stems, "images_dir": images_dir,
            "images_sha256": images}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--prereg-commit", default="177b313")
    parser.add_argument("--out", default="research/h005-distill/freeze-manifest-1000.json")
    parser.add_argument("--supersedes", default="research/h005-distill/freeze-manifest.json")
    parser.add_argument("--reason", default="implementation fixes + complete 1000-part pool; no Gate threshold change")
    args = parser.parse_args()

    code_commit = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    for relative in [*SCRIPTS, CONFIG]:
        blob = subprocess.run(["git", "show", f"HEAD:{relative}"], cwd=ROOT,
                              capture_output=True)
        if blob.returncode or hashlib.sha256(blob.stdout).hexdigest() != sha256(ROOT / relative):
            raise SystemExit(f"code is not committed at HEAD: {relative}")
    prereg_blob = subprocess.run(
        ["git", "show", f"{args.prereg_commit}:{PREREG}"], cwd=ROOT,
        capture_output=True)
    if prereg_blob.returncode or \
            hashlib.sha256(prereg_blob.stdout).hexdigest() != sha256(ROOT / PREREG):
        raise SystemExit("prereg commit blob differs from current prereg")

    candidates_path = ROOT / "_tmp/h005-candidates-1000.jsonl"
    candidates = read_jsonl(candidates_path)
    keys = {(row["part"], row["sample"]) for row in candidates}
    parts = {row["part"] for row in candidates}
    if len(candidates) != 8000 or len(keys) != 8000 or len(parts) != 1000:
        raise SystemExit("candidate pool is not complete 1000x8")
    source_path = ROOT / "_tmp/20261204-ac-overlays/data/h002_finetune_1000.jsonl"
    if len(read_jsonl(source_path)) != 1000:
        raise SystemExit("training source is not 1000 rows")

    train_path = ROOT / "runs/h005/train_rft_1000.jsonl"
    train = read_jsonl(train_path)
    if len(train) != 687 or len({row["part"] for row in train}) != 687:
        raise SystemExit("unexpected corrected RFT training set")
    calibration_path = ROOT / "runs/h005/calibration-1000.json"
    calibration = json.loads(calibration_path.read_text())
    if calibration.get("status") != "ok" or calibration.get("n_candidates") != 8000:
        raise SystemExit("calibration is not complete and ok")
    length_path = ROOT / "runs/h005/length_report_1000.json"
    lengths = json.loads(length_path.read_text())
    if lengths.get("n") != 687 or lengths.get("n_overlength") != 0:
        raise SystemExit("length precheck failed")
    proof_path = ROOT / "runs/h005/train_rft_1000.proof.json"
    proof = json.loads(proof_path.read_text())
    if proof.get("output_sha256") != sha256(train_path) or \
            proof.get("input_sha256") != sha256(candidates_path):
        raise SystemExit("training proof hashes do not match")

    out = ROOT / args.out
    if out.exists():
        raise SystemExit(f"refusing to overwrite existing manifest: {out}")
    previous = ROOT / args.supersedes
    manifest = {
        "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "prereg_id": "20261212-distill-rft",
        "prereg": PREREG,
        "prereg_commit": args.prereg_commit,
        "prereg_sha256": sha256(ROOT / PREREG),
        "code_commit": code_commit,
        "supersedes": {
            "path": str(previous.relative_to(ROOT)),
            "sha256": sha256(previous),
            "reason": args.reason,
        },
        "previous_receipt_inconsistency": {
            "path": "research/h005-distill/prereg.receipt.json",
            "declared_prereg_commit": "528b07d",
            "declared_commit_blob_sha256": "81498a3319b01d05ace2152ad9fba1c1527677872a03e34c142c733d73104295",
            "signed_file_sha256": "aaecbc66745f426e2a3085eca47fb47235bdd0c43054be1e2c4ec15c172d06f7",
            "actual_content_commit": "177b313",
        },
        "scripts": {path: sha256(ROOT / path) for path in SCRIPTS},
        "config": {"path": CONFIG, "sha256": sha256(ROOT / CONFIG)},
        "datasets": {
            "source_1000": {"path": str(source_path.relative_to(ROOT)),
                            "sha256": sha256(source_path), "n_rows": 1000},
            "candidates_1000": {
                "path": "runs/h005-sample/candidates.jsonl",
                "local_evidence": str(candidates_path.relative_to(ROOT)),
                "sha256": sha256(candidates_path), "n_rows": 8000,
                "n_parts": 1000, "n_unique_keys": 8000,
            },
            "train_rft_1000": {
                "path": str(train_path.relative_to(ROOT)),
                "sha256": sha256(train_path), "n_rows": 687,
                "proof_path": str(proof_path.relative_to(ROOT)),
                "proof_sha256": sha256(proof_path),
            },
            "smoke8": split_block("_tmp/20261206-bestofn/fresh24.jsonl",
                                  "_tmp/20261206-bestofn/images", 8),
            "confirm36": split_block("_tmp/20261206-confirm36/confirm36.jsonl",
                                     "_tmp/20261206-confirm36/images", 36),
        },
        "calibration": {
            "path": str(calibration_path.relative_to(ROOT)),
            "sha256": sha256(calibration_path),
            "tau_dup": calibration["tau_dup"],
            "rejection_rate": calibration["rejection_rate"],
            "status": calibration["status"],
        },
        "length_precheck": {
            "path": str(length_path.relative_to(ROOT)),
            "sha256": sha256(length_path), "max": lengths["max"],
            "n_overlength": lengths["n_overlength"],
        },
        "base_model": "baidu/Unlimited-SVG",
        "base_model_revision": "b639846504cd82058351bd2db65da17c4a848b6c",
        "outputs": {
            "training": "/data/runs/h005-rft-1000",
            "evaluation": "/data/runs/h005-eval-1000/eval_report.json",
        },
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"out": str(out.relative_to(ROOT)),
                      "manifest_sha256": sha256(out),
                      "code_commit": code_commit,
                      "candidates": 8000, "train_rows": 687,
                      "tau_dup": calibration["tau_dup"]}, indent=2))


if __name__ == "__main__":
    main()
