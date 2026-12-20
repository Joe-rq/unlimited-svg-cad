#!/usr/bin/env python3
"""Regression tests for scripts/h009_dim_metrics.py (#33).

Run: DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib uv run --no-project \\
         --with numpy --with scipy python scripts/test_h009_dim_metrics.py
"""
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import h009_dim_metrics as dm  # noqa: E402


# ---------------------------------------------------------------- synthetic drawing
def make_target():
    """200x200 viewBox; svg unit = 0.5 mm (px_per_mm=2, crop 200 px).

    linear 20 mm:  part edges x=20 and x=60 (40 units = 20 mm), extension lines at y=90
    diameter 20 mm: circle centre (110,50) r=20, leader tip (130,50)
    radius 8 mm:   circle centre (50,120) r=16 drawn as two A arcs, tip (66,120)
    label "A" (non-dimension)
    """
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200">'
        '<style>.visible{fill:none;stroke:#000}.dim,.ext,.arrow,.leader{fill:none;stroke:#333}</style>'
        '<g id="view-front" class="view">'
        '<g class="visible">'
        '<path d="M20 40H60V100H20Z"/>'
        '<circle cx="110" cy="50" r="20"/>'
        '<path d="M66 120A16 16 0 1 1 34 120A16 16 0 1 1 66 120Z"/>'
        '</g>'
        '<g class="dims">'
        '<g id="d_w" data-kind="linear" data-text="20">'
        '<path class="dim" d="M20 90L60 90"/>'
        '<path class="ext" d="M20 60L20 90M60 60L60 90"/>'
        '<path class="arrow" d="M20 90L24 88L24 92ZM60 90L56 88L56 92Z"/>'
        '<text x="40" y="84" font-size="10" text-anchor="middle">20</text></g>'
        '<g id="d_d" data-kind="diameter" data-text="Ø20">'
        '<path class="leader" d="M130 50L140 46"/>'
        '<path class="arrow" d="M130 50L134 48L133 46Z"/>'
        '<text x="142" y="46" font-size="10">Ø20</text></g>'
        '<g id="d_r" data-kind="radius" data-text="R8">'
        '<path class="leader" d="M66 120L78 124"/>'
        '<path class="arrow" d="M66 120L70 118L69 116Z"/>'
        '<text x="80" y="124" font-size="10">R8</text></g>'
        '<g id="title" data-kind="label" data-text="A">'
        '<text x="100" y="180" font-size="10">A</text></g>'
        '</g></g></svg>'
    )


def make_item():
    return {"item_id": "synth-1", "layer": "L1", "family": "f", "drawing_id": "d0",
            "view": "front", "crop_box": [0, 0, 200, 200], "crop_wh": [200, 200]}


def make_meta():
    return {
        "views": [{"name": "front", "px_per_mm": 2.0}],
        "drawing": {},
        "annotations": [
            {"id": "d_w", "kind": "linear", "view": "front", "text": "20", "value": 20},
            {"id": "d_d", "kind": "diameter", "view": "front", "text": "Ø20", "value": 20},
            {"id": "d_r", "kind": "radius", "view": "front", "text": "R8", "value": 8},
            {"id": "title", "kind": "label", "view": "front", "text": "A", "value": 0},
        ],
    }


def geom(svg):
    return dm.parse_svg_geometry(svg)


class CanonFieldsTests(unittest.TestCase):
    def test_numeric_equality_and_trailing_zeros(self):
        self.assertEqual(dm.canon_fields("Ø8"), dm.canon_fields("Ø8.0"))
        self.assertEqual(dm.canon_fields("15.0"), dm.canon_fields("15"))
        self.assertNotEqual(dm.canon_fields("Ø8"), dm.canon_fields("Ø9"))

    def test_prefix_symbol_is_compared(self):
        self.assertNotEqual(dm.canon_fields("Ø8"), dm.canon_fields("R8"))
        self.assertEqual(dm.canon_fields("SØ52"), dm.canon_fields("SØ52"))
        self.assertNotEqual(dm.canon_fields("SØ52"), dm.canon_fields("Ø52"))

    def test_tolerance_and_units(self):
        self.assertNotEqual(dm.canon_fields("Ø23 H7"), dm.canon_fields("Ø23 H8"))
        self.assertEqual(dm.canon_fields("Ø23 H7"), dm.canon_fields("Ø23 H7"))
        self.assertEqual(dm.canon_fields("30°"), dm.canon_fields("30 DEG"))
        self.assertEqual(dm.canon_fields("1.0X45°"), dm.canon_fields("1.0 x 45°"))
        self.assertEqual(dm.canon_fields("2X 0.5 x 45°"), dm.canon_fields("2X 0.5 × 45°"))

    def test_decimal_spacing_and_dashes(self):
        self.assertEqual(dm.canon_fields("6 . 5"), dm.canon_fields("6.5"))
        self.assertEqual(dm.canon_fields("A–A"), dm.canon_fields("A-A"))

    def test_qualifier_words_are_not_compared(self):
        # the four fields are numbers / prefixes / units / tolerances; words are qualifiers
        self.assertEqual(dm.canon_fields("Ø8 THRU"), dm.canon_fields("Ø8"))

    def test_units_prefixes_and_count_tokens_are_compared(self):
        self.assertNotEqual(dm.canon_fields("20 mm"), dm.canon_fields("20 cm"))
        self.assertEqual(dm.canon_fields("20 mm"), dm.canon_fields("20mm"))
        self.assertEqual(dm.canon_fields("20 mm"), dm.canon_fields("20 MM"))
        self.assertNotEqual(dm.canon_fields("R FULL"), dm.canon_fields("FULL"))
        self.assertEqual(dm.canon_fields("Ø8 CSK"), dm.canon_fields("Ø8"))
        # qualifier words with/without apostrophe are ignored
        self.assertEqual(dm.canon_fields("2X Ø4.5 THRU, C'BORE Ø8"),
                         dm.canon_fields("2X Ø4.5 THRU, CBORE Ø8"))
        self.assertEqual(dm.canon_fields("2×R2"), dm.canon_fields("2X R2"))
        self.assertNotEqual(dm.canon_fields("2×R2"), dm.canon_fields("R2"))
        self.assertEqual(dm.canon_fields("20 μm"), dm.canon_fields("20 um"))
        self.assertEqual(dm.canon_fields("20 µm"), dm.canon_fields("20 UM"))
        self.assertNotEqual(dm.canon_fields("20 μm"), dm.canon_fields("20 mm"))
        self.assertEqual(dm.canon_fields("Ø8 CSK"), dm.canon_fields("Ø8"))
        self.assertNotEqual(dm.canon_fields("1.00000000000000001"),
                            dm.canon_fields("1.00000000000000002"))
        self.assertNotEqual(dm.canon_fields("9007199254740992"),
                            dm.canon_fields("9007199254740993"))

    def test_signed_prefix_and_exact_decimals(self):
        self.assertNotEqual(dm.canon_fields("R−6"), dm.canon_fields("-6"))
        self.assertNotEqual(dm.canon_fields("1.0000001"), dm.canon_fields("1.0000002"))
        self.assertEqual(dm.canon_fields("R−6"), dm.canon_fields("R-6"))

    def test_label_key_normalizes_typography_but_not_letters(self):
        self.assertEqual(dm.label_key("A–A"), dm.label_key("A-A"))
        self.assertEqual(dm.label_key("SCALE 2 : 1"), dm.label_key("SCALE 2:1"))
        self.assertNotEqual(dm.label_key("A"), dm.label_key("Z"))

    def test_fit_and_plus_minus_tolerances(self):
        a = dm.canon_fields("Ø20 ±0.1")
        self.assertEqual(a[3], ("±0.1",))
        self.assertEqual(dm.canon_fields("Ø20 H7")[3], ("H7",))


class TextMatchTests(unittest.TestCase):
    @staticmethod
    def line(text, x, y, fs=10.0):
        return {"text": text, "canon": dm.canon_fields(text), "cx": x, "cy": y, "fs_canvas": fs}

    def test_identity_and_position_tolerance(self):
        ref = [self.line("20", 100, 100, fs=10)]       # tolerance max(20, 8) = 20
        ev = [self.line("20", 119, 100, fs=10)]
        self.assertEqual(dm.match_texts(ref, ev), {0: 0})
        ev_far = [self.line("20", 121, 100, fs=10)]
        self.assertEqual(dm.match_texts(ref, ev_far), {})

    def test_minimum_eight_pixel_floor(self):
        ref = [self.line("2", 100, 100, fs=1)]         # 2*1 < 8 -> floor 8
        self.assertEqual(dm.match_texts(ref, [self.line("2", 107.5, 100, fs=1)]), {0: 0})
        self.assertEqual(dm.match_texts(ref, [self.line("2", 108.5, 100, fs=1)]), {})

    def test_one_to_one_for_duplicate_texts(self):
        ref = [self.line("Ø5", 100, 100), self.line("Ø5", 140, 100)]
        ev = [self.line("Ø5", 101, 100)]
        m = dm.match_texts(ref, ev)
        self.assertEqual(len(m), 1)
        self.assertEqual(m[0], 0)
        ev2 = [self.line("Ø5", 139, 100), self.line("Ø5", 101, 100)]
        m2 = dm.match_texts(ref, ev2)
        self.assertEqual(m2, {0: 1, 1: 0})

    def test_prefix_swap_does_not_match(self):
        ref = [self.line("Ø20", 100, 100)]
        self.assertEqual(dm.match_texts(ref, [self.line("R20", 100, 100)]), {})

    def test_multiline_annotation_needs_all_lines(self):
        # match_texts returns how many lines can be paired (1 here); the per-annotation
        # all-lines rule itself is exercised in ScoreTests.test_multiline_annotation_all_lines
        ref = [self.line("DETAIL A", 100, 100), self.line("SCALE 1:2", 100, 120)]
        ev = [self.line("DETAIL A", 100, 100)]
        self.assertEqual(len(dm.match_texts(ref, ev)), 1)


class GeometryTests(unittest.TestCase):
    def test_circle_and_arc_primitives(self):
        g = geom('<svg viewBox="0 0 200 200"><circle cx="100" cy="100" r="20"/>'
                 '<path d="M120 100A20 20 0 1 1 80 100A20 20 0 1 1 120 100Z"/></svg>')
        self.assertEqual(len(g["circles"]), 1)
        self.assertEqual(len(g["arcs"]), 2)
        for (cx, cy, r, pts) in g["arcs"]:
            self.assertAlmostEqual(cx, 100 * g["rm"][0] + g["rm"][4], places=6)
            self.assertAlmostEqual(cy, 100 * g["rm"][0] + g["rm"][5], places=6)
            self.assertAlmostEqual(r, 20 * g["rm"][0], places=6)
            self.assertGreater(len(pts), 2)

    def test_quadratic_fillet_radius_is_the_design_radius(self):
        pp = dm.parse_path("M0 10Q10 10 10 0")     # quarter circle R=10 with control at corner
        self.assertEqual(len(pp["curves"]), 1)
        self.assertAlmostEqual(pp["curves"][0][2], 10.0, places=6)

    def test_cubic_arc_tangent_radius(self):
        k = 0.5522847498
        pp = dm.parse_path(f"M10 0C10 {10 * k} {10 * k} 10 0 10")
        self.assertEqual(len(pp["curves"]), 1)
        self.assertAlmostEqual(pp["curves"][0][2], 10.0, places=3)

    def test_s_and_t_shorthand_chords_end_at_the_endpoint(self):
        pp_s = dm.parse_path("M0 0S10 10 20 20")
        self.assertEqual(pp_s["segs"][-1][1], (20.0, 20.0))
        pp_t = dm.parse_path("M0 0T30 40")
        self.assertEqual(pp_t["segs"][-1][1], (30.0, 40.0))

    def test_discretised_arc_polyline_fit(self):
        n = 24
        pts = [(100 + 20 * math.cos(2 * math.pi * i / n), 100 + 20 * math.sin(2 * math.pi * i / n))
               for i in range(n + 1)]
        d = "M" + "L".join(f"{x:.4f} {y:.4f}" for x, y in pts)
        g = geom(f'<svg viewBox="0 0 200 200"><path d="{d}"/></svg>')
        cands = dm.polyline_circle_cands(g, 0.5)
        self.assertTrue(cands)
        radii = [c[2] / g["rm"][0] for c in cands]
        self.assertTrue(any(abs(r - 20) < 0.5 for r in radii))

    def test_use_and_defs_are_resolved_and_markers_skipped(self):
        svg = ('<svg viewBox="0 0 100 100"><defs>'
               '<marker id="m"><path d="M0 0L50 50"/></marker>'
               '<g id="hole"><circle cx="0" cy="0" r="5"/></g></defs>'
               '<use href="#hole" x="30" y="40"/>'
               '<line x1="0" y1="0" x2="10" y2="0" stroke="#000" marker-end="url(#m)"/></svg>')
        g = geom(svg)
        self.assertEqual(len(g["circles"]), 1)
        cx, cy, r = g["circles"][0]
        self.assertAlmostEqual(cx, 30 * g["rm"][0] + g["rm"][4], places=6)
        self.assertAlmostEqual(cy, 40 * g["rm"][0] + g["rm"][5], places=6)
        # marker geometry in <defs> must not contribute segments (the long 50,50 diagonal)
        self.assertTrue(all(math.hypot(q["p2"][0] - q["p1"][0], q["p2"][1] - q["p1"][1]) <
                            100 for q in g["segments"]))


    def test_paint_visibility_blank_and_hidden_circle(self):
        # root fill=none stroke=none: nothing is painted -> no text/geometry credit
        blank = make_target().replace(
            '<style>.visible{fill:none;stroke:#000}.dim,.ext,.arrow,.leader{fill:none;stroke:#333}</style>',
            '', 1).replace('<svg ', '<svg fill="none" stroke="none" ', 1)
        g = geom(blank)
        self.assertEqual((len(g["segments"]), len(g["circles"]), len(g["arcs"])), (0, 0, 0))
        rm = dm.canvas_root(dm.svg_viewbox(dm.ET.fromstring(blank)))
        self.assertEqual(dm.parse_texts(dm.ET.fromstring(blank), rm), [])
        r = dm.score_item_dimensions(make_item(), make_meta(), make_target(), blank)
        self.assertEqual((r["dim_hit"], r["consistency_pass"]), (0, 0))
        # hidden correct circle + visible wrong circle must not pass on the hidden one
        wrong = make_target().replace(
            '<circle cx="110" cy="50" r="20"/>',
            '<circle cx="110" cy="50" r="20" display="none"/>'
            '<circle cx="110" cy="50" r="24"/>')
        r2 = dm.score_item_dimensions(make_item(), make_meta(), make_target(), wrong)
        self.assertIn(r2["cons"]["d_d"][0], ("fail_geom", "no_geom"))

    def test_no_viewbox_uses_root_viewport_or_svg_default(self):
        g = dm.parse_svg_geometry('<svg width="200" height="100">'
                                  '<circle cx="100" cy="50" r="10"/></svg>')
        self.assertEqual(g["vb"], [0.0, 0.0, 200.0, 100.0])
        cx, cy, r = g["circles"][0]
        self.assertAlmostEqual(cx, 256.0, places=6)
        self.assertAlmostEqual(cy, 256.0, places=6)
        self.assertAlmostEqual(r, 10 * 512 / 200, places=6)
        g2 = dm.parse_svg_geometry('<svg><circle cx="0" cy="0" r="1"/></svg>')
        self.assertEqual(g2["vb"], [0.0, 0.0, 300.0, 150.0])

    def test_nonuniform_transform_does_not_treat_ellipse_as_circle(self):
        svg = ('<svg viewBox="0 0 100 100"><g transform="scale(1 0.5)">'
               '<circle cx="50" cy="50" r="10"/>'
               '<path d="M60 50A10 10 0 1 1 40 50A10 10 0 1 1 60 50Z"/>'
               '</g></svg>')
        g = geom(svg)
        self.assertEqual(g["circles"], [])
        self.assertEqual(g["arcs"], [])

    def test_reference_inherits_ancestor_text_style(self):
        svg = make_target().replace(
            '<g class="dims">', '<g class="dims" font-size="20" text-anchor="middle">', 1).replace(
            '<text x="40" y="84" font-size="10" text-anchor="middle">20</text>',
            '<text x="40" y="84">20</text>')
        anns, rm, _ = dm.reference_annotations(svg)
        ref = next(a for a in anns if a["id"] == "d_w")["lines"][0]
        eroot = dm.ET.fromstring(svg)
        eval_lines = dm.parse_texts(eroot, rm)
        ev = next(t for t in eval_lines if t["text"] == "20")
        self.assertAlmostEqual(ref["fs_canvas"], ev["fs_canvas"], places=6)
        self.assertAlmostEqual(ref["fs_canvas"], 20 * rm[0], places=6)
        self.assertAlmostEqual(ref["cx"], ev["cx"], places=6)
        self.assertAlmostEqual(ref["cy"], ev["cy"], places=6)

    def test_fill_stroke_opacity_and_per_tag_paint(self):
        blank = make_target().replace(
            '<style>.visible{fill:none;stroke:#000}.dim,.ext,.arrow,.leader{fill:none;stroke:#333}</style>',
            '', 1).replace('<svg ', '<svg fill-opacity="0" stroke-opacity="0" ', 1)
        r = dm.score_item_dimensions(make_item(), make_meta(), make_target(), blank)
        self.assertEqual((r["dim_hit"], r["consistency_pass"]), (0, 0))
        g = geom('<svg viewBox="0 0 100 100"><line x1="0" y1="0" x2="10" y2="10"/>'
                 '<path d="M0 0L10 10"/></svg>')
        self.assertEqual(g["segments"], [])
        g2 = geom('<svg viewBox="0 0 100 100" stroke="#000"><line x1="0" y1="0" x2="10" y2="10"/></svg>')
        self.assertEqual(len(g2["segments"]), 1)

    def test_use_instance_visibility_hides_referenced_circle(self):
        wrong = make_target().replace(
            '<circle cx="110" cy="50" r="20"/>',
            '<defs><circle id="correct" cx="110" cy="50" r="20"/></defs>'
            '<use href="#correct" visibility="hidden"/>'
            '<circle cx="110" cy="50" r="24"/>')
        r = dm.score_item_dimensions(make_item(), make_meta(), make_target(), wrong)
        self.assertIn(r["cons"]["d_d"][0], ("fail_geom", "no_geom"))
        hidden_fill = make_target().replace(
            '<circle cx="110" cy="50" r="20"/>',
            '<defs><circle id="correct" cx="110" cy="50" r="20"/></defs>'
            '<use href="#correct" fill="none" stroke="none"/>'
            '<circle cx="110" cy="50" r="24"/>')
        r2 = dm.score_item_dimensions(make_item(), make_meta(), make_target(), hidden_fill)
        self.assertIn(r2["cons"]["d_d"][0], ("fail_geom", "no_geom"))

    def test_nonuniform_curve_and_polyline_not_circle_candidates(self):
        bez = ('<svg viewBox="0 0 200 200"><g transform="translate(0 2.4) scale(1 .98)">'
               '<path d="M38.68629 108.68629 C44.93468 102.4379 55.06532 102.4379 61.31371 108.68629"/>'
               '</g></svg>')
        g = geom(bez)
        self.assertTrue(g["subpath_uniform"] and not any(g["subpath_uniform"]))
        self.assertEqual(dm.polyline_circle_cands(g, 0.1953125), [])
        n = 96
        pts = [(100 + 20 * math.cos(2 * math.pi * i / n), 100 + 20 * math.sin(2 * math.pi * i / n))
               for i in range(n + 1)]
        d = "M" + "L".join(f"{x:.4f} {y:.4f}" for x, y in pts)
        poly = geom(f'<svg viewBox="0 0 200 200"><g transform="scale(1 0.5)"><path d="{d}"/></g></svg>')
        self.assertEqual(dm.polyline_circle_cands(poly, 0.1953125), [])

    def test_malformed_svg_inputs_raise_svg_parse_error(self):
        cases = [
            '<svg viewBox="0 0 100 100"><g transform="translate()">'
            '<line x1="0" y1="0" x2="1" y2="1"/></g></svg>',
            '<svg viewBox="0 0 0 0"><line x1="0" y1="0" x2="1" y2="1"/></svg>',
            '<svg viewBox="0 0 100 100">' + '<g>' * 300 + '</g>' * 300 + '</svg>',
            '<svg viewBox="0 0 100 100"><g transform="matrix(1)"/></svg>',
            '<svg viewBox="0 0 100 100"><g transform="skewX(10)"/></svg>',
        ]
        for svg in cases:
            with self.assertRaises(dm.SvgParseError):
                dm.parse_svg_geometry(svg)

    def test_use_fan_hits_budget(self):
        defs = ['<g id="l0"><line x1="0" y1="0" x2="1" y2="1"/></g>']
        for i in range(1, 4):
            uses = "".join(f'<use href="#l{i - 1}"/>' for _ in range(40))
            defs.append(f'<g id="l{i}">{uses}</g>')
        svg = ('<svg viewBox="0 0 100 100"><defs>' + "".join(defs) +
               '</defs><use href="#l3"/></svg>')
        with self.assertRaises(dm.SvgParseError):
            dm.parse_svg_geometry(svg)

    def test_viewbox_commas_accepted_and_nondefault_aspect_ratio_rejected(self):
        g = dm.parse_svg_geometry('<svg viewBox="0,0,200,100"><circle cx="100" cy="25" r="5"/></svg>')
        self.assertEqual(len(g["circles"]), 1)
        with self.assertRaises(dm.SvgParseError):
            dm.parse_svg_geometry('<svg viewBox="0 0 200 100" preserveAspectRatio="none">'
                                  '<circle cx="100" cy="25" r="5"/></svg>')

    def test_use_at_deep_xml_nesting_still_resolves(self):
        inner = ''.join('<g>' for _ in range(12)) + '<use href="#c"/>' + '</g>' * 12
        svg = ('<svg viewBox="0 0 100 100"><defs><circle id="c" cx="5" cy="5" r="2"/></defs>'
               f'{inner}</svg>')
        g = dm.parse_svg_geometry(svg)
        self.assertEqual(len(g["circles"]), 1)

    def test_commas_between_transforms_are_accepted(self):
        root = dm.ET.fromstring('<svg viewBox="0 0 100 100" stroke="#000">'
                                '<g transform="translate(1 2), rotate(3)">'
                                '<line x1="0" y1="0" x2="1" y2="1"/></g></svg>')
        g = dm.parse_svg_geometry(dm.ET.tostring(root, encoding="unicode"))
        self.assertEqual(len(g["segments"]), 1)

    def test_hidden_geometry_is_not_measured_and_bad_root_rejected(self):
        svg = make_target().replace('<circle cx="110" cy="50" r="20"/>',
                                    '<circle cx="110" cy="50" r="20" display="none"/>')
        r = dm.score_item_dimensions(make_item(), make_meta(), make_target(), svg)
        # d_d (leader on the circle) has no visible circle -> no near geometry
        self.assertIn(r["cons"]["d_d"][0], ("no_geom", "fail_geom"))
        with self.assertRaises(dm.SvgParseError):
            dm.parse_svg_geometry(make_target().replace("<svg ", "<foo ", 1).replace("</svg>", "</foo>"))

    def test_symbol_via_use_is_instantiated_and_cycles_fail(self):
        sym = ('<svg viewBox="0 0 100 100"><defs><symbol id="s">'
               '<circle cx="5" cy="5" r="2"/></symbol></defs><use href="#s"/></svg>')
        self.assertEqual(len(dm.parse_svg_geometry(sym)["circles"]), 1)
        cyc = ('<svg viewBox="0 0 100 100"><defs><g id="a"><use href="#b"/></g>'
               '<g id="b"><use href="#a"/></g></defs><use href="#a"/></svg>')
        with self.assertRaises(dm.SvgParseError):
            dm.parse_svg_geometry(cyc)

    def test_non_finite_path_arc_is_svg_parse_error(self):
        svg = ('<svg viewBox="0 0 100 100">'
               '<path d="M20 40A10 10 1e999 0 1 60 60"/></svg>')
        with self.assertRaises(dm.SvgParseError):
            dm.parse_svg_geometry(svg)

    def test_defs_and_hidden_text_are_not_visible_text(self):
        svg = ('<svg viewBox="0 0 100 100"><defs><text x="1" y="2">20</text></defs>'
               '<text x="10" y="10" display="none">A</text>'
               '<text x="20" y="20" visibility="hidden">B</text>'
               '<g opacity="0"><text x="30" y="30">C</text></g>'
               '<text x="35" y="35" style="display:none">D</text>'
               '<text x="36" y="36" style="opacity:0.5">E</text>'
               '<text x="40" y="40">OK</text></svg>')
        root = dm.ET.fromstring(svg)
        texts = dm.parse_texts(root, dm.canvas_root([0, 0, 100, 100]))
        self.assertEqual([x["text"] for x in texts], ["E", "OK"])


class MeasurementTests(unittest.TestCase):
    def setUp(self):
        self.svg = make_target()
        self.g = geom(self.svg)
        self.mm = 0.1953125                         # mm per canvas px for the fixture
        specs = dm.build_specs(make_item(), make_meta(), self.svg)
        self.specs = {s["id"]: s for s in specs}

    def test_linear_measures_part_geometry_not_furniture(self):
        part = dm.parse_svg_geometry(self.svg, skip_furniture=True)
        m, how = dm.measure_linear_geometry(self.specs["d_w"], part, self.g, self.mm)
        self.assertTrue(how.startswith("geometry:"))
        self.assertAlmostEqual(m, 20.0, places=6)
        # the same extension/dimension furniture with no part outline cannot pass
        furniture_only = ('<svg viewBox="0 0 200 200"><g class="dims">'
                          '<path class="ext" d="M20 60L20 90M60 60L60 90"/>'
                          '<path class="dim" d="M20 90L60 90"/></g></svg>')
        m_none, _ = dm.measure_linear_geometry(self.specs["d_w"],
                                               dm.parse_svg_geometry(furniture_only, skip_furniture=True),
                                               geom(furniture_only), self.mm)
        self.assertIsNone(m_none)

    def test_linear_wrong_part_span_is_detected(self):
        wide = self.svg.replace('<path d="M20 40H60V100H20Z"/>', '<path d="M20 40H70V100H20Z"/>')
        r = dm.score_item_dimensions(make_item(), make_meta(), self.svg, wide)
        self.assertEqual(r["dim_hit"], 3)
        self.assertNotEqual(r["cons"]["d_w"][0], "pass")

    def test_linear_geometry_requires_part_geometry(self):
        part = dm.parse_svg_geometry(self.svg, skip_furniture=True)
        m, how = dm.measure_linear_geometry(self.specs["d_w"], part, self.g, self.mm)
        self.assertTrue(how.startswith("geometry:"))
        self.assertAlmostEqual(m, 20.0, places=6)
        # moving the part while leaving the dimension furniture unchanged must NOT pass
        moved = dm.perturb_geometry_only(self.svg, frac=0.2)
        p2 = dm.parse_svg_geometry(moved, skip_furniture=True)
        m2, _ = dm.measure_linear_geometry(self.specs["d_w"], p2, geom(moved), self.mm)
        self.assertTrue(m2 is None or abs(m2 - 20.0) > 1.0)

    def test_diameter_leader_measures_circle(self):
        fam, _ = dm.measure_circle_feature(self.specs["d_d"], self.g, self.mm, "diameter")
        self.assertTrue(any(abs(x - 20.0) < 1e-6 for x in fam))

    def test_radius_measures_arc(self):
        r, _ = dm.measure_circle_feature(self.specs["d_r"], self.g, self.mm, "radius")
        self.assertAlmostEqual(r, 8.0, places=6)

    def test_chamfer_and_angle_measurements(self):
        svg = ('<svg viewBox="0 0 200 200" stroke="#000">'
               '<line x1="100" y1="100" x2="100" y2="50"/>'
               '<line x1="100" y1="100" x2="150" y2="100"/></svg>')
        g = geom(svg)
        mm = 0.1953125
        # chamfer edge along 45 degrees, length 20 units = 10 mm -> leg = 10/sqrt(2)
        ch = geom('<svg viewBox="0 0 200 200" stroke="#000">'
                  '<line x1="10" y1="10" x2="30" y2="30"/></svg>')
        sp = {"ref_edge": ((20 * 2.56, 20 * 2.56), (30 * 2.56, 30 * 2.56))}
        leg, how = dm.measure_chamfer(sp, ch, mm)
        # reference midpoint (20,20)*2.56; generated segment midpoint (20,20)*2.56; length 20*sqrt2 units
        self.assertEqual(how, "seg")
        self.assertAlmostEqual(leg, 20 * 2.56 * mm, places=6)
        # angle: 90 degrees between the two rays
        sp_a = {"vertex": (100 * 2.56, 100 * 2.56), "u1": (0.0, -1.0), "u2": (1.0, 0.0)}
        ang, _ = dm.measure_angle(sp_a, g, mm)
        self.assertAlmostEqual(ang, 90.0, places=3)
        # obtuse 120-degree pair: rays along +x and 120 degrees (canvas y-down)
        ob = geom('<svg viewBox="0 0 200 200" stroke="#000">'
                  '<line x1="100" y1="100" x2="160" y2="100"/>'
                  '<line x1="100" y1="100" x2="70" y2="151.9615"/></svg>')
        sp_o = {"vertex": (100 * 2.56, 100 * 2.56), "u1": (1.0, 0.0),
                "u2": (-0.5, math.sqrt(3) / 2)}
        ang_o, _ = dm.measure_angle(sp_o, ob, mm)
        self.assertAlmostEqual(ang_o, 120.0, places=2)


class ScoreTests(unittest.TestCase):
    def _score(self, eval_svg, meta=None, item=None):
        return dm.score_item_dimensions(item or make_item(), meta or make_meta(),
                                        make_target(), eval_svg)

    def test_truth_full_marks(self):
        r = self._score(make_target())
        self.assertEqual((r["n_dims"], r["dim_hit"]), (3, 3))
        self.assertEqual((r["n_labels"], r["label_hit"]), (1, 1))
        self.assertEqual((r["consistency_applicable"], r["consistency_pass"]), (3, 3))
        self.assertFalse(r["parse_error"])

    def test_wrong_circle_keeps_text_hit_but_fails_consistency(self):
        bad = make_target().replace('<circle cx="110" cy="50" r="20"/>',
                                    '<circle cx="110" cy="50" r="24"/>')
        r = self._score(bad)
        self.assertEqual(r["dim_hit"], 3)                  # text untouched
        self.assertEqual(r["cons"][ "d_d"][0], "fail_geom")
        self.assertEqual(r["cons"]["d_w"][0], "pass")
        self.assertEqual(r["cons"]["d_r"][0], "pass")

    def test_changed_digit_fails_hit_and_consistency(self):
        bad = make_target().replace('>20</text>', '>30</text>')
        r = self._score(bad)
        self.assertFalse(r["hits"]["d_w"])
        self.assertEqual(r["cons"]["d_w"][0], "fail_geom")
        self.assertEqual(r["hits"]["d_d"], True)

    def test_moved_text_fails_hit_keeps_consistency(self):
        specs = dm.build_specs(make_item(), make_meta(), make_target())
        dw = next(s for s in specs if s["id"] == "d_w")
        r0 = self._score(dm.perturb_move_text(make_target(), dw))
        self.assertFalse(r0["hits"]["d_w"])
        self.assertEqual(r0["cons"]["d_w"][0], "pass")

    def test_swapped_prefix_fails_hit_keeps_consistency(self):
        r = self._score(make_target().replace("Ø20", "R20"))
        self.assertFalse(r["hits"]["d_d"])
        self.assertEqual(r["cons"]["d_d"][0], "pass")

    def test_deleted_dimension_fails_hit_and_consistency(self):
        specs = dm.build_specs(make_item(), make_meta(), make_target())
        dw = next(s for s in specs if s["id"] == "d_w")
        r = self._score(dm.perturb_delete_dimension(make_target(), dw))
        self.assertFalse(r["hits"]["d_w"])
        self.assertEqual(r["cons"]["d_w"][0], "no_text")

    def test_unparseable_output_counts_all_as_missing(self):
        r = self._score("<svg><unclosed>")
        self.assertTrue(r["parse_error"])
        self.assertEqual(r["dim_hit"], 0)
        self.assertEqual(r["consistency_pass"], 0)
        self.assertEqual(r["consistency_applicable"], 3)
        self.assertEqual(r["consistency_status"].get("no_text"), 3)

    def test_non_numeric_text_is_consistency_na_but_hit_able(self):
        svg = make_target().replace(">R8</text>", ">R TYPICAL</text>")
        meta = make_meta()
        for a in meta["annotations"]:
            if a["id"] == "d_r":
                a["text"] = "R TYPICAL"
        r = dm.score_item_dimensions(make_item(), meta, svg, svg)
        self.assertEqual((r["consistency_applicable"], r["consistency_pass"]), (2, 2))
        self.assertEqual(r["cons"]["d_r"][0], "na")
        self.assertEqual(r["dim_hit"], 3)                  # "R TYPICAL" matches its own reference text

    def test_reference_value_mismatch_is_a_loud_error_not_na(self):
        bad = make_target().replace('>20</text>', '>25</text>')
        with self.assertRaises(ValueError):
            dm.build_specs(make_item(), make_meta(), bad)

    def test_geometry_linear_fails_when_outline_missing(self):
        no_outline = make_target().replace('<path d="M20 40H60V100H20Z"/>', '')
        r = self._score(no_outline)
        self.assertEqual(r["dim_hit"], 3)                  # text/furniture untouched
        self.assertIn(r["cons"]["d_w"][0], ("no_geom", "fail_geom"))

    def test_furniture_without_outer_dims_group_cannot_pass_linear(self):
        svg = make_target().replace('<g class="dims">', '<g>', 1).replace(
            '<path d="M20 40H60V100H20Z"/>', '')
        r = self._score(svg)
        self.assertNotEqual(r["cons"]["d_w"][0], "pass")
        self.assertIn(r["cons"]["d_w"][0], ("no_geom", "fail_geom"))

    def test_wrong_outline_edge_trap_does_not_pass(self):
        svg = make_target().replace('<path d="M20 40H60V100H20Z"/>',
                                    '<path d="M20 40H70V65H20Z"/>')
        r = self._score(svg)
        self.assertEqual(r["dim_hit"], 3)
        self.assertNotEqual(r["cons"]["d_w"][0], "pass")

    def test_role_lookup_does_not_read_other_prefix_number(self):
        ref = make_target().replace('<text x="142" y="46" font-size="10">Ø20</text>',
                                    '<text x="142" y="46" font-size="10">M6 Ø20</text>')
        meta = make_meta()
        for a in meta["annotations"]:
            if a["id"] == "d_d":
                a["text"] = "M6 Ø20"
        ev = ref.replace('<text x="142" y="46" font-size="10">M6 Ø20</text>',
                         '<text x="142" y="46" font-size="10">Ø20 M6</text>').replace(
            '<circle cx="110" cy="50" r="20"/>', '<circle cx="110" cy="50" r="6"/>')
        r = dm.score_item_dimensions(make_item(), meta, ref, ev)
        self.assertNotEqual(r["cons"]["d_d"][0], "pass")

    def test_label_and_dimension_are_global_one_to_one(self):
        ref = make_target().replace('<text x="100" y="180" font-size="10">A</text>',
                                    '<text x="100" y="180" font-size="10">20</text>')
        meta = make_meta()
        for a in meta["annotations"]:
            if a["id"] == "title":
                a["text"] = "20"
        ev = ref.replace('<text x="100" y="180" font-size="10">20</text>', '')
        r = dm.score_item_dimensions(make_item(), meta, ref, ev)
        self.assertTrue(r["hits"]["d_w"])
        self.assertEqual(r["label_hit"], 0)

    def test_baseline_credentials_are_bound(self):
        exp3 = ROOT / "docs/experiments/exp003-dimensioned-baseline/scores.json"
        if exp3.is_file():
            data = dm.verify_baseline_scores(exp3.read_bytes())
            self.assertEqual(data["schema"], "h009-scores-v1")
            with self.assertRaises(SystemExit):
                dm.verify_baseline_scores(exp3.read_bytes() + b"\n")
        with self.assertRaises(SystemExit):
            dm.verify_baseline_scores(b"{}")
        man = ROOT / "docs/experiments/exp004-dimension-metrics/baseline-outputs.json"
        if man.is_file():
            m = dm.verify_baseline_output_manifest(man.read_bytes())
            self.assertEqual(m["n"], 120)
            bad = json.loads(man.read_text(encoding="utf-8"))
            bad["baseline_scores_sha256"] = "0" * 64
            with self.assertRaises(SystemExit):
                dm.verify_baseline_output_manifest(json.dumps(bad).encode())

    def test_break_span_is_consistency_na(self):
        meta = make_meta()
        meta["drawing"] = {"break": {"x_px": [30, 50]}}
        # crop_box [0,0,200,200], viewBox 200 -> px = svg units; the linear span (20..60) crosses [30,50]
        r = self._score(make_target(), meta)
        self.assertEqual(r["cons"]["d_w"][0], "na")
        self.assertEqual((r["consistency_applicable"], r["consistency_pass"]), (2, 2))

    def test_multiline_annotation_all_lines(self):
        svg2 = make_target().replace(
            '<text x="40" y="84" font-size="10" text-anchor="middle">20</text>',
            '<text x="40" y="84" font-size="10" text-anchor="middle">20</text>'
            '<text x="40" y="96" font-size="10" text-anchor="middle">THRU</text>')
        r1 = dm.score_item_dimensions(make_item(), make_meta(), svg2, svg2)
        self.assertTrue(r1["hits"]["d_w"])
        svg3 = svg2.replace('<text x="40" y="96" font-size="10" text-anchor="middle">THRU</text>', '')
        r2 = dm.score_item_dimensions(make_item(), make_meta(), svg2, svg3)
        self.assertFalse(r2["hits"]["d_w"])

    def test_non_finite_path_in_output_is_parse_error(self):
        bad = make_target().replace(
            '<path d="M20 40H60V100H20Z"/>',
            '<path d="M20 40H140V100H20ZA10 10 1e999 0 1 60 60"/>')
        r = self._score(bad)
        self.assertTrue(r["parse_error"])
        self.assertEqual(r["dim_hit"], 0)

    def test_existing_metrics_zero_recalls_when_unrenderable(self):
        gen = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 bad bad">'
               '<text x="1" y="1">20</text></svg>')
        tgt = make_target()
        m = dm._existing_metrics(gen, tgt)
        self.assertIsNone(m["line_f1"])
        self.assertEqual(m["dim_numeric_recall_h006"], 0.0)
        self.assertEqual(m["dim_token_recall_h006"], 0.0)
        self.assertEqual(m["dim_exact_recall"], 0.0)

    def test_malformed_transform_is_parse_error_not_crash(self):
        bad = make_target().replace('viewBox="0 0 200 200"',
                                    'viewBox="0 0 200 200"')
        bad = bad.replace('<g id="view_', '<g transform="translate()" id="view_')             if '<g id="view_' in bad else bad.replace(
                '<g class="visible">', '<g class="visible" transform="translate()">', 1)
        r = self._score(bad)
        self.assertTrue(r["parse_error"])
        self.assertEqual(r["dim_hit"], 0)
        self.assertEqual(r["consistency_applicable"], 3)
        self.assertEqual(r["consistency_pass"], 0)

    def test_defs_text_gives_no_credit(self):
        svg = make_target()
        # move the d_w text into <defs> (same coords) -> not a visible text
        svg = svg.replace('<text x="40" y="84" font-size="10" text-anchor="middle">20</text>', '')
        svg = svg.replace('<g class="visible">',
                          '<defs><text x="40" y="84" font-size="10" text-anchor="middle">20</text></defs>'
                          '<g class="visible">', 1)
        r = self._score(svg)
        self.assertFalse(r["hits"]["d_w"])
        self.assertEqual(r["cons"]["d_w"][0], "no_text")

    def test_label_text_change_misses(self):
        svg = make_target().replace('>A</text>', '>Z</text>')
        r = self._score(svg)
        self.assertEqual((r["n_labels"], r["label_hit"]), (1, 0))

    def test_missing_declared_slot_is_no_value(self):
        # reference "M6 Ø20": declared value 20 is slot 1 (after prefix number 6)
        svg = make_target().replace(
            '<text x="40" y="84" font-size="10" text-anchor="middle">20</text>',
            '<text x="40" y="84" font-size="10" text-anchor="middle">M6 Ø20</text>')
        meta = make_meta()
        for a in meta["annotations"]:
            if a["id"] == "d_w":
                a["text"] = "M6 Ø20"
        specs = dm.build_specs(make_item(), meta, svg)
        dw = next(s for s in specs if s["id"] == "d_w")
        self.assertEqual((dw["value_line"], dw["value_index"]), (0, 1))
        # evaluated text keeps only "M6" -> slot 1 missing -> fail, not pass
        bad = svg.replace("M6 Ø20</text>", "M6</text>")
        r = dm.score_item_dimensions(make_item(), meta, svg, bad, specs=specs)
        self.assertEqual(r["cons"]["d_w"][0], "no_value")

    def test_baseline_output_manifest_is_verified(self):
        man = {"svg_sha256": {"x": dm.ms.sha256_bytes(b"<svg/>")}}
        dm.verify_baseline_output("x", b"<svg/>", man)
        with self.assertRaises(SystemExit):
            dm.verify_baseline_output("x", b"<svg />", man)
        with self.assertRaises(SystemExit):
            dm.verify_baseline_output("y", b"<svg/>", man)

    def test_target_hash_is_verified(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "t.svg").write_text(make_target(), encoding="utf-8")
            it = dict(make_item(), target_file="t.svg",
                      target_sha256=dm.ms.sha256_bytes(make_target().encode()))
            self.assertEqual(dm.read_target(d, it), make_target())
            (d / "t.svg").write_text(make_target() + " ", encoding="utf-8")
            with self.assertRaises(SystemExit):
                dm.read_target(d, it)

    def test_perturbation_gate_is_loud(self):
        ok_table = {k: {"passed": True, "reasons": []} for k in
                    ("change_digit", "move_text", "swap_prefix", "delete_dimension", "scale_change")}
        dm._gate_perturbations(ok_table)
        bad = dict(ok_table)
        bad["scale_change"] = {"passed": False, "reasons": ["nope"]}
        with self.assertRaises(SystemExit):
            dm._gate_perturbations(bad)
        missing = dict(ok_table)
        del missing["move_text"]
        with self.assertRaises(SystemExit):
            dm._gate_perturbations(missing)

    def test_atomic_write_preserves_old_file_on_serialization_error(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "x.json"
            dm._write_json_atomic(out, {"a": 1})
            before = out.read_text(encoding="utf-8")
            self.assertEqual(json.loads(before), {"a": 1})
            with self.assertRaises((TypeError, ValueError)):
                dm._write_json_atomic(out, {"bad": float("nan")})
            self.assertEqual(out.read_text(encoding="utf-8"), before)
            self.assertEqual([p.name for p in Path(td).iterdir()], ["x.json"])

    def test_one_moved_text_cannot_be_borrowed_by_two_reference_annotations(self):
        lines = [{"text": "20", "canon": dm.canon_fields("20"), "label_key": dm.label_key("20"),
                  "cx": 100.0, "cy": 100.0, "fs_canvas": 10.0}]
        specs = [{"kind": "linear", "id": "a", "value_line": 0, "value_index": 0,
                  "lines": lines}, {"kind": "linear", "id": "b", "value_line": 0,
                                    "value_index": 0, "lines": lines}]
        eval_texts = [{"text": "20", "canon": dm.canon_fields("20"), "label_key": dm.label_key("20"),
                       "cx": 900.0, "cy": 900.0, "fs_canvas": 10.0}]
        res = dm.assign_values(specs, eval_texts, {})
        self.assertEqual(sorted(v[1] for v in res.values()), ["no_text", "ok"])

    def test_aggregate_counts(self):
        row_a = dm.row_summary(self._score(make_target()))
        row_b = dm.row_summary(self._score("<bad"))
        agg = dm.aggregate_rows([row_a, row_b])
        self.assertEqual((agg["n_dims"], agg["dim_hit"]), (6, 3))
        self.assertEqual(agg["dim_hit_rate"], 0.5)
        self.assertEqual((agg["consistency_applicable"], agg["consistency_pass"]), (6, 3))
        self.assertEqual(agg["parse_error_items"], 1)


class PerturbTests(unittest.TestCase):
    def setUp(self):
        self.svg = make_target()
        self.specs = {s["id"]: s for s in dm.build_specs(make_item(), make_meta(), self.svg)}

    def test_change_digit_changes_value_beyond_tolerance(self):
        ps = dm.perturb_change_digit(self.svg, self.specs["d_w"])
        g = geom(ps)
        texts = dm.parse_texts(g["root"], g["rm"])
        self.assertIn(22.0, [n for t in texts for n in t["canon"][0]])

    def test_change_digit_skips_count_prefix(self):
        svg = make_target().replace('>Ø20</text>', '>2X Ø20</text>')
        meta = make_meta()
        for a in meta["annotations"]:
            if a["id"] == "d_d":
                a["text"] = "2X Ø20"
        specs = dm.build_specs(make_item(), meta, svg)
        dd = next(s for s in specs if s["id"] == "d_d")
        ps = dm.perturb_change_digit(svg, dd)
        self.assertIn("2X Ø22", ps)
        self.assertNotIn("3X", ps)

    def test_move_text_beyond_tolerance(self):
        ps = dm.perturb_move_text(self.svg, self.specs["d_w"])
        r = dm.score_item_dimensions(make_item(), make_meta(), self.svg, ps)
        self.assertFalse(r["hits"]["d_w"])
        self.assertEqual(r["cons"]["d_w"][0], "pass")

    def test_swap_prefix(self):
        ps = dm.perturb_swap_prefix(self.svg, self.specs["d_d"])
        self.assertIn("R20", ps)
        svg_r = self.svg.replace("Ø20", "R20")
        sheet = dm.build_specs(make_item(), make_meta(), svg_r)
        ps2 = dm.perturb_swap_prefix(svg_r, next(s for s in sheet if s["id"] == "d_d"))
        self.assertIn("Ø20", ps2)

    def test_delete_dimension(self):
        ps = dm.perturb_delete_dimension(self.svg, self.specs["d_w"])
        self.assertNotIn('id="d_w"', ps)

    def test_geometry_only_keeps_dims(self):
        ps = dm.perturb_geometry_only(self.svg, frac=0.2)
        root = dm.ET.fromstring(ps)
        g = [x for x in root.iter(dm.NS + "g") if x.get("id") == "d_w"][0]
        self.assertEqual(g.find(dm.NS + "text").get("x"), "40")   # text untouched
        moved = [x for x in root.iter(dm.NS + "g") if x.get("transform")]
        self.assertEqual(len(moved), 1)
        self.assertTrue(moved[0].get("transform").startswith("translate(40"))


class Exp002Tests(unittest.TestCase):
    def test_linear_and_diameter_consistency(self):
        meta = {
            "part": "mini", "scale": 1.0,
            "views": [{"id": "top", "bbox_sheet_mm": [10, 10, 40, 40],
                       "bbox_model_mm": [-15, -15, 15, 15]}],
            "dimensions": [
                {"id": "w", "type": "linear", "value_mm": 30.0,
                 "p1": [10.0, 20.0], "p2": [40.0, 20.0], "view": "top"},
                {"id": "d", "type": "diameter", "value_mm": 12.0,
                 "p1": [31.0, 25.0], "p2": None, "view": "top",
                 "linked": {"kind": "circle", "center_model_mm": [0.0, 0.0]}},
            ],
        }
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 420 297">'
               '<g id="dimension" fill="none" stroke="#000">'
               '<line x1="10" y1="15" x2="10" y2="25"/>'
               '<line x1="40" y1="15" x2="40" y2="25"/>'
               '<line x1="10" y1="20" x2="40" y2="20"/>'
               '</g><g id="outline"><circle cx="25" cy="25" r="6"/>'
               '<path d="M10 10H40V30H10Z"/></g></svg>')
        ok, total, by_type = dm.score_exp002_drawing(meta, svg)
        self.assertEqual((ok, total), (2, 2))
        self.assertEqual(dict(by_type), {"linear": 1, "diameter": 1})
        # wrong value must fail
        meta["dimensions"][0]["value_mm"] = 31.0
        ok2, total2, _ = dm.score_exp002_drawing(meta, svg)
        self.assertEqual((ok2, total2), (1, 2))


    def test_portrait_viewbox_uses_max_dimension(self):
        meta = {"part": "portrait", "scale": 1.0, "views": [],
                "dimensions": [{"id": "w", "type": "linear", "value_mm": 30.0,
                                "p1": [10.0, 20.0], "p2": [40.0, 20.0], "view": "top"}]}
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 297 420">'
               '<g id="dimension" fill="none" stroke="#000"><line x1="10" y1="15" x2="10" y2="25"/>'
               '<line x1="40" y1="15" x2="40" y2="25"/>'
               '<line x1="10" y1="20" x2="40" y2="20"/></g>'
               '<g id="outline"><path d="M10 10H40V30H10Z"/></g></svg>')
        ok, total, _ = dm.score_exp002_drawing(meta, svg)
        self.assertEqual((ok, total), (1, 1))


    def test_diameter_rejects_furniture_circle_and_tip_mismatch(self):
        meta = {"part": "mini", "scale": 1.0,
                "views": [{"id": "top", "bbox_sheet_mm": [0, 0, 80, 80],
                           "bbox_model_mm": [0, 0, 80, 80]}],
                "dimensions": [{"id": "d", "type": "diameter", "value_mm": 12.0,
                                "p1": [31.0, 25.0], "p2": None, "view": "top",
                                "linked": {"kind": "circle", "center_model_mm": [25.0, 55.0]}}]}
        base = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 80">{}</svg>'
        furniture = base.format('<g id="dimension" fill="none" stroke="#000">'
                                '<circle cx="25" cy="25" r="6"/></g>')
        self.assertEqual(dm.score_exp002_drawing(meta, furniture)[0], 0)
        mismatched = base.format('<g id="outline" fill="none" stroke="#000">'
                                 '<circle cx="32" cy="25" r="6"/></g>')
        self.assertEqual(dm.score_exp002_drawing(meta, mismatched)[0], 0)

    def test_exp002_bundle_loader_reads_svg_json(self):
        import types
        src = ROOT / "docs/experiments/exp004-dimension-metrics/fixtures/exp002_synth"
        bundle = ROOT / "docs/experiments/exp004-dimension-metrics/fixtures/exp002_synth_svgs.json"
        if not (src.is_dir() and bundle.is_file()):
            self.skipTest("exp002 fixtures not present")
        with tempfile.TemporaryDirectory() as td:
            for jp in sorted(src.glob("*.json")):
                (Path(td) / jp.name).write_text(jp.read_text(encoding="utf-8"), encoding="utf-8")
            res = dm.mode_exp002(types.SimpleNamespace(synth_dir=td, synth_bundle=str(bundle)))
            self.assertEqual((res["n_parts"], res["n_dims"], res["pass"]), (10, 73, 73))


class ConstantsTests(unittest.TestCase):
    def test_frozen_constants(self):
        self.assertEqual(dm.FROZEN_ITEMS_SHA256,
                         "f620834a5e6b42c26f9f8e5d5037a3145f8ca70219db16774de75f919b9fce14")
        self.assertEqual((dm.POS_TEXT_MULT, dm.POS_MIN_PX), (2.0, 8.0))
        self.assertEqual((dm.LEN_REL_TOL, dm.LEN_ABS_CANVAS_PX), (0.02, 1.0))
        self.assertEqual((dm.ANGLE_REL_TOL, dm.ANGLE_ABS_DEG), (0.02, 0.5))
        self.assertEqual(dm.DIMENSION_KINDS,
                         ("linear", "aligned", "diameter", "radius", "fillet", "angle", "chamfer"))
        self.assertEqual(dm.EXTRA_KINDS, ("label",))
        self.assertEqual(dm.FROZEN_TRUTH["n_dims"], 393)
        self.assertEqual(dm.FROZEN_TRUTH["consistency_applicable"], 389)
        self.assertEqual((dm.EXP002_PARTS, dm.EXP002_DIMS), (10, 73))
        self.assertEqual(dm.EXP002_BY_TYPE, {"linear": 60, "diameter": 13})
        self.assertEqual((dm.TEXT_CHAR_W, dm.TEXT_CENTER_Y), (0.58, 0.35))
        self.assertEqual((dm.VALUE_MATCH_REL, dm.VALUE_MATCH_ABS), (1e-4, 1e-6))
        self.assertIn("value_match_rule", dm.FROZEN_RULES)
        self.assertEqual(dm.FROZEN_RULES["text_estimate"],
                         {"char_width_em": 0.58, "centre_above_baseline_em": 0.35})

    def test_subset_hash_matches_exp003_receipt(self):
        p = ROOT / "docs/experiments/exp003-dimensioned-baseline/freeze-receipt.json"
        if not p.is_file():
            self.skipTest("exp003 receipt not present")
        receipt = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(receipt["verification"]["items_jsonl_sha256"], dm.FROZEN_ITEMS_SHA256)


if __name__ == "__main__":
    unittest.main(verbosity=2)
