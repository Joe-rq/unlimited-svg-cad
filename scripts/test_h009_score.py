#!/usr/bin/env python3
"""Regression tests for scripts/h009_score.py (#32).

A synthetic target with known geometry and two dimension texts (160, 80); the input PNG is
rendered from it. The truth plays the model, then known perturbations are scored.

Run: DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib uv run --no-project --with numpy --with scipy \\
         python scripts/test_h009_score.py
"""
import hashlib
import itertools
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import h009_score as sc  # noqa: E402

STYLE = ("<style>.visible{fill:none;stroke:#000;stroke-width:2}.dim{fill:none;stroke:#000;"
         "stroke-width:1}.text{font-family:sans-serif;font-size:14px}</style>")


def target(text_w="160", text_h="80"):
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 150">'
        f'{STYLE}<g id="view-A"><path class="visible" d="M20 60H180V140H20Z"/>'
        '<g id="d_w"><path class="dim" d="M20 30H180"/>'
        f'<text class="text" x="100" y="26" text-anchor="middle">{text_w}</text></g>'
        '<g id="d_h"><path class="dim" d="M188 60V140"/>'
        f'<text class="text" x="196" y="100">{text_h}</text></g></g></svg>'
    )


def png_of(svg, w=200, h=150):
    import cairosvg
    return cairosvg.svg2png(bytestring=svg.encode(), output_width=w, output_height=h,
                            background_color="white")


class ScoreItemTests(unittest.TestCase):
    def setUp(self):
        self.t = target()
        self.png = png_of(self.t)

    def score(self, gen, tgt=None):
        return sc.score_item(gen, tgt or self.t, self.png, (200, 150))

    def test_truth_scores_full_marks(self):
        row = self.score(self.t)
        self.assertTrue(row["renderable"] and row["xml_valid"] and row["svg_present"])
        self.assertGreaterEqual(row["line_f1"], 0.99)
        self.assertEqual(row["numeric_recall"], 1.0)
        self.assertEqual(row["exact_text_recall"], 1.0)
        self.assertTrue(row["text_present"])
        self.assertGreaterEqual(row["geom_f1"], 0.99)
        self.assertGreaterEqual(row["f1_vs_input"], 0.99)
        self.assertEqual(row["n_text"], 2)

    def test_unrenderable_output_counts_as_zero_in_aggregates(self):
        row = self.score("<svg><path d='M0 0'")
        self.assertTrue(row["svg_present"])
        self.assertFalse(row["renderable"])
        self.assertIsNone(row["line_f1"])
        self.assertFalse(row["text_present"])
        self.assertEqual(row["numeric_recall"], 0.0)          # reference is non-empty
        s = sc.summarize([dict(row, family="f", upscale=2.0, projection="third", view_kind=None,
                               gt_gt_f1=1.0, generated_tokens=None, hit_token_limit=None,
                               generation_seconds=None)])
        self.assertEqual(s["n"], 1)
        self.assertEqual(s["line_f1_all_mean"], 0.0)
        self.assertIsNone(s["line_f1_renderable_mean"])
        self.assertEqual(s["renderable_rate"], 0.0)

    def test_missing_output(self):
        row = self.score(None)
        self.assertFalse(row["svg_present"])
        self.assertIsNone(row["line_f1"])
        s = sc.summarize([dict(row, family="f", upscale=2.0, projection=None, view_kind=None,
                               gt_gt_f1=None)])
        self.assertEqual(s["missing_outputs"], 1)
        self.assertEqual(sc.decide({"L1": dict(s, line_f1_all_mean=0.95, numeric_recall_mean=0.99)})["verdict"],
                         "uncertain")                         # 0 scored < the minimum

    def test_geometry_without_dimensions(self):
        row = self.score(sc.perturb(self.t, "drop_dimensions"))
        self.assertLess(row["line_f1"], self.score(self.t)["line_f1"] - 0.02)
        self.assertEqual(row["numeric_recall"], 0.0)
        self.assertGreater(row["geom_f1"], row["line_f1"])    # dropping the truth's text closes part of the gap
        self.assertLess(row["geom_f1"], 0.99)                 # but its dimension lines are still missing

    def test_line_f1_is_blind_to_dimension_values(self):
        """Same drawing, wrong numbers: F1 barely moves — hence the text metrics."""
        good, typo = self.score(self.t), self.score(target("161", "81"))
        self.assertLess(abs(typo["line_f1"] - good["line_f1"]), 0.02)
        self.assertEqual(typo["numeric_recall"], 0.0)
        self.assertEqual(typo["exact_text_recall"], 0.0)

    def test_shifted_output_loses_f1(self):
        row = self.score(sc.perturb(self.t, "shift"))
        self.assertLess(row["line_f1"], 0.95)
        self.assertGreaterEqual(row["numeric_recall"], 0.999)  # text is still all there

    def test_perturb_rejects_unknown_kind(self):
        with self.assertRaises(ValueError):
            sc.perturb(self.t, "bogus")

    def test_text_removed_but_lines_kept(self):
        row = self.score(sc.perturb(self.t, "drop_text"))
        self.assertFalse(row["text_present"])
        self.assertEqual(row["numeric_recall"], 0.0)
        self.assertLessEqual(row["line_f1"], self.score(self.t)["line_f1"])
        self.assertGreaterEqual(row["geom_f1"], 0.99)         # geometry and dimension lines intact


class UnrenderableRecallTests(unittest.TestCase):
    def test_xml_valid_but_unrenderable_output_gets_zero_recall(self):
        """README: 'unrenderable = 0' applies to B as well as A — an XML-valid SVG that cairo
        cannot draw keeps no text hits."""
        t = target()
        bad = t.replace('viewBox="0 0 200 150"', 'viewBox="0 0 bad bad"')
        png = png_of(t)
        row = sc.score_item(bad, t, png, (200, 150))
        self.assertTrue(row["xml_valid"])
        self.assertFalse(row["renderable"])
        self.assertEqual(row["dim_numeric_recall"], 0.0)
        self.assertEqual(row["dim_token_recall"], 0.0)
        self.assertEqual(row["dim_exact_recall"], 0.0)
        self.assertEqual(row["numeric_recall"], 0.0)
        self.assertEqual(row["exact_text_recall"], 0.0)
        good = sc.score_item(t, t, png, (200, 150))
        self.assertEqual(good["dim_numeric_recall"], 1.0)


class ItemHashTests(unittest.TestCase):
    def test_subset_files_must_match_the_frozen_item_hashes(self):
        it = {"item_id": "x", "input_sha256": hashlib.sha256(b"png").hexdigest(),
              "target_sha256": hashlib.sha256(b"<svg/>").hexdigest()}
        sc.check_item_hashes(it, b"<svg/>", b"png")
        with self.assertRaises(SystemExit):
            sc.check_item_hashes(it, b"<svg/>x", b"png")
        with self.assertRaises(SystemExit):
            sc.check_item_hashes(it, b"<svg/>", b"pngx")

    def test_frozen_constants_are_the_documented_ones(self):
        self.assertEqual(sc.FROZEN_ITEMS_SHA256,
                         "f620834a5e6b42c26f9f8e5d5037a3145f8ca70219db16774de75f919b9fce14")
        self.assertIn((100, 20), sc.ALLOWED_PLANS)
        self.assertIn((60, 12), sc.ALLOWED_PLANS)
        self.assertEqual(len(sc.ALLOWED_PLANS), 2)

    def test_plan_from_env_limits(self):
        self.assertEqual(sc.plan_from_limits({"L1": 0, "L2": 0}), (100, 20))
        self.assertEqual(sc.plan_from_limits({"L1": 60, "L2": 12}), (60, 12))
        for bad in ({}, {"L1": 100}, {"L1": -1, "L2": 0}, {"L1": "x", "L2": 0}, None):
            with self.assertRaises(SystemExit):
                sc.plan_from_limits(bad)

    def test_only_the_frozen_plans_are_accepted(self):
        counts = {"smoke": 3, "L1": 100, "L2": 20}
        sc.check_plans({"L1", "L2"}, 100, 20, counts)
        sc.check_plans({"L1", "L2"}, 60, 12, counts)
        sc.check_plans({"L1"}, 60, 20, counts)           # L1-only reduced run keeps L2 default
        sc.check_plans({"smoke"}, 100, 20, counts)
        sc.check_plans({"L2"}, 60, 12, counts)           # L2-only reduced run is the same pair
        for want, l1, l2 in (({"L1", "L2"}, 60, 20), ({"L1", "L2"}, 100, 12), ({"L1"}, 70, 20),
                             ({"L2"}, 100, 19), ({"L1"}, 0, 20), ({"L1"}, 101, 20)):
            with self.assertRaises(SystemExit, msg=(want, l1, l2)):
                sc.check_plans(want, l1, l2, counts)


class DimensionReferenceTests(unittest.TestCase):
    """The main reading looks at dimension texts only; titles and section marks are diagnostics.
    DraftForge spells dimension groups three ways (d_<param>, dN, dN_<param>) and keeps reference
    dimensions in r_<param>."""

    TITLED = target().replace("</g></svg>", '<g id="title_front"><text class="text" x="20" y="12">'
                              'DETAIL 2</text></g><g id="d7"><text class="text" x="150" y="50">25</text>'
                              '</g><g id="d3_t"><text class="text" x="150" y="60">12</text></g>'
                              '<g id="r_w"><text class="text" x="150" y="70">(160)</text></g>'
                              '<g id="cut_front"><text class="text" x="150" y="80">A</text></g>'
                              '</g></svg>')

    def test_dimension_pieces_cover_every_spelling_and_skip_the_rest(self):
        self.assertEqual(sc.dimension_pieces(self.TITLED), ["160", "80", "25", "12", "(160)"])
        self.assertEqual(sc.dimension_pieces(target()), ["160", "80"])
        for not_dimension in ("title_x", "cut_x", "sheet_text", "view-A", "drawing", "dx", "d", "rd_"):
            self.assertIsNone(sc.DIMENSION_ID.match(not_dimension), not_dimension)
        for dimension in ("d_w", "d7", "d3_t", "r_w"):
            self.assertIsNotNone(sc.DIMENSION_ID.match(dimension), dimension)
        self.assertEqual(sc.dimension_pieces("<svg><text>x</text></svg>"), [])     # no namespace
        self.assertEqual(sc.dimension_pieces("<svg><path"), [])

    def test_main_recall_reads_zero_when_every_dimension_is_missing(self):
        """Remove all dimension groups: the dimension-only recall is zero even though the title's
        standalone digit '2' (and the section letter) keep the all-text diagnostics above zero."""
        png = png_of(self.TITLED)
        row = sc.score_item(sc.perturb(self.TITLED, "drop_dimensions"), self.TITLED, png, (200, 150))
        self.assertEqual(row["dim_numeric_recall"], 0.0)
        self.assertEqual(row["dim_exact_recall"], 0.0)
        self.assertEqual(row["ref_dim_numeric_unique"], 4)
        self.assertGreater(row["numeric_recall"], 0.0)          # "2" of "DETAIL 2" is still matched
        whole = sc.score_item(self.TITLED, self.TITLED, png, (200, 150))
        self.assertEqual(whole["dim_numeric_recall"], 1.0)
        self.assertEqual(whole["dim_exact_recall"], 1.0)

    def test_view_without_dimension_text_has_no_main_recall(self):
        plain = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 50 50">' \
                '<g id="view-A"><path d="M5 5H45V45H5Z"/></g></svg>'
        row = sc.score_item(plain, plain, png_of(plain, 50, 50), (50, 50))
        self.assertIsNone(row["dim_numeric_recall"])
        self.assertIsNone(row["dim_exact_recall"])
        self.assertGreaterEqual(row["line_f1"], 0.99)


class PlanItemsTests(unittest.TestCase):
    def items(self):
        return ([{"item_id": f"L1-{i}", "layer": "L1"} for i in range(100)]
                + [{"item_id": f"L2-{i}", "layer": "L2"} for i in range(20)]
                + [{"item_id": f"s-{i}", "layer": "smoke"} for i in range(3)])

    def test_full_plan_keeps_every_item_of_the_wanted_layers(self):
        got = sc.plan_items(self.items(), {"L1", "L2"}, {"L1": 100, "L2": 20, "smoke": 3})
        self.assertEqual([r["item_id"] for r in got],
                         [f"L1-{i}" for i in range(100)] + [f"L2-{i}" for i in range(20)])

    def test_reduced_plan_scores_only_the_first_n_in_frozen_order(self):
        got = sc.plan_items(self.items(), {"L1", "L2"}, {"L1": 60, "L2": 12})
        self.assertEqual(len(got), 72)
        self.assertEqual(got[0]["item_id"], "L1-0")
        self.assertEqual(got[59]["item_id"], "L1-59")
        self.assertEqual(got[60]["item_id"], "L2-0")
        self.assertEqual(got[-1]["item_id"], "L2-11")
        self.assertNotIn("L1-60", [r["item_id"] for r in got])   # never counted as a missing output

    def test_out_of_range_plans_raise(self):
        for plan in (0, -1, 101):
            with self.assertRaises(SystemExit):
                sc.plan_items(self.items(), {"L1"}, {"L1": plan})


class LoadDiagTests(unittest.TestCase):
    def test_corrupt_wrong_shape_or_other_input_is_discarded(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "a.json").write_text('{"input_sha256": "x", "generated_tokens": 5, '
                                      '"generation_seconds": 1.5, "hit_token_limit": false}')
            got = sc.load_diag(d, "a", "x")
            self.assertEqual(got["generated_tokens"], 5)
            self.assertEqual(sc.load_diag(d, "a", "y"), {})            # sidecar belongs to another input
            (d / "b.json").write_text('{"input_sha256": "x", "generated_tokens": NaN, '
                                      '"generation_seconds": Infinity, "hit_token_limit": "yes"}')
            got = sc.load_diag(d, "b", "x")
            self.assertIsNone(got["generated_tokens"])
            self.assertIsNone(got["generation_seconds"])
            self.assertIsNone(got["hit_token_limit"])
            (d / "c.json").write_text('"x"')
            self.assertEqual(sc.load_diag(d, "c", "x"), {})
            (d / "e.json").write_text('{"input_sha256": "x", "gen')
            self.assertEqual(sc.load_diag(d, "e", "x"), {})
            self.assertEqual(sc.load_diag(d, "missing", "x"), {})


class SelfTestTeethTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.items = []
        for i in range(5):
            name = f"fam-70000{i}-d0__front"
            (self.dir / f"{name}.svg").write_text(target(), encoding="utf-8")
            (self.dir / f"{name}.png").write_bytes(png_of(target()))
            self.items.append({"item_id": name, "layer": "L1", "target_file": f"{name}.svg",
                               "image_file": f"{name}.png", "crop_wh": [200, 150]})

    def tearDown(self):
        self.tmp.cleanup()

    def test_real_scoring_passes_every_predicted_direction(self):
        table = sc.selftest(self.items, self.dir, n_l1=5, n_l2=0)
        self.assertEqual(set(table), set(sc.EXPECTED))
        self.assertTrue(all(entry["pass"] for entry in table.values()))
        self.assertEqual(table["drop_dimensions"]["means"]["dim_numeric_recall"], 0.0)
        self.assertLess(table["drop_dimensions"]["means"]["line_f1"], 0.95)
        self.assertLess(abs(table["typos"]["means"]["line_f1"] - 1.0), 0.02)

    def test_a_ruler_that_scores_everything_full_marks_fails_the_self_test(self):
        real = sc.score_item

        def always_perfect(gen_svg, target_svg, input_png, crop_wh, diag=None, diagnostics=True):
            return real(target_svg, target_svg, input_png, crop_wh, diag, diagnostics)

        sc.score_item = always_perfect
        try:
            with self.assertRaises(SystemExit) as ctx:
                sc.selftest(self.items, self.dir, n_l1=5, n_l2=0)
            self.assertIn("drop_dimensions", str(ctx.exception))
        finally:
            sc.score_item = real

    def test_too_few_dimension_items_is_refused(self):
        for it in self.items[1:]:
            (self.dir / it["target_file"]).write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 150"><path d="M0 0H10V10Z"/>'
                '</svg>', encoding="utf-8")
        with self.assertRaises(SystemExit):
            sc.selftest(self.items, self.dir, n_l1=5, n_l2=0)


class LooseVsExactTests(unittest.TestCase):
    """The minimal counter-example for issue #33: substring matching hides wrong numbers."""

    def test_substring_recall_can_be_one_while_every_number_is_wrong(self):
        ref = '<svg xmlns="http://www.w3.org/2000/svg"><text x="0" y="10">5</text></svg>'
        gen = '<svg xmlns="http://www.w3.org/2000/svg"><text x="0" y="10">15</text></svg>'
        png = png_of(ref, 20, 20)
        row = sc.score_item(gen, ref, png, (20, 20))
        self.assertEqual(row["numeric_recall"], 1.0)          # "5" is inside "15"
        self.assertEqual(row["exact_text_recall"], 0.0)

    def test_exact_recall_folds_case_and_whitespace(self):
        ref = ['  R5  ', 'Ø 18', 'R5']
        gen = '<svg xmlns="http://www.w3.org/2000/svg"><text>r5</text><text>Ø&#160;18</text></svg>'
        self.assertEqual(sc.exact_text_recall(gen, ref), 1.0)       # reference is a set: {"R5", "Ø 18"}
        self.assertEqual(sc.exact_text_recall(gen, ["R5", "R6"]), 0.5)
        self.assertEqual(sc.exact_text_recall(gen, ["6", "Ø19"]), 0.0)
        self.assertIsNone(sc.exact_text_recall(gen, ["  "]))


class SummaryTests(unittest.TestCase):
    def row(self, f1, **kw):
        num = kw.pop("num", 0.9)
        base = {"svg_present": True, "renderable": f1 is not None, "line_f1": f1, "n_text": 1,
                "text_present": True, "token_recall": 0.9, "numeric_recall": num,
                "dim_token_recall": num, "dim_numeric_recall": kw.pop("dim", num),
                "ref_numeric_unique": 1, "ref_dim_numeric_unique": 1,
                "exact_text_recall": 0.5, "dim_exact_recall": 0.5, "geom_f1": f1,
                "f1_vs_input": f1, "gt_gt_f1": 1.0, "family": "f", "upscale": 2.0,
                "projection": "third", "view_kind": None}
        base.update(kw)
        return base

    def test_aggregates_treat_unrenderable_as_zero(self):
        rows = [self.row(1.0), self.row(None, num=None), self.row(0.5, generated_tokens=3000,
                                                                  hit_token_limit=True,
                                                                  generation_seconds=40.0)]
        s = sc.summarize(rows)
        self.assertEqual(s["n"], 3)
        self.assertEqual(s["renderable_rate"], round(2 / 3, 6))
        self.assertEqual(s["line_f1_all_mean"], 0.5)
        self.assertEqual(s["line_f1_renderable_mean"], 0.75)
        self.assertEqual(s["numeric_recall_mean"], 0.9)       # diagnostic key: all target text
        self.assertEqual(s["numeric_recall_n"], 2)
        self.assertEqual(s["dim_numeric_recall_mean"], 0.9)   # None skipped, like h006
        self.assertEqual(s["dim_numeric_recall_n"], 2)
        self.assertEqual(s["dim_exact_recall_mean"], 0.5)
        self.assertEqual(s["hit_token_limit_n"], 1)
        self.assertEqual(s["seconds_p95"], 40.0)
        self.assertEqual(sc.summarize([]), {"n": 0})

    def test_upscale_buckets(self):
        self.assertEqual([sc.bucket_upscale(u) for u in (1.0, 3.0, 3.01, 6.0, 6.01, 20.0)],
                         ["<=3x", "<=3x", "3-6x", "3-6x", ">6x", ">6x"])


class DecisionRuleTests(unittest.TestCase):
    """far: recall < 0.90 or F1 < 0.85 · near: recall >= 0.97 and F1 >= 0.916 · else uncertain."""

    def test_grid_is_exclusive_and_exhaustive(self):
        d = 1e-4
        f1s = [0.0, 0.5, sc.FAR_F1 - d, sc.FAR_F1, 0.88, sc.NEAR_F1 - d, sc.NEAR_F1, 0.95, 1.0]
        nums = [0.0, 0.5, sc.FAR_NUMERIC - d, sc.FAR_NUMERIC, 0.95, sc.NEAR_NUMERIC - d,
                sc.NEAR_NUMERIC, 1.0]
        seen = set()
        for f1, num in itertools.product(f1s, nums):
            v = sc.verdict_of(f1, num)
            self.assertIn(v, ("far", "near", "uncertain"))
            seen.add(v)
            expected = "far" if (num < sc.FAR_NUMERIC or f1 < sc.FAR_F1) else (
                "near" if (num >= sc.NEAR_NUMERIC and f1 >= sc.NEAR_F1) else "uncertain")
            self.assertEqual(v, expected, (f1, num))
        self.assertEqual(seen, {"far", "near", "uncertain"})

    def test_boundaries(self):
        d = 1e-4
        self.assertEqual(sc.verdict_of(sc.FAR_F1, sc.NEAR_NUMERIC), "uncertain")  # on the line is not far
        self.assertEqual(sc.verdict_of(sc.FAR_F1 - d, 0.99), "far")
        self.assertEqual(sc.verdict_of(sc.NEAR_F1, sc.NEAR_NUMERIC), "near")
        self.assertEqual(sc.verdict_of(sc.NEAR_F1 - d, sc.NEAR_NUMERIC), "uncertain")
        self.assertEqual(sc.verdict_of(0.99, sc.FAR_NUMERIC - d), "far")
        self.assertEqual(sc.verdict_of(0.99, sc.FAR_NUMERIC), "uncertain")        # F1 high, recall mid-band

    def test_three_readings_as_the_smoke_check_requires(self):
        self.assertEqual(sc.verdict_of(0.95, 0.99), "near")         # clearly good
        self.assertEqual(sc.verdict_of(0.80, 0.95), "far")          # clearly bad
        self.assertEqual(sc.verdict_of(0.90, 0.94), "uncertain")    # ambiguous must not leak

    def test_fewer_than_min_l1_is_uncertain(self):
        base = {"line_f1_all_mean": 0.95, "dim_numeric_recall_mean": 0.99, "missing_outputs": 0,
                "dim_numeric_recall_n": sc.min_dim(100)}
        self.assertEqual(sc.decide({"L1": dict(base, n=sc.min_scored(100) - 1)})["verdict"], "uncertain")
        self.assertEqual(sc.decide({"L1": dict(base, n=sc.min_scored(100))})["verdict"], "near")
        self.assertEqual(sc.decide({"L1": dict(base, n=sc.min_scored(100) + 5, missing_outputs=6)})["verdict"],
                         "uncertain")
        self.assertEqual(sc.decide({})["verdict"], "uncertain")

    def test_undefined_reading_is_uncertain(self):
        self.assertEqual(sc.decide({"L1": {"n": 100, "line_f1_all_mean": None,
                                           "dim_numeric_recall_mean": 0.5}})["verdict"], "uncertain")

    def test_too_few_items_with_a_numeric_dimension_reading_is_uncertain(self):
        good = {"n": 100, "line_f1_all_mean": 0.95, "dim_numeric_recall_mean": 0.99,
                "dim_numeric_recall_n": sc.min_dim(100) - 1}
        self.assertEqual(sc.decide({"L1": good})["verdict"], "uncertain")
        good["dim_numeric_recall_n"] = sc.min_dim(100)
        self.assertEqual(sc.decide({"L1": good})["verdict"], "near")
        self.assertEqual(sc.decide({"L1": dict(good, dim_numeric_recall_n=0)})["readings"]["L1"]
                         ["dim_numeric_recall_n"], 0)

    def test_reduced_plan_scales_the_minimum(self):
        self.assertEqual(sc.min_scored(100), 90)
        self.assertEqual(sc.min_scored(60), 54)
        self.assertEqual(sc.min_scored(5), 5)            # ceil(4.5), not banker's 4
        self.assertEqual(sc.min_scored(25), 23)          # ceil(22.5)
        self.assertEqual(sc.min_dim(100), 60)
        self.assertEqual(sc.min_dim(60), 36)
        good = {"line_f1_all_mean": 0.95, "dim_numeric_recall_mean": 0.99, "missing_outputs": 0,
                "dim_numeric_recall_n": 50}              # the real first 60 L1 items: 50 numeric readings
        self.assertEqual(sc.decide({"L1": dict(good, n=54)}, l1_plan=60)["verdict"], "near")
        self.assertEqual(sc.decide({"L1": dict(good, n=53)}, l1_plan=60)["verdict"], "uncertain")
        self.assertEqual(sc.decide({"L1": dict(good, n=54)})["verdict"], "uncertain")   # plan still 100
        self.assertEqual(sc.decide({"L1": dict(good, n=60)}, l1_plan=60)["rule"]["l1_plan"], 60)
        self.assertEqual(sc.decide({"L1": dict(good, n=54, dim_numeric_recall_n=35)}, l1_plan=60)["verdict"],
                         "uncertain")
        self.assertEqual(sc.decide({"L1": dict(good, n=54, dim_numeric_recall_n=36)}, l1_plan=60)["verdict"],
                         "near")

    def test_rule_text_is_reported_with_the_verdict(self):
        out = sc.decide({"L1": {"n": 100, "line_f1_all_mean": 0.95, "dim_numeric_recall_mean": 0.99,
                                "dim_numeric_recall_n": 82}})
        self.assertIn(str(sc.NEAR_F1), out["rule"]["near"])
        self.assertIn(str(sc.FAR_F1), out["rule"]["far"])
        self.assertEqual(out["readings"]["L1"]["scored"], 100)
        self.assertEqual(out["readings"]["L1"]["dim_numeric_recall_n"], 82)


if __name__ == "__main__":
    unittest.main(verbosity=2)
