#!/usr/bin/env python3
"""h008 (#29): DXF export acceptance samples + readback reports.

Exports the known-dimension plate (calibrated with reference length) and the
two h007 prototype SVG samples, verifies each with the independent readback
verifier, and writes:
  runs/h008/dxf_samples/{known_plate,geometry,real_text}.dxf
  runs/h008/dxf_samples/{...}.verify.json
  runs/h008/dxf_acceptance.json

Usage: .venv/bin/python scripts/h008_dxf_acceptance.py
"""
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import svg_to_dxf  # noqa: E402
import verify_dxf_export  # noqa: E402

OUT_DIR = ROOT / "runs/h008/dxf_samples"
REPORT = ROOT / "runs/h008/dxf_acceptance.json"


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cases = [
        ("known_plate", "research/h008-dxf-export/samples/known_plate.svg",
         (100.0, 50.0), "已知尺寸测试板（嵌套变换/闭合轮廓/孔/弧方向/标注）"
                        "参考长度 100px=50mm"),
        ("geometry", "research/h007-prototype/samples/geometry.svg",
         None, "h007 纯几何样例（h004 N=8 部署 smoke SVG）"),
        ("real_text", "research/h007-prototype/samples/real_text.svg",
         None, "h007 带尺寸文字真实图样例（h006 OOD vLLM 贪心 SVG）"),
    ]
    out_cases = {}
    for name, rel, cal, note in cases:
        svg_text = (ROOT / rel).read_text(encoding="utf-8")
        dxf_path = OUT_DIR / f"{name}.dxf"
        ref_px, ref_mm = (cal if cal else (None, None))
        exp = svg_to_dxf.export_svg_to_dxf(svg_text, dxf_path, ref_px, ref_mm)
        ver = verify_dxf_export.verify_dxf_export(
            dxf_path, svg_text, ref_px, ref_mm)
        verify_path = OUT_DIR / f"{name}.verify.json"
        verify_path.write_text(json.dumps(ver, ensure_ascii=False,
                                          indent=2) + "\n",
                               encoding="utf-8")
        out_cases[name] = {
            "note": note, "svg": rel, "svg_sha256": sha(ROOT / rel),
            "dxf": str(dxf_path.relative_to(ROOT)),
            "dxf_sha256": sha(dxf_path),
            "dxf_bytes": dxf_path.stat().st_size,
            "verify_report": str(verify_path.relative_to(ROOT)),
            "export_gate": exp["gate"],
            "audit_ok": exp["audit_ok"],
            "entity_counts": exp["entity_counts"],
            "entity_total": exp["entity_total"],
            "units": exp["units"],
            "risks": exp["risks"],
            "degradations": exp["degradations"],
            "verification": {
                k: ver[k] for k in
                ("passed", "failures", "audit_ok", "units", "texts_ok",
                 "expected_n_text", "n_text",
                 "max_dxf_to_svg_px", "max_svg_to_dxf_px",
                 "bbox_error_px", "length_ratio", "tolerances")},
        }
        print(f"{name}: gate={exp['gate']['passed']} "
              f"verify={ver['passed']} counts={exp['entity_counts']} "
              f"maxdev={ver['max_dxf_to_svg_px']}/{ver['max_svg_to_dxf_px']}")
    report = {
        "schema": "usvg-h008-dxf-acceptance-v1",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "mapping_table": svg_to_dxf.MAPPING_TABLE,
        "tolerances": {
            "unit_entity_tol_px":
                verify_dxf_export.UNIT_ENTITY_TOL_PX,
            "curve_chord_tol_px":
                verify_dxf_export.CURVE_CHORD_TOL_PX,
            "geometry_tol_px": verify_dxf_export.GEOMETRY_TOL_PX,
            "length_ratio_tol": verify_dxf_export.LENGTH_RATIO_TOL,
            "flatten_chord_px": svg_to_dxf.DEFAULT_FLATTEN_TOL,
        },
        "cases": out_cases,
        "manual_review": {
            "status": "pending_human",
            "items": [
                "在 CAD 软件（AutoCAD/LibreCAD/QCAD 等）打开 "
                "runs/h008/dxf_samples/*.dxf，抽查选中/编辑实体",
                "确认 known_plate 的 200×120 px 外框在 100px=50mm 校准下"
                "读作 100×60 mm、线长 50 mm、孔 r=10 mm",
                "确认未校准样例只显示为无单位坐标，不作为毫米使用",
            ],
        },
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                      encoding="utf-8")
    print(json.dumps({"report": str(REPORT.relative_to(ROOT)),
                      "sha256": sha(REPORT),
                      "cases": list(out_cases)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
