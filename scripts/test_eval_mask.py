#!/usr/bin/env python3
"""Regression tests for scripts/eval_mask.py (#34).

Checks the letterbox placement arithmetic, PNG -> mask behaviour (non-square,
transparent background, input types, threshold), the non-uniform-stretch
counterexample, and same-image SVG/PNG line F1 >= 0.95 on the ten committed
exp002 fixtures rendered to a non-square PNG.

Run: DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib .venv/bin/python \\
         scripts/test_eval_mask.py
"""
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import eval_mask as em  # noqa: E402
import eval_render  # noqa: E402

FIXTURES = (ROOT / "docs/experiments/exp004-dimension-metrics/fixtures/"
            "exp002_synth_svgs.json")


def bbox(mask):
    ys, xs = np.nonzero(mask)
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


class LetterboxPlacementTest(unittest.TestCase):
    def test_landscape_pads_top_and_bottom(self):
        self.assertEqual(em.letterbox_placement(400, 100, 512),
                         (512, 128, 0, 192))

    def test_portrait_pads_left_and_right(self):
        self.assertEqual(em.letterbox_placement(100, 400, 512),
                         (128, 512, 192, 0))

    def test_square_fills_the_canvas(self):
        self.assertEqual(em.letterbox_placement(300, 300, 512),
                         (512, 512, 0, 0))

    def test_extreme_aspect_keeps_at_least_one_pixel(self):
        w, h, x, y = em.letterbox_placement(1000, 1, 512)
        self.assertEqual((w, h, x, y), (512, 1, 0, 255))

    def test_invalid_arguments_raise(self):
        with self.assertRaises(ValueError):
            em.letterbox_placement(100, 100, 0)
        with self.assertRaises(ValueError):
            em.letterbox_placement(0, 100, 512)


class PngToMaskTest(unittest.TestCase):
    def _canvas(self, mode="RGB"):
        return Image.new(mode, (200, 100), (255, 255, 255))

    def test_non_square_png_is_letterboxed_not_stretched(self):
        im = self._canvas()
        ImageDraw.Draw(im).rectangle([0, 40, 199, 59], fill=(0, 0, 0))
        mask = em.png_to_mask(im, size=128, ink_threshold=200)
        self.assertEqual(mask.shape, (128, 128))
        self.assertEqual(mask.dtype, np.bool_)
        x0, y0, x1, y1 = bbox(mask)
        self.assertEqual((x0, x1), (0, 128))
        # 200x100 -> scale 0.64 -> 128x64 placed at y=32; rows 40..59 map to
        # 32+40*0.64=57.6 .. 32+60*0.64=70.4
        self.assertAlmostEqual(y0, 58, delta=1)
        self.assertAlmostEqual(y1, 70, delta=1)
        # the letterbox bands are white (no ink), the content spans the width
        self.assertFalse(mask[:50].any())
        self.assertFalse(mask[78:].any())

    def test_portrait_png_is_letterboxed(self):
        im = Image.new("RGB", (100, 200), (255, 255, 255))
        ImageDraw.Draw(im).rectangle([40, 0, 59, 199], fill=(0, 0, 0))
        mask = em.png_to_mask(im, size=128, ink_threshold=200)
        x0, y0, x1, y1 = bbox(mask)
        self.assertEqual((y0, y1), (0, 128))
        self.assertAlmostEqual(x0, 58, delta=1)
        self.assertAlmostEqual(x1, 70, delta=1)

    def test_square_png_fills_canvas(self):
        im = Image.new("RGB", (64, 64), (255, 255, 255))
        ImageDraw.Draw(im).rectangle([0, 0, 63, 63], outline=(0, 0, 0), width=2)
        mask = em.png_to_mask(im, size=128, ink_threshold=200)
        x0, y0, x1, y1 = bbox(mask)
        self.assertEqual((x0, y0, x1, y1), (0, 0, 128, 128))

    def test_transparent_background_is_white_not_ink(self):
        im = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
        ImageDraw.Draw(im).line([(50, 10), (50, 90)], fill=(0, 0, 0, 255),
                                width=2)
        mask = em.png_to_mask(im, size=64, ink_threshold=200)
        self.assertGreater(int(mask.sum()), 0)
        self.assertLess(int(mask.sum()), 64 * 64 // 10)
        self.assertTrue(mask[:, 30:34].any())
        self.assertFalse(mask[:, :10].any())
        self.assertFalse(mask[:, 54:].any())

    def test_accepts_bytes_path_and_image_identically(self):
        im = Image.new("RGB", (120, 60), (255, 255, 255))
        ImageDraw.Draw(im).rectangle([10, 10, 100, 50], fill=(0, 0, 0))
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "x.png"
            path.write_bytes(buf.getvalue())
            a = em.png_to_mask(im, size=128)
            b = em.png_to_mask(buf.getvalue(), size=128)
            c = em.png_to_mask(path, size=128)
        np.testing.assert_array_equal(a, b)
        np.testing.assert_array_equal(a, c)

    def test_ink_threshold_is_honoured(self):
        im = Image.new("RGB", (50, 50), (255, 255, 255))
        ImageDraw.Draw(im).rectangle([0, 0, 24, 49], fill=(210, 210, 210))
        self.assertFalse(em.png_to_mask(im, 64, 200).any())
        self.assertTrue(em.png_to_mask(im, 64, 230).any())

    def test_invalid_size_raises(self):
        im = Image.new("RGB", (10, 10), (255, 255, 255))
        for bad in (0, -1, em.MAX_SIZE + 1, True):
            with self.assertRaises(ValueError):
                em.png_to_mask(im, size=bad)
        for bad in (-1, 0, 256):
            with self.assertRaises(ValueError):
                em.png_to_mask(im, size=16, ink_threshold=bad)
        for bad in (-1, float('nan'), float('inf'), True, 100.0):
            with self.assertRaises(ValueError):
                em.svg_png_line_f1('<svg/>', im, tol=bad)

    def test_pixel_cap_and_bad_image_bytes(self):
        import struct
        import zlib

        def chunk(tag, data):
            crc = zlib.crc32(tag + data) & 0xffffffff
            return struct.pack(">I", len(data)) + tag + data + \
                struct.pack(">I", crc)

        header = b"\x89PNG\r\n\x1a\n" + chunk(
            b"IHDR", struct.pack(">IIBBBBB", 6000, 6000, 8, 2, 0, 0, 0)
        ) + chunk(b"IEND", b"")
        with self.assertRaises(ValueError):
            em.png_to_mask(header, size=64)
        with self.assertRaises(ValueError):
            em.png_to_mask(b"not an image", size=64)


class SameImagePairTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import cairosvg
        cls.cairosvg = cairosvg
        cls.fixtures = json.loads(FIXTURES.read_text(encoding="utf-8"))["svgs"]

    def svg2png(self, svg, width, height):
        return self.cairosvg.svg2png(
            bytestring=svg.encode("utf-8"), output_width=width,
            output_height=height, background_color="white")

    def test_exp002_fixtures_svg_vs_non_square_png_f1_ge_095(self):
        for name, rec in self.fixtures.items():
            svg = rec["svg"]
            png = self.svg2png(svg, 1000, 707)
            f1 = em.svg_png_line_f1(svg, png, size=512, tol=2.0,
                                    ink_threshold=200)
            self.assertGreaterEqual(f1, 0.95, f"{name}: {f1}")

    def test_non_uniform_stretch_is_the_wrong_rule(self):
        """The same pair stretched to a square falls far below the letterboxed one."""
        rec = self.fixtures["boss_plate.svg"]
        svg = rec["svg"]
        png = self.svg2png(svg, 1000, 707)
        svg_mask = eval_render.svg_to_mask(svg, 512, 200)
        with Image.open(io.BytesIO(png)) as im:
            stretched = np.asarray(
                im.convert("L").resize((512, 512), Image.LANCZOS)) < 200
        stretched_f1 = eval_render.line_f1(svg_mask, stretched, 2.0)
        letterboxed_f1 = eval_render.line_f1(
            svg_mask, em.png_to_mask(png, 512, 200), 2.0)
        self.assertGreaterEqual(letterboxed_f1, 0.95)
        self.assertLess(stretched_f1, 0.5)

    def test_very_non_square_synthetic_pair(self):
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 100">'
               '<path d="M10 10 L150 10 L150 90 L10 90 Z" fill="none" '
               'stroke="black" stroke-width="2"/>'
               '<circle cx="330" cy="50" r="30" fill="none" stroke="black" '
               'stroke-width="2"/></svg>')
        png = self.svg2png(svg, 400, 100)
        svg_mask = eval_render.svg_to_mask(svg, 512, 200)
        png_mask = em.png_to_mask(png, size=512, ink_threshold=200)
        self.assertGreaterEqual(
            eval_render.line_f1(svg_mask, png_mask, 2.0), 0.95)
        x0, y0, x1, y1 = bbox(png_mask)
        # 400x100 -> 512x128 placed at y=192; ink spans nearly the full width
        self.assertLessEqual(abs(y0 - 202), 2)
        self.assertLessEqual(abs(y1 - 310), 2)
        self.assertGreater(x1 - x0, 440)

    def test_viewport_viewbox_aspect_mismatch_is_rejected(self):
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="1200" '
               'height="600" viewBox="0 0 600 600">'
               '<rect x="40" y="40" width="520" height="520" fill="none" '
               'stroke="black" stroke-width="5"/></svg>')
        png = self.svg2png(svg, 1200, 600)
        with self.assertRaises(ValueError):
            em.svg_png_line_f1(svg, png)

    def test_square_viewport_matches_native_png(self):
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="512" '
               'height="512" viewBox="0 0 600 600">'
               '<rect x="40" y="40" width="520" height="520" fill="none" '
               'stroke="black" stroke-width="5"/></svg>')
        png = self.svg2png(svg, 512, 512)
        self.assertGreaterEqual(em.svg_png_line_f1(svg, png), 0.95)

    def test_viewport_viewbox_aspect_mismatch_mixed_units(self):
        for width, height in (("1200px", "600"), ("12.5in", "600px"),
                               ("1.2e3", "600")):
            svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
                   f'height="{height}" viewBox="0 0 600 600">'
                   '<rect x="40" y="40" width="520" height="520" fill="none" '
                   'stroke="black" stroke-width="5"/></svg>')
            png = self.svg2png(svg, 1200, 600)
            with self.assertRaises(ValueError):
                em.svg_png_line_f1(svg, png)

    def test_small_size_mask_does_not_validate_default_tol(self):
        im = Image.new("L", (20, 20), 255)
        mask = em.png_to_mask(im, size=16)
        self.assertEqual(mask.shape, (16, 16))
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="16" '
               'height="16" viewBox="0 0 16 16">'
               '<rect x="2" y="2" width="12" height="12" fill="none" '
               'stroke="black"/></svg>')
        png = self.svg2png(svg, 16, 16)
        self.assertGreaterEqual(em.svg_png_line_f1(svg, png, size=16,
                                                   tol=0.0), 0.95)

    def test_malformed_svg_api_raises_value_error(self):
        png = self.svg2png(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">'
            '<path d="M1 1 L9 9" stroke="black"/></svg>', 100, 100)
        with self.assertRaises(ValueError):
            em.svg_png_line_f1("<svg>", png)

    def test_no_viewbox_no_absolute_size_is_a_known_limit(self):
        """Documented precondition: without viewBox / absolute width-height the
        SVG side resolves 100% against the 512 viewport and does not match a
        letterboxed native PNG."""
        svg = ('<svg xmlns="http://www.w3.org/2000/svg">'
               '<rect x="10" y="10" width="180" height="80" fill="none" '
               'stroke="black" stroke-width="2"/></svg>')
        png = self.svg2png(svg, 300, 150)
        self.assertLess(em.svg_png_line_f1(svg, png), 0.95)

    def test_ink_extents_follow_letterbox_placement(self):
        """png_to_mask's ink lands inside the box letterbox_placement predicts."""
        for w, h in ((400, 100), (100, 400), (300, 300), (160, 90)):
            im = Image.new("RGB", (w, h), (255, 255, 255))
            ImageDraw.Draw(im).rectangle([0, 0, w - 1, h - 1],
                                         outline=(0, 0, 0), width=2)
            mask = em.png_to_mask(im, size=256, ink_threshold=200)
            _, _, x, y = em.letterbox_placement(w, h, 256)
            nw, nh, _, _ = em.letterbox_placement(w, h, 256)
            mx0, my0, mx1, my1 = bbox(mask)
            for got, want in ((mx0, x), (my0, y),
                              (mx1, x + nw), (my1, y + nh)):
                self.assertLessEqual(abs(got - want), 2,
                                     f"{w}x{h}: {mask.shape}")


if __name__ == "__main__":
    unittest.main()
