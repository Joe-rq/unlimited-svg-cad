#!/usr/bin/env python3
"""Regression tests for scripts/eval_structure.py (#26).

Known-truth positive/negative examples: overlap & split segments, near
parallel lines, wrong joins, legitimate open contours, invisible geometry,
arc approximations, coordinate transforms, input-order / split-path
invariance, and not-evaluable states.

Run: .venv/bin/python scripts/test_eval_structure.py
"""
import json
import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import eval_structure as es  # noqa: E402
import eval_vector_metrics as evm  # noqa: E402

NS = 'xmlns="http://www.w3.org/2000/svg"'


def make_svg(body, viewbox="0 0 512 512"):
    return f'<svg {NS} viewBox="{viewbox}">{body}</svg>'


def run(body, viewbox="0 0 512 512"):
    return es.evaluate_svg(make_svg(body, viewbox), name="test.svg")


def of_type(report, itype):
    return [i for i in report["issues"] if i["type"] == itype]


class DuplicateSegmentsTest(unittest.TestCase):
    def test_overlapping_collinear_segments(self):
        r = run('<path d="M10 10 L110 10"/><path d="M50 10 L150 10"/>')
        dups = of_type(r, "duplicate_segments")
        self.assertEqual(len(dups), 1)
        d = dups[0]
        self.assertAlmostEqual(d["measure"]["duplicate_length_px"], 60.0,
                               places=3)
        self.assertAlmostEqual(d["measure"]["ratio"], 0.3, places=4)
        self.assertEqual(d["measure"]["n_segments"], 2)
        self.assertEqual(len(d["elements"]), 2)
        pos = d["position"]
        self.assertAlmostEqual(pos[1], 10.0, places=2)
        self.assertTrue(50.0 <= pos[0] <= 110.0)
        self.assertEqual(d["threshold"]["overlap_px"], evm.OVERLAP_EPS)
        # cross-check against the frozen metric total
        frozen = evm.metrics_for_svg(make_svg(
            '<path d="M10 10 L110 10"/><path d="M50 10 L150 10"/>'))
        self.assertAlmostEqual(r["metrics"]["duplicate_segments"]["dup_len"],
                               round(frozen["dup_seg_len"], 4), places=3)

    def test_split_equivalent_path_keeps_verdict(self):
        a = run('<path d="M10 10 L110 10"/><path d="M50 10 L150 10"/>')
        b = run('<path d="M10 10 L60 10 L110 10"/>'
                '<path d="M50 10 L150 10"/>')
        for rep in (a, b):
            self.assertEqual(len(of_type(rep, "duplicate_segments")), 1)
            self.assertEqual(rep["summary"]["by_type"].keys(),
                             {"duplicate_segments"})
        self.assertAlmostEqual(
            a["metrics"]["duplicate_segments"]["dup_len"],
            b["metrics"]["duplicate_segments"]["dup_len"], places=4)
        self.assertAlmostEqual(
            a["metrics"]["duplicate_segments"]["ratio"],
            b["metrics"]["duplicate_segments"]["ratio"], places=4)

    def test_split_path_not_flagged_as_gap_or_duplicate(self):
        r = run('<path d="M10 10 L60 10 L110 10"/>')
        self.assertEqual(r["issues"], [])
        self.assertEqual(r["geometry"]["n_segments"], 2)

    def test_near_parallel_lines_are_not_duplicates(self):
        r = run('<path d="M10 10 L110 10"/><path d="M10 12 L110 12"/>')
        self.assertEqual(of_type(r, "duplicate_segments"), [])
        self.assertAlmostEqual(
            r["metrics"]["duplicate_segments"]["dup_len"], 0.0)

    def test_disjoint_collinear_is_not_duplicate(self):
        r = run('<path d="M0 0 L10 0"/><path d="M20 0 L30 0"/>')
        self.assertEqual(of_type(r, "duplicate_segments"), [])

    def test_subpath_order_does_not_change_duplicate_result(self):
        a = run('<path d="M10 10 L110 10 M50 10 L150 10"/>')
        b = run('<path d="M50 10 L150 10 M10 10 L110 10"/>')
        da, db = of_type(a, "duplicate_segments"), of_type(b, "duplicate_segments")
        self.assertEqual(len(da), 1)
        self.assertEqual(len(db), 1)
        self.assertEqual(da[0]["position"], db[0]["position"])
        self.assertEqual(da[0]["measure"]["duplicate_length_px"],
                         db[0]["measure"]["duplicate_length_px"])


class ClosureTest(unittest.TestCase):
    def test_closed_contour_has_no_issue(self):
        r = run('<path d="M10 10 L110 10 L110 110 L10 110 Z"/>')
        self.assertEqual(of_type(r, "contour_gap"), [])
        self.assertEqual(of_type(r, "open_contour_not_closed"), [])
        m = r["metrics"]["contour_closure"]
        self.assertEqual(m["n_closed"], 1)
        self.assertEqual(m["n_open"], 0)

    def test_small_contour_gap_is_flagged(self):
        r = run('<path d="M10 10 L110 10 L110 110 L10 110 L10 11.5"/>')
        gaps = of_type(r, "contour_gap")
        self.assertEqual(len(gaps), 1)
        self.assertAlmostEqual(gaps[0]["measure"]["gap_px"], 1.5, places=3)
        self.assertEqual(gaps[0]["position"], [10.0, 10.75])
        self.assertEqual(gaps[0]["threshold"]["gap_window_px"],
                         es.GAP_WINDOW_PX)
        self.assertEqual(of_type(r, "open_contour_not_closed"), [])

    def test_geometrically_closed_without_z_is_flagged(self):
        r = run('<path d="M10 10 L110 10 L110 110 L10 110 L10 10"/>')
        un = of_type(r, "open_contour_not_closed")
        self.assertEqual(len(un), 1)
        self.assertAlmostEqual(un[0]["measure"]["gap_px"], 0.0, places=3)

    def test_legitimate_open_contour_is_not_flagged(self):
        r = run('<path d="M10 10 L110 10 L110 110 L10 110"/>')
        self.assertEqual(of_type(r, "contour_gap"), [])
        self.assertEqual(of_type(r, "open_contour_not_closed"), [])
        m = r["metrics"]["contour_closure"]
        self.assertEqual(m["n_intentional_open"], 1)
        self.assertEqual(m["n_contour_gap"], 0)

    def test_gap_beyond_window_is_intentional(self):
        r = run('<path d="M10 10 L110 10 L110 110 L10 110 L10 15"/>')
        self.assertEqual(of_type(r, "contour_gap"), [])
        self.assertEqual(
            r["metrics"]["contour_closure"]["n_intentional_open"], 1)

    def test_closed_flag_comes_from_polygon_and_rect(self):
        r = run('<polygon points="10,10 110,10 110,110 10,110"/>'
                '<rect x="200" y="200" width="50" height="50" fill="none" '
                'stroke="black"/>')
        self.assertEqual(r["summary"]["by_type"].get("endpoint_gap"), None)
        m = r["metrics"]["contour_closure"]
        self.assertEqual(m["n_closed"], 2)
        self.assertEqual(m["n_open"], 0)


class ConnectivityTest(unittest.TestCase):
    def test_endpoint_gap_between_subpaths(self):
        r = run('<path d="M10 10 L110 10"/><path d="M112 10 L212 10"/>')
        gaps = of_type(r, "endpoint_gap")
        self.assertEqual(len(gaps), 1)
        self.assertAlmostEqual(gaps[0]["measure"]["gap_px"], 2.0, places=3)
        self.assertEqual(gaps[0]["position"], [111.0, 10.0])
        self.assertEqual(len(gaps[0]["elements"]), 2)
        self.assertEqual(r["metrics"]["endpoint_connectivity"]
                         ["n_endpoint_gap"], 1)

    def test_endpoints_within_tolerance_are_connected(self):
        r = run('<path d="M10 10 L110 10"/><path d="M110.3 10 L210.3 10"/>')
        self.assertEqual(of_type(r, "endpoint_gap"), [])

    def test_noncollinear_nearby_endpoints_are_not_flagged(self):
        # perpendicular near-miss corner: not a collinear continuation
        r = run('<path d="M10 10 L110 10"/><path d="M112 10 L112 110"/>')
        self.assertEqual(of_type(r, "endpoint_gap"), [])
        self.assertEqual(of_type(r, "endpoint_off_segment"), [])

    def test_endpoint_stops_short_of_segment_interior(self):
        r = run('<path d="M10 10 L110 10"/><path d="M60 12 L60 100"/>')
        issues = of_type(r, "endpoint_off_segment")
        self.assertEqual(len(issues), 1)
        self.assertAlmostEqual(issues[0]["measure"]["extension_px"], 2.0,
                               places=3)
        self.assertEqual(issues[0]["position"], [60.0, 10.0])
        self.assertEqual(of_type(r, "endpoint_gap"), [])

    def test_endpoint_touching_segment_interior_is_connected(self):
        r = run('<path d="M10 10 L110 10"/><path d="M60 10 L60 100"/>')
        self.assertEqual(of_type(r, "endpoint_off_segment"), [])

    def test_closed_only_drawing_reports_not_applicable(self):
        r = run('<path d="M10 10 L110 10 L110 110 Z"/>')
        self.assertEqual(r["metrics"]["endpoint_connectivity"]["status"],
                         "not_applicable")
        self.assertEqual(r["metrics"]["endpoint_connectivity"]["reason"],
                         "no_open_endpoints")


class InvisibleGeometryTest(unittest.TestCase):
    def test_hidden_and_zero_paint_are_ignored(self):
        body = (
            '<path d="M10 10 L110 10"/>'
            '<path d="M10 10 L110 10" style="display:none"/>'
            '<g visibility="hidden"><path d="M10 10 L110 10"/></g>'
            '<path d="M10 10 L110 10" fill="none" stroke="none"/>'
            '<path d="M0 0 L512 0 L512 512 Z" fill="white"/>'
        )
        r = run(body)
        self.assertEqual(r["geometry"]["n_segments"], 1)
        self.assertEqual(r["summary"]["n_issues"], 0)

    def test_all_invisible_is_not_evaluable(self):
        r = run('<path d="M10 10 L110 10" style="display:none"/>'
                '<path d="M10 10 L110 10" fill="none" stroke="none"/>')
        self.assertFalse(r["evaluable"])
        self.assertEqual(r["not_evaluable_reason"], "no_visible_geometry")
        for name in es.METRIC_NAMES:
            self.assertEqual(r["metrics"][name]["status"], "not_evaluable")
            self.assertEqual(r["metrics"][name]["reason"],
                             "no_visible_geometry")

    def test_malformed_xml_is_not_evaluable(self):
        r = es.evaluate_svg("<svg><path d='M0 0'", name="bad.svg")
        self.assertFalse(r["evaluable"])
        self.assertEqual(r["not_evaluable_reason"], "xml_parse_error")

    def test_no_arcs_is_not_evaluable_for_circle_arc(self):
        r = run('<path d="M10 10 L110 10"/>')
        m = r["metrics"]["circle_arc"]
        self.assertEqual(m["status"], "not_evaluable")
        self.assertEqual(m["reason"], "no_circular_geometry")

    def test_empty_visible_drawing_is_not_evaluable(self):
        r = run("")
        self.assertFalse(r["evaluable"])
        self.assertEqual(r["not_evaluable_reason"], "no_visible_geometry")


class TransformTest(unittest.TestCase):
    def test_gap_tolerance_is_in_512_space_after_transform(self):
        body = ('<g transform="translate(100,50) scale(2)">'
                '<path d="M10 10 L60 10 L60 60 L10 60 L10 11"/></g>')
        r = run(body)
        gaps = of_type(r, "contour_gap")
        self.assertEqual(len(gaps), 1)
        self.assertAlmostEqual(gaps[0]["measure"]["gap_px"], 2.0, places=3)
        self.assertEqual(gaps[0]["position"], [120.0, 71.0])

    def test_rotation_preserves_gap_measure(self):
        body = ('<g transform="rotate(90 256 256)">'
                '<path d="M10 10 L110 10 L110 110 L10 110 L10 11.5"/></g>')
        r = run(body)
        gaps = of_type(r, "contour_gap")
        self.assertEqual(len(gaps), 1)
        self.assertAlmostEqual(gaps[0]["measure"]["gap_px"], 1.5, places=3)
        # (10,10.75) -> (501.25, 10) under rotate(90) about (256,256)
        self.assertAlmostEqual(gaps[0]["position"][0], 501.25, places=2)
        self.assertAlmostEqual(gaps[0]["position"][1], 10.0, places=2)

    def test_duplicate_under_scale(self):
        body = ('<g transform="scale(2)">'
                '<path d="M10 10 L110 10"/><path d="M50 10 L150 10"/></g>')
        r = run(body)
        dups = of_type(r, "duplicate_segments")
        self.assertEqual(len(dups), 1)
        self.assertAlmostEqual(dups[0]["measure"]["duplicate_length_px"],
                               120.0, places=3)
        self.assertAlmostEqual(dups[0]["measure"]["ratio"], 0.3, places=4)

    def test_viewbox_scaling_normalises_to_512(self):
        # viewBox 0 0 200 200 -> scale 2.56; gap 1 local -> 2.56 px
        body = '<path d="M10 10 L60 10 L60 60 L10 60 L10 11"/>'
        r = run(body, viewbox="0 0 200 200")
        gaps = of_type(r, "contour_gap")
        self.assertEqual(len(gaps), 1)
        self.assertAlmostEqual(gaps[0]["measure"]["gap_px"],
                               2.56, places=2)


def polygon_d(cx, cy, r, n):
    pts = [(cx + r * math.cos(2 * math.pi * k / n),
            cy + r * math.sin(2 * math.pi * k / n)) for k in range(n)]
    return "M " + " L ".join(f"{x:.6f},{y:.6f}" for x, y in pts) + " Z"


class CircleArcTest(unittest.TestCase):
    def test_circle_element_is_recognised_healthy(self):
        r = run('<circle cx="256" cy="256" r="80" fill="none" '
                'stroke="black"/>')
        m = r["metrics"]["circle_arc"]
        self.assertEqual(m["status"], "ok")
        self.assertGreaterEqual(m["n_recognized"], 1)
        self.assertEqual(m["n_distorted"], 0)
        self.assertEqual(m["primitives"]["circle"], 1)
        self.assertEqual(of_type(r, "arc_distorted"), [])

    def test_fine_polygon_approximation_is_healthy(self):
        r = run(f'<path d="{polygon_d(256, 256, 80, 48)}"/>')
        m = r["metrics"]["circle_arc"]
        self.assertEqual(m["status"], "ok")
        self.assertGreaterEqual(m["n_closed_loops"], 1)
        self.assertEqual(m["n_distorted"], 0)
        self.assertEqual(of_type(r, "arc_distorted"), [])

    def test_coarse_polygon_approximation_is_distorted(self):
        r = run(f'<path d="{polygon_d(256, 256, 80, 12)}"/>')
        issues = of_type(r, "arc_distorted")
        self.assertEqual(len(issues), 1)
        # 12-gon sagitta = 80 * (1 - cos(15 deg)) ~= 2.73 px
        self.assertAlmostEqual(issues[0]["measure"]["max_radial_deviation_px"],
                               2.73, delta=0.1)
        self.assertAlmostEqual(issues[0]["measure"]["radius_px"], 80.0,
                               delta=0.2)
        self.assertAlmostEqual(issues[0]["threshold"]["radial_tol_px"],
                               max(es.ARC_RADIAL_TOL_PX,
                                   es.ARC_RADIAL_TOL_REL * 80.0), places=3)
        self.assertEqual(r["metrics"]["circle_arc"]["n_distorted"], 1)

    def test_arc_segment_is_recognised(self):
        n = 24
        pts = [(256 + 80 * math.cos(math.pi + math.pi * k / n),
                256 + 80 * math.sin(math.pi + math.pi * k / n))
               for k in range(n + 1)]
        d = "M " + " L ".join(f"{x:.6f},{y:.6f}" for x, y in pts)
        r = run(f'<path d="{d}"/>')
        m = r["metrics"]["circle_arc"]
        self.assertEqual(m["status"], "ok")
        self.assertGreaterEqual(m["n_black_arcs"], 1)
        self.assertEqual(m["n_distorted"], 0)

    def test_circle_under_anisotropic_scale_is_distorted(self):
        body = ('<g transform="translate(256,256) scale(1,0.5) '
                'translate(-256,-256)">'
                '<circle cx="256" cy="256" r="80" fill="none" '
                'stroke="black"/></g>')
        r = run(body)
        issues = of_type(r, "arc_distorted")
        self.assertEqual(len(issues), 1)
        self.assertAlmostEqual(issues[0]["measure"]["anisotropy"], 2.0,
                               places=3)
        self.assertEqual(issues[0]["threshold"]["anisotropy_tol"],
                         es.CIRCLE_ANISOTROPY_TOL)

    def test_polyline_without_curvature_is_not_an_arc(self):
        r = run('<polyline points="10,10 110,10 110,110"/>')
        self.assertEqual(of_type(r, "arc_distorted"), [])
        self.assertEqual(r["metrics"]["circle_arc"]["status"],
                         "not_evaluable")


class OrderInvarianceTest(unittest.TestCase):
    @staticmethod
    def canonical(report):
        out = []
        for issue in report["issues"]:
            m = {k: v for k, v in issue["measure"].items()
                 if k not in ("positions",)}
            out.append((issue["type"], tuple(issue["position"]),
                        json.dumps(m, sort_keys=True)))
        return sorted(out)

    def test_element_order_does_not_change_verdict(self):
        p1 = '<path d="M10 10 L110 10"/>'
        p2 = '<path d="M50 10 L150 10"/>'
        p3 = '<path d="M112 10 L112 110"/>'
        a = run(p1 + p2 + p3)
        b = run(p3 + p2 + p1)
        self.assertEqual(self.canonical(a), self.canonical(b))
        self.assertEqual(a["summary"]["by_type"], b["summary"]["by_type"])

    def test_arc_and_closure_order_invariance(self):
        p1 = f'<path d="{polygon_d(200, 200, 60, 12)}"/>'
        p2 = ('<path d="M300 300 L400 300 L400 400 L300 400 L300 301.5"/>')
        a = run(p1 + p2)
        b = run(p2 + p1)
        self.assertEqual(self.canonical(a), self.canonical(b))
        self.assertEqual(a["summary"]["by_type"], b["summary"]["by_type"])


if __name__ == "__main__":
    unittest.main()
