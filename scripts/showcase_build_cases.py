#!/usr/bin/env python3
"""Build the showcase case library from already-recorded real model outputs.

Cases (no new inference; evidence-backed):
  * geometry-00001014  — confirm36 00001014, h004 deploy-smoke8 N=8 result (internal only)
  * real-v0-front-door — h006 OOD vLLM greedy output (GPL-3.0 Voron drawing, public)
  * real-v0-buildplate — h006 OOD vLLM greedy output (public)
  * real-trident-buildplate-250 — h006 OOD vLLM greedy output (public)
  * real-v0-mid-panel  — h006 OOD vLLM greedy output (harder case, F1 0.705, public)
  * synthetic-known-plate — project-made synthetic test plate (public; demo of
    structure check + calibrated DXF; not a model output)

Each case directory gets: input.png, generated.svg, structure.json,
dxf.dxf, dxf_export.json, dxf_verify.json, case.json.
Writes showcase/cases/index.json.
"""
import hashlib
import json
import math
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import eval_structure  # noqa: E402
import svg_to_dxf  # noqa: E402
import verify_dxf_export  # noqa: E402

OUT = ROOT / "showcase/cases"
CONFIRM = ROOT / "_tmp/20261206-confirm36"
OOD = ROOT / "_tmp/20261209-issue18/ood"
OOD_GEN = ROOT / "_tmp/20261209-issue18/ood-eval/gen"

REAL_CASES = [
    {"id": "geometry-00001014", "kind": "geometry", "visibility": "internal",
     "title": "纯几何零件图 00001014",
     "input": "_tmp/20261206-confirm36/images/00001014_FrontTopRight.png",
     "generated_svg": "_tmp/deploy-smoke8/deploy-smoke8/result.svg",
     "provenance": {
         "kind": "h004_deploy_smoke_n8",
         "note": "h004 部署接口 N=8 smoke：从 8 个候选里按 selector 选中 sample 7",
         "selected_sample": 7, "selected_selector": 0.9780263502062628,
         "base_selector": 0.7239249532661695,
         "source_file": "runs/h004-bestofn/deploy_smoke_n8.json",
         "timings_s": {"candidates_total": None, "base": 19.6},
     },
     "metrics": {"selector": 0.9780263502062628,
                 "note": "该 smoke 输出未记录 GT F1；h004 同图早停口径另测 F1=1.0"},
     "license": {"name": "CAD-VGDrawing / DeepCAD", "status": "unclear",
                 "note": "数据许可未明确，仅仓内展示，不进入公开材料"}},
    {"id": "real-v0-front-door", "kind": "real_text", "visibility": "public",
     "part_id": "v0-front-door", "title": "Voron 0.2 前门板（简单）",
     "input": "_tmp/20261209-issue18/ood/png/v0-front-door.png",
     "generated_svg": "_tmp/20261209-issue18/ood-eval/gen/v0-front-door.svg",
     "provenance": {
         "kind": "h006_ood_vllm_greedy",
         "note": "h006 OOD 盲测：vLLM 贪心生成（真实 Voron 工程图）",
         "source_file": "runs/h006/ood_report.json"},
     "license": {"name": "GPL-3.0", "status": "redistributable_with_terms",
                 "note": "VoronDesign/Voron-0 Drawings（GPL-3.0），需保留来源与许可"}},
    {"id": "real-v0-buildplate", "kind": "real_text", "visibility": "public",
     "part_id": "v0-buildplate", "title": "Voron 0.2 热床板（中等）",
     "input": "_tmp/20261209-issue18/ood/png/v0-buildplate.png",
     "generated_svg": "_tmp/20261209-issue18/ood-eval/gen/v0-buildplate.svg",
     "provenance": {
         "kind": "h006_ood_vllm_greedy",
         "note": "h006 OOD 盲测：vLLM 贪心生成（真实 Voron 工程图）",
         "source_file": "runs/h006/ood_report.json"},
     "license": {"name": "GPL-3.0", "status": "redistributable_with_terms",
                 "note": "VoronDesign/Voron-0 Drawings（GPL-3.0），需保留来源与许可"}},
    {"id": "real-trident-buildplate-250", "kind": "real_text",
     "visibility": "public", "part_id": "trident-buildplate-250",
     "title": "Voron Trident 250 热床板（复杂，52 条文字）",
     "input": "_tmp/20261209-issue18/ood/png/trident-buildplate-250.png",
     "generated_svg":
         "_tmp/20261209-issue18/ood-eval/gen/trident-buildplate-250.svg",
     "provenance": {
         "kind": "h006_ood_vllm_greedy",
         "note": "h006 OOD 盲测：vLLM 贪心生成（真实 Voron 工程图）",
         "source_file": "runs/h006/ood_report.json"},
     "license": {"name": "GPL-3.0", "status": "redistributable_with_terms",
                 "note": "VoronDesign/Voron-Trident Drawings（GPL-3.0），"
                         "需保留来源与许可"}},
    {"id": "real-v0-mid-panel", "kind": "real_text", "visibility": "public",
     "part_id": "v0-mid-panel", "title": "Voron 0.2 中板（较难案例，F1 0.705）",
     "input": "_tmp/20261209-issue18/ood/png/v0-mid-panel.png",
     "generated_svg": "_tmp/20261209-issue18/ood-eval/gen/v0-mid-panel.svg",
     "provenance": {
         "kind": "h006_ood_vllm_greedy",
         "note": "h006 OOD 盲测：vLLM 贪心生成（真实 Voron 工程图）",
         "source_file": "runs/h006/ood_report.json"},
     "license": {"name": "GPL-3.0", "status": "redistributable_with_terms",
                 "note": "VoronDesign/Voron-0 Drawings（GPL-3.0），"
                         "需保留来源与许可"}},
]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def make_synthetic_plate():
    """Draw a self-made plate PNG matching known_plate.svg approximately."""
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (512, 512), "white")
    d = ImageDraw.Draw(img)
    d.rectangle([100, 80, 300, 200], outline="black", width=2)
    d.ellipse([140, 120, 180, 160], outline="black", width=2)
    # quarter arc from (220,80) clockwise to (260,120), center (220,120), r 40
    d.arc([180, 80, 260, 160], start=270, end=360, fill="black", width=2)
    d.line([100, 260, 200, 260], fill="black", width=2)
    d.line([100, 400, 200, 400], fill="black", width=2)
    try:
        from PIL import ImageFont
        font = ImageFont.load_default(size=16)
    except Exception:
        font = None
    d.text((100, 340), "Ø20", fill="black", font=font)
    return img


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    ood_manifest = {
        r["part_id"]: r for r in
        json.loads((ROOT / "research/h006-vector-eval/ood-manifest.json")
                   .read_text())["parts"]}
    ood_report = {
        r["part"]: r for r in
        json.loads((ROOT / "runs/h006/ood_report.json").read_text())["rows"]}
    index = []
    for case in REAL_CASES:
        cdir = OUT / case["id"]
        cdir.mkdir(parents=True)
        src_in = ROOT / case["input"]
        src_svg = ROOT / case["generated_svg"]
        shutil.copyfile(src_in, cdir / "input.png")
        shutil.copyfile(src_svg, cdir / "generated.svg")
        svg_text = src_svg.read_text(encoding="utf-8")
        structure = eval_structure.evaluate_svg(
            svg_text, name=case["id"] + ".svg")
        (cdir / "structure.json").write_text(
            json.dumps(structure, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
        export_rep = svg_to_dxf.export_svg_to_dxf(
            svg_text, cdir / "dxf.dxf")
        (cdir / "dxf_export.json").write_text(
            json.dumps(export_rep, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
        verify_rep = verify_dxf_export.verify_dxf_export(
            cdir / "dxf.dxf", svg_text)
        (cdir / "dxf_verify.json").write_text(
            json.dumps(verify_rep, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
        meta = {
            "id": case["id"], "title": case["title"], "kind": case["kind"],
            "visibility": case["visibility"],
            "input": {"file": "input.png", "sha256": sha(cdir / "input.png"),
                      "bytes": (cdir / "input.png").stat().st_size},
            "generated_svg": {
                "file": "generated.svg",
                "sha256": sha(cdir / "generated.svg"),
                "bytes": (cdir / "generated.svg").stat().st_size},
            "provenance": case["provenance"],
            "license": case["license"],
            "metrics": case.get("metrics", {}),
            "structure": {
                "evaluable": structure["evaluable"],
                "n_issues": structure["summary"]["n_issues"],
                "by_type": structure["summary"]["by_type"],
                "by_severity": structure["summary"].get("by_severity", {})},
            "dxf": {
                "export_gate": export_rep["gate"],
                "audit_ok": export_rep["audit_ok"],
                "entity_counts": export_rep["entity_counts"],
                "units_calibrated": export_rep["units"]["calibrated"],
                "insunits": export_rep["units"]["insunits"],
                "risk_codes": [r["code"] for r in export_rep["risks"]],
                "verify_passed": verify_rep["passed"],
                "verify_failures": verify_rep["failures"],
                "max_dxf_to_svg_px": verify_rep["max_dxf_to_svg_px"],
                "max_svg_to_dxf_px": verify_rep["max_svg_to_dxf_px"],
                "bbox_error_px": verify_rep["bbox_error_px"],
                "length_ratio": verify_rep["length_ratio"]},
        }
        if case.get("part_id"):
            om = ood_manifest[case["part_id"]]
            meta["source_drawing"] = {
                "repo": om["source_repo"], "commit": om["source_commit"],
                "url": om["source_url"],
                "license": om["source_license"],
                "pdf_sha256": om["pdf_sha256"]}
            row = ood_report[case["part_id"]]
            meta["metrics"] = {
                "renderable": row["geometry"]["renderable"],
                "line_f1": row["geometry"]["line_f1"],
                "ink_gt": row["geometry"]["ink_gt"],
                "ink_gen": row["geometry"]["ink_gen"],
                "text_present": row["text"]["text_present"],
                "n_text_elems": row["text"]["n_text_elems"],
                "token_recall": row["text"]["token_recall"],
                "numeric_recall": row["text"]["numeric_recall"],
                "node_redundancy": row["vector"]["node_redundancy"],
                "dup_seg_len_ratio": row["vector"]["dup_seg_len_ratio"],
                "source_file": "runs/h006/ood_report.json",
            }
        (cdir / "case.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
        index.append(meta)
        print(case["id"], meta["structure"]["by_type"],
              meta["dxf"]["verify_passed"], meta["dxf"]["entity_counts"])

    # synthetic known plate (public, project-made)
    cid = "synthetic-known-plate"
    cdir = OUT / cid
    cdir.mkdir(parents=True)
    make_synthetic_plate().save(cdir / "input.png")
    plate_svg = (ROOT / "research/h008-dxf-export/samples/known_plate.svg")
    shutil.copyfile(plate_svg, cdir / "generated.svg")
    svg_text = plate_svg.read_text(encoding="utf-8")
    structure = eval_structure.evaluate_svg(svg_text, name=cid + ".svg")
    (cdir / "structure.json").write_text(
        json.dumps(structure, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    export_rep = svg_to_dxf.export_svg_to_dxf(
        svg_text, cdir / "dxf.dxf", reference_px=100.0, reference_mm=50.0)
    (cdir / "dxf_export.json").write_text(
        json.dumps(export_rep, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    verify_rep = verify_dxf_export.verify_dxf_export(
        cdir / "dxf.dxf", svg_text, reference_px=100.0, reference_mm=50.0)
    (cdir / "dxf_verify.json").write_text(
        json.dumps(verify_rep, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    meta = {
        "id": cid, "title": "自建合成测试板（结构检查 + 校准 DXF 演示）",
        "kind": "synthetic", "visibility": "public",
        "input": {"file": "input.png", "sha256": sha(cdir / "input.png"),
                  "bytes": (cdir / "input.png").stat().st_size},
        "generated_svg": {"file": "generated.svg",
                          "sha256": sha(cdir / "generated.svg"),
                          "bytes": (cdir / "generated.svg").stat().st_size},
        "provenance": {
            "kind": "synthetic_reference",
            "note": "项目自制合成测试板；输出为手写参考 SVG，非模型推理"},
        "license": {"name": "Project MIT", "status": "own",
                    "note": "本项目自制，仓内 MIT 许可"},
        "metrics": {"note": "合成测试板：矩形 200×120 px、孔 r20、弧 r40、"
                            "嵌套变换线 100 px；校准 100px=50mm"},
        "structure": {
            "evaluable": structure["evaluable"],
            "n_issues": structure["summary"]["n_issues"],
            "by_type": structure["summary"]["by_type"],
            "by_severity": structure["summary"].get("by_severity", {})},
        "dxf": {
            "export_gate": export_rep["gate"], "audit_ok": export_rep["audit_ok"],
            "entity_counts": export_rep["entity_counts"],
            "units_calibrated": export_rep["units"]["calibrated"],
            "insunits": export_rep["units"]["insunits"],
            "risk_codes": [r["code"] for r in export_rep["risks"]],
            "verify_passed": verify_rep["passed"],
            "verify_failures": verify_rep["failures"],
            "max_dxf_to_svg_px": verify_rep["max_dxf_to_svg_px"],
            "max_svg_to_dxf_px": verify_rep["max_svg_to_dxf_px"],
            "bbox_error_px": verify_rep["bbox_error_px"],
            "length_ratio": verify_rep["length_ratio"],
            "calibration": {"reference_px": 100.0, "reference_mm": 50.0}},
    }
    (cdir / "case.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    index.append(meta)
    print(cid, meta["structure"]["by_type"], meta["dxf"]["verify_passed"],
          meta["dxf"]["entity_counts"])
    summary = {
        "schema": "usvg-showcase-cases-v1",
        "generated": "2026-12-17",
        "n_cases": len(index),
        "public_cases": [c["id"] for c in index
                         if c["visibility"] == "public"],
        "internal_cases": [c["id"] for c in index
                           if c["visibility"] != "public"],
        "cases": index,
    }
    (OUT / "index.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    print(json.dumps({"cases": len(index),
                      "public": summary["public_cases"],
                      "internal": summary["internal_cases"]},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
