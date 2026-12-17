#!/usr/bin/env python3
"""h007 (#28) acceptance demo: drives the prototype API end to end.

Cases (all reproducible, $0 CPU):
  1. geometry   — pure-geometry drawing (confirm36 00001014 + h004 N=8 SVG)
  2. real_text  — real drawing with dimension text (h006 OOD Voron + vLLM SVG)
  3. error_input — unsupported / corrupt / empty inputs + 2-page PDF flow
  4. failure    — fixed failed inference sample + retry still fails cleanly
  5. safety     — SVG sanitizer + preview/download separation checks

Writes runs/h007/prototype_acceptance.json and prints a summary.

Usage: .venv/bin/python scripts/h007_prototype_acceptance.py
"""
import io
import json
import os
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
SAMPLES = ROOT / "research/h007-prototype/samples"
OUT = ROOT / "runs/h007/prototype_acceptance.json"


def main():
    os.environ["USVG_H007_RUNTIME"] = tempfile.mkdtemp(prefix="h007-demo-")
    os.environ["USVG_INFER_MODE"] = "demo"
    from fastapi.testclient import TestClient
    import pymupdf
    from PIL import Image
    import h007_app

    client = TestClient(h007_app.app)
    record = {"schema": "usvg-h007-acceptance-v1",
              "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
              "infer_mode": "demo", "cases": {}}

    def upload(name, data):
        return client.post("/api/upload",
                           files={"file": (name, data, "application/octet-stream")})

    def case_ok(label, filename, expect_reason=None):
        data = (SAMPLES / filename).read_bytes()
        up = upload(filename, data)
        assert up.status_code == 200, up.text
        meta = up.json()
        fid = meta["file_id"]
        preview = client.get(f"/api/preview/{fid}?page=1")
        assert preview.status_code == 200
        img = Image.open(io.BytesIO(preview.content))
        assert img.size == (512, 512), img.size
        t0 = time.monotonic()
        conv = client.post("/api/convert",
                           json={"file_id": fid, "page": 1})
        wall = time.monotonic() - t0
        assert conv.status_code == 200, conv.text
        body = conv.json()
        inf = body["inference"]
        out = {"label": label, "filename": filename,
               "upload": {k: meta[k] for k in
                          ("kind", "format", "width", "height",
                           "orientation")},
               "preview_px": list(img.size),
               "request_wall_s": round(wall, 4),
               "inference_status": inf["status"],
               "inference_reason": inf["reason"],
               "fallback_reason": inf["fallback_reason"],
               "selected": inf.get("selected"),
               "selection": inf.get("selection"),
               "warnings": inf.get("warnings"),
               "has_svg": body["has_svg"],
               "infer_wall_s": body["infer_wall_s"],
               "structure_summary": (body["structure"] or {}).get(
                   "summary"),
               "structure_evaluable": (body["structure"] or {}).get(
                   "evaluable"),
               "download_url": body["download_url"],
               "preview_svg_url": body["preview_svg_url"]}
        if expect_reason is not None:
            assert inf["status"] == "failed"
            assert inf["reason"] == expect_reason, inf
            assert body["structure"] is None
            assert body["download_url"] is None
            up2 = upload(filename, data)
            retry = client.post("/api/convert", json={
                "file_id": up2.json()["file_id"], "page": 1})
            out["retry_status"] = retry.json()["inference"]["status"]
            out["retry_reason"] = retry.json()["inference"]["reason"]
            out["structure_groups"] = "未检测（无生成结果）"
            dxf_fail = client.post(
                f"/api/result/{body['conversion_id']}/dxf")
            out["dxf_export"] = {
                "http_status": dxf_fail.status_code,
                "error_code": dxf_fail.json().get("error_code"),
            }
            out["svg_retained"] = body["download_url"] is None
        else:
            st = body["structure"]
            assert inf["status"] == "ok", inf
            assert body["has_svg"] and st and st["evaluable"]
            raw = client.get(body["download_url"])
            san = client.get(body["preview_svg_url"])
            assert raw.status_code == 200 and san.status_code == 200
            assert raw.content == (SAMPLES / filename.replace(
                ".png", ".svg")).read_bytes()
            root = ET.fromstring(raw.content)
            n_paths = sum(1 for el in root.iter()
                          if isinstance(el.tag, str)
                          and el.tag.split("}")[-1] == "path")
            n_text = sum(1 for el in root.iter()
                         if isinstance(el.tag, str)
                         and el.tag.split("}")[-1] == "text")
            assert n_paths > 0
            low = raw.content.decode("utf-8", "replace").lower()
            assert "check-marker" not in low and "data-issue" not in low
            sroot = ET.fromstring(san.content)
            for el in sroot.iter():
                tag = el.tag.split("}")[-1].lower() \
                    if isinstance(el.tag, str) else ""
                assert tag not in ("script", "foreignobject", "iframe")
                for attr in el.attrib:
                    assert not attr.split("}")[-1].lower().startswith("on")
            out.update({
                "raw_svg_bytes": len(raw.content),
                "raw_svg_sha256": h007_app.sha256_bytes(raw.content),
                "raw_svg_path_elements": n_paths,
                "raw_svg_text_elements": n_text,
                "raw_svg_unmodified": True,
                "preview_svg_sanitized": True,
                "preview_csp": san.headers.get("content-security-policy"),
                "download_disposition":
                    raw.headers.get("content-disposition"),
            })
            # #29 DXF export gate via the prototype endpoint
            dxf_res = client.post(
                f"/api/result/{body['conversion_id']}/dxf")
            assert dxf_res.status_code == 200, dxf_res.text
            dxf = dxf_res.json()
            assert dxf["status"] == "ok", dxf
            assert dxf["verification"]["passed"], dxf["verification"]
            assert any(r["code"] == "unit_uncalibrated"
                       for r in dxf["risks"])
            dxf_dl = client.get(dxf["download_url"])
            assert dxf_dl.status_code == 200
            import verify_dxf_export
            dxf_tmp = Path(tempfile.mkdtemp(prefix="h007-acc-")) / "x.dxf"
            dxf_tmp.write_bytes(dxf_dl.content)
            dxf_verify = verify_dxf_export.verify_dxf_export(
                dxf_tmp, raw.content.decode("utf-8"))
            assert dxf_verify["passed"], dxf_verify["failures"]
            out["dxf_export"] = {
                "status": dxf["status"],
                "entity_counts": dxf["entity_counts"],
                "units_calibrated": dxf["units"]["calibrated"],
                "insunits": dxf["units"]["insunits"],
                "risk_codes": [r["code"] for r in dxf["risks"]],
                "verification_passed": dxf["verification"]["passed"],
                "dxf_bytes": len(dxf_dl.content),
                "dxf_sha256": h007_app.sha256_bytes(dxf_dl.content),
                "max_dxf_to_svg_px":
                    dxf["verification"]["max_dxf_to_svg_px"],
                "max_svg_to_dxf_px":
                    dxf["verification"]["max_svg_to_dxf_px"],
                "audit_ok": dxf["verification"]["audit_ok"],
            }
        record["cases"][label] = out

    case_ok("geometry_pure", "geometry.png")
    case_ok("real_text_drawing", "real_text.png")
    case_ok("inference_failure", "failure_input.png",
            expect_reason="base_fallback_failed")

    # ---- error inputs
    errs = {}
    for name, content in (
            ("notes.txt", b"plain text"),
            ("broken.png", b"\x89PNG not really"),
            ("broken.pdf", b"%PDF-1.4 broken"),
            ("empty.png", b"")):
        res = upload(name, content)
        errs[name] = {"status": res.status_code, **res.json()}
        assert res.status_code == 400
        assert res.json().get("message")
    # 2-page PDF flow
    doc = pymupdf.open()
    for _ in range(2):
        page = doc.new_page(width=612, height=792)
        page.draw_rect(pymupdf.Rect(50, 50, 400, 300), color=(0, 0, 0))
        page.insert_text((60, 340), "h007 pdf demo", fontsize=18)
    pdf_bytes = doc.tobytes()
    doc.close()
    up = upload("two-pages.pdf", pdf_bytes)
    assert up.status_code == 200, up.text
    meta = up.json()
    assert meta["kind"] == "pdf" and len(meta["pages"]) == 2
    fid = meta["file_id"]
    p1 = client.get(f"/api/preview/{fid}?page=1")
    p2 = client.get(f"/api/preview/{fid}?page=2")
    assert p1.status_code == 200 and p2.status_code == 200
    assert Image.open(io.BytesIO(p2.content)).size == (512, 512)
    bad_page = client.post("/api/convert",
                           json={"file_id": fid, "page": 3})
    assert bad_page.status_code == 400 and \
        bad_page.json()["error_code"] == "invalid_page"
    conv2 = client.post("/api/convert", json={"file_id": fid, "page": 2})
    assert conv2.status_code == 200
    # demo mode has no PDF fixture -> clear inference_not_configured failure
    assert conv2.json()["inference"]["reason"] == "inference_not_configured"
    record["cases"]["error_input_and_pdf"] = {
        "errors": errs,
        "pdf": {"pages": meta["pages"], "preview_px": [512, 512],
                "bad_page": {"status": bad_page.status_code,
                             **bad_page.json()},
                "convert_page_2_status":
                    conv2.json()["inference"]["status"],
                "convert_page_2_reason":
                    conv2.json()["inference"]["reason"]},
    }

    # ---- safety: sanitizer on a hostile SVG
    hostile = ('<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)">'
               '<script>alert(2)</script>'
               '<foreignObject><body>x</body></foreignObject>'
               '<path d="M0 0 L10 10" onclick="alert(3)" '
               'style="fill:url(http://evil/x)" '
               'xlink:href="javascript:alert(4)" '
               'xmlns:xlink="http://www.w3.org/1999/xlink"/>'
               '<path d="M1 1 L2 2" stroke="black"/></svg>')
    cleaned = h007_app.sanitize_svg(hostile)
    low = cleaned.lower()
    for bad in ("script", "foreignobject", "onload", "onclick",
                "javascript:", "url("):
        assert bad not in low, (bad, cleaned)
    assert "stroke" in cleaned and "path" in cleaned
    assert h007_app.sanitize_svg("not xml") is None
    html = client.get("/")
    js = client.get("/static/app.js")
    css = client.get("/static/styles.css")
    record["cases"]["safety_and_ui"] = {
        "sanitizer_removed": ["script", "foreignObject", "on* handlers",
                              "javascript: href", "style url()"],
        "sanitizer_kept_path": "stroke" in cleaned,
        "sanitizer_rejects_non_svg": True,
        "index": html.status_code, "app_js": js.status_code,
        "styles_css": css.status_code,
        "ui_ids_present": all(tok in html.text for tok in
                              ("dropzone", "fileInput", "pageSelect",
                               "opacityRange", "overlayLayer",
                               "downloadLink", "structureGroups")),
    }

    record["manual_review"] = {
        "status": "pending_human",
        "items": [
            "在浏览器打开原型，按 geometry / real_text 样例核对原图与生成"
            "结果叠加是否对齐、透明度与缩放平移是否同步、点击问题是否定位",
            "将下载的原始 SVG 用矢量编辑器（Inkscape/Illustrator 等）打开，"
            "确认可选中路径且不含检查标记",
            "复核 structure 列表中 warning 是否真缺陷（见 "
            "research/h008-structure-eval/README.md 的待抽查清单）",
        ],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    print(json.dumps({
        "out": str(OUT.relative_to(ROOT)),
        "cases": list(record["cases"].keys()),
        "geometry_structure": record["cases"]["geometry_pure"][
            "structure_summary"],
        "real_text_structure": record["cases"]["real_text_drawing"][
            "structure_summary"],
        "failure": record["cases"]["inference_failure"]["inference_reason"],
        "manual_review_status": record["manual_review"]["status"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
