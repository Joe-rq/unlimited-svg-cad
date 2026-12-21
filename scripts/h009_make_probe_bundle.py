#!/usr/bin/env python3
"""h009 (#35): build a ModelScope probe-inference bundle (base-retest or LoRA; subset or Voron).

Two item sources:
  subset : the frozen #32 subset data/draftforge-subset (items.jsonl SHA-256 checked against
           docs/experiments/exp003-dimensioned-baseline/subset.json; packed fields only)
  voron  : the 20 prepared Voron pages _tmp/20261209-issue18/ood/png/*.png (layer OOD, no targets)
An optional PEFT adapter (adapter_model.safetensors + adapter_config.json) is copied into
bundle/adapter/ and pinned by the manifest.

  uv run --no-project python -I scripts/h009_make_probe_bundle.py \
      --name base-retest --subset data/draftforge-subset \
      --out-dir _tmp/20261220-issue35/probe-base-retest \
      --receipt _tmp/20261220-issue35/probe-base-retest/receipt.json
  ... --name lora-eval --adapter-dir _tmp/20261220-issue35/train-out/adapter
  ... --name voron-lora --ood-dir _tmp/20261209-issue18/ood --adapter-dir ...

The zip stays under _tmp/ (not committed); the receipt records what was packed.
"""
import argparse
import datetime as dt
import hashlib
import json
import shutil
import sys
import zipfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from h009_fetch_draftforge import sha256_file as sha  # noqa: E402

FILES = [
    "h009_probe_infer.py",
    "h009_modelscope_infer.py",
    "h007_modelscope_bench.py",
    "infer_service.py",
    "deploy_bestofn.py",
    "eval_render.py",
]
ITEM_FIELDS = ("item_id", "layer", "family", "tokens_view", "input_sha256", "image_file")
ADAPTER_FILES = ("adapter_model.safetensors", "adapter_config.json")


def pack_subset_items(subset: Path) -> tuple[list, bytes]:
    items_bytes = (subset / "items.jsonl").read_bytes()
    summary = json.loads((ROOT / "docs/experiments/exp003-dimensioned-baseline/subset.json")
                         .read_text(encoding="utf-8"))
    frozen_sha = summary["files"]["items_sha256"]
    if hashlib.sha256(items_bytes).hexdigest() != frozen_sha:
        raise SystemExit(f"{subset / 'items.jsonl'} does not match the frozen subset hash {frozen_sha[:16]}")
    items = [json.loads(l) for l in items_bytes.decode("utf-8").splitlines() if l.strip()]
    packed = [{k: it[k] for k in ITEM_FIELDS} for it in items]
    return items, ("".join(json.dumps(it, ensure_ascii=False) + "\n" for it in packed)).encode()


def pack_voron_items(ood_dir: Path) -> tuple[list, bytes]:
    pngs = sorted((ood_dir / "png").glob("*.png"))
    if len(pngs) != 20:
        raise SystemExit(f"expected 20 Voron PNGs in {ood_dir / 'png'}, found {len(pngs)}")
    items = []
    for p in pngs:
        items.append({"item_id": p.stem, "layer": "OOD", "family": "voron", "tokens_view": None,
                      "input_sha256": sha(p), "image_file": f"images/{p.name}"})
    packed = [{k: it[k] for k in ITEM_FIELDS} for it in items]
    return items, ("".join(json.dumps(it, ensure_ascii=False) + "\n" for it in packed)).encode()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--subset", default=None)
    src.add_argument("--ood-dir", default=None)
    ap.add_argument("--adapter-dir", default=None)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--receipt", required=True)
    args = ap.parse_args()

    out = Path(args.out_dir).resolve()
    bundle = out / "bundle"
    if bundle.exists():
        shutil.rmtree(bundle)
    (bundle / "images").mkdir(parents=True)
    if args.subset:
        items, packed_bytes = pack_subset_items(Path(args.subset))
        source_dir = Path(args.subset)
    else:
        items, packed_bytes = pack_voron_items(Path(args.ood_dir))
        source_dir = Path(args.ood_dir) / "png"
    (bundle / "items.jsonl").write_bytes(packed_bytes)

    files = {}
    for name in FILES:
        shutil.copyfile(ROOT / "scripts" / name, bundle / name)
        files[name] = sha(ROOT / "scripts" / name)
    files["items.jsonl"] = hashlib.sha256(packed_bytes).hexdigest()
    for it in items:
        rel = Path(it["image_file"])
        if rel.is_absolute() or ".." in rel.parts or rel.parts[0] != "images":
            raise SystemExit(f"image_file must be a relative path under images/: {it['image_file']!r}")
        src_path = (source_dir / rel.name) if args.ood_dir else (Path(args.subset) / rel)
        if sha(src_path) != it["input_sha256"]:
            raise SystemExit(f"{src_path}: sha256 differs from items.jsonl")
        shutil.copyfile(src_path, bundle / rel)
        files[it["image_file"]] = it["input_sha256"]
    adapter_sha = None
    if args.adapter_dir:
        ad = Path(args.adapter_dir)
        (bundle / "adapter").mkdir(parents=True)
        for name in ADAPTER_FILES:
            shutil.copyfile(ad / name, bundle / "adapter" / name)
            files[f"adapter/{name}"] = sha(ad / name)
        digest = hashlib.sha256()
        for name in ADAPTER_FILES:
            digest.update(name.encode("utf-8"))
            digest.update((ad / name).read_bytes())
        adapter_sha = digest.hexdigest()
    (bundle / "manifest.json").write_text(json.dumps({"files": files}, indent=1, sort_keys=True) + "\n",
                                          encoding="utf-8")
    bundle_manifest_sha256 = sha(bundle / "manifest.json")
    zip_path = out / f"usvg-h009-probe-{args.name}.zip"
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(bundle.rglob("*")):
            if p.is_file():
                zf.write(p, p.relative_to(bundle))
    receipt = {
        "schema": "h009-probe-bundle-v1",
        "name": args.name,
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "source": ("subset" if args.subset else "voron"),
        "zip": str(zip_path.relative_to(ROOT)), "zip_bytes": zip_path.stat().st_size,
        "zip_sha256": sha(zip_path),
        "n_items": len(items), "items_per_layer": dict(Counter(it["layer"] for it in items)),
        "packed_items_sha256": files["items.jsonl"],
        "bundle_manifest_sha256": bundle_manifest_sha256,
        "adapter_sha256": adapter_sha,
        "scripts_sha256": {name: files[name] for name in FILES},
        "contains_targets": False,
    }
    rp = Path(args.receipt)
    rp.parent.mkdir(parents=True, exist_ok=True)
    rp.write_text(json.dumps(receipt, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: receipt[k] for k in ("name", "zip", "zip_bytes", "zip_sha256",
                                               "n_items", "adapter_sha256")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
