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
import h009_probe_infer as pr_pi  # noqa: E402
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


class SidecarValidOutputTests(unittest.TestCase):
    def _setup(self, d):
        gen = Path(d) / "gen"
        gen.mkdir()
        svg = "<svg/>"
        sha = hashlib.sha256(svg.encode()).hexdigest()
        (gen / "a.svg").write_text(svg)
        rec = {"input_sha256": "in-a", "config_fingerprint": "fp", "status": "ok",
               "svg_sha256": sha, "attempts": 1}
        (gen / "a.json").write_text(json.dumps(rec))
        return gen, rec

    def test_valid_sidecar_needs_ok_svg_sha_and_attempt_budget(self):
        import tempfile
        items = [{"item_id": "a", "input_sha256": "in-a"}]
        env = {"config_fingerprint": "fp"}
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
            (gen / "a.json").write_text(json.dumps(dict(rec, config_fingerprint="other")))
            valid, probs = pr.sidecar_valid_outputs(gen, items, env)
            self.assertTrue(any("config_fingerprint" in x for x in probs))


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
                self.assertIsNone(pr_pi.load_done_probe(out, item, True, "fp", pr.sha256_file))
                if status != "error" or True:
                    self._sidecar(gen, status, 1)
                    rec = pr_pi.load_done_probe(out, item, False, "fp", pr.sha256_file)
                    self.assertEqual(rec["status"], status)
                self._sidecar(gen, status, 2)
                rec = pr_pi.load_done_probe(out, item, True, "fp", pr.sha256_file)
                self.assertEqual(rec["status"], status)        # retry budget exhausted
            self._sidecar(gen, "ok", 1)
            rec = pr_pi.load_done_probe(out, item, True, "fp", pr.sha256_file)
            self.assertEqual(rec["status"], "ok")
            (gen / "a.svg").write_text("<svg>x</svg>")          # broken ok sidecar
            self.assertIsNone(pr_pi.load_done_probe(out, item, False, "fp", pr.sha256_file))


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
                "train_error": None, "losses": [[1, 1.0]]}
        length = {"n": cfg["n_samples"], "max_seq_len": 4096, "n_overlength": 0}
        (train_out / "loss_report.json").write_text(json.dumps(loss))
        (train_out / "length_report.json").write_text(json.dumps(length))
        (train_out / "summary.json").write_text(json.dumps(
            {"status": "finished", "attempt_id": "att", "global_step": cfg["max_steps"]}))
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
                {"status": "failed", "attempt_id": "att", "global_step": 125}))
            fails, _ = pr.training_checks(train_out, bpath, cfg, receipt, manifest, cfg_path)
            self.assertTrue(any("status" in f for f in fails))
            (train_out / "summary.json").write_text(json.dumps(
                {"status": "finished", "attempt_id": "att", "global_step": 125}))
            (train_out / "loss_report.json").write_text(json.dumps(
                {"n_logged_steps": 125, "finite": False, "non_finite": True,
                 "train_error": "non-finite training loss"}))
            fails, _ = pr.training_checks(train_out, bpath, cfg, receipt, manifest, cfg_path)
            self.assertTrue(any("loss_report" in f for f in fails))

    def test_score_env_binding_checks_fingerprint_and_limits(self):
        env = {"config_fingerprint": "F", "limits": {"L1": 0, "L2": 0}}
        rep = {"inference_env": {"config_fingerprint": "F", "limits": {"L1": 0, "L2": 0}}}
        self.assertEqual(pr.score_env_binding(rep, env, "lora"), [])
        bad = {"inference_env": {"config_fingerprint": "OTHER",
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
