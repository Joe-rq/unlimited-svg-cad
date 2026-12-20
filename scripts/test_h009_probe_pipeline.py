#!/usr/bin/env python3
"""Regression tests for the #35 probe pipeline scripts (local, CPU, no torch).

Covers the pure/offline parts: probe_common.prepare_model_dir, length smoke item picker and
bundle picker, probe_infer.adapter_digest, train bundle config, report rule functions.

Run: DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib uv run --no-project --with numpy --with scipy \
         python scripts/test_h009_probe_pipeline.py
"""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import h009_length_smoke as ls  # noqa: E402
import h009_make_length_smoke_bundle as mlb  # noqa: E402
import h009_make_probe_bundle as mpb  # noqa: E402
import h009_make_train_bundle as mtb  # noqa: E402
import h009_make_train_subset as mt  # noqa: E402
import h009_probe_common as pc  # noqa: E402
import h009_probe_freeze as pf  # noqa: E402
import h009_probe_infer as pi  # noqa: E402
import h009_probe_report as pr  # noqa: E402


class PrepareModelDirTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.snap = self.base / "snap"
        self.snap.mkdir()
        (self.snap / "config.json").write_text("{}")
        (self.snap / "model-00001-of-000001.safetensors").write_bytes(b"WEIGHTS")
        (self.snap / "modeling_unlimitedsvg.py").write_text(
            "def forward():\n" + pc.MODELING_ANCHOR + "\n    pass\n")
        (self.snap / "tokenizer.json").write_text("{}")

    def tearDown(self):
        self.tmp.cleanup()

    def test_copies_small_files_symlinks_weights_and_patches_copy_only(self):
        orig = (self.snap / "modeling_unlimitedsvg.py").read_text()
        info = pc.prepare_model_dir(self.snap, self.base / "work")
        work = self.base / "work"
        self.assertTrue((work / "model-00001-of-000001.safetensors").is_symlink())
        self.assertEqual((work / "config.json").read_text(), "{}")
        src = (work / "modeling_unlimitedsvg.py").read_text()
        self.assertIn(pc.MODELING_CLONE + pc.MODELING_ANCHOR, src)
        self.assertEqual((self.snap / "modeling_unlimitedsvg.py").read_text(), orig)
        self.assertEqual(info["patched_model_sha256"],
                         hashlib.sha256(src.encode()).hexdigest())
        # idempotent: a second call does not double-insert the clone line
        pc.prepare_model_dir(self.snap, work)
        src2 = (work / "modeling_unlimitedsvg.py").read_text()
        self.assertEqual(src2.count("inputs_embeds = inputs_embeds.clone()"), 1)

    def test_missing_anchor_or_bad_snapshot_raises(self):
        (self.snap / "modeling_unlimitedsvg.py").write_text("no anchor here\n")
        with self.assertRaises(SystemExit):
            pc.prepare_model_dir(self.snap, self.base / "work")
        self.snap2 = self.base / "snap2"
        self.snap2.mkdir()
        with self.assertRaises(SystemExit):
            pc.prepare_model_dir(self.snap2, self.base / "work2")


class VerifyBundleFilesTests(unittest.TestCase):
    def _make(self, d: Path):
        (d / "a.py").write_text("print(1)\n")
        (d / "manifest.json").write_text(json.dumps({"files": {
            "a.py": hashlib.sha256(b"print(1)\n").hexdigest()}}))

    def test_valid_bundle_passes_and_extra_file_fails(self):
        with tempfile.TemporaryDirectory() as d:
            b = Path(d)
            self._make(b)
            self.assertIn("files", pc.verify_bundle_files(b))
            (b / "extra.txt").write_text("x")
            with self.assertRaises(SystemExit):
                pc.verify_bundle_files(b)

    def test_sha_mismatch_and_tampered_manifest_raise(self):
        with tempfile.TemporaryDirectory() as d:
            b = Path(d)
            self._make(b)
            (b / "a.py").write_text("print(2)\n")
            with self.assertRaises(SystemExit):
                pc.verify_bundle_files(b)
            (b / "manifest.json").write_text(json.dumps({"files": {"../x": "0" * 64}}))
            with self.assertRaises(SystemExit):
                pc.verify_bundle_files(b)


class LengthSmokePickTests(unittest.TestCase):
    def test_pick_item_matches_case_and_missing_raises(self):
        with tempfile.TemporaryDirectory() as d:
            b = Path(d)
            (b / "items.jsonl").write_text(
                "\n".join(json.dumps({"max_seq_len": c, "image": f"images/{c}.png"})
                          for c in (3072, 4096, 8192)) + "\n")
            self.assertEqual(ls._pick_item(b, 4096)["image"], "images/4096.png")
            with self.assertRaises(SystemExit):
                ls._pick_item(b, 12345)


class AdapterDigestTests(unittest.TestCase):
    def test_digest_is_deterministic_and_sensitive(self):
        with tempfile.TemporaryDirectory() as d:
            ad = Path(d)
            (ad / "adapter_model.safetensors").write_bytes(b"A")
            (ad / "adapter_config.json").write_text("{}")
            a = pi.adapter_digest(ad)
            self.assertEqual(a, pi.adapter_digest(ad))
            (ad / "adapter_model.safetensors").write_bytes(b"B")
            self.assertNotEqual(a, pi.adapter_digest(ad))


class BundleBuilderTests(unittest.TestCase):
    def test_voron_items_need_20_pngs(self):
        with tempfile.TemporaryDirectory() as d:
            ood = Path(d)
            (ood / "png").mkdir()
            for i in range(19):
                (ood / "png" / f"p{i:02d}.png").write_bytes(b"x")
            with self.assertRaises(SystemExit):
                mpb.pack_voron_items(ood)
            (ood / "png" / "p19.png").write_bytes(b"x")
            items, packed = mpb.pack_voron_items(ood)
            self.assertEqual(len(items), 20)
            self.assertTrue(all(it["layer"] == "OOD" for it in items))
            self.assertEqual(len(packed.decode().splitlines()), 20)

    def test_length_smoke_pick_longest_within_budget(self):
        cands = [
            {"drawing_id": "a-d0", "view": "front", "family": "plate", "part_id": "a",
             "tokens_view": 2000, "eligible": True},
            {"drawing_id": "b-d0", "view": "front", "family": "plate", "part_id": "b",
             "tokens_view": 2011, "eligible": True},
            {"drawing_id": "c-d0", "view": "front", "family": "plate", "part_id": "c",
             "tokens_view": 2012, "eligible": True},
            {"drawing_id": "d-d0", "view": "front", "family": "plate", "part_id": "d",
             "tokens_view": 3000, "eligible": True},
            {"drawing_id": "e-d0", "view": "front", "family": "plate", "part_id": "e",
             "tokens_view": 3035, "eligible": False},
            {"drawing_id": "f-d0", "view": "front", "family": "plate", "part_id": "f",
             "tokens_view": 7131, "eligible": True},
            {"drawing_id": "g-d0", "view": "front", "family": "plate", "part_id": "g",
             "tokens_view": 7000, "eligible": True},
        ]
        picks = mlb.pick_items(cands)
        self.assertEqual(picks[3072]["drawing_id"], "b-d0")     # 2011 fits, 2012 does not
        self.assertEqual(picks[4096]["drawing_id"], "d-d0")     # 3035 ineligible, 3000 best
        self.assertEqual(picks[8192]["drawing_id"], "f-d0")     # 7131 exactly
        with self.assertRaises(SystemExit):
            mlb.pick_items([c for c in cands if c["tokens_view"] > 2011])


class LengthSmokeSelectionTests(unittest.TestCase):
    def test_picks_highest_passing_case(self):
        cases = [
            {"case": 8192, "status": "oom", "peak_reserved_gib": None,
             "step_seconds_median": None},
            {"case": 4096, "status": "ok", "peak_reserved_gib": 17.2,
             "step_seconds_median": 2.5},
            {"case": 3072, "status": "ok", "peak_reserved_gib": 14.8,
             "step_seconds_median": 2.0},
        ]
        self.assertEqual(pf.select_case(cases)["case"], 4096)

    def test_rejects_memory_or_time_failures(self):
        cases = [
            {"case": 4096, "status": "ok", "peak_reserved_gib": 23.0,
             "step_seconds_median": 2.5},
            {"case": 3072, "status": "ok", "peak_reserved_gib": 14.8,
             "step_seconds_median": 15.0},          # 1000 * 15 s > 4 h
        ]
        self.assertIsNone(pf.select_case(cases))
        cases[1]["step_seconds_median"] = 2.0
        self.assertEqual(pf.select_case(cases)["case"], 3072)


class TrainBundleConfigTests(unittest.TestCase):
    def test_config_matches_frozen_defaults(self):
        cfg = mtb.build_config(8192, "deadbeef")
        self.assertEqual(cfg["n_samples"], 1000)
        self.assertEqual(cfg["max_steps"], 125)
        self.assertEqual(cfg["learning_rate"], 0.0001)
        self.assertEqual(cfg["lr_scheduler"], "cosine")
        self.assertEqual(cfg["warmup_ratio"], 0.05)
        self.assertEqual(cfg["gradient_accumulation_steps"], 8)
        self.assertEqual(cfg["lora_r"], 16)
        self.assertEqual(cfg["lora_alpha"], 32)
        self.assertEqual(cfg["seed"], 42)
        self.assertEqual(cfg["max_seq_len"], 8192)
        self.assertEqual(mt.budget_for(cfg["max_seq_len"]), 7131)


def _row(f1, renderable=True, present=True, status="ok"):
    return {"line_f1": f1, "renderable": renderable, "svg_present": present,
            "gen_status": status}


class ReportRuleTests(unittest.TestCase):
    def test_paired_f1_counts_wins_losses_severe(self):
        base = {"a": _row(0.50), "b": _row(0.90), "c": _row(0.70), "d": _row(0.80)}
        other = {"a": _row(0.60), "b": _row(0.90), "c": _row(0.50), "d": _row(0.95)}
        st = pr.paired_f1(base, other, ["a", "b", "c", "d"])
        self.assertEqual(st["wins"], 2)            # a (+0.10), d (+0.15)
        self.assertEqual(st["losses"], 1)          # c (-0.20, also severe)
        self.assertEqual(st["ties"], 1)
        self.assertEqual(st["severe_degradation"], 1)
        self.assertAlmostEqual(st["mean_diff"], (0.10 + 0.0 - 0.20 + 0.15) / 4, places=6)
        self.assertAlmostEqual(st["sign_p"], pr.h5.exact_sign_p(2, 1), places=12)
        self.assertFalse(st["passes"])             # mean diff 0.0125 < 0.03 and severe present

    def test_paired_f1_unrenderable_counts_zero(self):
        base = {"a": _row(0.40)}
        other = {"a": _row(None, renderable=False)}
        st = pr.paired_f1(base, other, ["a"])
        self.assertEqual(st["losses"], 1)
        self.assertEqual(st["severe_degradation"], 1)

    def test_consistency_transitions_and_stats(self):
        base = {"i1": {"cons": {"s1": ("pass",), "s2": ("fail_geom",), "s3": ("na",)}},
                "i2": {"cons": {"s4": ("fail_geom",), "s5": ("pass",)}}}
        other = {"i1": {"cons": {"s1": ("pass",), "s2": ("pass",), "s3": ("na",)}},
                 "i2": {"cons": {"s4": ("pass",), "s5": ("fail_geom",)}}}
        trans = pr.consistency_transitions(base, other, ["i1", "i2"])
        self.assertEqual(len(trans), 5)
        st = pr.consistency_stats(trans, reps=200)
        self.assertEqual(st["n_evaluable"], 4)
        self.assertEqual(st["fail_to_pass"], 2)
        self.assertEqual(st["pass_to_fail"], 1)
        self.assertAlmostEqual(st["delta"], 0.25)
        self.assertEqual(st["base_pass"], 2)
        self.assertEqual(st["other_pass"], 3)

    def test_consistency_key_mismatch_raises(self):
        base = {"i1": {"cons": {"s1": ("pass",)}}}
        other = {"i1": {"cons": {"s2": ("pass",)}}}
        with self.assertRaises(SystemExit):
            pr.consistency_transitions(base, other, ["i1"])

    def test_decide_truth_table(self):
        self.assertEqual(pr.decide(False, True, True, True)[0], "uncertain")
        self.assertEqual(pr.decide(True, False, True, True)[0], "refuted")
        self.assertEqual(pr.decide(True, True, True, False)[0], "refuted")
        self.assertEqual(pr.decide(True, True, False, True)[0], "refuted")
        self.assertEqual(pr.decide(True, True, True, True)[0], "supported")


if __name__ == "__main__":
    unittest.main(verbosity=2)
