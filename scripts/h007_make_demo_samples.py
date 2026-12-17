#!/usr/bin/env python3
"""Build the fixed demo samples for the h007 prototype (#28 / showcase).

Sources (evidence-backed; copied into research/h007-prototype/samples/):
  * geometry      — confirm36 00001014 + h004 deploy-smoke8 N=8 result SVG
                    (internal only: CAD-VGDrawing/DeepCAD data licence unclear)
  * real_text     — h006 OOD Voron trident-buildplate-250 + vLLM greedy SVG
  * v0_front_door / v0_buildplate / v0_mid_panel — h006 OOD Voron drawings +
                    vLLM greedy SVGs (GPL-3.0, public)
  * synthetic_plate — project-made test plate (public; reference SVG, not model)
  * failure       — confirm36 00003117 fixed failed result stub (internal)

Usage: .venv/bin/python scripts/h007_make_demo_samples.py
"""
import hashlib
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "research/h007-prototype/samples"
sys.path.insert(0, str(ROOT / "scripts"))

import infer_service as svc  # noqa: E402

OOD_PNG = "_tmp/20261209-issue18/ood/png"
OOD_SVG = "_tmp/20261209-issue18/ood-eval/gen"

SOURCES = {
    "geometry_png": "_tmp/20261206-confirm36/images/00001014_FrontTopRight.png",
    "geometry_svg": "_tmp/deploy-smoke8/deploy-smoke8/result.svg",
    "geometry_result": "_tmp/deploy-smoke8/deploy-smoke8/result.json",
    "real_png": f"{OOD_PNG}/trident-buildplate-250.png",
    "real_svg": f"{OOD_SVG}/trident-buildplate-250.svg",
    "v0_front_door_png": f"{OOD_PNG}/v0-front-door.png",
    "v0_front_door_svg": f"{OOD_SVG}/v0-front-door.svg",
    "v0_buildplate_png": f"{OOD_PNG}/v0-buildplate.png",
    "v0_buildplate_svg": f"{OOD_SVG}/v0-buildplate.svg",
    "v0_mid_panel_png": f"{OOD_PNG}/v0-mid-panel.png",
    "v0_mid_panel_svg": f"{OOD_SVG}/v0-mid-panel.svg",
    "synthetic_png":
        "showcase/cases/synthetic-known-plate/input.png",
    "synthetic_svg":
        "showcase/cases/synthetic-known-plate/generated.svg",
    "failure_png": "_tmp/20261206-confirm36/images/00003117_FrontTopRight.png",
}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def fixed_result(sid, protocol, warning, basis):
    return {
        "schema": svc.SCHEMA,
        "status": "ok", "reason": None, "detail": None,
        "id": sid, "attempt": 1,
        "selected": {"sample": None, "selector": None, "has_svg": True,
                     "source": "fixed_sample", "stage": "fixed_sample"},
        "candidates": [],
        "selection": {"basis": basis, "stopped_at_4": False,
                      "candidates_generated": 0, "generations": 0,
                      "tau": svc.TAU, "tie_break": "lowest_sample"},
        "fallback_reason": None, "warnings": [warning],
        "version": {"model": svc.BASE_MODEL,
                    "revision": svc.BASE_MODEL_REVISION,
                    "protocol": protocol,
                    "service_code_sha256": svc.SERVICE_CODE_SHA256},
        "timings": {"preprocess_s": None, "generate_s": None,
                    "scoring_s": None, "total_s": None,
                    "stages": {"first_batch_s": None,
                               "supplement_s": None, "greedy_s": None}},
    }


def main():
    missing = [p for p in SOURCES.values() if not (ROOT / p).is_file()]
    if missing:
        raise SystemExit(f"missing sample sources: {missing}")
    OUT.mkdir(parents=True, exist_ok=True)
    copies = [
        ("geometry_png", "geometry.png"),
        ("geometry_svg", "geometry.svg"),
        ("real_png", "real_text.png"),
        ("real_svg", "real_text.svg"),
        ("v0_front_door_png", "v0_front_door.png"),
        ("v0_front_door_svg", "v0_front_door.svg"),
        ("v0_buildplate_png", "v0_buildplate.png"),
        ("v0_buildplate_svg", "v0_buildplate.svg"),
        ("v0_mid_panel_png", "v0_mid_panel.png"),
        ("v0_mid_panel_svg", "v0_mid_panel.svg"),
        ("synthetic_png", "synthetic_plate.png"),
        ("synthetic_svg", "synthetic_plate.svg"),
        ("failure_png", "failure_input.png"),
    ]
    for key, dst in copies:
        shutil.copyfile(ROOT / SOURCES[key], OUT / dst)

    smoke = json.loads((ROOT / SOURCES["geometry_result"]).read_text())
    candidates = [
        {"sample": c["sample"], "stage": "first_batch" if c["sample"] < 4
         else "supplement", "has_svg": bool(c.get("has_svg")),
         "selector": (round(c["selector"], 6)
                      if c.get("selector") is not None else None)}
        for c in smoke["candidates"]]
    geom_result = {
        "schema": svc.SCHEMA,
        "status": "ok", "reason": None, "detail": None,
        "id": "geometry", "attempt": 1,
        "selected": {"sample": smoke["selected_sample"],
                     "selector": round(smoke["selected_selector"], 6),
                     "has_svg": True, "source": "candidate",
                     "stage": "supplement"},
        "candidates": candidates,
        "selection": {"basis": "fixed_sample_n8_deploy_smoke",
                      "stopped_at_4": False,
                      "candidates_generated": len(candidates),
                      "generations": len(candidates) + 1,
                      "tau": svc.TAU, "tie_break": "lowest_sample"},
        "fallback_reason": None,
        "warnings": ["固定样例：h004 部署接口 N=8 smoke 产物"
                     "（_tmp/deploy-smoke8），非本服务实时推理"],
        "version": {"model": smoke["model"],
                    "revision": smoke["revision"],
                    "protocol": "fixed-sample-deploy-smoke-n8",
                    "service_code_sha256": svc.SERVICE_CODE_SHA256},
        "timings": {
            "preprocess_s": None,
            "generate_s": round(sum(c.get("seconds", 0.0)
                                    for c in smoke["candidates"])
                                + smoke["base"]["seconds"], 3),
            "scoring_s": None, "total_s": None,
            "stages": {"first_batch_s": None, "supplement_s": None,
                       "greedy_s": smoke["base"]["seconds"]},
        },
    }
    fallback = svc._skeleton("", "failure_input.png", "failure", 1)
    fallback.update({
        "status": "failed", "reason": "base_fallback_failed",
        "detail": "固定失败样例：所有候选无效且贪心兜底不可渲染",
        "fallback_reason": "no_valid_candidate",
        "candidates": [{"sample": i, "stage": "first_batch" if i < 4
                        else "supplement", "has_svg": False,
                        "selector": None} for i in range(8)],
        "selection": {"basis": None, "stopped_at_4": False,
                      "candidates_generated": 8, "generations": 9,
                      "tau": svc.TAU, "tie_break": "lowest_sample"},
        "warnings": ["固定失败样例（模拟推理失败，用于演示失败/重试状态）"],
        "timings": {"preprocess_s": 0.04, "generate_s": 6.0,
                    "scoring_s": 0.0, "total_s": 6.06,
                    "stages": {"first_batch_s": 2.0,
                               "supplement_s": 2.0, "greedy_s": 2.0}},
    })

    def entry(sid, role, note, public, input_file, svg_file, result):
        return {
            "id": sid, "role": role, "note": note, "public": public,
            "input": input_file, "input_sha256": sha(OUT / input_file),
            "svg": svg_file, "result": result,
        }

    ood_warning = ("固定样例：h006 OOD vLLM 贪心生成结果"
                   "（_tmp/20261209-issue18/ood-eval/gen），非本服务实时推理")
    ood_protocol = "fixed-sample-h006-ood-greedy"
    ood_basis = "fixed_sample_h006_ood_greedy"

    manifest = {
        "schema": "usvg-h007-demo-samples-v2",
        "note": "真实模型输出固定样例（h004 部署 smoke / h006 OOD 贪心）"
                "+ 自制合成测试板 + 失败桩；非本服务实时推理。"
                "public=false 的样例（CAD-VGDrawing 来源）仅仓内演示，"
                "不进入公开创空间。",
        "samples": [
            entry("geometry", "纯几何图（00001014，仓内）",
                  "h004 部署 smoke N=8 选中 sample 7", False,
                  "geometry.png", "geometry.svg", geom_result),
            entry("real_text", "真实图：Voron Trident 250（复杂）",
                  "h006 OOD 贪心，52 条文字，F1 0.931", True,
                  "real_text.png", "real_text.svg",
                  fixed_result("real_text", ood_protocol, ood_warning,
                               ood_basis)),
            entry("v0_front_door", "真实图：Voron 0.2 前门板（简单）",
                  "h006 OOD 贪心，2 条文字，F1 0.881", True,
                  "v0_front_door.png", "v0_front_door.svg",
                  fixed_result("v0_front_door", ood_protocol, ood_warning,
                               ood_basis)),
            entry("v0_buildplate", "真实图：Voron 0.2 热床板（中等）",
                  "h006 OOD 贪心，9 条文字，F1 0.888", True,
                  "v0_buildplate.png", "v0_buildplate.svg",
                  fixed_result("v0_buildplate", ood_protocol, ood_warning,
                               ood_basis)),
            entry("v0_mid_panel", "真实图：Voron 0.2 中板（较难）",
                  "h006 OOD 贪心，10 条文字，F1 0.705", True,
                  "v0_mid_panel.png", "v0_mid_panel.svg",
                  fixed_result("v0_mid_panel", ood_protocol, ood_warning,
                               ood_basis)),
            entry("synthetic_plate", "自建合成测试板（演示结构检查/DXF）",
                  "项目自制，非模型推理；含校准 100px=50mm DXF 示例", True,
                  "synthetic_plate.png", "synthetic_plate.svg",
                  fixed_result(
                      "synthetic_plate", "synthetic-demo-reference",
                      "自建合成测试板参考输出（非模型推理），用于演示结构"
                      "检查与 DXF 导出", "synthetic_demo_reference")),
            entry("failure", "推理失败样例（仓内）",
                  "固定失败桩：展示失败/重试状态", False,
                  "failure_input.png", None, fallback),
        ],
    }
    (OUT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    print(json.dumps({"out": str((OUT / "manifest.json").relative_to(ROOT)),
                      "n_samples": len(manifest["samples"]),
                      "public": [s["id"] for s in manifest["samples"]
                                 if s["public"]],
                      "internal": [s["id"] for s in manifest["samples"]
                                   if not s["public"]]},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
