#!/usr/bin/env python3
"""Build the ModelScope bundle for the 5-case #28/#29 showcase demo.

Cases:
  * geometry_00001014  — confirm36 00001014_FrontTopRight (pure geometry)
  * geometry_00003117  — confirm36 00003117_FrontTopRight (pure geometry)
  * real_v0_front_door — OOD Voron v0-front-door (simple, dimension text)
  * real_v0_buildplate — OOD Voron v0-buildplate (medium, dimension text)
  * real_trident_250   — OOD Voron trident-buildplate-250 (complex, 52 texts)

Writes _tmp/20261217-h007-demo/usvg-h007-demo-bundle.zip (bundle dir kept).
"""
import hashlib
import json
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "_tmp/20261217-h007-demo"
BUNDLE = OUT_DIR / "bundle"
ZIP = OUT_DIR / "usvg-h007-demo-bundle.zip"
CONFIRM = ROOT / "_tmp/20261206-confirm36/confirm36.jsonl"
OOD = ROOT / "_tmp/20261209-issue18/ood"

CASES = [
    {"id": "geometry_00001014", "kind": "geometry", "source": "confirm36",
     "part": "00001014_FrontTopRight",
     "note": "纯几何零件图（confirm36）"},
    {"id": "geometry_00003117", "kind": "geometry", "source": "confirm36",
     "part": "00003117_FrontTopRight",
     "note": "纯几何零件图，线条更密（confirm36）"},
    {"id": "real_v0_front_door", "kind": "real_text", "source": "voron_ood",
     "part": "v0-front-door",
     "note": "带尺寸标注真实图纸，简单（h006 OOD Voron）"},
    {"id": "real_v0_buildplate", "kind": "real_text", "source": "voron_ood",
     "part": "v0-buildplate",
     "note": "带尺寸标注真实图纸，中等（h006 OOD Voron）"},
    {"id": "real_trident_250", "kind": "real_text", "source": "voron_ood",
     "part": "trident-buildplate-250",
     "note": "带尺寸标注真实图纸，复杂、52 条文字（h006 OOD Voron）"},
]

FILES = [
    ("scripts/h007_modelscope_bench.py", "h007_modelscope_bench.py"),
    ("scripts/infer_service.py", "infer_service.py"),
    ("scripts/deploy_bestofn.py", "deploy_bestofn.py"),
    ("scripts/eval_render.py", "eval_render.py"),
]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    confirm = {Path(r["image"]).stem: r for r in
               (json.loads(line) for line in
                CONFIRM.read_text(encoding="utf-8").splitlines()
                if line.strip())}
    if BUNDLE.exists():
        shutil.rmtree(BUNDLE)
    (BUNDLE / "images").mkdir(parents=True)
    manifest = {}
    for rel, name in FILES:
        shutil.copyfile(ROOT / rel, BUNDLE / name)
        manifest[name] = sha(ROOT / rel)
    rows = []
    images_info = {}
    for case in CASES:
        part = case["part"]
        if case["source"] == "confirm36":
            row = confirm[part]
            img_src = ROOT / "_tmp/20261206-confirm36/images" / f"{part}.png"
            target = row["target"]
        else:
            img_src = OOD / "png" / f"{part}.png"
            target = (OOD / "svg" / f"{part}.svg").read_text(encoding="utf-8")
        if not img_src.is_file():
            raise SystemExit(f"missing image: {img_src}")
        dst = BUNDLE / "images" / f"{part}.png"
        shutil.copyfile(img_src, dst)
        images_info[case["id"]] = {
            "part": part, "image": f"images/{part}.png",
            "image_sha256": sha(dst), "kind": case["kind"],
            "source": case["source"], "note": case["note"]}
        rows.append({"image": f"images/{part}.png",
                     "prompt": "<image> SVG:", "target": target})
    (BUNDLE / "demo_cases.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
        encoding="utf-8")
    info = {"cases": images_info,
            "n_cases": len(rows),
            "runner": "h007_modelscope_bench.py",
            "note": "5-case showcase demo bundle (geometry x2 + real_text x3)"}
    (BUNDLE / "demo_manifest.json").write_text(
        json.dumps(info, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    manifest["demo_cases.jsonl"] = sha(BUNDLE / "demo_cases.jsonl")
    for cid, meta in images_info.items():
        manifest[meta["image"]] = meta["image_sha256"]
    (BUNDLE / "manifest.json").write_text(
        json.dumps({"n_cases": len(rows), "sha256": manifest},
                   ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(BUNDLE.rglob("*")):
            if path.is_file():
                zf.write(path, path.relative_to(BUNDLE))
    print(json.dumps({"zip": str(ZIP.relative_to(ROOT)),
                      "size_bytes": ZIP.stat().st_size,
                      "zip_sha256": sha(ZIP),
                      "n_cases": len(rows),
                      "cases": list(images_info.keys())},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
