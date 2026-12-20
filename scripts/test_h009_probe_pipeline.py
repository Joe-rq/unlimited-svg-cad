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
            {"case": 8192, "status": "oom", "peak_reserved_gib": None,
             "step_seconds_median": None},
            {"case": 4096, "status": "ok", "peak_reserved_gib": 23.0,
             "step_seconds_median": 2.5},
            {"case": 3072, "status": "ok", "peak_reserved_gib": 14.8,
             "step_seconds_median": 15.0},          # 1000 * 15 s > 4 h
        ]
        with self.assertRaises(ValueError):
            pf.select_case(cases)
        cases[2]["step_seconds_median"] = 2.0
        self.assertEqual(pf.select_case(cases)["case"], 3072)

    def test_incomplete_cases_or_bad_status_raise(self):
        ok = {"case": 4096, "status": "ok", "peak_reserved_gib": 17.2,
              "step_seconds_median": 2.5}
        oom = {"case": 8192, "status": "oom", "peak_reserved_gib": None,
               "step_seconds_median": None}
        low = {"case": 3072, "status": "ok", "peak_reserved_gib": 14.8,
               "step_seconds_median": 2.0}
        with self.assertRaises(ValueError):        # 8192 record deleted
            pf.select_case([ok, low])
        err = dict(low, status="error")
        with self.assertRaises(ValueError):
            pf.select_case([oom, ok, err])
        dup = [ok, ok, low]
        with self.assertRaises(ValueError):
            pf.select_case(dup)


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


class ExactBoundaryTests(unittest.TestCase):
    def _rows(self, f1s):
        return {f"i{k}": {"line_f1": v, "renderable": True, "svg_present": True,
                          "gen_status": "ok"} for k, v in enumerate(f1s)}

    def test_mean_diff_threshold_uses_exact_micro_sum_not_rounded_mean(self):
        n = 100
        base = self._rows([0.5] * n)
        other = self._rows([0.5 + 0.03] * 99 + [0.5 + 0.029999])
        st = pr.paired_f1(base, other, list(base))
        self.assertEqual(st["mean_diff_micro_sum"], 2_999_999)
        self.assertEqual(st["mean_diff"], 0.03)        # display rounds to 0.03 ...
        self.assertFalse(st["passes"])                 # ... but the exact rule does not pass
        other = self._rows([0.5 + 0.03] * n)
        st = pr.paired_f1(base, other, list(base))
        self.assertEqual(st["mean_diff_micro_sum"], 3_000_000)
        self.assertTrue(st["passes"])

    def test_win_loss_and_severe_thresholds_are_exact(self):
        base = self._rows([0.50, 0.50, 0.50, 0.50, 0.50, 0.50])
        other = self._rows([0.505001, 0.494999, 0.505, 0.495, 0.50, 0.40])
        st = pr.paired_f1(base, other, list(base))
        # +0.005001 win; -0.005001 and -0.10 are losses; +-0.005 exactly and 0 are ties
        self.assertEqual((st["wins"], st["losses"], st["ties"]), (1, 2, 3))
        self.assertEqual(st["severe_degradation"], 0)   # -0.10 exactly is NOT severe (< -0.10)
        other = self._rows([0.505001, 0.494999, 0.505, 0.495, 0.50, 0.399999])
        st = pr.paired_f1(base, other, list(base))
        self.assertEqual(st["severe_degradation"], 1)   # -0.100001 is severe
        other = self._rows([0.505001, 0.494999, 0.505, 0.495, 0.50, 0.400001])
        st = pr.paired_f1(base, other, list(base))
        self.assertEqual(st["severe_degradation"], 0)   # -0.099999 is not severe


class ConsistencyGatingTests(unittest.TestCase):
    def test_invalid_output_masked_as_failure_and_na_preserved(self):
        base = {"i1": {"cons": {"s1": ("pass",), "s2": ("fail_geom",), "s3": ("na",)}}}
        other = {"i1": {"cons": {"s1": ("pass",), "s2": ("pass",), "s3": ("na",)}}}
        trans = pr.consistency_transitions(base, other, ["i1"],
                                           valid_base={"i1"}, valid_other=set())
        d = {(sid): (sb, so) for _, sid, sb, so in trans}
        self.assertEqual(d["s1"], ("pass", "no_text"))    # invalid other -> failure
        self.assertEqual(d["s2"], ("fail_geom", "no_text"))
        self.assertEqual(d["s3"], ("na", "na"))
        st = pr.consistency_stats(trans, reps=50)
        self.assertEqual(st["n_evaluable"], 2)
        self.assertEqual(st["pass_to_fail"], 1)
        self.assertEqual(st["fail_to_pass"], 0)

    def test_na_mismatch_raises(self):
        base = {"i1": {"cons": {"s1": ("na",)}}}
        other = {"i1": {"cons": {"s1": ("pass",)}}}
        with self.assertRaises(SystemExit):
            pr.consistency_transitions(base, other, ["i1"])


class ValidScoreHelpersTests(unittest.TestCase):
    def test_all_rows_and_valid_ids(self):
        rows = {"base": {"a": {"svg_present": True, "gen_status": "ok"},
                         "b": {"svg_present": False, "gen_status": None}}}
        rows_l2 = {"base": {"c": {"svg_present": True, "gen_status": "timeout"}},
                   "lora": {"d": {"svg_present": True, "gen_status": "ok"}}}
        arm = pr.all_rows(rows, rows_l2, "base")
        self.assertEqual(set(arm), {"a", "b", "c"})
        self.assertEqual(pr.valid_score_ids(arm, ["a", "b", "c"]), {"a"})
        self.assertEqual(pr.valid_score_ids(pr.all_rows(rows, rows_l2, "lora"), ["d"]), {"d"})


class BaseRetestMatchTests(unittest.TestCase):
    def test_missing_and_diff_count_as_not_matched_with_fixed_denominator(self):
        import tempfile
        ids = ["i%03d" % k for k in range(100)]
        with tempfile.TemporaryDirectory() as d:
            base, retest = Path(d) / "base", Path(d) / "retest"
            base.mkdir(); retest.mkdir()
            manifest = {"svg_sha256": {}}
            for iid in ids:
                payload = ("<svg>" + iid + "</svg>").encode()
                manifest["svg_sha256"][iid] = hashlib.sha256(payload).hexdigest()
                (retest / f"{iid}.svg").write_bytes(payload)
            m = pr.base_retest_match(base, retest, ids, manifest)
            self.assertEqual(m["matched"], 100)
            self.assertTrue(m["ok"])
            (retest / "i000.svg").unlink()                 # missing == not matched
            m = pr.base_retest_match(base, retest, ids, manifest)
            self.assertEqual((m["matched"], m["not_matched"], m["ok"]), (99, 1, True))
            (retest / "i001.svg").write_bytes(b"<svg>tampered</svg>")
            m = pr.base_retest_match(base, retest, ids, manifest)
            self.assertEqual((m["matched"], m["ok"]), (98, False))
            # an SVG that matches base bytes but whose sidecar is invalid is NOT matched
            for iid in ids:
                (retest / f"{iid}.svg").write_bytes(("<svg>" + iid + "</svg>").encode())
            m = pr.base_retest_match(base, retest, ids, manifest,
                                     valid_retest=set(ids) - {"i002"})
            self.assertEqual((m["matched"], m["ok"]), (99, True))
            m2 = pr.base_retest_match(base, retest, ids, manifest,
                                      valid_retest=set(ids) - {"i001", "i002"})
            self.assertEqual((m2["matched"], m2["ok"]), (98, False))


class SidecarValidOutputTests(unittest.TestCase):
    def _setup(self, d):
        gen = Path(d) / "gen"
        gen.mkdir()
        svg = "<svg/>"
        sha = hashlib.sha256(svg.encode()).hexdigest()
        (gen / "a.svg").write_text(svg)
        rec = {"input_sha256": "in-a", "config_fingerprint": "a" * 64, "status": "ok",
               "svg_sha256": sha, "attempts": 1}
        (gen / "a.json").write_text(json.dumps(rec))
        return gen, rec

    def test_valid_sidecar_needs_ok_svg_sha_and_attempt_budget(self):
        import tempfile
        items = [{"item_id": "a", "input_sha256": "in-a"}]
        env = {"config_fingerprint": "a" * 64}
        with tempfile.TemporaryDirectory() as d:
            gen, rec = self._setup(d)
            valid, probs = pr.sidecar_valid_outputs(gen, items, env)
            self.assertEqual(valid, {"a"})
            self.assertEqual(probs, [])
            (gen / "a.svg").write_text("<svg>changed</svg>")   # sha mismatch
            valid, probs = pr.sidecar_valid_outputs(gen, items, env)
            self.assertEqual(valid, set())
            self.assertTrue(any("sha256" in x for x in probs))
            (gen / "a.svg").write_text("<svg/>")
            (gen / "a.json").write_text(json.dumps(dict(rec, attempts=3)))
            valid, probs = pr.sidecar_valid_outputs(gen, items, env)
            self.assertEqual(valid, set())
            self.assertTrue(any("attempts" in x for x in probs))
            (gen / "a.json").write_text(json.dumps(dict(rec, config_fingerprint="b" * 64)))
            valid, probs = pr.sidecar_valid_outputs(gen, items, env)
            self.assertTrue(any("config_fingerprint" in x for x in probs))
            legacy = dict(rec)
            legacy.pop("attempts")
            (gen / "a.json").write_text(json.dumps(legacy))
            valid, probs = pr.sidecar_valid_outputs(gen, items, env)   # legacy #32 sidecar
            self.assertEqual(valid, {"a"})
            valid, probs = pr.sidecar_valid_outputs(gen, items, env, require_attempts=True)
            self.assertEqual(valid, set())
            self.assertTrue(any("attempts" in x for x in probs))


class RetryBudgetTests(unittest.TestCase):
    def _sidecar(self, gen, status, attempts, svg=True):
        rec = {"input_sha256": "in-a", "config_fingerprint": "fp", "status": status,
               "generation_seconds": 1.0, "attempts": attempts}
        if status == "ok" and svg:
            (gen / "a.svg").write_text("<svg/>")
            rec["svg_sha256"] = hashlib.sha256(b"<svg/>").hexdigest()
        (gen / "a.json").write_text(json.dumps(rec))

    def test_retry_once_includes_empty_and_bounds_attempts(self):
        import tempfile
        item = {"item_id": "a", "input_sha256": "in-a"}
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            gen = out / "gen"
            gen.mkdir()
            for status in ("timeout", "error", "empty"):
                self._sidecar(gen, status, 1)
                self.assertIsNone(pi.load_done_probe(out, item, True, "fp", pr.sha256_file))
                rec = pi.load_done_probe(out, item, False, "fp", pr.sha256_file)
                self.assertEqual(rec["status"], status)        # no retry flag: reused as-is
                self._sidecar(gen, status, 2)
                rec = pi.load_done_probe(out, item, True, "fp", pr.sha256_file)
                self.assertEqual(rec["status"], status)        # retry budget exhausted
            self._sidecar(gen, "ok", 1)
            rec = pi.load_done_probe(out, item, True, "fp", pr.sha256_file)
            self.assertEqual(rec["status"], "ok")
            (gen / "a.svg").write_text("<svg>x</svg>")          # broken ok sidecar
            self.assertIsNone(pi.load_done_probe(out, item, False, "fp", pr.sha256_file))


class TrainingChecksTests(unittest.TestCase):
    def _make(self, d):
        root = Path(d)
        train_out = root / "train-out"
        adapter = train_out / "adapter"
        adapter.mkdir(parents=True)
        (adapter / "adapter_model.safetensors").write_bytes(b"MODEL")
        (adapter / "adapter_config.json").write_text("{}")
        cfg = mtb.build_config(4096, "trainjsonlsha")
        cfg_path = root / "config.json"
        cfg_path.write_text(json.dumps(cfg, indent=1) + "\n")
        cfg_sha = hashlib.sha256(cfg_path.read_bytes()).hexdigest()
        digest = hashlib.sha256()
        for name in ("adapter_model.safetensors", "adapter_config.json"):
            digest.update(name.encode()); digest.update((adapter / name).read_bytes())
        loss = {"n_logged_steps": cfg["max_steps"], "finite": True, "non_finite": False,
                "train_error": None,
                "losses": [[k, 1.5 / k] for k in range(1, cfg["max_steps"] + 1)]}
        length = {"n": cfg["n_samples"], "min": 1062, "median": 2600, "max": 4096,
                  "max_seq_len": 4096, "n_overlength": 0}
        (train_out / "loss_report.json").write_text(json.dumps(loss))
        (train_out / "length_report.json").write_text(json.dumps(length))
        digest_hex = digest.hexdigest()
        (train_out / "summary.json").write_text(json.dumps(
            {"status": "finished", "attempt_id": "att", "global_step": cfg["max_steps"],
             "adapter_sha256": digest_hex}))
        binding = {
            "schema": "h009-probe-binding-v1", "attempt_id": "att",
            "adapter_sha256": digest.hexdigest(), "config_sha256": cfg_sha,
            "train_jsonl_sha256": "trainjsonlsha", "bundle_manifest_sha256": "bmsha",
            "max_seq_len": 4096, "lora_r": 16, "lora_alpha": 32, "lora_dropout": 0.05,
            "learning_rate": 0.0001, "gradient_accumulation_steps": 8,
            "per_device_train_batch_size": 1, "epochs": 1, "seed": 42,
            "max_steps": cfg["max_steps"], "global_step": cfg["max_steps"],
            "routed_expert_target_count": 0, "target_modules": ["x.q_proj"],
            "n_samples": cfg["n_samples"], "snapshot_files_sha256": {"w": "0" * 64},
            "loss_report_sha256": hashlib.sha256((train_out / "loss_report.json").read_bytes()).hexdigest(),
            "length_report_sha256": hashlib.sha256((train_out / "length_report.json").read_bytes()).hexdigest(),
            "versions": {"torch": "2.13.0"}, "gpu": "NVIDIA A10",
        }
        (adapter / "binding.json").write_text(json.dumps(binding))
        receipt = {"schema": "h009-train-bundle-v1", "config_sha256": cfg_sha,
                   "train_jsonl_sha256": "trainjsonlsha",
                   "bundle_manifest_sha256": "bmsha"}
        manifest = {"train_subset": {"train_jsonl_sha256": "trainjsonlsha"}}
        return train_out, adapter / "binding.json", cfg, receipt, manifest, cfg_path

    def test_valid_training_passes_and_mutations_fail(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            train_out, bpath, cfg, receipt, manifest, cfg_path = self._make(d)
            fails, binding = pr.training_checks(train_out, bpath, cfg, receipt, manifest, cfg_path)
            self.assertEqual(fails, [])
            bad = dict(binding, global_step=2)          # 2-step preflight adapter
            bpath.write_text(json.dumps(bad))
            fails, _ = pr.training_checks(train_out, bpath, cfg, receipt, manifest, cfg_path)
            self.assertTrue(any("global_step" in f for f in fails))
            bpath.write_text(json.dumps(binding))
            (train_out / "summary.json").write_text(json.dumps(
                {"status": "failed", "attempt_id": "att", "global_step": 125,
                 "adapter_sha256": binding["adapter_sha256"]}))
            fails, _ = pr.training_checks(train_out, bpath, cfg, receipt, manifest, cfg_path)
            self.assertTrue(any("status" in f for f in fails))
            (train_out / "summary.json").write_text(json.dumps(
                {"status": "finished", "attempt_id": "att", "global_step": 125,
                 "adapter_sha256": binding["adapter_sha256"]}))
            (train_out / "loss_report.json").write_text(json.dumps(
                {"n_logged_steps": 125, "finite": False, "non_finite": True,
                 "train_error": "non-finite training loss"}))
            fails, _ = pr.training_checks(train_out, bpath, cfg, receipt, manifest, cfg_path)
            self.assertTrue(any("loss_report" in f for f in fails))
            # a report that claims 125 finite steps but only carries one loss value fails
            (train_out / "loss_report.json").write_text(json.dumps(
                {"n_logged_steps": 125, "finite": True, "non_finite": False,
                 "train_error": None, "losses": [[1, 1.0]]}))
            fails, _ = pr.training_checks(train_out, bpath, cfg, receipt, manifest, cfg_path)
            self.assertTrue(any("losses" in f for f in fails))

    def test_score_env_binding_checks_fingerprint_and_limits(self):
        fp = "c" * 64
        env = {"config_fingerprint": fp, "limits": {"L1": 0, "L2": 0}}
        rep = {"inference_env": {"config_fingerprint": fp, "limits": {"L1": 0, "L2": 0}}}
        self.assertEqual(pr.score_env_binding(rep, env, "lora"), [])
        bad = {"inference_env": {"config_fingerprint": "d" * 64,
                                 "limits": {"L1": 0, "L2": 0}}}
        f = pr.score_env_binding(bad, env, "lora")
        self.assertTrue(any("fingerprint" in x for x in f))


class ReportTriStateTests(unittest.TestCase):
    def test_missing_inputs_still_write_an_uncertain_report(self):
        import subprocess
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "report.json"
            cmd = [sys.executable, str(ROOT / "scripts/h009_probe_report.py"),
                   "--subset", str(Path(d) / "nosuchsubset"),
                   "--base-retest-scores", "x", "--lora-scores", "x",
                   "--base-retest-dim-scores", "x", "--lora-dim-scores", "x",
                   "--base-gen-dir", "x", "--base-retest-gen-dir", "x", "--lora-gen-dir", "x",
                   "--train-out", "x", "--out", str(out)]
            proc = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr[-400:])
            rep = json.loads(out.read_text())
            self.assertEqual(rep["verdict"], "uncertain")
            self.assertFalse(rep["integrity"]["ok"])
            self.assertTrue(rep["integrity"]["failures"])


class BuildReportEndToEndTests(unittest.TestCase):
    def test_three_arm_build_report_returns_supported(self):
        import argparse
        import tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            ids_l1 = [f"i{k:03d}" for k in range(100)]
            ids_l2 = [f"j{k:02d}" for k in range(20)]
            items = [{"item_id": iid, "layer": "L1" if iid in ids_l1 else "L2",
                      "family": "fam", "input_sha256": "in-" + iid,
                      "image_file": "images/x.png", "target_file": "targets/x.svg",
                      "crop_wh": [10, 10], "drawing_id": "d", "view": "v"}
                     for iid in ids_l1 + ids_l2]
            digest = {f"f{k:02d}": "%064x" % k for k in range(12)}
            adapter_dir = root / "train-out" / "adapter"
            adapter_dir.mkdir(parents=True)
            (adapter_dir / "adapter_model.safetensors").write_bytes(b"M")
            (adapter_dir / "adapter_config.json").write_text("{}")
            adapter_sha = pr.adapter_digest(adapter_dir)
            adapter_files = {n: pr.sha256_file(adapter_dir / n) for n in
                             ("adapter_model.safetensors", "adapter_config.json")}
            deploy_sha, infer_sha, entry_sha, bm_sha = "d" * 64, "e" * 64, "f" * 64, "a" * 64
            manifest_stub = {
                "frozen_eval_scripts": {"scripts/deploy_bestofn.py": deploy_sha,
                                        "scripts/infer_service.py": infer_sha},
                "probe_scripts": {"scripts/h009_probe_infer.py": entry_sha},
                "model_snapshot": {"model_files_sha256": digest}}
            binding = {"adapter_sha256": adapter_sha, "snapshot_files_sha256": digest}

            def write_arm(name, fp, svg, adapter_sha_v, adapter_files_v, probe):
                out = root / name / "out"
                gen = out / "gen"
                gen.mkdir(parents=True)
                sha = hashlib.sha256(svg.encode()).hexdigest()
                for it in items:
                    (gen / f"{it['item_id']}.svg").write_text(svg)
                    rec = {"item_id": it["item_id"], "input_sha256": it["input_sha256"],
                           "config_fingerprint": fp, "status": "ok", "svg_sha256": sha,
                           "attempts": 1}
                    (gen / f"{it['item_id']}.json").write_text(json.dumps(rec))
                env = {"config_fingerprint": fp, "limits": {"L1": 0, "L2": 0},
                       "max_seconds": 900.0, "max_tokens": 12288,
                       "model_files_sha256": digest,
                       "deploy_bestofn_sha256": deploy_sha,
                       "infer_service_sha256": infer_sha,
                       "adapter_sha256": adapter_sha_v, "adapter_files": adapter_files_v}
                if probe:
                    env.update(probe=True, entry_sha256=entry_sha,
                               bundle_manifest_sha256=bm_sha)
                (out / "env.json").write_text(json.dumps(env))
                return gen

            fp_base, fp_re, fp_lo = "1" * 64, "2" * 64, "3" * 64
            base_gen = write_arm("base", fp_base, "L80-BAD", None, None, False)
            retest_gen = write_arm("retest", fp_re, "L80-BAD", None, None, True)
            lora_gen = write_arm("lora", fp_lo, "L90-GOOD", adapter_sha, adapter_files, True)

            def score_rep(fp, f1):
                return {"schema": "h009-scores-v1",
                        "subset": {"items_sha256": pr.sc.FROZEN_ITEMS_SHA256},
                        "inference_env": {"config_fingerprint": fp,
                                          "limits": {"L1": 0, "L2": 0}},
                        "layers": {l: {"line_f1_all_p10": f1, "n": 2} for l in ("L1", "L2")},
                        "rows": [{"item_id": it["item_id"], "layer": it["layer"],
                                  "line_f1": f1, "renderable": True, "svg_present": True,
                                  "gen_status": "ok"} for it in items]}

            def fake_dims(it, meta, target_svg, eval_svg):
                ok = "GOOD" in eval_svg
                st = "pass" if ok else "fail_geom"
                return {"n_dims": 1, "dim_hit": 1 if ok else 0, "n_labels": 0, "label_hit": 0,
                        "consistency_applicable": 1, "consistency_pass": 1 if ok else 0,
                        "consistency_na": 0, "parse_error": False,
                        "hit_by_kind": {"linear": {"n": 1, "hit": 1 if ok else 0}},
                        "consistency_by_kind": {"linear": {"n": 1, "applicable": 1,
                                                           "pass": 1 if ok else 0, "na": 0}},
                        "consistency_status": {st: 1},
                        "cons": {"s1": (st,)}, "hits": {"s1": ok}}

            def dim_rep(ok):
                st = "pass" if ok else "fail_geom"
                return {"schema": "h009-dim-metrics-scores-v1",
                        "subset": {"items_sha256": pr.sc.FROZEN_ITEMS_SHA256},
                        "layers": {l: {"consistency_rate": 1.0 if ok else 0.0}
                                   for l in ("L1", "L2")},
                        "rows": [{"item_id": it["item_id"], "layer": it["layer"], "n_dims": 1,
                                  "dim_hit": 1 if ok else 0, "n_labels": 0, "label_hit": 0,
                                  "consistency_applicable": 1,
                                  "consistency_pass": 1 if ok else 0, "consistency_na": 0,
                                  "parse_error": False,
                                  "hit_by_kind": {"linear": {"n": 1, "hit": 1 if ok else 0}},
                                  "consistency_by_kind": {"linear": {"n": 1, "applicable": 1,
                                                                     "pass": 1 if ok else 0,
                                                                     "na": 0}},
                                  "consistency_status": {st: 1}}
                                 for it in items]}
            scores = {"base": score_rep(fp_base, 0.80), "ret": score_rep(fp_re, 0.80),
                      "lo": score_rep(fp_lo, 0.90)}
            dims = {"base": dim_rep(False), "ret": dim_rep(False), "lo": dim_rep(True)}
            base_sha = hashlib.sha256(b"L80-BAD").hexdigest()
            fake_manifest_out = {"svg_sha256": {it["item_id"]: base_sha for it in items}}

            def fake_score_item(svg, target, png, crop_wh, diag=None, diagnostics=True):
                if svg is None:
                    return {"line_f1": None, "renderable": False, "svg_present": False,
                            "gen_status": "ok"}
                return {"line_f1": 0.90 if "L90" in svg else 0.80, "renderable": True,
                        "svg_present": True, "gen_status": "ok"}

            bundled = {
                "base_retest": {"bundle_manifest_sha256": bm_sha, "adapter_sha256": None,
                                "zip_sha256": "b" * 64, "packed_items_sha256": "p" * 64,
                                "scripts_sha256": {"h009_probe_infer.py": entry_sha,
                                                   "deploy_bestofn.py": deploy_sha,
                                                   "infer_service.py": infer_sha}},
                "lora": {"bundle_manifest_sha256": bm_sha, "adapter_sha256": adapter_sha,
                         "zip_sha256": "c" * 64, "packed_items_sha256": "p" * 64,
                         "scripts_sha256": {"h009_probe_infer.py": entry_sha,
                                            "deploy_bestofn.py": deploy_sha,
                                            "infer_service.py": infer_sha}}}
            (root / "bundles.json").write_text(json.dumps(bundled))
            cfg_path = root / "config.json"
            cfg_path.write_text(json.dumps({"max_seq_len": 4096}))
            (root / "tr.json").write_text(json.dumps({"schema": "h009-train-bundle-v1"}))
            (root / "m.json").write_text("{}")
            (root / "subset" / "images").mkdir(parents=True)
            (root / "subset" / "images" / "x.png").write_bytes(b"png")
            ns = argparse.Namespace(
                subset=str(root / "subset"), data=str(root / "data"),
                manifest=str(root / "tm.json"), base_scores=str(root / "b.json"),
                base_retest_scores=str(root / "r.json"), lora_scores=str(root / "l.json"),
                base_dim_scores=str(root / "bd.json"),
                base_retest_dim_scores=str(root / "rd.json"),
                lora_dim_scores=str(root / "ld.json"), base_gen_dir=str(base_gen),
                base_retest_gen_dir=str(retest_gen), lora_gen_dir=str(lora_gen),
                base_output_manifest=str(root / "m.json"), config=str(cfg_path),
                train_receipt=str(root / "tr.json"),
                train_subset_summary=str(root / "ts.json"),
                train_jsonl=str(root / "t.jsonl"), train_items=str(root / "ti.jsonl"),
                freeze_manifest=str(root / "fm.json"), prereg=str(root / "p.md"),
                prereg_receipt=str(root / "pr.json"), train_out=str(root / "train-out"),
                binding=None, voron_base_gen_dir=None, voron_lora_gen_dir=None,
                ood_dir=str(root / "ood"), pymupdf_dir=str(root / "py"),
                h006_report=str(root / "h6.json"), out=str(root / "rep.json"),
                probe_bundles=str(root / "bundles.json"))

            def pick(table, token):
                return lambda p, require_base_sha=False: (
                    table["ret"] if "r.json" in str(p) or "rd.json" in str(p)
                    else table["lo"] if "l.json" in str(p) or "ld.json" in str(p)
                    else table["base"])

            with mock.patch.object(pr, "load_items", return_value=items), \
                 mock.patch.object(pr.dm, "load_metas", return_value={"d": {}}), \
                 mock.patch.object(pr.dm, "read_target", return_value="<svg/>"), \
                 mock.patch.object(pr.dm, "verify_baseline_output_manifest",
                                   return_value=fake_manifest_out), \
                 mock.patch.object(pr.dm, "verify_baseline_output", return_value=None), \
                 mock.patch.object(pr.dm, "score_item_dimensions", side_effect=fake_dims), \
                 mock.patch.object(pr.sc, "score_item", side_effect=fake_score_item), \
                 mock.patch.object(pr, "load_scores", side_effect=pick(scores, "s")), \
                 mock.patch.object(pr, "load_dim_scores", side_effect=pick(dims, "d")), \
                 mock.patch.object(pr, "frozen_chain_checks",
                                   return_value=([], {"manifest": manifest_stub,
                                                      "train_summary": {},
                                                      "model_files_sha256": digest})), \
                 mock.patch.object(pr, "training_checks", return_value=([], binding)), \
                 mock.patch.object(pr, "env_checks",
                                   return_value={"checks": {}, "failures": [], "ok": True}):
                rep = pr.build_report(ns)
            self.assertEqual(rep["integrity"]["failures"], [])
            self.assertTrue(rep["integrity"]["ok"])
            self.assertEqual(rep["verdict"], "supported", rep["verdict_reasons"])
            self.assertEqual(rep["integrity"]["valid_outputs_L1"],
                             {"base": 100, "base_retest": 100, "lora": 100})
            self.assertAlmostEqual(rep["primary"]["line_f1"]["mean_diff"], 0.1)
            self.assertEqual(rep["primary"]["consistency"]["fail_to_pass"], 100)
            self.assertTrue(rep["primary"]["both_pass"])
            self.assertTrue(rep["guards"]["ok"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
