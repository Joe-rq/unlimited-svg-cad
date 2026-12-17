#!/usr/bin/env python3
"""Regression tests for SVG -> DXF export + independent readback (#29).

Known-truth fixtures cover: nested transforms, closed contours & holes,
line/polyline/polygon/rect, circle/ellipse/arc direction (including large
arc), curve chord tolerance, text transforms/anchors/tspans, use/symbol,
hidden/zero-paint skipping, unsupported features & gate, reference-length
unit calibration, verifier tolerance report and tamper detection.

Run: .venv/bin/python scripts/test_svg_to_dxf.py
"""
import math
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import svg_to_dxf as s2d  # noqa: E402
import verify_dxf_export as vdx  # noqa: E402

NS = 'xmlns="http://www.w3.org/2000/svg"'


def svg(body):
    return f'<svg {NS} viewBox="0 0 512 512">{body}</svg>'


def export(body, calibration=None):
    tmp = Path(tempfile.mkdtemp(prefix="dxf-test-"))
    out = tmp / "out.dxf"
    text = svg(body) if body.lstrip().startswith("<") else svg(body)
    rep = s2d.export_svg_to_dxf(
        text, out,
        reference_px=calibration[0] if calibration else None,
        reference_mm=calibration[1] if calibration else None)
    return rep, out, text


def verify(rep, out, text, calibration=None):
    return vdx.verify_dxf_export(
        out, text,
        reference_px=calibration[0] if calibration else None,
        reference_mm=calibration[1] if calibration else None)


def codes(rep):
    return {r["code"] for r in rep["risks"]}


class MappingAndGeometryTest(unittest.TestCase):
    def test_mapping_table_covers_required_features(self):
        features = " ".join(m["feature"] for m in s2d.MAPPING_TABLE)
        for tok in ("line", "polyline", "polygon", "circle", "ellipse",
                    "arc", "curve", "text", "image", "clipPath"):
            self.assertIn(tok, features)

    def test_line_and_polyline_polygon_rect(self):
        rep, out, text = export(
            '<line x1="10" y1="10" x2="110" y2="10" stroke="black"/>'
            '<polyline points="0,0 50,0 50,50" fill="none" stroke="black"/>'
            '<polygon points="200,200 250,200 225,250" fill="none" '
            'stroke="black"/>'
            '<rect x="300" y="300" width="40" height="20" fill="none" '
            'stroke="black"/>')
        self.assertTrue(rep["audit_ok"])
        self.assertEqual(rep["entity_counts"],
                         {"LINE": 1, "LWPOLYLINE": 3})
        ver = verify(rep, out, text)
        self.assertTrue(ver["passed"], ver["failures"])
        closed = [p["closed"] for p in ver["entities"]["polylines"]]
        self.assertEqual(closed, [False, True, True])
        rect = ver["entities"]["polylines"][2]
        self.assertEqual(rect["points"],
                         [[300.0, 300.0], [340.0, 300.0],
                          [340.0, 320.0], [300.0, 320.0]])
        self.assertEqual(ver["entities"]["lines"][0],
                         {"start": [10.0, 10.0], "end": [110.0, 10.0]})
        # y-flip check directly on the DXF file
        import ezdxf
        doc = ezdxf.readfile(str(out))
        line = next(e for e in doc.modelspace() if e.dxftype() == "LINE")
        self.assertAlmostEqual(line.dxf.start.x, 10.0)
        self.assertAlmostEqual(line.dxf.start.y, 502.0)  # 512 - 10
        self.assertAlmostEqual(line.dxf.end.y, 502.0)

    def test_nested_transform_and_circle(self):
        rep, out, text = export(
            '<g transform="translate(100,50)"><g transform="scale(2)">'
            '<line x1="10" y1="10" x2="60" y2="10" stroke="black"/>'
            '<circle cx="20" cy="20" r="10" fill="none" stroke="black"/>'
            '</g></g>')
        ver = verify(rep, out, text)
        self.assertTrue(ver["passed"], ver["failures"])
        line = ver["entities"]["lines"][0]
        self.assertEqual(line, {"start": [120.0, 70.0],
                                "end": [220.0, 70.0]})
        circle = ver["entities"]["circles"][0]
        self.assertEqual(circle["center"], [140.0, 90.0])
        self.assertEqual(circle["radius"], 20.0)

    def test_holes_and_closed_contours(self):
        rep, out, text = export(
            '<path d="M 50 50 L 250 50 L 250 250 L 50 250 Z '
            'M 120 120 L 180 120 L 180 180 L 120 180 Z" '
            'fill-rule="evenodd" fill="none" stroke="black"/>'
            '<circle cx="350" cy="350" r="20" fill="none" stroke="black"/>')
        self.assertEqual(rep["entity_counts"],
                         {"LWPOLYLINE": 2, "CIRCLE": 1})
        ver = verify(rep, out, text)
        self.assertTrue(ver["passed"], ver["failures"])
        polys = ver["entities"]["polylines"]
        self.assertEqual([p["closed"] for p in polys], [True, True])
        self.assertEqual([p["n_vertices"] for p in polys], [4, 4])
        self.assertEqual(ver["entities"]["circles"][0]["radius"], 20.0)

    def test_arc_directions_and_large_arc(self):
        rep, out, text = export(
            '<path d="M 50 100 A 50 50 0 0 1 150 100" fill="none" '
            'stroke="black"/>')
        ver = verify(rep, out, text)
        self.assertTrue(ver["passed"], ver["failures"])
        arc = ver["entities"]["arcs"][0]
        self.assertEqual(arc["center"], [100.0, 100.0])
        self.assertEqual(arc["radius"], 50.0)
        # sweep=1 is the top arc: DXF CCW interval must pass through 90 deg
        a0, a1 = arc["start_angle"], arc["end_angle"]
        span = (a1 - a0) % 360
        self.assertLessEqual((90 - a0) % 360, span + 1e-6)

        rep0, out0, text0 = export(
            '<path d="M 50 100 A 50 50 0 0 0 150 100" fill="none" '
            'stroke="black"/>')
        ver0 = verify(rep0, out0, text0)
        self.assertTrue(ver0["passed"], ver0["failures"])
        arc0 = ver0["entities"]["arcs"][0]
        a0, a1 = arc0["start_angle"], arc0["end_angle"]
        span = (a1 - a0) % 360
        self.assertLessEqual((270 - a0) % 360, span + 1e-6)

        rep_l, out_l, text_l = export(
            '<path d="M 50 100 A 80 80 0 1 1 150 100" fill="none" '
            'stroke="black"/>')
        ver_l = verify(rep_l, out_l, text_l)
        self.assertTrue(ver_l["passed"], ver_l["failures"])
        arc_l = ver_l["entities"]["arcs"][0]
        self.assertEqual(arc_l["radius"], 80.0)

    def test_curve_flatten_chord_deviation_within_budget(self):
        rep, out, text = export(
            '<path d="M 0 0 C 0 150 150 150 150 0" fill="none" '
            'stroke="black"/>')
        self.assertIn("curve_to_polyline", codes(rep))
        self.assertEqual(rep["entity_counts"], {"LWPOLYLINE": 1})
        ver = verify(rep, out, text)
        self.assertTrue(ver["passed"], ver["failures"])
        poly = ver["entities"]["polylines"][0]["points"]
        segs = [(poly[i], poly[i + 1]) for i in range(len(poly) - 1)]

        def cubic(t):
            u = 1 - t
            return (3 * u * u * t * 0 + 3 * u * t * t * 150
                    + t ** 3 * 150,
                    3 * u * u * t * 150 + 3 * u * t * t * 150
                    + t ** 3 * 0)

        max_dev = 0.0
        for k in range(101):
            p = cubic(k / 101.0)
            d, _ = min((vdx._pt_seg_dist(p, a, b), i)
                       for i, (a, b) in enumerate(segs))
            max_dev = max(max_dev, d)
        self.assertLessEqual(max_dev, s2d.DEFAULT_FLATTEN_TOL + 1e-6)

    def test_ellipse_and_anisotropic_circle(self):
        rep, out, text = export(
            '<ellipse cx="100" cy="100" rx="40" ry="20" fill="none" '
            'stroke="black"/>')
        self.assertEqual(rep["entity_counts"], {"ELLIPSE": 1})
        ver = verify(rep, out, text)
        self.assertTrue(ver["passed"], ver["failures"])
        el = ver["entities"]["ellipses"][0]
        self.assertEqual(el["center"], [100.0, 100.0])
        self.assertAlmostEqual(el["ratio"], 0.5, places=4)

        rep2, out2, text2 = export(
            '<g transform="translate(250,250) scale(2,1)">'
            '<circle cx="0" cy="0" r="30" fill="none" stroke="black"/></g>')
        self.assertIn("circle_to_ellipse", codes(rep2))
        self.assertEqual(rep2["entity_counts"], {"ELLIPSE": 1})
        ver2 = verify(rep2, out2, text2)
        self.assertTrue(ver2["passed"], ver2["failures"])
        self.assertEqual(ver2["entities"]["ellipses"][0]["center"],
                         [250.0, 250.0])

    def test_non_similarity_arc_degrades_to_polyline(self):
        rep, out, text = export(
            '<g transform="scale(2,1)"><path d="M 20 100 '
            'A 50 50 0 0 1 120 100" fill="none" stroke="black"/></g>')
        self.assertIn("arc_to_polyline", codes(rep))
        self.assertEqual(rep["entity_counts"], {"LWPOLYLINE": 1})
        ver = verify(rep, out, text)
        self.assertTrue(ver["passed"], ver["failures"])

    def test_text_transform_rotation_and_content(self):
        rep, out, text = export(
            '<text x="10" y="20" font-size="12" transform="rotate(30)" '
            'fill="black">Ø12</text>')
        ver = verify(rep, out, text)
        self.assertTrue(ver["passed"], ver["failures"])
        t = ver["entities"]["texts"][0]
        self.assertEqual(t["text"], "Ø12")
        self.assertAlmostEqual(t["insert"][0], -1.339746, places=4)
        self.assertAlmostEqual(t["insert"][1], 22.320508, places=4)
        self.assertAlmostEqual(t["height"], 12.0, places=4)
        self.assertAlmostEqual(t["rotation"], -30.0, places=3)

    def test_text_anchor_and_tspan_notes(self):
        rep, out, text = export(
            '<text x="100" y="100" font-size="10" text-anchor="middle" '
            'fill="black">AB</text>')
        self.assertIn("text_anchor_approx", codes(rep))
        ver = verify(rep, out, text)
        self.assertTrue(ver["passed"], ver["failures"])
        self.assertEqual(ver["entities"]["texts"][0]["insert"], [94.0, 100.0])
        rep2, out2, text2 = export(
            '<text x="10" y="20" font-size="12" fill="black">a'
            '<tspan x="50">b</tspan></text>')
        self.assertIn("tspan_positions_ignored", codes(rep2))
        ver2 = verify(rep2, out2, text2)
        self.assertTrue(ver2["passed"], ver2["failures"])
        self.assertEqual(ver2["entities"]["texts"][0]["text"], "ab")

    def test_use_symbol_expansion(self):
        rep, out, text = export(
            '<defs><g id="g1"><line x1="0" y1="0" x2="10" y2="0" '
            'stroke="black"/></g></defs>'
            '<use href="#g1" x="100" y="50"/>')
        ver = verify(rep, out, text)
        self.assertTrue(ver["passed"], ver["failures"])
        self.assertEqual(ver["entities"]["lines"][0],
                         {"start": [100.0, 50.0], "end": [110.0, 50.0]})

    def test_hidden_zero_paint_background_skipped(self):
        rep, out, text = export(
            '<line x1="10" y1="10" x2="50" y2="10" stroke="black"/>'
            '<line x1="10" y1="10" x2="50" y2="10" style="display:none"/>'
            '<line x1="10" y1="10" x2="50" y2="10" fill="none" '
            'stroke="none"/>'
            '<rect x="0" y="0" width="50" height="50" fill="white"/>')
        self.assertEqual(rep["entity_counts"], {"LINE": 1})
        ver = verify(rep, out, text)
        self.assertTrue(ver["passed"], ver["failures"])


class UnitsAndRiskTest(unittest.TestCase):
    def test_uncalibrated_units_warning_and_hint(self):
        rep, out, text = export(
            '<line x1="0" y1="0" x2="100" y2="0" stroke="black"/>')
        self.assertFalse(rep["units"]["calibrated"])
        self.assertEqual(rep["units"]["insunits"], 0)
        self.assertIn("unit_uncalibrated", codes(rep))
        self.assertIn("--reference-px", rep["units"]["calibration"]["hint"])
        self.assertTrue(rep["gate"]["passed"])
        ver = verify(rep, out, text)
        self.assertTrue(ver["units"]["ok"])
        self.assertEqual(ver["units"]["insunits"], 0)

    def test_reference_length_calibration_to_mm(self):
        rep, out, text = export(
            '<line x1="0" y1="0" x2="256" y2="0" stroke="black"/>',
            calibration=(512, 100))
        self.assertTrue(rep["units"]["calibrated"])
        self.assertEqual(rep["units"]["insunits"], 4)
        self.assertAlmostEqual(rep["units"]["scale_units_per_px"],
                               100.0 / 512.0)
        self.assertNotIn("unit_uncalibrated", codes(rep))
        ver = verify(rep, out, text, calibration=(512, 100))
        self.assertTrue(ver["passed"], ver["failures"])
        self.assertTrue(ver["units"]["ok"])
        self.assertEqual(ver["entities"]["lines"][0]["end"][0], 256.0)
        import ezdxf
        doc = ezdxf.readfile(str(out))
        line = next(e for e in doc.modelspace() if e.dxftype() == "LINE")
        self.assertAlmostEqual(line.dxf.end.x, 256.0 * 100.0 / 512.0)
        self.assertAlmostEqual(line.dxf.end.y, 512.0 * 100.0 / 512.0)

    def test_unsupported_image_blocks_gate(self):
        rep, out, text = export(
            '<line x1="0" y1="0" x2="10" y2="0" stroke="black"/>'
            '<image href="x.png" x="0" y="0" width="10" height="10"/>')
        self.assertFalse(rep["gate"]["passed"])
        self.assertIn("unsupported_element:image", rep["gate"]["reasons"])
        self.assertEqual(rep["entity_counts"], {"LINE": 1})
        blocking = [r for r in rep["risks"] if r["blocking"]]
        self.assertEqual([r["code"] for r in blocking],
                         ["unsupported_element:image"])
        self.assertEqual(rep["unsupported"][0]["tag"], "image")

    def test_clip_and_dash_warnings(self):
        rep, out, text = export(
            '<defs><clipPath id="c"><rect x="0" y="0" width="5" '
            'height="5"/></clipPath></defs>'
            '<line x1="0" y1="0" x2="50" y2="0" stroke="black" '
            'stroke-dasharray="4 2"/>')
        self.assertIn("clip_or_mask_not_applied", codes(rep))
        self.assertIn("dash_not_mapped", codes(rep))
        self.assertTrue(rep["gate"]["passed"])

    def test_empty_geometry_blocks_gate(self):
        rep, out, text = export(
            '<line x1="0" y1="0" x2="10" y2="0" style="display:none"/>')
        self.assertFalse(rep["gate"]["passed"])
        self.assertIn("no_entities", rep["gate"]["reasons"])


class VerifierTamperTest(unittest.TestCase):
    def test_verifier_reports_tolerances(self):
        rep, out, text = export(
            '<path d="M 10 10 L 110 10 L 110 110 Z" fill="none" '
            'stroke="black"/>')
        ver = verify(rep, out, text)
        self.assertTrue(ver["passed"])
        self.assertEqual(ver["failures"], [])
        self.assertEqual(ver["tolerances"]["unit_entity_tol_px"], 0.01)
        self.assertEqual(ver["tolerances"]["curve_chord_tol_px"], 0.5)
        self.assertEqual(ver["tolerances"]["geometry_tol_px"], 0.51)
        self.assertEqual(ver["tolerances"]["length_ratio_tol"], 0.02)
        self.assertEqual(ver["max_dxf_to_svg_px"], 0.0)
        self.assertEqual(ver["bbox_error_px"], 0.0)

    def test_tampered_dxf_fails(self):
        import ezdxf
        rep, out, text = export(
            '<line x1="10" y1="10" x2="110" y2="10" stroke="black"/>'
            '<line x1="10" y1="50" x2="110" y2="50" stroke="black"/>')
        doc = ezdxf.readfile(str(out))
        msp = doc.modelspace()
        line = next(e for e in msp if e.dxftype() == "LINE")
        line.dxf.end = (line.dxf.end.x + 5, line.dxf.end.y)
        bad = out.with_name("shifted.dxf")
        doc.saveas(str(bad))
        ver = vdx.verify_dxf_export(bad, text)
        self.assertFalse(ver["passed"])
        self.assertTrue(ver["failures"])

    def test_missing_entity_fails(self):
        import ezdxf
        rep, out, text = export(
            '<line x1="10" y1="10" x2="110" y2="10" stroke="black"/>')
        doc = ezdxf.readfile(str(out))
        msp = doc.modelspace()
        for e in list(msp):
            msp.delete_entity(e)
        bad = out.with_name("empty.dxf")
        doc.saveas(str(bad))
        ver = vdx.verify_dxf_export(bad, text)
        self.assertFalse(ver["passed"])
        self.assertIn("geometry_missing", ver["failures"])


if __name__ == "__main__":
    unittest.main()
