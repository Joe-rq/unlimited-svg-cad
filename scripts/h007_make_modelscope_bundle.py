#!/usr/bin/env python3
"""Build the ModelScope Notebook bundle for the #25 fixed-test-set bench.

Bundle (flat): h007_modelscope_bench.py + infer_service.py +
deploy_bestofn.py + eval_render.py + confirm36.jsonl + images/*.png +
README-MODELSCOPE.md. Output zip stays in _tmp (not committed).

Usage: .venv/bin/python scripts/h007_make_modelscope_bundle.py
"""
import hashlib
import json
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "_tmp/20261206-confirm36"
OUT_DIR = ROOT / "_tmp/20261217-h007-modelscope"
BUNDLE = OUT_DIR / "bundle"
ZIP = OUT_DIR / "usvg-h007-bench-bundle.zip"

FILES = [
    ("scripts/h007_modelscope_bench.py", "h007_modelscope_bench.py"),
    ("scripts/infer_service.py", "infer_service.py"),
    ("scripts/deploy_bestofn.py", "deploy_bestofn.py"),
    ("scripts/eval_render.py", "eval_render.py"),
    ("_tmp/20261206-confirm36/confirm36.jsonl", "confirm36.jsonl"),
    ("research/h007-infer-service/MODELSCOPE-BENCH.md",
     "README-MODELSCOPE.md"),
]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    for rel, _ in FILES:
        if not (ROOT / rel).is_file():
            raise SystemExit(f"missing bundle input: {rel}")
    if BUNDLE.exists():
        shutil.rmtree(BUNDLE)
    (BUNDLE / "images").mkdir(parents=True)
    manifest = {}
    for rel, name in FILES:
        shutil.copyfile(ROOT / rel, BUNDLE / name)
        manifest[name] = sha(ROOT / rel)
    rows = [json.loads(line) for line in
            (DATA_DIR / "confirm36.jsonl").read_text().splitlines()
            if line.strip()]
    for row in rows:
        src = DATA_DIR / row["image"]
        if not src.is_file():
            raise SystemExit(f"missing confirm36 image: {src}")
        dst = BUNDLE / "images" / src.name
        shutil.copyfile(src, dst)
        manifest[f"images/{src.name}"] = sha(src)
    (BUNDLE / "manifest.json").write_text(
        json.dumps({"n_rows": len(rows), "sha256": manifest},
                   ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(BUNDLE.rglob("*")):
            if path.is_file():
                zf.write(path, path.relative_to(BUNDLE))
    print(json.dumps({
        "zip": str(ZIP.relative_to(ROOT)),
        "size_bytes": ZIP.stat().st_size,
        "zip_sha256": sha(ZIP),
        "n_images": len(rows),
        "files": sorted(str(p.relative_to(BUNDLE))
                        for p in BUNDLE.rglob("*") if p.is_file())[:8]
        + ["..."],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
