#!/usr/bin/env python3
"""Regression tests for the h007 prototype app (scripts/h007_app.py, #28).

Uses the committed fixed samples + a synthetic 2-page PDF; $0 CPU.
Run: .venv/bin/python scripts/test_h007_app.py
"""
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
SAMPLES = ROOT / "research/h007-prototype/samples"
os.environ["USVG_H007_RUNTIME"] = tempfile.mkdtemp(prefix="h007-unit-")
os.environ["USVG_INFER_MODE"] = "demo"

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402
import pymupdf  # noqa: E402
import h007_app  # noqa: E402


class AppTestBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["USVG_H007_RUNTIME"] = tempfile.mkdtemp(
            prefix="h007-unit-")
        os.environ["USVG_INFER_MODE"] = "demo"
        cls.client = TestClient(h007_app.app)

    def upload(self, name, data):
        return self.client.post(
            "/api/upload",
            files={"file": (name, data, "application/octet-stream")})

    def upload_sample(self, filename):
        res = self.upload(filename, (SAMPLES / filename).read_bytes())
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()


class UploadValidationTest(AppTestBase):
    def test_unsupported_format_is_actionable(self):
        res = self.upload("notes.txt", b"hello")
        self.assertEqual(res.status_code, 400)
        body = res.json()
        self.assertEqual(body["error_code"], "unsupported_format")
        self.assertIn("PNG", body["message"])

    def test_empty_file(self):
        res = self.upload("empty.png", b"")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()["error_code"], "empty_file")

    def test_corrupt_image_and_pdf(self):
        res = self.upload("broken.png", b"\x89PNG broken")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()["error_code"], "corrupt_image")
        res = self.upload("broken.pdf", b"%PDF-1.4 broken")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()["error_code"], "corrupt_pdf")

    def test_valid_image_metadata_and_512_preview(self):
        meta = self.upload_sample("geometry.png")
        self.assertEqual(meta["kind"], "image")
        self.assertEqual(meta["width"], 2048)
        self.assertEqual(meta["orientation"], "square")
        self.assertEqual(meta["pages"][0]["page"], 1)
        preview = self.client.get(f"/api/preview/{meta['file_id']}?page=1")
        self.assertEqual(preview.status_code, 200)
        img = Image.open(io.BytesIO(preview.content))
        self.assertEqual(img.size, (512, 512))

    def test_jpeg_upload(self):
        buf = io.BytesIO()
        Image.new("RGB", (300, 200), (255, 255, 255)).save(buf,
                                                          format="JPEG")
        res = self.upload("photo.jpg", buf.getvalue())
        self.assertEqual(res.status_code, 200, res.text)
        meta = res.json()
        self.assertEqual(meta["format"], "jpeg")
        self.assertEqual(meta["orientation"], "landscape")

    def test_pdf_pages_preview_and_page_validation(self):
        doc = pymupdf.open()
        for _ in range(2):
            page = doc.new_page(width=612, height=792)
            page.draw_line((10, 10), (100, 100))
        data = doc.tobytes()
        doc.close()
        res = self.upload("two.pdf", data)
        self.assertEqual(res.status_code, 200, res.text)
        meta = res.json()
        self.assertEqual(meta["kind"], "pdf")
        self.assertEqual(len(meta["pages"]), 2)
        self.assertEqual(meta["orientation"], "portrait")
        self.assertEqual(meta["pages"][1]["page"], 2)
        fid = meta["file_id"]
        for page in (1, 2):
            pv = self.client.get(f"/api/preview/{fid}?page={page}")
            self.assertEqual(pv.status_code, 200)
            self.assertEqual(Image.open(io.BytesIO(pv.content)).size,
                             (512, 512))
        bad = self.client.get(f"/api/preview/{fid}?page=3")
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(bad.json()["error_code"], "invalid_page")
        conv = self.client.post("/api/convert",
                                json={"file_id": fid, "page": 3})
        self.assertEqual(conv.status_code, 400)
        self.assertEqual(conv.json()["error_code"], "invalid_page")
        # demo mode has no PDF fixture -> explicit failure, not a crash
        conv = self.client.post("/api/convert",
                                json={"file_id": fid, "page": 2})
        self.assertEqual(conv.status_code, 200)
        self.assertEqual(conv.json()["inference"]["status"], "failed")
        self.assertEqual(conv.json()["inference"]["reason"],
                         "inference_not_configured")

    def test_unknown_ids(self):
        self.assertEqual(self.client.get("/api/preview/ffffffffffff")
                         .status_code, 404)
        self.assertEqual(self.client.get("/api/preview/../../etc")
                         .status_code, 404)
        res = self.client.post("/api/convert",
                               json={"file_id": "ffffffffffff", "page": 1})
        self.assertEqual(res.status_code, 404)
        self.assertEqual(self.client.get("/api/result/ffffffffffff")
                         .status_code, 404)


class ConvertFlowTest(AppTestBase):
    def test_geometry_sample_end_to_end(self):
        meta = self.upload_sample("geometry.png")
        res = self.client.post("/api/convert",
                               json={"file_id": meta["file_id"], "page": 1})
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        inf = body["inference"]
        self.assertEqual(inf["status"], "ok")
        self.assertEqual(inf["selected"]["sample"], 7)
        self.assertEqual(inf["selection"]["basis"],
                         "fixed_sample_n8_deploy_smoke")
        self.assertEqual(len(inf["candidates"]), 8)
        self.assertEqual(inf["version"]["revision"],
                         "b639846504cd82058351bd2db65da17c4a848b6c")
        for key in ("preprocess_s", "generate_s", "scoring_s",
                    "total_s"):
            self.assertIn(key, inf["timings"])
        self.assertTrue(body["has_svg"])
        st = body["structure"]
        self.assertTrue(st["evaluable"])
        self.assertEqual(st["summary"]["by_type"],
                         {"duplicate_segments": 3})
        self.assertTrue(all("position" in i and "measure" in i
                            and "threshold" in i and "element" in i
                            for i in st["issues"]))
        # raw download is byte-identical to the fixed sample SVG
        raw = self.client.get(body["download_url"])
        self.assertEqual(raw.status_code, 200)
        self.assertEqual(raw.content,
                         (SAMPLES / "geometry.svg").read_bytes())
        self.assertIn("attachment", raw.headers["content-disposition"])
        # preview is sanitized with CSP
        san = self.client.get(body["preview_svg_url"])
        self.assertEqual(san.status_code, 200)
        self.assertEqual(san.headers["content-security-policy"],
                         "default-src 'none'")
        self.assertEqual(san.headers["x-content-type-options"], "nosniff")

    def test_real_text_sample_structure_and_text(self):
        meta = self.upload_sample("real_text.png")
        body = self.client.post("/api/convert", json={
            "file_id": meta["file_id"], "page": 1}).json()
        self.assertEqual(body["inference"]["status"], "ok")
        raw = self.client.get(body["download_url"]).content.decode()
        self.assertIn("<text", raw)
        st = body["structure"]
        self.assertTrue(st["evaluable"])
        types = st["summary"]["by_type"]
        for key in ("duplicate_segments", "contour_gap", "endpoint_gap",
                    "open_contour_not_closed"):
            self.assertIn(key, types)
        # every reported issue points to a locatable element/position
        for issue in st["issues"]:
            self.assertEqual(len(issue["position"]), 2)
            self.assertIsNotNone(issue["element"]["index"])

    def test_failure_sample_and_retry_is_clean_failure(self):
        meta = self.upload_sample("failure_input.png")
        body = self.client.post("/api/convert", json={
            "file_id": meta["file_id"], "page": 1}).json()
        inf = body["inference"]
        self.assertEqual(inf["status"], "failed")
        self.assertEqual(inf["reason"], "base_fallback_failed")
        self.assertEqual(inf["fallback_reason"], "no_valid_candidate")
        self.assertFalse(body["has_svg"])
        self.assertIsNone(body["structure"])
        self.assertIsNone(body["download_url"])
        retry = self.client.post("/api/convert", json={
            "file_id": meta["file_id"], "page": 1}).json()
        self.assertEqual(retry["inference"]["status"], "failed")
        self.assertEqual(retry["inference"]["reason"],
                         "base_fallback_failed")
        self.assertEqual(self.client.get(
            f"/api/result/{body['conversion_id']}/download.svg")
            .status_code, 404)

    def test_unmatched_image_fails_with_configuration_reason(self):
        buf = io.BytesIO()
        Image.new("RGB", (64, 64), (255, 255, 255)).save(buf, format="PNG")
        meta = self.upload("unknown.png", buf.getvalue()).json()
        body = self.client.post("/api/convert", json={
            "file_id": meta["file_id"], "page": 1}).json()
        self.assertEqual(body["inference"]["status"], "failed")
        self.assertEqual(body["inference"]["reason"],
                         "inference_not_configured")
        self.assertIsNone(body["structure"])

    def test_conversion_record_endpoint(self):
        meta = self.upload_sample("geometry.png")
        body = self.client.post("/api/convert", json={
            "file_id": meta["file_id"], "page": 1}).json()
        rec = self.client.get(
            f"/api/result/{body['conversion_id']}").json()
        self.assertEqual(rec["conversion_id"], body["conversion_id"])
        self.assertEqual(rec["inference"]["status"], "ok")
        self.assertTrue(rec["structure"]["evaluable"])


class DxfExportEndpointTest(AppTestBase):
    def test_dxf_export_ok_endpoint_and_download(self):
        import verify_dxf_export
        meta = self.upload_sample("geometry.png")
        body = self.client.post("/api/convert", json={
            "file_id": meta["file_id"], "page": 1}).json()
        cid = body["conversion_id"]
        # before export: download is unavailable
        self.assertEqual(self.client.get(
            f"/api/result/{cid}/download.dxf").status_code, 404)
        res = self.client.post(f"/api/result/{cid}/dxf")
        self.assertEqual(res.status_code, 200, res.text)
        rep = res.json()
        self.assertEqual(rep["status"], "ok")
        self.assertTrue(rep["verification"]["passed"])
        self.assertFalse(rep["units"]["calibrated"])
        self.assertIn("unit_uncalibrated",
                      {r["code"] for r in rep["risks"]})
        self.assertIsNotNone(rep["download_url"])
        dl = self.client.get(rep["download_url"])
        self.assertEqual(dl.status_code, 200)
        self.assertEqual(dl.headers["content-type"], "application/dxf")
        self.assertIn("attachment", dl.headers["content-disposition"])
        self.assertIn(b"SECTION", dl.content[:200])
        # independent readback on the downloaded bytes
        tmp = Path(tempfile.mkdtemp(prefix="h007-dxf-"))
        path = tmp / "dl.dxf"
        path.write_bytes(dl.content)
        ver = verify_dxf_export.verify_dxf_export(
            path, (SAMPLES / "geometry.svg").read_text(encoding="utf-8"))
        self.assertTrue(ver["passed"], ver["failures"])

    def test_dxf_export_real_text(self):
        meta = self.upload_sample("real_text.png")
        body = self.client.post("/api/convert", json={
            "file_id": meta["file_id"], "page": 1}).json()
        rep = self.client.post(
            f"/api/result/{body['conversion_id']}/dxf").json()
        self.assertEqual(rep["status"], "ok")
        self.assertGreaterEqual(rep["entity_counts"].get("TEXT", 0), 1)
        self.assertTrue(rep["verification"]["passed"])
        self.assertTrue(rep["verification"]["texts_ok"])

    def test_dxf_export_without_svg_and_unknown(self):
        meta = self.upload_sample("failure_input.png")
        body = self.client.post("/api/convert", json={
            "file_id": meta["file_id"], "page": 1}).json()
        res = self.client.post(
            f"/api/result/{body['conversion_id']}/dxf")
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.json()["error_code"], "no_svg")
        self.assertEqual(self.client.post(
            "/api/result/ffffffffffff/dxf").status_code, 404)

    def test_dxf_blocked_risk_keeps_svg(self):
        # inject a conversion with an unsupported visible <image>
        cid = "abcabcabcabc"
        conv_dir = h007_app.runtime_dir() / "conversions" / cid
        conv_dir.mkdir(parents=True, exist_ok=True)
        (conv_dir / "raw.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" '
            'viewBox="0 0 512 512">'
            '<line x1="0" y1="0" x2="10" y2="0" stroke="black"/>'
            '<image href="x.png" x="0" y="0" width="10" height="10"/>'
            '</svg>', encoding="utf-8")
        rep = self.client.post(f"/api/result/{cid}/dxf").json()
        self.assertEqual(rep["status"], "blocked")
        self.assertIsNone(rep["download_url"])
        self.assertTrue(any(r["blocking"] for r in rep["risks"]))
        self.assertEqual(self.client.get(
            f"/api/result/{cid}/download.dxf").status_code, 409)

    def test_ui_exposes_dxf_controls(self):
        html = self.client.get("/").text
        self.assertIn('id="dxfBtn"', html)
        self.assertIn('id="dxfBox"', html)


class SampleGalleryTest(AppTestBase):
    def test_samples_list_and_convert(self):
        res = self.client.get("/api/samples")
        self.assertEqual(res.status_code, 200)
        samples = {s["id"]: s for s in res.json()["samples"]}
        for sid in ("real_text", "v0_front_door", "v0_buildplate",
                    "v0_mid_panel", "synthetic_plate", "geometry",
                    "failure"):
            self.assertIn(sid, samples)
        self.assertFalse(samples["geometry"]["public"])
        self.assertTrue(samples["v0_buildplate"]["public"])
        conv = self.client.post("/api/samples/v0_buildplate/convert")
        self.assertEqual(conv.status_code, 200, conv.text)
        body = conv.json()
        self.assertEqual(body["inference"]["status"], "ok")
        self.assertEqual(body["sample_id"], "v0_buildplate")
        self.assertEqual(body["file_meta"]["filename"], "v0_buildplate.png")
        self.assertTrue(body["structure"]["evaluable"])
        self.assertTrue(body["has_svg"])
        pv = self.client.get(
            f"/api/preview/{body['file_meta']['file_id']}?page=1")
        self.assertEqual(pv.status_code, 200)
        self.assertEqual(self.client.get(body["download_url"]).status_code,
                         200)

    def test_public_only_filter(self):
        os.environ["USVG_H007_PUBLIC_ONLY"] = "1"
        try:
            ids = [s["id"] for s in
                   self.client.get("/api/samples").json()["samples"]]
            self.assertNotIn("geometry", ids)
            self.assertNotIn("failure", ids)
            self.assertIn("v0_front_door", ids)
            self.assertIn("synthetic_plate", ids)
            res = self.client.post("/api/samples/geometry/convert")
            self.assertEqual(res.status_code, 404)
            self.assertEqual(res.json()["error_code"], "unknown_sample")
        finally:
            os.environ.pop("USVG_H007_PUBLIC_ONLY", None)

    def test_unknown_sample_404(self):
        res = self.client.post("/api/samples/nope/convert")
        self.assertEqual(res.status_code, 404)


class SanitizerTest(unittest.TestCase):
    def test_removes_active_content_and_keeps_geometry(self):
        hostile = (
            '<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)">'
            '<script>alert(2)</script>'
            '<foreignObject><body>x</body></foreignObject>'
            '<path d="M0 0 L10 10" onclick="alert(3)" '
            'style="fill:url(http://evil/x)" '
            'xlink:href="javascript:alert(4)" '
            'xmlns:xlink="http://www.w3.org/1999/xlink"/>'
            '<path d="M1 1 L2 2" stroke="black"/>'
            '<a href="https://evil.example"><path d="M0 0"/></a>'
            '</svg>')
        cleaned = h007_app.sanitize_svg(hostile)
        low = cleaned.lower()
        for bad in ("script", "foreignobject", "onload", "onclick",
                    "javascript:", "url(", "https://evil"):
            self.assertNotIn(bad, low)
        self.assertIn("stroke", cleaned)
        self.assertIn('xmlns="http://www.w3.org/2000/svg"', cleaned)

    def test_invalid_inputs_return_none(self):
        self.assertIsNone(h007_app.sanitize_svg(""))
        self.assertIsNone(h007_app.sanitize_svg("not xml"))
        self.assertIsNone(h007_app.sanitize_svg("<html></html>"))


class StaticUiTest(AppTestBase):
    def test_index_and_assets_served(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        for token in ("dropzone", "fileInput", "pageSelect",
                      "opacityRange", "toggleOverlay", "overlayLayer",
                      "downloadLink", "structureGroups", "retryBtn"):
            self.assertIn(token, res.text)
        self.assertEqual(self.client.get("/static/app.js").status_code,
                         200)
        self.assertEqual(self.client.get("/static/styles.css").status_code,
                         200)
        health = self.client.get("/api/health").json()
        self.assertEqual(health["status"], "ok")
        self.assertEqual(health["infer_mode"], "demo")


if __name__ == "__main__":
    unittest.main()
