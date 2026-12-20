#!/usr/bin/env python3
"""Regression tests for scripts/eval_structure_layers.py (#34).

Covers full / geometry / annotation modes, both layer conventions (<g id> as
in exp002 and <style> class tokens as in DraftForge), inheritance/override,
unclassified elements, malformed input, metadata, and the exp002 regression
against the committed fixtures and results_validate.json (full 234 issues,
geometry 70 issues, per-item counts and by_type identical).

Run: .venv/bin/python scripts/test_eval_structure_layers.py
"""
import hashlib
import json
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import eval_structure as es  # noqa: E402
import eval_structure_layers as esl  # noqa: E402

NS = 'xmlns="http://www.w3.org/2000/svg"'
FIXTURES = (ROOT / "docs/experiments/exp004-dimension-metrics/fixtures/"
            "exp002_synth_svgs.json")
VALIDATE = (ROOT / "docs/experiments/exp002-dimensioned-svg-smoke/"
            "results_validate.json")


def make_svg(body, viewbox="0 0 512 512"):
    return f'<svg {NS} viewBox="{viewbox}">{body}</svg>'


def dup_pair(y):
    """Two overlapping collinear segments on row y -> exactly one duplicate cluster."""
    return f'<path d="M10 {y} L110 {y}"/><path d="M50 {y} L150 {y}"/>'


def by_type(report):
    return report["summary"]["by_type"]


class FullModeTest(unittest.TestCase):
    def test_full_mode_is_identical_to_eval_structure(self):
        svg = make_svg(dup_pair(10) + '<path d="M10 100 L110 100 L110 200"/>')
        direct = es.evaluate_svg(svg, name="t.svg")
        wrapped = esl.evaluate_svg(svg, mode="full", name="t.svg")
        layer = wrapped.pop("layer")
        self.assertEqual(wrapped, direct)
        self.assertEqual(layer["mode"], "full")
        self.assertFalse(layer["filtered"])
        self.assertEqual(layer["source_sha256"], layer["filtered_sha256"])
        self.assertEqual(layer["source_sha256"],
                         hashlib.sha256(svg.encode()).hexdigest())
        self.assertEqual(wrapped["input"]["sha256"], layer["source_sha256"])

    def test_select_layer_full_returns_original_text(self):
        svg = make_svg(dup_pair(10))
        self.assertEqual(esl.select_layer(svg, "full"), svg)

    def test_unknown_mode_raises(self):
        svg = make_svg(dup_pair(10))
        for bad in ("dims", "GEOMETRY", "", None):
            with self.assertRaises(ValueError):
                esl.select_layer(svg, bad)
            with self.assertRaises(ValueError):
                esl.evaluate_svg(svg, mode=bad)

    def test_full_keeps_unclassified_geometry(self):
        svg = make_svg(dup_pair(10) + '<path d="M200 200 L300 200"/>')
        full = esl.evaluate_svg(svg, "full")
        geo = esl.evaluate_svg(svg, "geometry")
        self.assertEqual(by_type(full), {"duplicate_segments": 1})
        self.assertFalse(geo["evaluable"])
        self.assertEqual(geo["not_evaluable_reason"], "no_visible_geometry")
        self.assertEqual(full["layer"]["element_layers"]["unclassified"], 3)
        self.assertEqual(geo["layer"]["unclassified_elements"], 3)


class GIdLayerTest(unittest.TestCase):
    def setUp(self):
        self.svg = make_svg(
            f'<g id="frame">{dup_pair(90)}</g>'
            f'<g id="outline">{dup_pair(10)}</g>'
            f'<g id="hidden">{dup_pair(30)}</g>'
            f'<g id="centerline">{dup_pair(50)}</g>'
            f'<g id="dimension">{dup_pair(70)}</g>'
            '<g id="arrowheads"><polygon points="300,300 310,300 310,310"/></g>'
            '<g id="text"><text x="10" y="400">10</text></g>')

    def test_geometry_keeps_only_outline_and_hidden(self):
        rep = esl.evaluate_svg(self.svg, "geometry", name="g.svg")
        self.assertEqual(rep["summary"]["n_issues"], 2)
        self.assertEqual(by_type(rep), {"duplicate_segments": 2})
        self.assertTrue(rep["evaluable"])
        # direct evaluation of the same two groups gives an identical verdict
        direct = es.evaluate_svg(
            make_svg(f'<g id="outline">{dup_pair(10)}</g>'
                     f'<g id="hidden">{dup_pair(30)}</g>'))
        self.assertEqual(rep["summary"], direct["summary"])
        self.assertEqual(rep["metrics"], direct["metrics"])
        self.assertEqual(rep["issues"], direct["issues"])
        layer = rep["layer"]
        self.assertEqual(layer["mode"], "geometry")
        self.assertEqual(layer["selected_layers"], ["geometry"])
        self.assertTrue(layer["filtered"])
        self.assertEqual(layer["unclassified_elements"], 0)
        self.assertEqual(layer["element_layers"],
                         {"geometry": 4, "annotation": 4, "sheet": 2,
                          "construction": 2, "unclassified": 0})

    def test_annotation_keeps_only_annotation_groups(self):
        rep = esl.evaluate_svg(self.svg, "annotation", name="g.svg")
        self.assertEqual(rep["summary"]["n_issues"], 1)
        self.assertEqual(by_type(rep), {"duplicate_segments": 1})
        self.assertEqual(rep["geometry"]["n_segments"], 5)  # 2 lines + polygon
        # the dimension group, not outline/hidden/frame/centerline, is what is kept
        selected = esl.select_layer(self.svg, "annotation")
        self.assertIn('id="dimension"', selected)
        self.assertIn('id="arrowheads"', selected)
        self.assertIn('id="text"', selected)
        for gone in ("frame", "outline", "hidden", "centerline"):
            self.assertNotIn(f'id="{gone}"', selected)

    def test_full_sums_all_groups(self):
        rep = esl.evaluate_svg(self.svg, "full")
        self.assertEqual(rep["summary"]["n_issues"], 5)
        self.assertEqual(rep["layer"]["element_layers"],
                         {"geometry": 4, "annotation": 4, "sheet": 2,
                          "construction": 2, "unclassified": 0})
        self.assertIn("duplicate_segments", rep["summary"]["by_type"])

    def test_real_style_geometry_and_text_groups(self):
        # exp002 real drawings: <g id="geometry"> + <g id="text">
        svg = make_svg(f'<g id="geometry">{dup_pair(10)}</g>'
                       '<g id="text"><text x="1" y="1">50</text></g>')
        geo = esl.evaluate_svg(svg, "geometry")
        self.assertEqual(geo["summary"]["n_issues"], 1)
        ann = esl.evaluate_svg(svg, "annotation")
        self.assertFalse(ann["evaluable"])
        self.assertEqual(ann["not_evaluable_reason"], "no_visible_geometry")
        self.assertEqual(ann["layer"]["element_layers"]["annotation"], 1)


class ClassLayerTest(unittest.TestCase):
    def setUp(self):
        self.style = (
            '<style>.visible{fill:none;stroke:#000}'
            '.hidden{fill:none;stroke:#000;stroke-dasharray:8 4}'
            '.dim{fill:none;stroke:#000}</style>')
        self.svg = (
            f'<svg {NS} viewBox="0 0 512 512">{self.style}'
            '<rect id="paper" class="paper" x="0" y="0" width="512" height="512"/>'
            f'<g id="sheet"><path class="sheet-thick" d="M5 5 L100 5"/>'
            '<path class="sheet-thick" d="M50 5 L150 5"/></g>'
            '<g id="drawing"><g id="view-top" class="view">'
            f'<g class="visible"><path class="visible" d="M10 10 L110 10"/></g>'
            f'<path class="visible" d="M50 10 L150 10"/>'
            f'<g class="hidden"><path class="hidden" d="M10 30 L110 30"/></g>'
            f'<path class="hidden" d="M50 30 L150 30"/>'
            '<path class="thread" d="M10 40 L110 40"/>'
            '<path class="thread-hidden" d="M10 45 L110 45"/>'
            f'<path class="hatch" d="M10 50 L110 50"/><path class="hatch" d="M50 50 L150 50"/>'
            f'<g class="center"><path class="center" d="M10 70 L110 70"/>'
            f'<path class="center" d="M50 70 L150 70"/></g>'
            f'<path class="break" d="M10 80 L110 80"/><path class="break" d="M50 80 L150 80"/>'
            f'<g class="dims"><g id="d_w" data-kind="linear" data-text="10">'
            f'<path class="dim" d="M10 110 L110 110"/><path class="dim" d="M50 110 L150 110"/>'
            '<path class="ext" d="M200 100 L200 140"/>'
            '<path class="arrow" d="M206 100 L212 100 L212 106 Z"/>'
            '<text class="text" x="220" y="110">10</text></g></g>'
            '</g>'
            f'<g id="notes"><g id="n1" data-kind="note" data-text="NOTE">'
            f'<path class="leader" d="M10 130 L110 130"/><path class="leader" d="M50 130 L150 130"/>'
            '<text class="text" x="10" y="150">NOTE</text></g></g>'
            '</g>'
            '<path id="loose" class="mystery" d="M300 300 L400 300"/>'
            '</svg>')

    def test_geometry_keeps_visible_hidden_thread_only(self):
        rep = esl.evaluate_svg(self.svg, "geometry", name="df.svg")
        self.assertTrue(rep["evaluable"])
        # duplicates from visible and hidden; thread lines are single non-duplicated
        self.assertEqual(rep["summary"]["n_issues"], 2)
        self.assertEqual(by_type(rep), {"duplicate_segments": 2})
        selected = esl.select_layer(self.svg, "geometry")
        self.assertIn("<style", selected)
        for gone in ("hatch", "center", "break", 'class="dim"',
                     'class="sheet-thick"', 'class="leader"', "mystery"):
            self.assertNotIn(gone, selected)
        self.assertIn('class="visible"', selected)
        self.assertIn('class="thread-hidden"', selected)
        self.assertEqual(rep["layer"]["unclassified_elements"], 1)

    def test_annotation_keeps_dims_notes_and_data_kind(self):
        rep = esl.evaluate_svg(self.svg, "annotation", name="df.svg")
        self.assertEqual(rep["summary"]["n_issues"], 2)
        self.assertEqual(by_type(rep), {"duplicate_segments": 2})
        selected = esl.select_layer(self.svg, "annotation")
        self.assertIn('class="dim"', selected)
        self.assertIn('class="leader"', selected)
        self.assertIn('data-kind="note"', selected)
        self.assertNotIn('class="visible"', selected)
        self.assertNotIn('class="hatch"', selected)
        self.assertNotIn("sheet-thick", selected)
        self.assertNotIn("mystery", selected)

    def test_full_counts_every_layer(self):
        rep = esl.evaluate_svg(self.svg, "full")
        # duplicates: sheet, visible, hidden, hatch, center, break, dims, notes
        self.assertEqual(rep["summary"]["n_issues"], 8)
        layers = rep["layer"]["element_layers"]
        self.assertEqual(layers["unclassified"], 1)
        self.assertGreater(layers["geometry"], 0)
        self.assertGreater(layers["annotation"], 0)
        self.assertGreater(layers["sheet"], 0)
        self.assertGreater(layers["construction"], 0)

    def test_inheritance_override_and_wrapper_transform(self):
        svg = make_svg(
            '<g id="outline" transform="translate(10,0)">'
            f'<path d="M10 10 L110 10"/>'
            f'<path class="dim" d="M10 30 L110 30"/>'
            '</g>')
        geo = esl.evaluate_svg(svg, "geometry")
        self.assertEqual(geo["geometry"]["n_segments"], 1)
        ann = esl.evaluate_svg(svg, "annotation")
        self.assertEqual(ann["geometry"]["n_segments"], 1)
        selected = esl.select_layer(svg, "annotation")
        self.assertIn('transform="translate(10,0)"', selected)

    def test_empty_annotation_group_is_not_evaluable(self):
        svg = make_svg('<g class="dims"></g>'
                       '<g class="visible"><path d="M10 10 L110 10"/></g>')
        ann = esl.evaluate_svg(svg, "annotation")
        self.assertFalse(ann["evaluable"])
        self.assertEqual(ann["not_evaluable_reason"], "no_visible_geometry")
        self.assertEqual(ann["layer"]["element_layers"]["annotation"], 0)
        geo = esl.evaluate_svg(svg, "geometry")
        self.assertTrue(geo["evaluable"])

    def test_unclassified_only_is_not_evaluable_in_layer_modes(self):
        svg = make_svg('<path d="M10 10 L110 10"/>')
        for mode in ("geometry", "annotation"):
            rep = esl.evaluate_svg(svg, mode)
            self.assertFalse(rep["evaluable"])
            self.assertEqual(rep["not_evaluable_reason"],
                             "no_visible_geometry")
            self.assertEqual(rep["layer"]["unclassified_elements"], 1)


class MetadataAndRobustnessTest(unittest.TestCase):
    def test_report_hashes_and_views(self):
        svg = make_svg(f'<g id="outline">{dup_pair(10)}</g>',
                       viewbox="0 0 200 200")
        rep = esl.evaluate_svg(svg, "geometry", name="n.svg")
        selected = esl.select_layer(svg, "geometry")
        self.assertEqual(rep["layer"]["source_sha256"],
                         hashlib.sha256(svg.encode()).hexdigest())
        self.assertEqual(rep["layer"]["filtered_sha256"],
                         hashlib.sha256(selected.encode()).hexdigest())
        self.assertEqual(rep["input"]["sha256"],
                         rep["layer"]["filtered_sha256"])
        self.assertEqual(rep["input"]["name"], "n.svg")
        self.assertIn('viewBox="0 0 200 200"', selected)
        # viewBox scaling still normalises to 512 (gap 1 local -> 2.56 px)
        gap_svg = make_svg('<g id="outline">'
                           '<path d="M10 10 L60 10 L60 60 L10 60 L10 11"/>'
                           '</g>', viewbox="0 0 200 200")
        rep_gap = esl.evaluate_svg(gap_svg, "geometry")
        gaps = [i for i in rep_gap["issues"] if i["type"] == "contour_gap"]
        self.assertEqual(len(gaps), 1)
        self.assertAlmostEqual(gaps[0]["measure"]["gap_px"], 2.56, places=2)

    def test_malformed_xml_is_not_evaluable_in_every_mode(self):
        bad = "<svg><path d='M0 0'"
        for mode in ("full", "geometry", "annotation"):
            rep = esl.evaluate_svg(bad, mode, name="bad.svg")
            self.assertFalse(rep["evaluable"])
            self.assertEqual(rep["not_evaluable_reason"], "xml_parse_error")
            self.assertEqual(rep["layer"]["mode"], mode)
        geo = esl.evaluate_svg(bad, "geometry")
        self.assertIn("parse_error", geo["layer"])
        self.assertFalse(geo["layer"]["filtered"])
        full = esl.evaluate_svg(bad, "full")
        self.assertIn("parse_error", full["layer"])

    def test_empty_svg_does_not_crash(self):
        svg = f'<svg {NS} viewBox="0 0 512 512"/>'
        for mode in ("full", "geometry", "annotation"):
            rep = esl.evaluate_svg(svg, mode)
            self.assertFalse(rep["evaluable"])
            self.assertEqual(rep["not_evaluable_reason"],
                             "no_visible_geometry")

    def test_symbols_and_markers_outside_defs_are_preserved(self):
        svg = make_svg(
            '<symbol id="s"><path d="M10 10 L110 10"/>'
            '<path d="M50 10 L150 10"/></symbol>'
            '<g id="outline"><use href="#s"/></g>')
        full = esl.evaluate_svg(svg, "full")
        geo = esl.evaluate_svg(svg, "geometry")
        self.assertTrue(geo["evaluable"])
        self.assertEqual(geo["summary"]["n_issues"], 1)
        self.assertEqual(geo["summary"], full["summary"])
        self.assertEqual(geo["layer"]["element_layers"]["geometry"], 1)
        self.assertEqual(geo["layer"]["unclassified_elements"], 0)
        selected = esl.select_layer(svg, "geometry")
        self.assertIn('<symbol id="s">', selected)

    def test_foreign_namespace_elements_are_ignored(self):
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" '
               'xmlns:ink="http://www.inkscape.org/namespaces/inkscape" '
               'viewBox="0 0 512 512">'
               '<sodipodi:namedview xmlns:sodipodi="http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd"/>'
               '<g id="outline"><ink:label>L</ink:label>'
               '<path d="M10 10 L110 10"/></g></svg>')
        geo = esl.evaluate_svg(svg, "geometry")
        self.assertTrue(geo["evaluable"])
        self.assertEqual(geo["layer"]["element_layers"]["geometry"], 1)
        self.assertEqual(geo["layer"]["unclassified_elements"], 0)
        self.assertEqual(geo["layer"]["element_layers"]["unclassified"], 0)
        selected = esl.select_layer(svg, "geometry")
        self.assertNotIn("label", selected)
        self.assertNotIn("namedview", selected)

    def test_layer_priority_and_data_kind_scope(self):
        # class beats id; token order inside class decides
        svg = make_svg('<g id="outline" class="dims">'
                       '<path d="M10 10 L110 10"/></g>')
        self.assertFalse(esl.evaluate_svg(svg, "geometry")["evaluable"])
        self.assertTrue(esl.evaluate_svg(svg, "annotation")["evaluable"])
        for cls, mode, evaluable in (("visible dims", "geometry", True),
                                     ("visible dims", "annotation", False),
                                     ("dims visible", "geometry", False),
                                     ("dims visible", "annotation", True)):
            svg = make_svg(f'<g class="{cls}">'
                           '<path d="M10 10 L110 10"/></g>')
            self.assertEqual(
                esl.evaluate_svg(svg, mode)["evaluable"], evaluable,
                f"{cls} {mode}")
        # data-kind is an annotation marker only on a non-empty <g>
        svg = make_svg('<g class="visible"><path data-kind="contour" '
                       'd="M10 10 L110 10"/></g>')
        geo = esl.evaluate_svg(svg, "geometry")
        self.assertTrue(geo["evaluable"])
        self.assertEqual(geo["geometry"]["n_segments"], 1)
        svg = make_svg('<g data-kind="note"><path d="M10 10 L110 10"/></g>')
        self.assertTrue(esl.evaluate_svg(svg, "annotation")["evaluable"])
        self.assertFalse(esl.evaluate_svg(svg, "geometry")["evaluable"])
        svg = make_svg('<g id="outline"><g data-kind="">'
                       '<path d="M10 10 L110 10"/></g></g>')
        self.assertTrue(esl.evaluate_svg(svg, "geometry")["evaluable"])
        # containers whose children are all filtered out are pruned
        svg = make_svg('<g id="outline"><path class="dim" '
                       'd="M10 10 L110 10"/></g>')
        self.assertFalse(esl.evaluate_svg(svg, "geometry")["evaluable"])
        self.assertNotIn("outline", esl.select_layer(svg, "geometry"))

    def test_use_targets_in_defs_stay_resolvable(self):
        svg = make_svg(
            '<defs><path id="geom" d="M10 10 L110 10"/></defs>'
            '<g id="outline"><use href="#geom"/></g>')
        geo = esl.evaluate_svg(svg, "geometry")
        self.assertTrue(geo["evaluable"])
        self.assertEqual(geo["geometry"]["n_segments"], 1)
        selected = esl.select_layer(svg, "geometry")
        self.assertIn("<defs>", selected)

    def test_underscore_and_case_tokens_normalise(self):
        svg = make_svg('<g id="OUTLINE"><path d="M10 10 L110 10"/></g>'
                       '<g class="Sheet_Text"><text x="1" y="1">T</text></g>')
        rep = esl.evaluate_svg(svg, "geometry")
        self.assertTrue(rep["evaluable"])
        self.assertEqual(rep["layer"]["element_layers"]["geometry"], 1)
        self.assertEqual(rep["layer"]["element_layers"]["sheet"], 1)

    def test_mixed_text_content_survives_container_filter(self):
        svg = make_svg('<g class="dims"><g data-kind="linear">'
                       '<text class="text" x="10" y="10">A<tspan>B</tspan>C</text>'
                       '<path class="dim" d="M10 20 L90 20"/></g></g>')
        selected = esl.select_layer(svg, "annotation")
        root = ET.fromstring(selected)
        text = next(el for el in root.iter()
                    if el.tag.endswith("}text") or el.tag == "text")
        self.assertEqual(text.text, "A")
        self.assertEqual(text[0].text, "B")
        self.assertEqual(text[0].tail, "C")

    def test_drawing_element_keeps_own_layer_with_metadata_children(self):
        dim = ('<g class="dims"><path class="dim" d="M10 10 L110 10">'
               '<title>dimension</title></path></g>')
        svg = make_svg(dim)
        self.assertFalse(esl.evaluate_svg(svg, "geometry")["evaluable"])
        self.assertEqual(
            esl.evaluate_svg(svg, "geometry")["layer"]["element_layers"]
            ["annotation"], 1)
        ann = esl.evaluate_svg(svg, "annotation")
        self.assertTrue(ann["evaluable"])
        self.assertEqual(ann["geometry"]["n_segments"], 1)
        self.assertEqual(
            ann["layer"]["element_layers"]["annotation"], 1)
        # a visible path with only a foreign metadata child must survive
        svg = make_svg(
            '<g id="outline"><path class="visible" d="M10 10 L110 10">'
            '<ink:label xmlns:ink="urn:ink">L</ink:label></path></g>')
        geo = esl.evaluate_svg(svg, "geometry")
        self.assertTrue(geo["evaluable"])
        self.assertEqual(geo["geometry"]["n_segments"], 1)
        self.assertEqual(geo["layer"]["unclassified_elements"], 0)
        self.assertEqual(geo["layer"]["element_layers"]["geometry"], 1)

    def test_prefixed_svg_namespace_attributes_keep_their_namespace(self):
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" '
               'xmlns:s="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
               '<g id="outline">'
               '<path s:display="none" d="M10 10 L110 10"/>'
               '<path display="inline" s:stroke="none" d="M10 50 L110 50"/>'
               '</g></svg>')
        full = esl.evaluate_svg(svg, "full")
        geo = esl.evaluate_svg(svg, "geometry")
        self.assertEqual(geo["geometry"]["n_segments"],
                         full["geometry"]["n_segments"])
        selected = esl.select_layer(svg, "geometry")
        root = ET.fromstring(selected)
        paths = [el for el in root.iter() if str(el.tag).endswith("path")]
        self.assertEqual(len(paths), 2)
        self.assertEqual(
            paths[0].get("{http://www.w3.org/2000/svg}display"), "none")
        self.assertIsNone(paths[0].get("display"))
        self.assertEqual(paths[1].get("display"), "inline")
        self.assertEqual(
            paths[1].get("{http://www.w3.org/2000/svg}stroke"), "none")
        self.assertIsNone(paths[1].get("stroke"))

    def test_selected_use_keeps_its_unlayered_target_in_defs(self):
        svg = make_svg(
            '<path id="edge" d="M10 10 L110 10"/>'
            '<use class="visible" href="#edge" transform="translate(0,100)"/>'
            '<path class="visible" d="M10 50 L110 50"/>')
        geo = esl.evaluate_svg(svg, "geometry")
        self.assertTrue(geo["evaluable"])
        self.assertEqual(geo["geometry"]["n_segments"], 2)
        selected = esl.select_layer(svg, "geometry")
        root = ET.fromstring(selected)
        defs = [el for el in root if str(el.tag).endswith("defs")]
        self.assertEqual(len(defs), 1)
        self.assertIn("__usvgref_", selected)

    def test_selected_use_partially_kept_target_uses_original_subtree(self):
        svg = make_svg(
            '<g id="shape"><path class="visible" d="M10 10 L110 10"/>'
            '<path d="M10 30 L110 30"/></g>'
            '<use class="visible" href="#shape" y="100"/>')
        geo = esl.evaluate_svg(svg, "geometry")
        self.assertTrue(geo["evaluable"])
        # direct filtered visible line (1) + full original shape via use (2)
        self.assertEqual(geo["geometry"]["n_segments"], 3)

    def test_reference_target_with_only_metadata_kept_expands_full_original(self):
        svg = make_svg(
            '<g id="edge"><title>Edge</title>'
            '<path d="M10 10 L110 10"/></g>'
            '<use class="visible" href="#edge"/>')
        geo = esl.evaluate_svg(svg, "geometry")
        self.assertTrue(geo["evaluable"])
        self.assertEqual(geo["geometry"]["n_segments"], 1)

    def test_reference_copies_have_unique_ids_and_deterministic_hash(self):
        import os
        import subprocess
        svg = make_svg(
            '<g id="shape"><path id="edge" class="visible" '
            'd="M10 10 L110 10"/><path id="inner" d="M10 30 L110 30"/></g>'
            '<use class="visible" href="#shape"/><use class="visible" '
            'href="#edge" transform="translate(0,100)"/>')
        selected = esl.select_layer(svg, "geometry")
        root = ET.fromstring(selected)
        ids = [el.get("id") for el in root.iter() if el.get("id")]
        self.assertEqual(len(ids), len(set(ids)))
        code = ("import sys, hashlib; sys.path.insert(0, 'scripts'); "
                "import eval_structure_layers as e; "
                f"print(hashlib.sha256(e.select_layer({svg!r}, 'geometry')"
                ".encode()).hexdigest())")
        digests = []
        for seed in ("1", "2"):
            env = {**os.environ, "PYTHONHASHSEED": seed}
            out = subprocess.check_output([sys.executable, "-c", code],
                                          cwd=str(ROOT), env=env)
            digests.append(out.decode().strip())
        self.assertEqual(digests[0], digests[1])

    def test_plain_namespace_element_keeps_no_namespace(self):
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
               '<defs><data xmlns=""/></defs>'
               '<g id="outline"><path d="M10 10 L110 10"/></g></svg>')
        selected = esl.select_layer(svg, "geometry")
        root = ET.fromstring(selected)
        self.assertEqual(root.tag, "{http://www.w3.org/2000/svg}svg")
        data = next(el for el in root.iter() if str(el.tag).endswith("data"))
        self.assertEqual(data.tag, "data")

    def test_deep_tspan_is_depth_checked_in_every_mode(self):
        svg = make_svg(
            '<text class="text">' + '<tspan>' * 405 + 'x'
            + '</tspan>' * 405 + '</text>'
            '<path class="visible" d="M10 10 L110 10"/>')
        for mode in ("full", "geometry", "annotation"):
            rep = esl.evaluate_svg(svg, mode)
            self.assertFalse(rep["evaluable"], mode)
            self.assertEqual(rep["not_evaluable_reason"], "xml_too_deep",
                             mode)
        with self.assertRaises(ValueError):
            esl.select_layer(svg, "full")

    def test_concurrent_external_namespace_registration_is_isolated(self):
        import threading
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:foo="urn:foo" '
               'viewBox="0 0 512 512"><g id="outline" foo:bar="1">'
               '<path d="M10 10 L110 10"/></g></svg>')
        baseline = esl.select_layer(svg, "geometry")
        saved = dict(ET._namespace_map)
        stop = threading.Event()

        def register():
            i = 0
            while not stop.is_set():
                ET.register_namespace(f"ext{i % 3}", f"urn:other{i % 3}")
                i += 1

        thread = threading.Thread(target=register)
        thread.start()
        try:
            for _ in range(20):
                self.assertEqual(esl.select_layer(svg, "geometry"), baseline)
        finally:
            stop.set()
            thread.join()
            ET._namespace_map.clear()
            ET._namespace_map.update(saved)

    def test_serialization_leaves_et_namespace_map_untouched(self):
        svg = make_svg(f'<g id="outline">{dup_pair(10)}</g>')
        before = dict(ET._namespace_map)
        esl.select_layer(svg, "geometry")
        esl.evaluate_svg(svg, "geometry")
        self.assertEqual(dict(ET._namespace_map), before)

    def test_foreign_registration_does_not_change_filtered_sha(self):
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" '
               'xmlns:foo="urn:foo" viewBox="0 0 512 512">'
               '<g id="outline" foo:bar="1"><path d="M10 10 L110 10"/></g>'
               '</svg>')
        saved = dict(ET._namespace_map)
        try:
            a = esl.evaluate_svg(svg, "geometry")
            ET.register_namespace("zz", "urn:foo")
            b = esl.evaluate_svg(svg, "geometry")
            self.assertEqual(dict(ET._namespace_map),
                             {**saved, "urn:foo": "zz"})
        finally:
            ET._namespace_map.clear()
            ET._namespace_map.update(saved)
        self.assertEqual(a["layer"]["filtered_sha256"],
                         b["layer"]["filtered_sha256"])
        self.assertEqual(esl.select_layer(svg, "geometry"),
                         esl.select_layer(svg, "geometry"))

    def test_mixed_text_with_excluded_tspan_keeps_tails(self):
        svg = make_svg(
            '<text class="text">A<tspan class="text">B</tspan>C'
            '<tspan class="visible">D</tspan>E</text>')
        selected = esl.select_layer(svg, "annotation")
        root = ET.fromstring(selected)
        text = next(el for el in root.iter() if str(el.tag).endswith("text"))
        self.assertEqual("".join(text.itertext()), "ABCE")

    def test_deep_defs_and_full_depth_contract(self):
        deep_defs = make_svg(
            '<defs>' + '<g>' * 1000 + '<path d="M10 10 L110 10"/>'
            + '</g>' * 1000 + '</defs>'
            '<g id="outline"><path d="M10 10 L110 10"/></g>')
        with self.assertRaises(ValueError):
            esl.select_layer(deep_defs, "geometry")
        rep = esl.evaluate_svg(deep_defs, "geometry")
        self.assertFalse(rep["evaluable"])
        self.assertEqual(rep["not_evaluable_reason"], "xml_too_deep")
        deep405 = make_svg(
            '<g>' * (esl.MAX_LAYER_DEPTH + 5)
            + '<path d="M10 10 L110 10"/>'
            + '</g>' * (esl.MAX_LAYER_DEPTH + 5))
        full = esl.evaluate_svg(deep405, "full")
        self.assertFalse(full["evaluable"])
        self.assertEqual(full["not_evaluable_reason"], "xml_too_deep")

    def test_deep_nesting_is_not_evaluable_not_recursion_error(self):
        depth = esl.MAX_LAYER_DEPTH + 5
        inner = ('<g class="visible">' * depth
                 + '<path d="M10 10 L110 10"/>' + '</g>' * depth)
        svg = make_svg(inner)
        rep = esl.evaluate_svg(svg, "geometry")
        self.assertFalse(rep["evaluable"])
        self.assertEqual(rep["not_evaluable_reason"], "xml_too_deep")
        self.assertEqual(rep["layer"]["mode"], "geometry")
        self.assertIsNone(rep["layer"]["element_layers"])
        with self.assertRaises(ValueError):
            esl.select_layer(svg, "geometry")
        # full mode also returns a report rather than RecursionError
        deep = ('<g>' * 1200 + '<path d="M10 10 L110 10"/>' + '</g>' * 1200)
        full = esl.evaluate_svg(make_svg(deep), "full")
        self.assertFalse(full["evaluable"])
        self.assertEqual(full["not_evaluable_reason"], "xml_too_deep")


class Exp002RegressionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixtures = json.loads(FIXTURES.read_text(encoding="utf-8"))
        cls.validate = json.loads(VALIDATE.read_text(encoding="utf-8"))
        cls.rows = {row["part"] + ".svg": row
                    for row in cls.validate["synth_rows"]}

    def test_totals_match_results_validate(self):
        total_full = total_geo = 0
        for name, rec in self.fixtures["svgs"].items():
            svg = rec["svg"]
            full = esl.evaluate_svg(svg, "full", name=name)
            geo = esl.evaluate_svg(svg, "geometry", name=name)
            want = self.rows[name]
            self.assertEqual(full["summary"]["n_issues"],
                             want["structure_full"]["n_issues"], name)
            self.assertEqual(full["summary"]["by_type"],
                             want["structure_full"]["by_type"], name)
            self.assertEqual(geo["summary"]["n_issues"],
                             want["structure_geometry_only"]["n_issues"],
                             name)
            self.assertEqual(geo["summary"]["by_type"],
                             want["structure_geometry_only"]["by_type"],
                             name)
            self.assertLessEqual(geo["summary"]["n_issues"],
                                 full["summary"]["n_issues"], name)
            self.assertLessEqual(geo["summary"]["n_issues"], 14, name)
            total_full += full["summary"]["n_issues"]
            total_geo += geo["summary"]["n_issues"]
        self.assertEqual(len(self.fixtures["svgs"]), 10)
        self.assertEqual(len(self.rows), 10)
        self.assertEqual(total_full, 234)
        self.assertEqual(total_geo, 70)
        self.assertEqual(total_geo, self.validate["synth"]
                         ["structure_issues_geometry_only"])
        self.assertEqual(total_full, self.validate["synth"]
                         ["structure_issues_full"])

    def test_fixture_hashes_match_bundle(self):
        for name, rec in self.fixtures["svgs"].items():
            digest = hashlib.sha256(rec["svg"].encode("utf-8")).hexdigest()
            self.assertEqual(digest, rec["sha256"], name)

    def test_annotation_mode_evaluates_all_ten(self):
        counts = {}
        for name, rec in self.fixtures["svgs"].items():
            ann = esl.evaluate_svg(rec["svg"], "annotation", name=name)
            self.assertTrue(ann["evaluable"], name)
            counts[name] = ann["summary"]["n_issues"]
        # annotation furniture alone is 15 issues across the ten sheets
        self.assertEqual(counts, {
            "boss_plate.svg": 2, "cbore_plate.svg": 2, "flange.svg": 2,
            "hex_spacer.svg": 1, "lbracket.svg": 1, "plate4.svg": 1,
            "shaft.svg": 3, "slot_block.svg": 1, "uchannel.svg": 0,
            "washer.svg": 2})


if __name__ == "__main__":
    unittest.main()
