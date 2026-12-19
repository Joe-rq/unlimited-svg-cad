#!/usr/bin/env python3
"""h009 (#32): build the ModelScope Notebook inference bundle.

Bundle (flat): h009_modelscope_infer.py  h007_modelscope_bench.py  infer_service.py
               deploy_bestofn.py  eval_render.py  items.jsonl  images/*.png  manifest.json
Targets are not packed: the notebook only runs inference, scoring is done locally.
items.jsonl keeps the fields inference needs (no target text, no annotation data).

  uv run --no-project python -I scripts/h009_make_modelscope_bundle.py \
      --subset data/draftforge-subset \
      --receipt docs/experiments/exp003-dimensioned-baseline/bundle.json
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
OUT_DIR = ROOT / "_tmp/20261219-issue32"
BUNDLE = OUT_DIR / "bundle"
ZIP = OUT_DIR / "usvg-h009-infer-bundle.zip"

FILES = [
    ("scripts/h009_modelscope_infer.py", "h009_modelscope_infer.py"),
    ("scripts/h007_modelscope_bench.py", "h007_modelscope_bench.py"),
    ("scripts/infer_service.py", "infer_service.py"),
    ("scripts/deploy_bestofn.py", "deploy_bestofn.py"),
    ("scripts/eval_render.py", "eval_render.py"),
]
ITEM_FIELDS = ("item_id", "layer", "family", "tokens_view", "input_sha256", "image_file")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--subset", default=str(ROOT / "data/draftforge-subset"))
    ap.add_argument("--receipt", required=True)
    args = ap.parse_args()
    subset = Path(args.subset)
    for rel, _ in FILES:
        if not (ROOT / rel).is_file():
            raise SystemExit(f"missing bundle input: {rel}")
    if BUNDLE.exists():
        shutil.rmtree(BUNDLE)
    (BUNDLE / "images").mkdir(parents=True)

    items_bytes = (subset / "items.jsonl").read_bytes()
    summary_path = ROOT / "docs/experiments/exp003-dimensioned-baseline/subset.json"
    try:
        frozen_sha = json.loads(summary_path.read_text(encoding="utf-8"))["files"]["items_sha256"]
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise SystemExit(f"cannot read the frozen subset hash from {summary_path}: {exc}")
    if hashlib.sha256(items_bytes).hexdigest() != frozen_sha:
        raise SystemExit(f"{subset / 'items.jsonl'} does not match the frozen subset hash {frozen_sha[:16]}")
    items = [json.loads(l) for l in items_bytes.decode("utf-8").splitlines() if l.strip()]
    packed = [{k: it[k] for k in ITEM_FIELDS} for it in items]
    items_bytes = ("".join(json.dumps(it, ensure_ascii=False) + "\n" for it in packed)).encode()
    (BUNDLE / "items.jsonl").write_bytes(items_bytes)
    files = {}
    for rel, name in FILES:
        shutil.copyfile(ROOT / rel, BUNDLE / name)
        files[name] = sha(ROOT / rel)
    files["items.jsonl"] = hashlib.sha256(items_bytes).hexdigest()
    for it in items:
        rel = Path(it["image_file"])
        if rel.is_absolute() or ".." in rel.parts or rel.parts[0] != "images":
            raise SystemExit(f"image_file must be a relative path under images/: {it['image_file']!r}")
        src = subset / rel
        if sha(src) != it["input_sha256"]:
            raise SystemExit(f"{src}: sha256 differs from items.jsonl")
        shutil.copyfile(src, BUNDLE / rel)
        files[it["image_file"]] = it["input_sha256"]
    (BUNDLE / "manifest.json").write_text(json.dumps({"files": files}, indent=1, sort_keys=True) + "\n",
                                          encoding="utf-8")
    if ZIP.exists():
        ZIP.unlink()
    with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(BUNDLE.rglob("*")):
            if path.is_file():
                zf.write(path, path.relative_to(BUNDLE))

    layers = dict(Counter(it["layer"] for it in packed))
    receipt = {
        "schema": "h009-bundle-receipt-v1",
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "zip": str(ZIP.relative_to(ROOT)), "zip_bytes": ZIP.stat().st_size, "zip_sha256": sha(ZIP),
        "n_items": len(items), "items_per_layer": layers,
        "subset_items_sha256": sha(subset / "items.jsonl"),
        "packed_items_sha256": files["items.jsonl"],
        "scripts_sha256": {name: files[name] for _, name in FILES},
        "contains_targets": False,
    }
    receipt_path = Path(args.receipt)
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    receipt_path.write_text(json.dumps(receipt, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(receipt, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
