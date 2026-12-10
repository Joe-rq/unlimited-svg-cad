#!/usr/bin/env python3
"""Unit tests for eval_vector_metrics.py (CPU, no model, no data files).

Run: python3 scripts/test_vector_metrics.py
"""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from eval_vector_metrics import (  # noqa: E402
    _parse_svg_safe, dup_segment_ratio, dxf_completeness, metrics_for_svg,
    node_redundancy,
)


def svg(body, vb="0 0 200 200", extra=""):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vb}" '
            f'width="200" height="200"{extra}>{body}</svg>')


def _len(segs):
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in segs)


class NodeRedundancyTest(unittest.TestCase):
    def _nodes(self, body):
        _, subs = _parse_svg_safe(svg(body))
        return node_redundancy(subs)

    def test_collinear_middle_point(self):
        total, red = self._nodes('<path d="M 0 0 L 5 0 L 10 0" fill="none" stroke="#000"/>')
        self.assertEqual(red, 1)
        self.assertGreaterEqual(total, 3)

    def test_corner_not_redundant(self):
        total, red = self._nodes('<path d="M 0 0 L 10 0 L 10 10" fill="none" stroke="#000"/>')
        self.assertEqual(red, 0)

    def test_pen_lift_touching_at_endpoint(self):
        # Two subpaths share an endpoint coordinate but are separate.
        total, red = self._nodes(
            '<path d="M 0 0 L 10 0 M 10 0 L 20 0" fill="none" stroke="#000"/>')
        self.assertEqual(red, 0)
        self.assertEqual(total, 4)

    def test_pen_lift_near_endpoint(self):
        total, red = self._nodes(
            '<path d="M 0 0 L 10 0 M 10.2 0 L 20 0" fill="none" stroke="#000"/>')
        self.assertEqual(red, 0)
        self.assertEqual(total, 4)

    def test_spike_not_redundant(self):
        total, red = self._nodes(
            '<path d="M 0 0 L 10 0 L 5 0" fill="none" stroke="#000"/>')
        self.assertEqual(red, 0)

    def test_open_contour_near_seam_not_closed(self):
        # Endpoints 0.25 apart WITHOUT a Z: must not be treated as closed.
        total, red = self._nodes(
            '<path d="M 0 0 L 10 0 L 10 10 L 0 .25" fill="none" stroke="#000"/>')
        self.assertEqual(red, 0)

    def test_closed_contour_seam(self):
        total, red = self._nodes(
            '<path d="M10 0 L20 0 L20 10 L0 10 L0 0 Z" fill="none" stroke="#000"/>')
        self.assertEqual(red, 1)

    def test_zero_length_segment_counts(self):
        total, red = self._nodes(
            '<path d="M 0 0 L 10 0 L 10 0" fill="none" stroke="#000"/>')
        self.assertGreaterEqual(red, 1)

    def test_near_duplicate_node(self):
        total, red = self._nodes(
            '<path d="M 0 0 L 10 0 L 10.1 0 L 20 0" fill="none" stroke="#000"/>')
        self.assertGreaterEqual(red, 1)

    def test_clean_segments_zero(self):
        total, red = self._nodes(
            '<path d="M 0 0 L 10 0 M 0 10 L 10 10" fill="none" stroke="#000"/>')
        self.assertEqual(red, 0)


class DupSegmentTest(unittest.TestCase):
    def _ratio(self, body, vb="0 0 512 512"):
        segs, _ = _parse_svg_safe(svg(body, vb=vb))
        dup, total = dup_segment_ratio(segs)
        return dup, total

    def test_partial_overlap(self):
        dup, total = self._ratio(
            '<path d="M 0 0 L 10 0 M 5 0 L 15 0" fill="none" stroke="#000"/>')
        self.assertAlmostEqual(dup / total, 0.25, places=6)

    def test_reversed_direction_overlap(self):
        dup, total = self._ratio(
            '<path d="M 0 0 L 10 0 M 15 0 L 5 0" fill="none" stroke="#000"/>')
        self.assertAlmostEqual(dup / total, 0.25, places=6)

    def test_exact_duplicate(self):
        dup, total = self._ratio(
            '<path d="M 0 0 L 10 0" fill="none" stroke="#000"/>'
            '<path d="M 0 0 L 10 0" fill="none" stroke="#000"/>')
        self.assertAlmostEqual(dup / total, 0.5, places=6)

    def test_parallel_offset_not_counted(self):
        dup, total = self._ratio(
            '<path d="M 0 0 L 10 0 M 0 5 L 10 5" fill="none" stroke="#000"/>')
        self.assertAlmostEqual(dup, 0.0, places=9)

    def test_near_parallel_tilt_not_counted(self):
        dup, total = self._ratio(
            '<path d="M 400 0 L 500 0 M 400 2.8 L 500 3.5" fill="none" stroke="#000"/>')
        self.assertAlmostEqual(dup, 0.0, places=9)

    def test_sub_eps_overlap_ignored(self):
        dup, total = self._ratio(
            '<path d="M 0 0 L 10 0 M 9.75 0 L 20 0" fill="none" stroke="#000"/>')
        self.assertAlmostEqual(dup, 0.0, places=9)

    def test_three_lines_order_independent(self):
        # Cluster reference = first after a deterministic sort; the 0.8 px
        # line is NOT within 0.5 px of the 0 line, so only 0.4 joins.
        a = self._ratio('<path d="M 0 0 L 10 0 M 0 .4 L 10 .4 M 0 .8 L 10 .8" '
                        'fill="none" stroke="#000"/>')
        b = self._ratio('<path d="M 0 .4 L 10 .4 M 0 0 L 10 0 M 0 .8 L 10 .8" '
                        'fill="none" stroke="#000"/>')
        self.assertAlmostEqual(a[0] / a[1], 10 / 30, places=5)
        self.assertAlmostEqual(a[0] / a[1], b[0] / b[1], places=9)

    def test_chain_does_not_overshoot_reference(self):
        # 0/0.4/0.8/1.2: no single cluster spans all four (the reference
        # cut splits them into 0-0.4 and 0.8-1.2), so the total is two
        # independent duplicate pairs = 20, never the 30 of one chain.
        dup, total = self._ratio(
            '<path d="M 0 0 L 10 0 M 0 .4 L 10 .4 M 0 .8 L 10 .8 M 0 1.2 L 10 1.2" '
            'fill="none" stroke="#000"/>')
        self.assertAlmostEqual(dup, 20.0, places=5)

    def test_long_line_short_reference_bidirectional(self):
        # (0,0)-(100,0) vs (0,0)-(10,.08): the far end drifts 0.8 px off
        # the short line, so they are NOT the same line.
        dup, total = self._ratio(
            '<path d="M 0 0 L 100 0 M 0 0 L 10 .08" fill="none" stroke="#000"/>')
        self.assertAlmostEqual(dup, 0.0, places=9)

    def test_unrelated_line_between_does_not_split(self):
        # An unrelated horizontal line at y=20 must not separate the two
        # near-collinear lines from each other.
        dup, total = self._ratio(
            '<path d="M 0 0 L 100 -.2 M 0 20 L 100 20 M 0 0 L 100 .2" '
            'fill="none" stroke="#000"/>')
        self.assertGreater(dup, 99.0)

    def test_short_reference_does_not_overcount(self):
        # A short reference line at y=0 joins both long lines (each is within
        # 0.5 px of it), but the long lines are 0.84 px apart and must NOT
        # be counted as duplicates of each other.
        dup, total = self._ratio(
            '<path d="M 0 0 L 1 0 M 20 .4 L 40 .42 M 20 -.44 L 40 -.4" '
            'fill="none" stroke="#000"/>')
        self.assertAlmostEqual(dup, 0.0, places=6)

    def test_rotation_90_preserves_duplicate(self):
        a = self._ratio(
            '<path d="M 0 0 L 100 -.2 M 0 0 L 100 .2" fill="none" stroke="#000"/>')
        b = self._ratio(
            '<g transform="rotate(90 256 256)">'
            '<path d="M 0 0 L 100 -.2 M 0 0 L 100 .2" fill="none" stroke="#000"/></g>')
        self.assertGreater(a[0], 99.0)
        self.assertAlmostEqual(a[0], b[0], places=3)

    def test_per_cluster_threshold(self):
        # Two unrelated line families with 0.6 px overlap each: each
        # cluster is below the 1 px threshold and must contribute 0.
        dup, total = self._ratio(
            '<path d="M0 0L10 0 M9.4 0L20 0 M0 20L10 20 M9.4 20L20 20" '
            'fill="none" stroke="#000"/>')
        self.assertAlmostEqual(dup, 0.0, places=9)

    def test_zero_paint_not_in_denominator(self):
        # fill:none stroke:none draws nothing; a long invisible line must
        # not dilute the duplicate ratio.
        segs, _ = _parse_svg_safe(svg(
            '<path d="M0 0L100 0" fill="none" stroke="#000"/>'
            '<path d="M0 0L100 0" fill="none" stroke="#000"/>'
            '<path d="M0 100L10000 100" fill="none" stroke="none"/>'))
        dup, total = dup_segment_ratio(segs)
        self.assertGreater(dup / total, 0.4)
        self.assertLess(total, 600)  # two 100-unit lines at 512 scale

    def test_opposite_slopes_same_cluster(self):
        dup, total = self._ratio(
            '<path d="M 0 0 L 100 .2 M 0 0 L 100 -.2" fill="none" stroke="#000"/>')
        self.assertGreater(dup, 90.0)

    def test_split_copy_same_as_whole(self):
        # A 10 px copy split into 20 pieces of 0.5 px is still duplicate ink.
        pieces = " ".join(f"M {k * 0.5} 0 L {(k + 1) * 0.5} 0" for k in range(20))
        dup, total = self._ratio(
            '<path d="M 0 0 L 10 0" fill="none" stroke="#000"/>'
            f'<path d="{pieces}" fill="none" stroke="#000"/>')
        self.assertAlmostEqual(dup / total, 0.5, places=6)

    def test_three_coincident(self):
        dup, total = self._ratio(
            '<path d="M 0 0 L 10 0" fill="none" stroke="#000"/>'
            '<path d="M 0 0 L 10 0" fill="none" stroke="#000"/>'
            '<path d="M 0 0 L 10 0" fill="none" stroke="#000"/>')
        self.assertAlmostEqual(dup / total, 20 / 30, places=6)

    def test_translate_invariance(self):
        body = ('<g transform="translate(400 0)">'
                '<path d="M 0 0 L 100 0 M 0 0 L 100 .25" '
                'fill="none" stroke="#000"/></g>')
        dup, total = self._ratio(body)
        self.assertGreater(dup / total, 0.45)
        dup2, total2 = self._ratio(
            '<path d="M 0 0 L 100 0 M 0 0 L 100 .25" fill="none" stroke="#000"/>')
        self.assertAlmostEqual(dup / total, dup2 / total2, places=6)


class DxfCompletenessTest(unittest.TestCase):
    def test_all_mappable(self):
        out = dxf_completeness(svg(
            '<path d="M 0 0 L 10 0 L 10 10 Z" fill="none" stroke="#000"/>'
            '<rect x="20" y="20" width="5" height="5" fill="none" stroke="#000"/>'
            '<circle cx="50" cy="50" r="4" fill="none" stroke="#000"/>'))
        self.assertEqual(out["dxf_n_geom"], 3)
        self.assertEqual(out["dxf_n_unmapped"], 0)
        self.assertEqual(out["dxf_elem_coverage"], 1.0)
        self.assertTrue(out["dxf_audit_ok"])
        self.assertGreater(out["dxf_n_entities"], 0)

    def test_text_counted(self):
        out = dxf_completeness(svg(
            '<path d="M 0 0 L 10 0" fill="none" stroke="#000"/>'
            '<text x="10" y="10" font-size="4">R12</text>'))
        self.assertEqual(out["dxf_n_text"], 1)
        self.assertTrue(out["dxf_audit_ok"])

    def test_empty_text_not_mappable(self):
        out = dxf_completeness(svg(
            '<path d="M 0 0 L 10 0" fill="none" stroke="#000"/>'
            '<text x="10" y="10"></text>'))
        self.assertEqual(out["dxf_n_text"], 0)
        self.assertEqual(out["dxf_n_empty"], 1)

    def test_unmappable_image(self):
        out = dxf_completeness(svg(
            '<path d="M 0 0 L 10 0" fill="none" stroke="#000"/>'
            '<image x="0" y="0" width="10" height="10" href="x.png"/>'))
        self.assertEqual(out["dxf_n_unmapped"], 1)
        self.assertAlmostEqual(out["dxf_elem_coverage"], 0.5, places=6)

    def test_empty_geometry_not_full_coverage(self):
        out = dxf_completeness(svg('<path d="M10 10" fill="none" stroke="#000"/>'))
        self.assertEqual(out["dxf_n_geom"], 0)
        self.assertEqual(out["dxf_n_empty"], 1)
        self.assertEqual(out["dxf_elem_coverage"], 0.0)
        self.assertFalse(out["dxf_audit_ok"])

    def test_missing_use_target_is_unmapped(self):
        out = dxf_completeness(svg(
            '<path d="M 0 0 L 10 0" fill="none" stroke="#000"/>'
            '<use href="#missing"/>'))
        self.assertEqual(out["dxf_n_unmapped"], 1)
        self.assertAlmostEqual(out["dxf_elem_coverage"], 0.5, places=6)

    def test_use_reference_is_mappable(self):
        out = dxf_completeness(svg(
            '<defs><g id="g0"><path d="M 0 0 L 1 0"/></g></defs>'
            '<use href="#g0" x="5" y="5"/>'))
        self.assertEqual(out["dxf_n_use"], 1)
        self.assertEqual(out["dxf_n_unmapped"], 0)
        self.assertEqual(out["dxf_elem_coverage"], 1.0)
        self.assertGreater(out["dxf_n_entities"], 0)

    def test_empty_use_target_ignored(self):
        # pdftocairo space glyphs: an empty <g> target draws nothing and
        # must not be counted as an unmappable leaf.
        out = dxf_completeness(svg(
            '<defs><g id="space"/></defs>'
            '<path d="M0 0L10 0" fill="none" stroke="#000"/>'
            '<use href="#space"/>'))
        self.assertEqual(out["dxf_n_unmapped"], 0)
        self.assertEqual(out["dxf_elem_coverage"], 1.0)

    def test_use_cycle_is_unmapped(self):
        out = dxf_completeness(svg(
            '<defs><g id="loop"><use href="#loop"/></g></defs>'
            '<use href="#loop"/>'))
        self.assertGreaterEqual(out["dxf_n_unmapped"], 1)
        self.assertLess(out["dxf_elem_coverage"], 1.0)

    def test_use_symbol_expanded(self):
        out = dxf_completeness(svg(
            '<defs><symbol id="s0"><path d="M 0 0 L 5 0"/></symbol></defs>'
            '<use href="#s0"/>'))
        self.assertEqual(out["dxf_n_use"], 1)
        self.assertGreater(out["dxf_n_entities"], 0)

    def test_rect_closed_like_path_z(self):
        rect = metrics_for_svg(svg(
            '<rect x="10" y="10" width="20" height="30" fill="none" stroke="#000"/>'))
        pathz = metrics_for_svg(svg(
            '<path d="M10 10 H30 V40 H10 Z" fill="none" stroke="#000"/>'))
        self.assertEqual(rect["n_nodes"], pathz["n_nodes"])

    def test_single_radius_ellipse(self):
        row = metrics_for_svg(svg(
            '<ellipse cx="0" cy="0" rx="20" fill="none" stroke="#000"/>'))
        self.assertTrue(row["vector_ok"])

    def test_polygon_closed_like_path_z(self):
        poly = metrics_for_svg(svg(
            '<polygon points="10,0 20,0 20,10 0,10 0,0" fill="none" stroke="#000"/>'))
        pathz = metrics_for_svg(svg(
            '<path d="M10 0 L20 0 L20 10 L0 10 L0 0 Z" fill="none" stroke="#000"/>'))
        self.assertEqual(poly["n_redundant_nodes"], pathz["n_redundant_nodes"])

    def test_symbol_viewport_xmidymid_meet(self):
        segs, _ = _parse_svg_safe(svg(
            '<defs><symbol id="s" viewBox="10 20 10 10">'
            '<path d="M10 20 L20 30"/></symbol></defs>'
            '<use href="#s" x="20" y="30" width="100" height="50"/>',
            vb="0 0 512 512"))
        (a, b) = segs[0]
        pts = sorted([a, b])
        self.assertAlmostEqual(pts[0][0], 45.0, places=3)
        self.assertAlmostEqual(pts[0][1], 30.0, places=3)
        self.assertAlmostEqual(pts[1][0], 95.0, places=3)
        self.assertAlmostEqual(pts[1][1], 80.0, places=3)

    def test_symbol_zero_width_renders_nothing(self):
        row = metrics_for_svg(svg(
            '<defs><symbol id="s" viewBox="0 0 10 10">'
            '<path d="M0 0 L10 0"/></symbol></defs>'
            '<use href="#s" x="0" y="0" width="0" height="10"/>'))
        self.assertFalse(row["vector_ok"])

    def test_zero_radius_ellipse_renders_nothing(self):
        row = metrics_for_svg(svg(
            '<ellipse cx="0" cy="0" rx="10" ry="0" fill="none" stroke="#000"/>'))
        self.assertFalse(row["vector_ok"])

    def test_zero_size_rect_renders_nothing(self):
        row = metrics_for_svg(svg(
            '<rect x="0" y="0" width="0" height="10" fill="none" stroke="#000"/>'))
        self.assertFalse(row["vector_ok"])

    def test_symbol_viewport_scaling(self):
        out = dxf_completeness(svg(
            '<defs><symbol id="s" viewBox="0 0 10 10">'
            '<path d="M0 0 L10 0"/></symbol></defs>'
            '<use href="#s" x="20" y="30" width="100" height="100"/>'))
        self.assertEqual(out["dxf_n_use"], 1)
        self.assertGreater(out["dxf_n_entities"], 0)

    def test_same_defs_path_twice_topology_expands(self):
        row = metrics_for_svg(svg(
            '<defs><path id="p0" d="M 0 0 L 5 0"/></defs>'
            '<use href="#p0" x="0" y="0"/><use href="#p0" x="10" y="0"/>'))
        self.assertTrue(row["vector_ok"])
        self.assertGreaterEqual(row["n_paths"], 2)

    def test_defs_not_penalised(self):
        out = dxf_completeness(svg(
            '<defs><filter id="f"><feGaussianBlur stdDeviation="1"/></filter></defs>'
            '<path d="M 0 0 L 10 0" fill="none" stroke="#000"/>'))
        self.assertEqual(out["dxf_n_unmapped"], 0)
        self.assertEqual(out["dxf_elem_coverage"], 1.0)

    def test_arcs_flagged_approx(self):
        out = dxf_completeness(svg(
            '<path d="M 0 0 A 10 10 0 0 1 20 0" fill="none" stroke="#000"/>'))
        self.assertEqual(out["dxf_arcs_approx"], 1)


class ParserTest(unittest.TestCase):
    def _len(self, body, vb="0 0 200 200"):
        segs, _ = _parse_svg_safe(svg(body, vb=vb))
        return _len(segs)

    def test_s_command_uses_cubic(self):
        implicit = self._len('<path d="M0 0C0 20 10 20 10 0S20 -20 20 0"/>')
        explicit = self._len('<path d="M0 0C0 20 10 20 10 0C10 -20 20 -20 20 0"/>')
        self.assertAlmostEqual(implicit, explicit, places=3)

    def test_t_after_q_reflects(self):
        implicit = self._len('<path d="M0 0Q10 0 20 0T40 0"/>')
        explicit = self._len('<path d="M0 0Q10 0 20 0Q30 0 40 0"/>')
        self.assertAlmostEqual(implicit, explicit, places=3)

    def test_t_after_c_does_not_cross_family(self):
        # T after C: no quad control point exists -> control stays at cur.
        implicit = self._len('<path d="M0 0C0 10 10 10 10 0T20 0"/>')
        explicit = self._len('<path d="M0 0C0 10 10 10 10 0Q10 0 20 0"/>')
        self.assertAlmostEqual(implicit, explicit, places=3)

    def test_compact_arc_flags(self):
        segs, _ = _parse_svg_safe(svg('<path d="M0 0A10 10 0 0120 0"/>'))
        self.assertGreater(len(segs), 8)

    def test_arc_precision_semicircle(self):
        # r=256 semicircle: length must match pi*r to ~1 px.
        segs, _ = _parse_svg_safe(svg(
            '<path d="M0 0A256 256 0 0 1 512 0"/>', vb="0 0 512 512"))
        self.assertAlmostEqual(_len(segs), math.pi * 256, delta=1.0)

    def test_flatten_after_transform(self):
        implicit = self._len(
            '<path transform="scale(20)" d="M0 0Q1 .2 2 0"/>')
        explicit = self._len('<path d="M0 0Q20 4 40 0"/>')
        self.assertAlmostEqual(implicit, explicit, places=3)

    def test_degenerate_cubic_not_lost(self):
        # Zero chord with bulging controls: must still produce geometry.
        self.assertGreater(self._len('<path d="M0 0C0 100 100 100 0 0"/>'), 100)

    def test_quad_foldback_not_lost(self):
        # Control point beyond the endpoint: path folds back, length > 10.
        self.assertGreater(self._len('<path d="M0 0Q100 0 10 0"/>'), 10)

    def test_no_viewbox_uses_width_height(self):
        segs, _ = _parse_svg_safe(
            '<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100">'
            '<path d="M0 0 L100 0"/></svg>')
        self.assertAlmostEqual(_len(segs), 512.0, places=3)

    def test_hidden_display_and_style(self):
        segs, _ = _parse_svg_safe(svg(
            '<path d="M 0 0 L 10 0" fill="none" stroke="#000"/>'
            '<path d="M 0 0 L 10 0" fill="none" stroke="#000" display="none"/>'
            '<path d="M 0 0 L 10 0" fill="none" stroke="#000" style="display:none"/>'))
        self.assertAlmostEqual(_len(segs), 10 * 512 / 200, places=3)

    def test_visibility_override(self):
        segs, _ = _parse_svg_safe(svg(
            '<g visibility="hidden">'
            '<path d="M 0 0 L 10 0" fill="none" stroke="#000"/>'
            '<path d="M 0 5 L 10 5" fill="none" stroke="#000" visibility="visible"/>'
            '</g>'))
        self.assertAlmostEqual(_len(segs), 10 * 512 / 200, places=3)

    def test_foreign_namespace_ignored(self):
        segs, _ = _parse_svg_safe(
            '<svg xmlns="http://www.w3.org/2000/svg" '
            'xmlns:x="urn:foreign" viewBox="0 0 200 200">'
            '<x:path d="M0 0 L10 0"/></svg>')
        self.assertEqual(segs, [])

    def test_line_missing_attributes(self):
        row = metrics_for_svg(svg('<line x2="10" fill="none" stroke="#000"/>'))
        self.assertTrue(row["vector_ok"])

    def test_zero_width_rect_no_false_dup(self):
        segs, _ = _parse_svg_safe(svg(
            '<rect x="0" y="0" width="0" height="10" fill="none" stroke="#000"/>'))
        dup, total = dup_segment_ratio(segs)
        self.assertAlmostEqual(dup, 0.0, places=9)

    def test_deep_groups_not_dropped(self):
        body = '<path d="M 0 0 L 10 0" fill="none" stroke="#000"/>'
        for _ in range(13):
            body = f"<g>{body}</g>"
        segs, _ = _parse_svg_safe(svg(body))
        self.assertTrue(segs)

    def test_text_multiple_x(self):
        row = metrics_for_svg(svg(
            '<path d="M 0 0 L 10 0" fill="none" stroke="#000"/>'
            '<text x="10 20" y="10" font-size="4px">AB</text>'))
        self.assertTrue(row["vector_ok"])
        self.assertEqual(row["dxf_n_text"], 1)


class InvalidInputTest(unittest.TestCase):
    def test_invalid_xml(self):
        row = metrics_for_svg("<svg><path d='M 0 0 L")
        self.assertFalse(row["vector_ok"])
        self.assertIsNone(row["node_redundancy"])
        self.assertEqual(row["dxf_audit_ok"], None)

    def test_empty_svg(self):
        row = metrics_for_svg(svg(""))
        self.assertFalse(row["vector_ok"])

    def test_zero_viewbox(self):
        row = metrics_for_svg(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 0 0">'
            '<path d="M0 0 L10 0"/></svg>')
        self.assertFalse(row["vector_ok"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
