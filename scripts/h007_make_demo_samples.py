#!/usr/bin/env python3
"""Build the fixed demo samples for the h007 prototype (#28).

Sources (local, gitignored evidence — copied into research/h007-prototype/
samples/ so the prototype is reproducible without _tmp):
  * geometry  — confirm36 input 00001014 + h004 deploy-smoke8 N=8 result SVG
  * real_text — h006 OOD Voron trident-buildplate-250 input PNG + vLLM greedy SVG
  * failure   — confirm36 input 00003117 with a fixed failed result stub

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

SOURCES = {
    "geometry_png": "_tmp/20261206-confirm36/images/00001014_FrontTopRight.png",
    "geometry_svg": "_tmp/deploy-smoke8/deploy-smoke8/result.svg",
    "geometry_result": "_tmp/deploy-smoke8/deploy-smoke8/result.json",
    "real_png": "_tmp/20261209-issue18/ood/png/trident-buildplate-250.png",
    "real_svg": "_tmp/20261209-issue18/ood-eval/gen/trident-buildplate-250.svg",
    "failure_png": "_tmp/20261206-confirm36/images/00003117_FrontTopRight.png",
}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    missing = [p for rel, p in SOURCES.items() if not (ROOT / p).is_file()]
    if missing:
        raise SystemExit(f"missing sample sources: {missing}")
    OUT.mkdir(parents=True, exist_ok=True)
    for key, src, dst in (
            ("geometry_png", SOURCES["geometry_png"], "geometry.png"),
            ("geometry_svg", SOURCES["geometry_svg"], "geometry.svg"),
            ("real_png", SOURCES["real_png"], "real_text.png"),
            ("real_svg", SOURCES["real_svg"], "real_text.svg"),
            ("failure_png", SOURCES["failure_png"],
             "failure_input.png")):
        shutil.copyfile(ROOT / src, OUT / dst)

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
    real_result = {
        "schema": svc.SCHEMA,
        "status": "ok", "reason": None, "detail": None,
        "id": "real_text", "attempt": 1,
        "selected": {"sample": None, "selector": None, "has_svg": True,
                     "source": "fixed_sample", "stage": "fixed_sample"},
        "candidates": [],
        "selection": {"basis": "fixed_sample_h006_ood_greedy",
                      "stopped_at_4": False, "candidates_generated": 0,
                      "generations": 0, "tau": svc.TAU,
                      "tie_break": "lowest_sample"},
        "fallback_reason": None,
        "warnings": ["固定样例：h006 OOD vLLM 贪心生成结果"
                     "（_tmp/20261209-issue18/ood-eval/gen），"
                     "非本服务实时推理"],
        "version": {"model": svc.BASE_MODEL,
                    "revision": svc.BASE_MODEL_REVISION,
                    "protocol": "fixed-sample-h006-ood-greedy",
                    "service_code_sha256": svc.SERVICE_CODE_SHA256},
        "timings": {"preprocess_s": None, "generate_s": None,
                    "scoring_s": None, "total_s": None,
                    "stages": {"first_batch_s": None,
                               "supplement_s": None, "greedy_s": None}},
    }
    manifest = {
        "schema": "usvg-h007-demo-samples-v1",
        "note": "Modal spend limit 期间的固定演示样例；非本次服务实时推理。",
        "samples": [
            {"id": "geometry", "role": "纯几何图", "input": "geometry.png",
             "input_sha256": sha(OUT / "geometry.png"),
             "svg": "geometry.svg", "result": geom_result},
            {"id": "real_text", "role": "带尺寸文字的真实图",
             "input": "real_text.png",
             "input_sha256": sha(OUT / "real_text.png"),
             "svg": "real_text.svg", "result": real_result},
            {"id": "failure", "role": "推理失败样例",
             "input": "failure_input.png",
             "input_sha256": sha(OUT / "failure_input.png"),
             "svg": None, "result": fallback},
        ],
    }
    (OUT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    print(json.dumps({"out": str((OUT / "manifest.json").relative_to(ROOT)),
                      "sample_sha256": {
                          s["id"]: s["input_sha256"]
                          for s in manifest["samples"]}},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
