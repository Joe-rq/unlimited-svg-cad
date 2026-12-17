#!/usr/bin/env python3
"""h007 (#28): local conversion prototype API + static UI.

Endpoints:
  GET  /                          static UI (web/h007/index.html)
  GET  /api/health                mode/version info
  POST /api/upload                PNG/JPG/PDF validate + metadata (pages etc.)
  GET  /api/preview/{file_id}?page=N   512x512 padded preview PNG
  POST /api/convert               run #25 inference (or fixed demo sample)
                                  + #26 structure check -> conversion_id
  GET  /api/result/{cid}/preview.svg   sanitized SVG for safe preview
  GET  /api/result/{cid}/download.svg  original raw SVG (no check markers)

Inference modes (env USVG_INFER_MODE):
  demo  (default) fixed samples from research/h007-prototype/samples/
  vllm  call scripts/infer_service.VLLMBackend at USVG_VLLM_URL (default
        http://127.0.0.1:10000/v1); requires a running vLLM server.

Run:
  .venv/bin/python scripts/h007_app.py            # http://127.0.0.1:8000
"""
import copy
import hashlib
import io
import json
import os
import re
import sys
import time
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from fastapi import FastAPI, File, UploadFile  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse, Response  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel  # noqa: E402
from PIL import Image, ImageOps  # noqa: E402
import pymupdf  # noqa: E402

import eval_structure as es  # noqa: E402
import infer_service as svc  # noqa: E402

WEB_DIR = ROOT / "web/h007"
SAMPLES_DIR = ROOT / "research/h007-prototype/samples"
ALLOWED_EXT = {".png": "image", ".jpg": "image", ".jpeg": "image",
               ".pdf": "pdf"}
MAX_UPLOAD_BYTES = 50 * 1024 * 1024
SVG_NS = "http://www.w3.org/2000/svg"
BAD_SVG_TAGS = {"script", "foreignobject", "iframe", "embed", "object",
                "animate", "animatemotion", "animatetransform", "set",
                "handler", "listener"}
HEX_ID = re.compile(r"^[0-9a-f]{12}$")

app = FastAPI(title="usvg h007 conversion prototype")
if WEB_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")


def runtime_dir():
    path = Path(os.environ.get("USVG_H007_RUNTIME")
                or (ROOT / "_tmp/h007-app"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def api_error(status, code, message, extra=None):
    body = {"error_code": code, "message": message}
    if extra:
        body.update(extra)
    return JSONResponse(status_code=status, content=body)


def _flatten_alpha(image):
    if image.mode not in ("RGBA", "LA", "PA") and \
            "transparency" not in image.info:
        return image.convert("RGB")
    rgba = image.convert("RGBA")
    white = Image.new("RGB", rgba.size, (255, 255, 255))
    white.paste(rgba, mask=rgba.getchannel("A"))
    return white


def pad512(image):
    """512x512 padded preview in the same frame as inference/structure."""
    return ImageOps.pad(image.convert("RGB"), (512, 512),
                        method=Image.Resampling.LANCZOS,
                        color=(127, 127, 127))


def _orientation(w, h):
    if w > h:
        return "landscape"
    if h > w:
        return "portrait"
    return "square"


def _load_meta(file_id):
    if not HEX_ID.match(file_id or ""):
        return None, None
    folder = runtime_dir() / "uploads" / file_id
    meta_path = folder / "meta.json"
    if not meta_path.is_file():
        return None, None
    return json.loads(meta_path.read_text(encoding="utf-8")), folder


def _page_image(folder, meta, page):
    if meta["kind"] == "image":
        data = (folder / "original.bin").read_bytes()
        with Image.open(io.BytesIO(data)) as im:
            return _flatten_alpha(ImageOps.exif_transpose(im))
    data = (folder / "original.bin").read_bytes()
    doc = pymupdf.open(stream=data, filetype="pdf")
    try:
        pg = doc.load_page(page - 1)
        pix = pg.get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        img.load()
        return _flatten_alpha(img)
    finally:
        doc.close()


def sanitize_svg(text):
    """Allowlist-based cleanup for safe preview; None if unparseable."""
    if not text:
        return None
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return None
    if not isinstance(root.tag, str) or \
            root.tag.split("}")[-1].lower() != "svg":
        return None
    ET.register_namespace("", SVG_NS)

    def clean(node):
        local = node.tag.split("}")[-1].lower()
        if local in BAD_SVG_TAGS:
            return False
        for attr in list(node.attrib):
            name = attr.split("}")[-1].lower()
            value = (node.attrib[attr] or "").strip()
            low = value.lower()
            if name.startswith("on"):
                del node.attrib[attr]
                continue
            if name in ("href", "src"):
                if not value.startswith("#"):
                    del node.attrib[attr]
                continue
            if any(tok in low for tok in ("javascript:", "vbscript:",
                                          "data:")):
                del node.attrib[attr]
                continue
            if name == "style" and any(
                    tok in low for tok in ("url(", "expression",
                                           "import", "javascript:")):
                del node.attrib[attr]
        for child in list(node):
            if isinstance(child.tag, str) and not clean(child):
                node.remove(child)
        return True

    if not clean(root):
        return None
    return ET.tostring(root, encoding="unicode")


def _load_demo_manifest():
    path = SAMPLES_DIR / "manifest.json"
    if not path.is_file():
        return {"samples": []}
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if os.environ.get("USVG_H007_PUBLIC_ONLY", "").lower() in (
            "1", "true", "yes", "on"):
        manifest = dict(manifest)
        manifest["samples"] = [s for s in manifest.get("samples", [])
                               if s.get("public", True)]
    return manifest


_vllm_backend_cache = {}


def _get_vllm_backend(url):
    if url not in _vllm_backend_cache:
        _vllm_backend_cache[url] = svc.VLLMBackend(base_url=url)
    return _vllm_backend_cache[url]


def run_inference(image_bytes, filename):
    """Returns (result dict without svg? no—includes svg, svg_text|None)."""
    if not image_bytes:
        res = svc.failed_result(image_bytes, filename,
                                reason="empty_input",
                                detail="没有可推理的页面图像")
        return res, None
    mode = os.environ.get("USVG_INFER_MODE", "demo")
    if mode == "demo":
        key = sha256_bytes(image_bytes)
        manifest = _load_demo_manifest()
        sample = next((s for s in manifest.get("samples", [])
                       if s.get("input_sha256") == key), None)
        if sample is None:
            res = svc.failed_result(
                image_bytes, filename, reason="inference_not_configured",
                detail="当前为固定样例演示模式：该图不匹配任何固定样例，"
                       "且实时推理未接入（Modal spend limit）。"
                       "配置 USVG_INFER_MODE=vllm 并启动 vLLM 服务可接真实推理。",
                item_id=Path(filename).stem)
            return res, None
        res = copy.deepcopy(sample["result"])
        res["input_sha256"] = key
        res["filename"] = filename
        res.setdefault("id", sample.get("id"))
        svg_text = None
        if sample.get("svg"):
            svg_text = (SAMPLES_DIR / sample["svg"]).read_text(
                encoding="utf-8")
        res["svg"] = svg_text
        return res, svg_text
    if mode == "vllm":
        url = os.environ.get("USVG_VLLM_URL", "http://127.0.0.1:10000/v1")
        try:
            backend = _get_vllm_backend(url)
            res = svc.convert_one(backend, image_bytes, filename=filename,
                                  item_id=Path(filename).stem)
            return res, res.get("svg")
        except Exception as exc:
            res = svc.failed_result(
                image_bytes, filename, reason="inference_backend_error",
                detail=f"{type(exc).__name__}: {exc}",
                item_id=Path(filename).stem)
            return res, None
    res = svc.failed_result(
        image_bytes, filename, reason="inference_backend_unavailable",
        detail=f"未知的 USVG_INFER_MODE={mode!r}（支持 demo / vllm）")
    return res, None


@app.get("/")
def index():
    return FileResponse(WEB_DIR / "index.html")


@app.get("/api/health")
def health():
    mode = os.environ.get("USVG_INFER_MODE", "demo")
    return {"status": "ok", "infer_mode": mode,
            "samples": len(_load_demo_manifest().get("samples", [])),
            "version": svc.version_info()}


@app.post("/api/upload")
async def upload(file: UploadFile = File(...)):
    name = Path(file.filename or "upload").name
    ext = Path(name).suffix.lower()
    if ext not in ALLOWED_EXT:
        return api_error(
            400, "unsupported_format",
            f"不支持的文件类型 {ext or '（无扩展名）'}。"
            f"请上传 PNG、JPG 或 PDF。")
    data = await file.read()
    if not data:
        return api_error(400, "empty_file", "文件为空，请重新选择文件。")
    if len(data) > MAX_UPLOAD_BYTES:
        return api_error(413, "file_too_large",
                         "文件超过 50 MB 上限，请压缩或拆分后重试。")
    kind = ALLOWED_EXT[ext]
    file_id = uuid.uuid4().hex[:12]
    folder = runtime_dir() / "uploads" / file_id
    folder.mkdir(parents=True, exist_ok=False)
    if kind == "image":
        try:
            with Image.open(io.BytesIO(data)) as im:
                fmt = im.format
                if fmt not in ("PNG", "JPEG"):
                    raise ValueError(f"unexpected image format {fmt}")
                im.load()
                base = _flatten_alpha(ImageOps.exif_transpose(im))
                width, height = base.size
        except Exception as exc:
            folder.rmdir()
            return api_error(
                400, "corrupt_image",
                f"图片已损坏或无法解码（{type(exc).__name__}）。"
                f"请重新导出为 PNG/JPG 后重试。")
        orientation = _orientation(width, height)
        meta = {
            "file_id": file_id, "kind": "image", "filename": name,
            "format": fmt.lower(), "byte_size": len(data),
            "sha256": sha256_bytes(data),
            "width": width, "height": height,
            "orientation": orientation,
            "pages": [{"page": 1, "width_pt": None, "height_pt": None,
                       "rotation_deg": 0, "width_px": width,
                       "height_px": height, "orientation": orientation}],
        }
        (folder / "original.bin").write_bytes(data)
        pad512(base).save(folder / "preview_1.png")
    else:
        try:
            doc = pymupdf.open(stream=data, filetype="pdf")
        except Exception as exc:
            folder.rmdir()
            return api_error(
                400, "corrupt_pdf",
                f"PDF 已损坏或无法打开（{type(exc).__name__}）。"
                f"请重新导出 PDF 或转成 PNG/JPG 后重试。")
        try:
            if doc.needs_pass:
                folder.rmdir()
                return api_error(
                    400, "encrypted_pdf",
                    "PDF 已加密，无法读取页面。请取消加密后重试。")
            page_count = doc.page_count
            if page_count <= 0:
                raise ValueError("page_count is 0")
            pages = []
            for i in range(page_count):
                pg = doc.load_page(i)
                rect = pg.rect
                rot = int(pg.rotation or 0)
                w = rect.height if rot % 180 == 90 else rect.width
                h = rect.width if rot % 180 == 90 else rect.height
                pages.append({
                    "page": i + 1, "width_pt": round(rect.width, 2),
                    "height_pt": round(rect.height, 2),
                    "rotation_deg": rot,
                    "width_px": round(w, 2), "height_px": round(h, 2),
                    "orientation": _orientation(w, h)})
        except Exception as exc:
            folder.rmdir()
            return api_error(
                400, "corrupt_pdf",
                f"PDF 已损坏或无法读取页面（{type(exc).__name__}）。"
                f"请重新导出 PDF 或转成 PNG/JPG 后重试。")
        finally:
            doc.close()
        meta = {
            "file_id": file_id, "kind": "pdf", "filename": name,
            "format": "pdf", "byte_size": len(data),
            "sha256": sha256_bytes(data),
            "width": pages[0]["width_px"],
            "height": pages[0]["height_px"],
            "orientation": pages[0]["orientation"],
            "pages": pages,
        }
        (folder / "original.bin").write_bytes(data)
    (folder / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    return meta


@app.get("/api/preview/{file_id}")
def preview(file_id: str, page: int = 1):
    meta, folder = _load_meta(file_id)
    if meta is None:
        return api_error(404, "unknown_file", "找不到该文件，请重新上传。")
    page_count = len(meta["pages"])
    if page < 1 or page > page_count:
        return api_error(
            400, "invalid_page",
            f"页码超出范围：该文件共 {page_count} 页，收到第 {page} 页。")
    cached = folder / f"preview_{page}.png"
    if not cached.is_file():
        try:
            img = _page_image(folder, meta, page)
            pad512(img).save(cached)
        except Exception as exc:
            return api_error(
                400, "page_render_failed",
                f"第 {page} 页渲染失败（{type(exc).__name__}）。"
                f"请换一页或重新导出文件后重试。")
    return Response(content=cached.read_bytes(), media_type="image/png")


class ConvertRequest(BaseModel):
    file_id: str
    page: int = 1


def _run_conversion(meta, folder, page):
    if meta["kind"] == "pdf":
        try:
            img = _page_image(folder, meta, page)
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            infer_bytes = buf.getvalue()
        except Exception as exc:
            return api_error(400, "page_render_failed",
                             f"第 {page} 页渲染失败（{type(exc).__name__}）。")
        filename = f"{Path(meta['filename']).stem}-p{page}.png"
    else:
        infer_bytes = (folder / "original.bin").read_bytes()
        filename = meta["filename"]

    t0 = time.monotonic()
    result, svg_text = run_inference(infer_bytes, filename)
    infer_wall = time.monotonic() - t0
    summary = {k: v for k, v in result.items() if k != "svg"}

    structure = None
    if result.get("status") == "ok" and svg_text:
        try:
            structure = es.evaluate_svg(svg_text, name=filename)
        except Exception as exc:
            structure = {
                "schema": es.SCHEMA, "evaluable": False,
                "not_evaluable_reason":
                    f"structure_error: {type(exc).__name__}: {exc}",
                "issues": [], "metrics": {},
                "summary": {"n_issues": 0, "by_type": {},
                            "by_severity": {}},
            }

    cid = uuid.uuid4().hex[:12]
    conv_dir = runtime_dir() / "conversions" / cid
    conv_dir.mkdir(parents=True, exist_ok=False)
    preview_ok = False
    if svg_text:
        (conv_dir / "raw.svg").write_text(svg_text, encoding="utf-8")
        sanitized = sanitize_svg(svg_text)
        if sanitized:
            (conv_dir / "preview.svg").write_text(sanitized, encoding="utf-8")
            preview_ok = True
    record = {
        "conversion_id": cid, "file_id": meta["file_id"], "page": page,
        "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "infer_wall_s": round(infer_wall, 4),
        "inference": summary, "structure": structure,
        "has_svg": bool(svg_text), "preview_ok": preview_ok,
    }
    (conv_dir / "record.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    return {
        "conversion_id": cid, "file_id": meta["file_id"], "page": page,
        "infer_wall_s": round(infer_wall, 4),
        "inference": summary, "structure": structure,
        "has_svg": bool(svg_text),
        "original_svg_sha256": (sha256_bytes(svg_text.encode("utf-8"))
                                if svg_text else None),
        "download_url": (f"/api/result/{cid}/download.svg"
                         if svg_text else None),
        "preview_svg_url": (f"/api/result/{cid}/preview.svg"
                            if preview_ok else None),
    }


@app.post("/api/convert")
def convert(req: ConvertRequest):
    meta, folder = _load_meta(req.file_id)
    if meta is None:
        return api_error(404, "unknown_file", "找不到该文件，请重新上传。")
    page = int(req.page or 1)
    page_count = len(meta["pages"])
    if page < 1 or page > page_count:
        return api_error(
            400, "invalid_page",
            f"页码超出范围：该文件共 {page_count} 页，收到第 {page} 页。")
    result = _run_conversion(meta, folder, page)
    if isinstance(result, JSONResponse):
        return result
    result["file_meta"] = meta
    return result


def _make_image_upload(data, name):
    with Image.open(io.BytesIO(data)) as im:
        fmt = im.format
        if fmt not in ("PNG", "JPEG"):
            raise ValueError(f"unexpected image format {fmt}")
        im.load()
        base = _flatten_alpha(ImageOps.exif_transpose(im))
        width, height = base.size
    file_id = uuid.uuid4().hex[:12]
    folder = runtime_dir() / "uploads" / file_id
    folder.mkdir(parents=True, exist_ok=False)
    orientation = _orientation(width, height)
    meta = {
        "file_id": file_id, "kind": "image", "filename": name,
        "format": fmt.lower(), "byte_size": len(data),
        "sha256": sha256_bytes(data),
        "width": width, "height": height,
        "orientation": orientation,
        "pages": [{"page": 1, "width_pt": None, "height_pt": None,
                   "rotation_deg": 0, "width_px": width,
                   "height_px": height, "orientation": orientation}],
    }
    (folder / "original.bin").write_bytes(data)
    pad512(base).save(folder / "preview_1.png")
    (folder / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    return meta, folder


@app.get("/api/samples")
def samples():
    manifest = _load_demo_manifest()
    return {"samples": [{
        "id": s["id"], "role": s.get("role", s["id"]),
        "note": s.get("note", ""), "public": bool(s.get("public", True)),
        "filename": s.get("input"),
        "input_sha256": s.get("input_sha256"),
    } for s in manifest.get("samples", [])]}


@app.post("/api/samples/{sample_id}/convert")
def sample_convert(sample_id: str):
    manifest = _load_demo_manifest()
    sample = next((s for s in manifest.get("samples", [])
                   if s.get("id") == sample_id), None)
    if sample is None:
        return api_error(404, "unknown_sample", "找不到该固定样例。")
    input_path = SAMPLES_DIR / sample["input"]
    if not input_path.is_file():
        return api_error(404, "sample_file_missing", "样例输入文件缺失。")
    data = input_path.read_bytes()
    try:
        meta, folder = _make_image_upload(data, sample["input"])
    except Exception as exc:
        return api_error(400, "corrupt_image",
                         f"样例图片无法解码（{type(exc).__name__}）。")
    result = _run_conversion(meta, folder, 1)
    if isinstance(result, JSONResponse):
        return result
    result["file_meta"] = meta
    result["sample_id"] = sample_id
    return result


def _conv_dir(cid):
    if not HEX_ID.match(cid or ""):
        return None
    folder = runtime_dir() / "conversions" / cid
    return folder if folder.is_dir() else None


@app.get("/api/result/{cid}")
def result_record(cid: str):
    folder = _conv_dir(cid)
    if folder is None:
        return api_error(404, "unknown_conversion", "找不到该转换记录。")
    return JSONResponse(json.loads(
        (folder / "record.json").read_text(encoding="utf-8")))


@app.get("/api/result/{cid}/preview.svg")
def result_preview(cid: str):
    folder = _conv_dir(cid)
    if folder is None or not (folder / "preview.svg").is_file():
        return api_error(404, "no_preview", "没有可预览的 SVG。")
    return Response(
        content=(folder / "preview.svg").read_bytes(),
        media_type="image/svg+xml",
        headers={"Content-Security-Policy": "default-src 'none'",
                 "X-Content-Type-Options": "nosniff"})


@app.get("/api/result/{cid}/download.svg")
def result_download(cid: str):
    folder = _conv_dir(cid)
    if folder is None or not (folder / "raw.svg").is_file():
        return api_error(404, "no_svg", "该转换没有生成 SVG。")
    return Response(
        content=(folder / "raw.svg").read_bytes(),
        media_type="image/svg+xml",
        headers={
            "Content-Disposition":
                f'attachment; filename="result-{cid}.svg"',
            "X-Content-Type-Options": "nosniff"})


@app.post("/api/result/{cid}/dxf")
def result_dxf(cid: str):
    """Export DXF + independent readback; withhold download on failure."""
    folder = _conv_dir(cid)
    if folder is None:
        return api_error(404, "unknown_conversion", "找不到该转换记录。")
    svg_path = folder / "raw.svg"
    if not svg_path.is_file():
        return api_error(409, "no_svg",
                         "该转换没有生成 SVG，无法导出 DXF。")
    import svg_to_dxf
    import verify_dxf_export
    svg_text = svg_path.read_text(encoding="utf-8")
    dxf_path = folder / "export.dxf"
    export_report = svg_to_dxf.export_svg_to_dxf(svg_text, dxf_path)
    if dxf_path.is_file():
        verify_report = verify_dxf_export.verify_dxf_export(
            dxf_path, svg_text)
    else:
        verify_report = {"passed": False,
                         "failures": ["dxf_not_written"]}
    risks = [dict(r) for r in export_report.get("risks", [])]
    if not verify_report.get("passed", False):
        for failure in verify_report.get("failures", []):
            risks.append({"code": f"verify:{failure}", "blocking": True,
                          "message": f"回读验证失败：{failure}"})
    gate_ok = bool(export_report.get("gate", {}).get("passed")
                   and verify_report.get("passed"))
    status = "ok" if gate_ok else "blocked"
    summary = {
        "schema": "usvg-dxf-export-check-v1",
        "status": status, "conversion_id": cid,
        "svg_sha256": export_report.get("svg_sha256"),
        "dxf_sha256": export_report.get("dxf_sha256"),
        "entity_counts": export_report.get("entity_counts"),
        "units": export_report.get("units"),
        "risks": risks,
        "export_gate": export_report.get("gate"),
        "verification": {
            k: verify_report.get(k) for k in
            ("passed", "failures", "max_dxf_to_svg_px",
             "max_svg_to_dxf_px", "bbox_error_px", "length_ratio",
             "audit_ok", "units", "texts_ok", "tolerances")},
        "download_url": (f"/api/result/{cid}/download.dxf"
                         if status == "ok" else None),
    }
    (folder / "dxf_record.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    return summary


@app.get("/api/result/{cid}/download.dxf")
def result_dxf_download(cid: str):
    folder = _conv_dir(cid)
    if folder is None:
        return api_error(404, "unknown_conversion", "找不到该转换记录。")
    rec_path = folder / "dxf_record.json"
    dxf_path = folder / "export.dxf"
    if not rec_path.is_file() or not dxf_path.is_file():
        return api_error(404, "no_dxf",
                         "尚未检查/生成 DXF，请先调用 POST "
                         "/api/result/{cid}/dxf。")
    rec = json.loads(rec_path.read_text(encoding="utf-8"))
    if rec.get("status") != "ok":
        return api_error(409, "dxf_export_blocked",
                         "DXF 导出未通过检查，已保留 SVG 下载。")
    return Response(
        content=dxf_path.read_bytes(),
        media_type="application/dxf",
        headers={
            "Content-Disposition":
                f'attachment; filename="result-{cid}.dxf"',
            "X-Content-Type-Options": "nosniff"})


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=os.environ.get("HOST", "127.0.0.1"),
                port=int(os.environ.get("PORT", "8000")))
