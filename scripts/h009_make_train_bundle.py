#!/usr/bin/env python3
"""h009 (#35): build the ModelScope training bundle (frozen config + 1,000-view train set).

  uv run --no-project python -I scripts/h009_make_train_bundle.py \
      --subset data/draftforge-train-subset --max-seq-len <chosen from the length smoke> \
      --out-dir _tmp/20261220-issue35/train-bundle \
      --receipt _tmp/20261220-issue35/train-bundle/receipt.json

Config (frozen in research/h009-dimensioned-svg/prereg.md): LoRA r=16 alpha=32 dropout=0.05
on h005 targets (attention q/k/v/o + shared experts, routed experts asserted 0), lr 1e-4
cosine + 5% warmup, batch 1 x grad_accum 8, 1 epoch (= 125 optimizer steps for 1,000 views),
bf16, gradient checkpointing, AdamW fused, seed 42, save_steps 25 (keep 2).

Bundle (flat, verified against manifest.json): h009_train_probe.py h009_probe_common.py
h009_modelscope_infer.py deploy_bestofn.py eval_render.py train_lora.py h005_common.py
config.json train.jsonl images/*.png manifest.json. The zip stays under _tmp/ (not committed).
"""
import argparse
import datetime as dt
import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import h009_make_train_subset as mt  # noqa: E402
from h009_fetch_draftforge import sha256_file as sha  # noqa: E402

FILES = [
    "h009_train_probe.py",
    "h009_probe_common.py",
    "h009_modelscope_infer.py",
    "deploy_bestofn.py",
    "eval_render.py",     # deploy_bestofn imports it at module level (line_f1)
    "train_lora.py",
    "h005_common.py",
]
N_SAMPLES = 1000
GRAD_ACCUM = 8
MAX_STEPS = (N_SAMPLES + GRAD_ACCUM - 1) // GRAD_ACCUM     # 125


def build_config(max_seq_len: int, data_sha256: str) -> dict:
    return {
        "schema": "h009-probe-train-config-v1",
        "train_jsonl": "train.jsonl",
        "data_sha256": data_sha256,
        "n_samples": N_SAMPLES,
        "max_seq_len": max_seq_len,
        "max_steps": MAX_STEPS,
        "lora_r": 16, "lora_alpha": 32, "lora_dropout": 0.05,
        "learning_rate": 0.0001, "lr_scheduler": "cosine", "warmup_ratio": 0.05,
        "per_device_train_batch_size": 1, "gradient_accumulation_steps": GRAD_ACCUM,
        "epochs": 1, "seed": 42, "optim": "adamw_torch_fused",
        "freeze_vision": True, "gradient_checkpointing": True, "bf16": True,
        "save_steps": 25, "save_total_limit": 2, "logging_steps": 1,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--subset", default=str(ROOT / "data/draftforge-train-subset"))
    ap.add_argument("--max-seq-len", type=int, choices=mt.MAX_SEQ_LENS, required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--receipt", required=True)
    args = ap.parse_args()
    subset = Path(args.subset)
    budget = mt.budget_for(args.max_seq_len)

    items = [json.loads(l) for l in (subset / "items.jsonl").read_text(encoding="utf-8").splitlines()
             if l.strip()]
    if len(items) != N_SAMPLES:
        raise SystemExit(f"expected {N_SAMPLES} train items, found {len(items)}")
    over = [it["item_id"] for it in items if it["tokens_view"] > budget]
    if over:
        raise SystemExit(f"{len(over)} items exceed budget {budget} for max_seq_len "
                         f"{args.max_seq_len}: {over[:3]}")
    by_item = {it["item_id"]: it for it in items}
    rows = [json.loads(l) for l in (subset / "train.jsonl").read_text(encoding="utf-8").splitlines()
            if l.strip()]
    if len(rows) != N_SAMPLES or {r["item_id"] for r in rows} != set(by_item):
        raise SystemExit("train.jsonl does not match the frozen items.jsonl one-to-one")

    out = Path(args.out_dir).resolve()
    bundle = out / "bundle"
    if bundle.exists():
        shutil.rmtree(bundle)
    (bundle / "images").mkdir(parents=True)
    for r in rows:
        it = by_item[r["item_id"]]
        rel = Path(r["image"])
        if rel.is_absolute() or ".." in rel.parts or rel.parts[0] != "images":
            raise SystemExit(f"bad image path in train.jsonl: {r['image']!r}")
        src = subset / rel
        if sha(src) != it["input_sha256"]:
            raise SystemExit(f"{src}: sha256 differs from items.jsonl")
        shutil.copyfile(src, bundle / rel)

    train_bytes = (subset / "train.jsonl").read_bytes()
    (bundle / "train.jsonl").write_bytes(train_bytes)
    config = build_config(args.max_seq_len, hashlib.sha256(train_bytes).hexdigest())
    (bundle / "config.json").write_text(json.dumps(config, indent=1) + "\n", encoding="utf-8")
    files = {}
    for name in FILES:
        shutil.copyfile(ROOT / "scripts" / name, bundle / name)
        files[name] = sha(ROOT / "scripts" / name)
    for p in sorted(bundle.rglob("*")):
        if p.is_file():
            rel = p.relative_to(bundle).as_posix()
            files.setdefault(rel, sha(p))
    (bundle / "manifest.json").write_text(json.dumps({"files": files}, indent=1, sort_keys=True) + "\n",
                                          encoding="utf-8")
    bundle_manifest_sha256 = sha(bundle / "manifest.json")
    zip_path = out / "usvg-h009-train-bundle.zip"
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(bundle.rglob("*")):
            if p.is_file():
                zf.write(p, p.relative_to(bundle))
    receipt = {
        "schema": "h009-train-bundle-v1",
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "zip": str(zip_path.relative_to(ROOT)), "zip_bytes": zip_path.stat().st_size,
        "zip_sha256": sha(zip_path),
        "n_items": len(items), "max_seq_len": args.max_seq_len, "budget_tokens": budget,
        "items_sha256": sha(subset / "items.jsonl"),
        "train_jsonl_sha256": files["train.jsonl"],
        "bundle_manifest_sha256": bundle_manifest_sha256,
        "config_sha256": files["config.json"],
        "config": config,
        "scripts_sha256": {n: files[n] for n in FILES},
    }
    rp = Path(args.receipt)
    rp.parent.mkdir(parents=True, exist_ok=True)
    rp.write_text(json.dumps(receipt, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: receipt[k] for k in ("zip", "zip_bytes", "zip_sha256", "n_items",
                                               "max_seq_len", "budget_tokens")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
