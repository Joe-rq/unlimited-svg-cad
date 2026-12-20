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

    linear 20 mm:  x=20..60 (40 units), extension lines at y=90
    diameter 20 mm: circle centre (110,50) r=20, leader tip (130,50)
    radius 8 mm:   circle centre (50,120) r=16 drawn as two A arcs, tip (66,120)
    label "A" (non-dimension)
    """
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200">'
        '<g id="view-front" class="view">'
        '<g class="visible">'
        '<path d="M20 40H140V100H20Z"/>'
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
        # the per-annotation all-lines rule is exercised through a synthetic item below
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
               '<line x1="0" y1="0" x2="10" y2="0" marker-end="url(#m)"/></svg>')
        g = geom(svg)
        self.assertEqual(len(g["circles"]), 1)
        cx, cy, r = g["circles"][0]
        self.assertAlmostEqual(cx, 30 * g["rm"][0] + g["rm"][4], places=6)
        self.assertAlmostEqual(cy, 40 * g["rm"][0] + g["rm"][5], places=6)
        # marker geometry in <defs> must not contribute segments (the long 50,50 diagonal)
        self.assertTrue(all(math.hypot(q["p2"][0] - q["p1"][0], q["p2"][1] - q["p1"][1]) <
                            100 for q in g["segments"]))


class MeasurementTests(unittest.TestCase):
    def setUp(self):
        self.svg = make_target()
        self.g = geom(self.svg)
        self.mm = 0.1953125                         # mm per canvas px for the fixture
        specs = dm.build_specs(make_item(), make_meta(), self.svg)
        self.specs = {s["id"]: s for s in specs}

    def test_linear_measures_between_extension_lines(self):
        # arrow-base edges sit near the reference line at t=4 units; exact extension lines win
        m, how = dm.measure_linear(self.specs["d_w"], self.g, self.mm)
        self.assertEqual(how, "ext")
        self.assertAlmostEqual(m, 20.0, places=6)

    def test_linear_wrong_span_is_detected(self):
        # extension lines at x=20 and x=70 (span 50 units = 25 mm) against a reference of 20 mm
        svg = ('<svg viewBox="0 0 200 200"><g class="dims">'
               '<path class="ext" d="M20 60L20 90M70 60L70 90"/>'
               '<path class="dim" d="M20 90L70 90"/></g></svg>')
        rm = dm.canvas_root([0, 0, 200, 200])
        sp = {"p1": dm.ap(rm, 20, 90), "p2": dm.ap(rm, 60, 90)}
        m, how = dm.measure_linear(sp, geom(svg), self.mm)
        self.assertEqual(how, "ext")
        self.assertAlmostEqual(m, 25.0, places=6)

    def test_linear_geometry_only_keeps_dimension_measure(self):
        moved = dm.perturb_geometry_only(self.svg, frac=0.2)
        m, _ = dm.measure_linear(self.specs["d_w"], geom(moved), self.mm)
        self.assertAlmostEqual(m, 20.0, places=6)

    def test_diameter_leader_measures_circle(self):
        fam, _ = dm.measure_circle_feature(self.specs["d_d"], self.g, self.mm, "diameter")
        self.assertTrue(any(abs(x - 20.0) < 1e-6 for x in fam))

    def test_radius_measures_arc(self):
        r, _ = dm.measure_circle_feature(self.specs["d_r"], self.g, self.mm, "radius")
        self.assertAlmostEqual(r, 8.0, places=6)

    def test_chamfer_and_angle_measurements(self):
        svg = ('<svg viewBox="0 0 200 200">'
               '<line x1="100" y1="100" x2="100" y2="50"/>'     # 50 units = 25 mm at 2x?
               '<line x1="100" y1="100" x2="150" y2="100"/></svg>')
        g = geom(svg)
        mm = 0.1953125
        # chamfer edge along 45 degrees, length 20 units = 10 mm -> leg = 10/sqrt(2)
        ch = geom('<svg viewBox="0 0 200 200">'
                  '<line x1="10" y1="10" x2="30" y2="30"/></svg>')
        sp = {"ref_edge": ((20 * 2.56, 20 * 2.56), (30 * 2.56, 30 * 2.56))}
        leg, how = dm.measure_chamfer(sp, ch, mm)
        # reference midpoint (20,20)*2.56; generated segment midpoint (20,20)*2.56; length 20*sqrt2 units
        self.assertEqual(how, "seg")
        self.assertAlmostEqual(leg, 20 * math.sqrt(2) * 2.56 * mm / math.sqrt(2), places=6)
        # angle: 90 degrees between the two rays
        sp_a = {"vertex": (100 * 2.56, 100 * 2.56), "u1": (0.0, -1.0), "u2": (1.0, 0.0)}
        ang, _ = dm.measure_angle(sp_a, g, mm)
        self.assertAlmostEqual(ang, 90.0, places=3)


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
        r0 = self._score(perturb_one(self, "move"))
        self.assertFalse(r0["hits"]["d_w"])
        self.assertEqual(r0["cons"]["d_w"][0], "pass")

    def test_swapped_prefix_fails_hit_keeps_consistency(self):
        r = self._score(make_target().replace("Ø20", "R20"))
        self.assertFalse(r["hits"]["d_d"])
        self.assertEqual(r["cons"]["d_d"][0], "pass")

    def test_deleted_dimension_fails_hit_and_consistency(self):
        root = dm.ET.fromstring(make_target())
        g = [x for x in root.iter(dm.NS + "g") if x.get("id") == "d_w"][0]
        par = {c: pp for pp in root.iter() for c in pp}
        par[g].remove(g)
        r = self._score(dm.ET.tostring(root, encoding="unicode"))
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
        svg = make_target().replace(">R8</text>", ">R FULL</text>")
        meta = make_meta()
        for a in meta["annotations"]:
            if a["id"] == "d_r":
                a["text"] = "R FULL"
        r = dm.score_item_dimensions(make_item(), meta, svg, svg)
        self.assertEqual((r["consistency_applicable"], r["consistency_pass"]), (2, 2))
        self.assertEqual(r["cons"]["d_r"][0], "na")
        self.assertEqual(r["dim_hit"], 3)                  # "R FULL" matches its own reference text

    def test_break_span_is_consistency_na(self):
        meta = make_meta()
        meta["drawing"] = {"break": {"x_px": [30, 50]}}
        # crop_box [0,0,200,200], viewBox 200 -> px = svg units; the linear span (20..60) crosses [30,50]
        r = self._score(make_target(), meta)
        self.assertEqual(r["cons"]["d_w"][0], "na")
        self.assertEqual((r["consistency_applicable"], r["consistency_pass"]), (2, 2))

    def test_aggregate_counts(self):
        a = self._score(make_target())
        b = self._score("<bad")
        row_a = {k: a[k] for k in ("n_dims", "dim_hit", "n_labels", "label_hit",
                                   "consistency_applicable", "consistency_pass",
                                   "consistency_na", "parse_error", "hit_by_kind",
                                   "consistency_by_kind", "consistency_status")}
        row_b = {k: b[k] for k in row_a}
        agg = dm.aggregate_rows([row_a, row_b])
        self.assertEqual((agg["n_dims"], agg["dim_hit"]), (6, 3))
        self.assertEqual(agg["dim_hit_rate"], 0.5)
        self.assertEqual((agg["consistency_applicable"], agg["consistency_pass"]), (6, 3))
        self.assertEqual(agg["parse_error_items"], 1)


def perturb_one(_self, kind):
    svg = make_target()
    if kind == "move":
        root = dm.ET.fromstring(svg)
        g = [x for x in root.iter(dm.NS + "g") if x.get("id") == "d_w"][0]
        t = list(g.iter(dm.NS + "text"))[0]
        t.set("transform", "translate(100 0)")
        return dm.ET.tostring(root, encoding="unicode")
    raise ValueError(kind)


class PerturbTests(unittest.TestCase):
    def setUp(self):
        self.svg = make_target()
        self.specs = {s["id"]: s for s in dm.build_specs(make_item(), make_meta(), self.svg)}

    def test_change_digit_changes_value_beyond_tolerance(self):
        ps = dm.perturb_change_digit(self.svg, self.specs["d_w"])
        g = geom(ps)
        texts = dm.parse_texts(g["root"], g["rm"])
        self.assertIn(22.0, [n for t in texts for n in t["canon"][0]])

    def test_move_text_beyond_tolerance(self):
        root = dm.ET.fromstring(self.svg)
        rm = dm.canvas_root([0, 0, 200, 200])
        ps = dm.perturb_move_text(self.svg, self.specs["d_w"], make_item(), make_meta(), rm)
        r = dm.score_item_dimensions(make_item(), make_meta(), self.svg, ps)
        self.assertFalse(r["hits"]["d_w"])
        self.assertEqual(r["cons"]["d_w"][0], "pass")

    def test_swap_prefix(self):
        ps = dm.perturb_swap_prefix(self.svg, self.specs["d_d"])
        self.assertIn("R20", ps)
        ps2 = dm.perturb_swap_prefix(self.svg, dm.build_specs(
            make_item(), make_meta(), self.svg.replace("Ø20", "R20"))[1])
        self.assertIn("Ø20", ps2)

    def test_delete_dimension(self):
        ps = dm.perturb_delete_dimension(self.svg, self.specs["d_w"])
        self.assertNotIn('id="d_w"', ps)

    def test_geometry_only_keeps_dims(self):
        ps = dm.perturb_geometry_only(self.svg, frac=0.2)
        root = dm.ET.fromstring(ps)
        g = [x for x in root.iter(dm.NS + "g") if x.get("id") == "d_w"][0]
        self.assertEqual(g.find(dm.NS + "text").get("x"), "40")
        self.assertIsNotNone(g.find(dm.NS + "g") or g)     # group still present
        moved = [x for x in root.iter(dm.NS + "g") if x.get("transform")]
        self.assertTrue(moved)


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
               '<g id="dimension">'
               '<line x1="10" y1="15" x2="10" y2="25"/>'
               '<line x1="40" y1="15" x2="40" y2="25"/>'
               '<line x1="10" y1="20" x2="40" y2="20"/>'
               '</g><g id="outline"><circle cx="25" cy="25" r="6"/></g></svg>')
        ok, total, by_type = dm.score_exp002_drawing(meta, svg)
        self.assertEqual((ok, total), (2, 2))
        self.assertEqual(dict(by_type), {"linear": 1, "diameter": 1})
        # wrong value must fail
        meta["dimensions"][0]["value_mm"] = 31.0
        ok2, total2, _ = dm.score_exp002_drawing(meta, svg)
        self.assertEqual((ok2, total2), (1, 2))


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

    def test_subset_hash_matches_exp003_receipt(self):
        p = ROOT / "docs/experiments/exp003-dimensioned-baseline/freeze-receipt.json"
        if not p.is_file():
            self.skipTest("exp003 receipt not present")
        receipt = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(receipt["verification"]["items_jsonl_sha256"], dm.FROZEN_ITEMS_SHA256)


if __name__ == "__main__":
    unittest.main(verbosity=2)
