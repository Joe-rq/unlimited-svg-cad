#!/usr/bin/env python3
"""Regression tests for scripts/h009_make_subset.py (#32).

Known-answer examples on a synthetic sheet (SVG units == pixels, 400x300):
  view-A  square (50,50)-(150,150) with one dimension drawn above it at y=20
  view-B  square (250,50)-(350,150)
  a sheet frame runs along the page border (ink that belongs to no view)
The PNG is rendered from the SVG with the same cairosvg path, so GT-vs-GT is known to be ~1.

Run: DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib uv run --no-project --with "tokenizers<1" \
         python scripts/test_h009_make_subset.py
"""
import json
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import h009_make_subset as ms  # noqa: E402

STYLE = ("<style>.paper{fill:#fff;stroke:none}.visible{fill:none;stroke:#000;stroke-width:2}"
         ".dim{fill:none;stroke:#000;stroke-width:1}</style>")


def square(x0, y0, x1, y1):
    return f'M{x0} {y0}H{x1}V{y1}H{x0}Z'


def sheet(a=(50, 50, 150, 150), dim_y=20, b=(250, 50, 350, 150), with_flat=True):
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    flat = ('<g id="view-C"><path class="visible" d="' + square(30, 200, 330, 230) + '"/>'
            '<g id="d_c"><path class="dim" d="M30 185H330"/></g></g>\n') if with_flat else ""
    return (
        f'<svg xmlns="{ms.SVG_NS}" viewBox="0 0 400 300" width="400" height="300">\n'
        f'{STYLE}\n'
        f'<rect class="paper" width="400" height="300"/>\n'
        f'<g id="sheet"><path class="visible" d="{square(2, 2, 398, 298)}"/></g>\n'
        f'<g id="drawing">\n'
        f'<g id="view-A"><path class="visible" d="{square(ax0, ay0, ax1, ay1)}"/>'
        f'<g id="d_w"><path class="dim" d="M{ax0} {dim_y}H{ax1}"/>'
        f'<path class="dim" d="M{ax0} {dim_y}V{ay0 - 5}M{ax1} {dim_y}V{ay0 - 5}"/></g></g>\n'
        f'<g id="view-B"><path class="visible" d="{square(bx0, by0, bx1, by1)}"/></g>\n'
        f'{flat}'
        f'</g></svg>'
    )


def make_row(svg, views, scale=1, drawing_id="fam-700000-d0", part_id="fam-700000"):
    import cairosvg
    png = cairosvg.svg2png(bytestring=svg.encode(), output_width=400 * scale,
                           output_height=300 * scale, background_color="white")
    meta = {"views": [{"name": n, "box": bx} for n, bx in views],
            "drawing": {"projection": "third"},
            "annotations": [{"id": "d_w", "kind": "linear", "view": "A", "text": "100"}]}
    return {"id": drawing_id, "part_id": part_id, "family": "fam", "split": "test",
            "svg": svg, "meta": json.dumps(meta), "image": {"bytes": png}}


VIEWS = [("A", [50, 50, 150, 150]), ("B", [250, 50, 350, 150]), ("C", [30, 200, 330, 230])]


class CropRuleTests(unittest.TestCase):
    def setUp(self):
        self.ctx = ms.open_drawing(make_row(sheet(), VIEWS))
        self.a = ms.view_record(self.ctx, "A")

    def test_crop_box_is_all_view_ink_plus_margin(self):
        self.assertEqual(self.a["tight_box"], [49, 19, 151, 151])
        self.assertEqual(self.a["box"], [37, 7, 163, 163])          # 12 px on every side

    def test_geometry_box_does_not_contain_the_dimension(self):
        """meta.views[].box is the geometry only: the rule may not fall back to it."""
        self.assertEqual(self.ctx["meta"]["views"][0]["box"], [50, 50, 150, 150])
        self.assertLess(self.a["tight_box"][1], self.ctx["meta"]["views"][0]["box"][1])

    def test_target_holds_only_its_own_view(self):
        target = self.a["target"]
        self.assertIn('id="view-A"', target)
        self.assertIn('id="d_w"', target)                            # dimensions travel with the view
        self.assertNotIn("view-B", target)
        self.assertNotIn("sheet", target.split('id="view-A"')[0])
        root = ET.fromstring(target)
        self.assertEqual(root.tag, f"{{{ms.SVG_NS}}}svg")
        self.assertEqual([float(x) for x in root.get("viewBox").split()], [37, 7, 126, 156])

    def test_truth_scores_full_marks_and_is_eligible(self):
        self.assertGreaterEqual(self.a["gt_gt_f1"], 0.99)
        self.assertEqual(self.a["foreign_ink"], 0.0)
        self.assertEqual(ms.eligibility(self.a), (True, None))

    def test_crop_mask_follows_cairosvg_placement(self):
        """A very non-square crop: the PNG side and the SVG side must land on the same
        scale-to-fit + centred placement at 512 px (letterboxed, not stretched)."""
        def box_of(mask):
            ys, xs = np.nonzero(mask)
            return [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]

        flat = ms.view_record(self.ctx, "C")                                  # 326 x 71
        png_box = box_of(ms.crop_mask(flat["png"], *flat["crop_wh"]))
        svg_box = box_of(ms.eval_render.svg_to_mask(flat["target"], 512, 200))
        self.assertEqual(flat["crop_wh"], [326, 71])
        self.assertGreaterEqual(flat["gt_gt_f1"], 0.98)
        for a, b in zip(png_box, svg_box):
            self.assertLessEqual(abs(a - b), 2)
        # ink spans the content (302 x 47 before the 12 px margin): short side ≈ 47/302 of the canvas
        self.assertAlmostEqual((svg_box[3] - svg_box[1]) / 512, 47 / 302, delta=0.02)
        self.assertGreater(svg_box[1], 150)                                    # centred: wide margins

    def test_small_viewport_lets_content_overflow_into_the_letterbox(self):
        """Why the viewport must enclose the whole view group: cairosvg does not clip a root
        <svg> to its viewBox. With a letterboxed (non-square) viewport, whatever lies outside
        is painted into the margin while the cropped PNG does not have it, so the truth itself
        loses score. This is what happens when meta.views[].box (geometry only) is used."""
        small = ms.view_record(self.ctx, "A", box_override=[49, 49, 151, 121])   # 102 x 72
        self.assertLess(small["gt_gt_f1"], ms.GT_F1_MIN)
        self.assertLess(small["gt_gt_f1"], self.a["gt_gt_f1"])
        ink = ms.eval_render.svg_to_mask(small["target"], 512, 200)
        ys, _ = np.nonzero(ink)
        self.assertGreater(int(ys.max()) + 1, 512 - 20)                       # spills to the bottom edge

    def test_neighbour_ink_floods_and_is_rejected(self):
        close = ms.open_drawing(make_row(sheet(b=(160, 60, 260, 160)), VIEWS))
        a = ms.view_record(close, "A")
        self.assertGreater(a["foreign_ink"], ms.FOREIGN_MAX)
        ok, reason = ms.eligibility(a)
        self.assertFalse(ok)
        self.assertIn("foreign", reason)       # the intruding edge also costs GT-vs-GT score

    def test_translation_and_scale_do_not_change_the_verdict(self):
        moved = ms.open_drawing(make_row(sheet(a=(90, 110, 190, 210), dim_y=80,
                                                with_flat=False), VIEWS))
        big = ms.open_drawing(make_row(sheet(), VIEWS, scale=2))
        for ctx in (moved, big):
            a = ms.view_record(ctx, "A")
            self.assertEqual(ms.eligibility(a), (True, None))
            self.assertAlmostEqual(a["gt_gt_f1"], self.a["gt_gt_f1"], delta=0.01)
            self.assertEqual(a["foreign_ink"], 0.0)
        self.assertEqual(ms.view_record(moved, "A")["box"], [77, 67, 203, 223])
        self.assertEqual(ms.view_record(big, "A")["box"], [86, 27, 314, 314])   # margin stays 12 px
        self.assertAlmostEqual(self.a["upscale"], 2048 / 156, places=3)

    def test_scale_is_per_axis(self):
        """PNG pixel size is integral, so px-per-unit may differ slightly between x and y."""
        row = make_row(sheet(), VIEWS)
        import cairosvg
        row["image"]["bytes"] = cairosvg.svg2png(bytestring=sheet().encode(), output_width=401,
                                                 output_height=299, background_color="white")
        ctx = ms.open_drawing(row)
        self.assertAlmostEqual(ctx["k"][0], 401 / 400)
        self.assertAlmostEqual(ctx["k"][1], 299 / 300)
        self.assertGreaterEqual(ms.view_record(ctx, "A")["gt_gt_f1"], 0.98)

    def test_wrong_aspect_ratio_is_refused(self):
        import cairosvg
        row = make_row(sheet(), VIEWS)
        row["image"]["bytes"] = cairosvg.svg2png(bytestring=sheet().encode(), output_width=400,
                                                 output_height=200, background_color="white")
        with self.assertRaises(ValueError):
            ms.open_drawing(row)

    def test_missing_group_raises(self):
        with self.assertRaises(LookupError):
            ms.view_record(self.ctx, "D")


class NegativeControlTests(unittest.TestCase):
    def setUp(self):
        self.ctx = ms.open_drawing(make_row(sheet(), VIEWS))
        self.a = ms.view_record(self.ctx, "A")
        self.g = ms.guard_values(self.ctx, "A", self.a)

    def test_shifted_target_fails_the_gate(self):
        self.assertLess(self.g["shifted_f1"], ms.GT_F1_MIN)

    def test_whole_page_box_is_rejected(self):
        self.assertTrue(self.g["whole_page_rejected"])
        self.assertGreater(self.g["whole_page_foreign_ink"], ms.FOREIGN_MAX)

    def test_negative_guard_passes_on_good_items_and_names_the_culprit(self):
        items = [{"item_id": "a__A"}]
        report = ms.negative_guard(items, {"a__A": self.g}, ms.GUARD_N)
        self.assertEqual(report["whole_page_box"]["rejected"], 1)
        self.assertEqual(report["target_shifted_15pct"]["below_gate"], 1)
        bad = dict(self.g, shifted_f1=0.99)
        with self.assertRaises(AssertionError):
            ms.negative_guard(items, {"a__A": bad}, ms.GUARD_N)
        bad = dict(self.g, whole_page_rejected=False)
        with self.assertRaises(AssertionError):
            ms.negative_guard(items, {"a__A": bad}, ms.GUARD_N)

    def test_empty_draw_is_refused(self):
        with self.assertRaises(SystemExit):
            ms.negative_guard([], {}, ms.GUARD_N)

    def test_k1_median_threshold_is_enforced(self):
        """K1 lives in self_check: a layer whose GT-vs-GT median is below 0.98 must raise."""
        def item(name, f1):
            return {"item_id": f"{name}__A", "layer": "L1", "part_id": name, "gt_gt_f1": f1,
                    "foreign_ink": 0.0, "tokens_view": 500, "budget": 2011}

        m = np.zeros((4, 4), bool)
        m[1, 1] = True
        masks = {"a__A": {"crop_mask": m, "gt_mask": m},
                 "b__A": {"crop_mask": np.zeros_like(m), "gt_mask": np.zeros_like(m)}}
        self.assertLess(0.975, ms.GT_MEDIAN_MIN)
        with self.assertRaises(AssertionError):
            ms.self_check([item("a", 0.96), item("b", 0.99)], masks)
        report = ms.self_check([item("a", 0.99), item("b", 1.0)], masks)
        self.assertIn("mismatch_control", report)


class HelperTests(unittest.TestCase):
    def test_strip_images_removes_only_the_inset(self):
        svg = f'<svg xmlns="{ms.SVG_NS}"><image id="iso_inset" href="data:image/png;base64,AAAA"/></svg>'
        self.assertEqual(ms.strip_images(svg), f'<svg xmlns="{ms.SVG_NS}"></svg>')
        paired = f'<svg><image id="x">\n</image><path d="M0 0"/></svg>'
        self.assertEqual(ms.strip_images(paired), '<svg><path d="M0 0"/></svg>')
        clean = '<svg><path d="M0 0"/></svg>'
        self.assertEqual(ms.strip_images(clean), clean)
        newline = '<svg><image\n  id="iso_inset" xlink:href="data:x"/><path d="M0 0"/></svg>'
        self.assertEqual(ms.strip_images(newline), '<svg><path d="M0 0"/></svg>')

    def test_crop_box_clamps_to_the_page(self):
        m = np.zeros((10, 12), bool)
        m[0, 11] = True
        self.assertEqual(ms.crop_box(m, 12, (10, 12)), [0, 0, 12, 10])
        self.assertIsNone(ms.crop_box(np.zeros((4, 4), bool), 0, (4, 4)))

    def test_foreign_fraction(self):
        page = np.zeros((4, 4), bool)
        page[0, :2] = True            # own ink
        page[1, :2] = True            # someone else's
        view = page.copy()
        view[1, :] = False
        self.assertEqual(ms.foreign_fraction(page, view, [0, 0, 2, 2]), 0.5)
        self.assertIsNone(ms.foreign_fraction(page, view, [3, 3, 4, 4]))

    def test_budget_follows_the_training_collator(self):
        class Tok:
            """' SVG:' costs 2 tokens with the real tokenizer (ids [125430, 28])."""
            def encode(self, text, add_special_tokens=False):
                n = {"<image>": 1, " SVG:": 2}.get(text, len(text))
                return type("Ids", (), {"ids": list(range(n))})()

        # [BOS] + 1057 image tokens + " SVG:" (2) + target + [EOS], max 3072 -> budget 2011
        self.assertEqual(ms.budget_tokens(Tok()), 2011)
        self.assertEqual(ms.budget_tokens(Tok()), 3072 - 1 - 1057 - 2 - 1)
        self.assertEqual(ms.PROMPT, "<image> SVG:")
        self.assertEqual(ms.PROMPT, ms.eval_render.PROMPT)

    def test_budget_constants_match_train_lora(self):
        """Drift guard: the frozen budget constants are the ones train_lora.py actually uses."""
        import ast
        tree = ast.parse((ROOT / "scripts" / "train_lora.py").read_text(encoding="utf-8"))
        consts = {n.targets[0].id: n.value.value for n in tree.body
                  if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)
                  and isinstance(n.value, ast.Constant)}
        self.assertEqual(consts.get("NUM_IMAGE_TOKENS"), ms.IMAGE_TOKENS)
        defaults = [n.args[1].value for n in ast.walk(tree)
                    if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                    and n.func.attr == "get" and len(n.args) >= 2
                    and isinstance(n.args[0], ast.Constant) and n.args[0].value == "max_seq_len"
                    and isinstance(n.args[1], ast.Constant)]
        self.assertTrue(defaults)
        self.assertTrue(all(d == ms.MAX_SEQ_LEN for d in defaults), defaults)

    def test_allocate_splits_equally_then_refills(self):
        self.assertEqual(ms.allocate(10, {"a": 10, "b": 10, "c": 1}), {"a": 5, "b": 4, "c": 1})
        self.assertEqual(ms.allocate(6, {"a": 50, "b": 50, "c": 50}), {"a": 2, "b": 2, "c": 2})
        self.assertEqual(ms.allocate(3, {"a": 0, "b": 7}), {"b": 3})
        self.assertEqual(ms.allocate(5, {}), {})
        self.assertEqual(ms.allocate(100, {"a": 3}), {"a": 3})      # never more than the pool


class ReadMetaTests(unittest.TestCase):
    def test_minimal_and_null_fields_are_tolerated(self):
        fields, heads, anns = ms.read_meta('{"views": [{"name": "front", "box": [0, 0, 1, 1]}]}')
        self.assertEqual(fields, {"projection": None})
        self.assertEqual(heads, [{"view": "front", "view_kind": None, "geometry_box": [0, 0, 1, 1]}])
        self.assertEqual(anns, [])
        fields, heads, anns = ms.read_meta('{"drawing": {"projection": "third"}, '
                                           '"views": [{"name": "a"}], "annotations": null, '
                                           '"unrelated": 1}')
        self.assertEqual(fields, {"projection": "third"})
        self.assertEqual(anns, [])
        _, _, anns = ms.read_meta('{"views": [], "annotations": [{"kind": "linear"}, null, 3]}')
        self.assertEqual(anns, [{"kind": "linear"}])

    def test_malformed_meta_raises(self):
        for raw in ("not json", "[]", '{"views": [{"name": ""}]}', '{"views": [1]}'):
            with self.assertRaises(Exception, msg=raw):
                ms.read_meta(raw)


class SelectTests(unittest.TestCase):
    def candidates(self):
        rows = []
        for i in range(60):
            fam = f"f{i % 6}"
            part = f"{fam}-{i:03d}"
            rows.append({"family": fam, "drawing_id": part + "-d0", "part_id": part,
                         "view": "front", "budget": 2011, "tokens_view": 500 + i})
            rows.append({"family": fam, "drawing_id": part + "-d0", "part_id": part,
                         "view": "top", "budget": 2011, "tokens_view": 3000 + i})
        return rows

    def test_deterministic_and_respects_layers_and_parts(self):
        cands = self.candidates()
        sizes = {"smoke": 3, "L1": 12, "L2": 6}
        first, second = ms.select(cands, 7, sizes), ms.select(list(reversed(cands)), 7, sizes)
        self.assertEqual([c["drawing_id"] + c["view"] for c in first],
                         [c["drawing_id"] + c["view"] for c in second])
        self.assertNotEqual([c["drawing_id"] for c in first],
                            [c["drawing_id"] for c in ms.select(cands, 8, sizes)])
        from collections import Counter
        self.assertEqual(Counter(c["layer"] for c in first), Counter(sizes))
        for c in first:
            over = c["tokens_view"] > c["budget"]
            self.assertEqual(c["layer"] == "L2", over)
        parts = [c["part_id"] for c in first]
        self.assertEqual(len(parts), len(set(parts)))
        self.assertEqual(len({c["part_id"] for c in first if c["layer"] == "smoke"}), 3)
        self.assertEqual(Counter(c["family"] for c in first if c["layer"] == "L1"),
                         Counter({f"f{i}": 2 for i in range(6)}))

    def test_seed_is_part_of_the_order(self):
        self.assertNotEqual(ms.order_key(1, "fam-700000-d0", "front"),
                            ms.order_key(2, "fam-700000-d0", "front"))
        cands = self.candidates()
        sizes = {"smoke": 0, "L1": 5, "L2": 0}
        a = [c["drawing_id"] for c in ms.select(cands, 1, sizes)]
        b = [c["drawing_id"] for c in ms.select(cands, 2, sizes)]
        self.assertNotEqual(a, b)


if __name__ == "__main__":
    unittest.main(verbosity=2)
