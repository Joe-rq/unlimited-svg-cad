#!/usr/bin/env python3
"""h005 audit regression tests (stdlib + numpy via CLI; no GPU/Modal/model).

Covers acceptance checks of issues #22 / #23 / #30 that were not exercised by
the frozen scripts/test_h005_pipeline.py. Frozen scripts and manifests are
never edited; source-contract checks read them as text.

Run: .venv/bin/python scripts/test_h005_audit.py
"""
import hashlib
import json
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

from h005_common import mechanical_gate, paired_statistics  # noqa: E402

SVG_ONE = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
           '<path d="M0 0 L10 0"/></svg>')
SVG_DUP = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
           '<path d="M0 0 L10 0 M0 0 L10 0"/></svg>')
SVG_B = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
         '<path d="M0 0 L20 20"/></svg>')


def run_cli(script, *args):
    return subprocess.run(
        [sys.executable, str(SCRIPTS / script), *map(str, args)],
        capture_output=True, text=True, cwd=str(ROOT))


def write_jsonl(path, rows):
    Path(path).write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
        encoding="utf-8")


def sha_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class CalibrationThresholdTest(unittest.TestCase):
    """#22: candidate accounting, missing metrics, partial sampling, 50% edge."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _pool(self, name, rows):
        path = self.dir / name
        write_jsonl(path, rows)
        return path

    def _balanced(self):
        # 12 parts x 2 samples = 24 candidates: 12 dup=0, 12 dup=0.5.
        rows = []
        for i in range(12):
            part = f"p{i:02d}"
            rows.append({"part": part, "sample": 0, "svg": SVG_ONE,
                         "selector": 0.96})
            rows.append({"part": part, "sample": 1, "svg": SVG_DUP,
                         "selector": 0.96})
        return rows

    def test_exactly_50_percent_is_ok(self):
        path = self._pool("exact.jsonl", self._balanced())
        out = self.dir / "cal.json"
        res = run_cli("h005_calibrate.py", "--candidates", path, "--out", out,
                      "--expect-candidates", 24, "--expect-parts", 12)
        self.assertEqual(res.returncode, 0, res.stderr)
        report = json.loads(out.read_text())
        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["n_filtered"], 24)
        self.assertEqual(report["n_rejected"], 12)
        self.assertEqual(report["rejection_rate"], 0.5)
        self.assertAlmostEqual(report["tau_dup"], 0.25)

    def test_over_50_percent_is_uncertain(self):
        rows = self._balanced()
        # swap the last part's sample 0 to a duplicate -> 11 zeros, 13 halves
        rows[-2]["svg"] = SVG_DUP
        path = self._pool("over.jsonl", rows)
        out = self.dir / "cal.json"
        res = run_cli("h005_calibrate.py", "--candidates", path, "--out", out)
        self.assertNotEqual(res.returncode, 0)
        report = json.loads(out.read_text())
        self.assertEqual(report["status"], "uncertain")
        self.assertEqual(report["n_rejected"], 13)
        self.assertGreater(report["rejection_rate"], 0.5)

    def test_missing_metrics_are_excluded_and_counted(self):
        rows = self._balanced()
        rows[0]["svg"] = None       # no SVG -> not scored
        rows[3]["selector"] = None  # selector missing -> not filtered
        path = self._pool("missing.jsonl", rows)
        out = self.dir / "cal.json"
        res = run_cli("h005_calibrate.py", "--candidates", path, "--out", out)
        self.assertEqual(res.returncode, 0, res.stderr)
        report = json.loads(out.read_text())
        self.assertEqual(report["n_candidates"], 24)
        self.assertEqual(report["n_scored"], 23)
        self.assertEqual(report["n_filtered"], 22)
        self.assertEqual(report["n_rejected"], 11)
        self.assertEqual(report["status"], "ok")

    def test_duplicate_candidate_key_is_rejected(self):
        rows = self._balanced()
        rows.append(dict(rows[0]))
        path = self._pool("dup.jsonl", rows)
        res = run_cli("h005_calibrate.py", "--candidates", path,
                      "--out", self.dir / "cal.json")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("duplicate (part, sample)", res.stderr)

    def test_partial_sampling_is_rejected(self):
        path = self._pool("partial.jsonl", self._balanced())
        res = run_cli("h005_calibrate.py", "--candidates", path,
                      "--out", self.dir / "cal.json",
                      "--expect-candidates", 23)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("candidate count", res.stderr)
        res = run_cli("h005_calibrate.py", "--candidates", path,
                      "--out", self.dir / "cal.json",
                      "--expect-parts", 11)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("input part count", res.stderr)


class PrepareTrainRulesTest(unittest.TestCase):
    """#22: per-candidate rules, per-part compression, geometry dedup."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.cal = self.dir / "cal.json"
        self.cal.write_text(json.dumps({"status": "ok", "tau_dup": 0.25}))
        self.heldout = self.dir / "heldout.jsonl"
        write_jsonl(self.heldout, [{"image": "images/z.png", "target": SVG_B}])
        rows = [
            {"part": "A", "sample": 0, "svg": SVG_ONE, "selector": 0.95,
             "dup_seg_len_ratio": 0.0, "image": "images/A.png"},
            {"part": "A", "sample": 1, "svg": SVG_DUP, "selector": 0.98,
             "dup_seg_len_ratio": 0.1, "image": "images/A.png"},
            {"part": "B", "sample": 0, "svg": SVG_B, "selector": 0.99,
             "dup_seg_len_ratio": 0.0, "image": "images/B.png"},
            {"part": "C", "sample": 0, "svg": None, "selector": 0.99,
             "dup_seg_len_ratio": 0.0, "image": "images/C.png"},
            {"part": "D", "sample": 0, "svg": SVG_ONE, "selector": None,
             "dup_seg_len_ratio": 0.0, "image": "images/D.png"},
            {"part": "E", "sample": 0, "svg": SVG_ONE, "selector": 0.97,
             "dup_seg_len_ratio": 0.0, "image": "images/E.png"},
            {"part": "E", "sample": 1, "svg": SVG_DUP, "selector": 0.97,
             "dup_seg_len_ratio": 0.0, "image": "images/E.png"},
            {"part": "F", "sample": 0, "svg": SVG_ONE, "selector": 0.99,
             "dup_seg_len_ratio": 0.9, "image": "images/F.png"},
            {"part": "G", "sample": 0, "svg": SVG_ONE, "selector": 0.99,
             "dup_seg_len_ratio": None, "image": "images/G.png"},
        ]
        self.candidates = self.dir / "candidates.jsonl"
        write_jsonl(self.candidates, rows)

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self, out):
        return run_cli("h005_prepare_train.py",
                       "--candidates", self.candidates,
                       "--calibration", self.cal,
                       "--heldout", self.heldout,
                       "--out", out)

    def test_accounting_and_rules(self):
        out = self.dir / "train.jsonl"
        res = self._run(out)
        self.assertEqual(res.returncode, 0, res.stderr)
        proof = json.loads(out.with_suffix(".proof.json").read_text())
        self.assertEqual(proof["n_candidates"], 9)
        self.assertEqual(proof["n_no_svg"], 1)           # C
        self.assertEqual(proof["n_filter_rejected"], 4)  # C, D, F, G
        self.assertEqual(proof["n_passed_filter"], 5)    # A0,A1,B0,E0,E1
        self.assertEqual(proof["n_not_selected_per_part"], 2)  # A0, E1
        self.assertEqual(proof["n_excluded_by_geometry"], 1)   # B
        self.assertEqual(proof["n_positive"], 2)         # A, E
        self.assertEqual(proof["n_rejected"], 7)
        rows = [json.loads(l) for l in out.read_text().splitlines() if l]
        self.assertEqual([r["part"] for r in rows], ["A", "E"])
        best_a = [r for r in rows if r["part"] == "A"][0]
        self.assertEqual((best_a["sample"], best_a["target"]), (1, SVG_DUP))
        tie_e = [r for r in rows if r["part"] == "E"][0]
        self.assertEqual((tie_e["sample"], tie_e["target"]), (0, SVG_ONE))
        self.assertEqual(
            proof["output_sha256"],
            hashlib.sha256(out.read_bytes()).hexdigest())

    def test_duplicate_candidate_key_is_rejected(self):
        rows = [json.loads(l) for l in self.candidates.read_text().splitlines()
                if l]
        rows.append(dict(rows[0]))
        write_jsonl(self.candidates, rows)
        res = self._run(self.dir / "train.jsonl")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("duplicate candidate key", res.stderr)


class DedupAuditTest(unittest.TestCase):
    """#22: dual (part id + original target SHA-256) exclusion audit."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.source = self.dir / "source.jsonl"
        write_jsonl(self.source, [
            {"image": "images/a.png", "target": "TA"},
            {"image": "images/b.png", "target": "TB"},
            {"image": "images/c.png", "target": "TC"},
            {"image": "images/d.png", "target": "TD"},
        ])
        self.heldout = self.dir / "heldout.jsonl"
        write_jsonl(self.heldout, [
            {"image": "images/c.png", "target": "TX"}])
        self.confirm = self.dir / "confirm.jsonl"
        write_jsonl(self.confirm, [
            {"image": "images/z.png", "target": "TB"}])
        self.candidates = self.dir / "candidates.jsonl"
        write_jsonl(self.candidates, [
            {"part": p, "sample": 0} for p in ("a", "b", "c", "e")])
        self.train = self.dir / "train.jsonl"
        write_jsonl(self.train, [
            {"part": "a", "sample": 0, "selector": 0.99,
             "dup_seg_len_ratio": 0.0},
            {"part": "b", "sample": 0, "selector": 0.99,
             "dup_seg_len_ratio": 0.0},
        ])
        self.train_before = self.train.read_bytes()

    def tearDown(self):
        self.tmp.cleanup()

    def _args(self, out, revised, expect):
        return ["--source", self.source,
                "--split", f"heldout50={self.heldout}",
                "--split", f"confirm36={self.confirm}",
                "--candidates", self.candidates,
                "--train", self.train,
                "--out", out, "--revised-out", revised,
                "--expect-kept", expect]

    def test_double_dedup_and_deviation(self):
        out = self.dir / "audit.json"
        revised = self.dir / "revised.jsonl"
        res = run_cli("h005_dedup_audit.py",
                      *self._args(out, revised, 2))
        self.assertEqual(res.returncode, 0, res.stderr)
        report = json.loads(out.read_text())
        self.assertEqual(report["counts"]["excluded"], 2)
        self.assertEqual(report["counts"]["kept"], 2)
        self.assertEqual(
            [e["part"] for e in report["excluded_ordered"]], ["b", "c"])
        by_part = {e["part"]: e for e in report["excluded_ordered"]}
        self.assertEqual(by_part["b"]["reasons"][0]["kind"],
                         "target_sha256_match")
        self.assertEqual(by_part["b"]["reasons"][0]["matched_part"], "z")
        self.assertEqual(by_part["c"]["reasons"][0]["kind"], "part_match")
        self.assertEqual(by_part["b"]["target_sha256"], sha_text("TB"))
        self.assertEqual(by_part["b"]["part_sha256"], sha_text("b"))
        self.assertEqual([k["part"] for k in report["kept_ordered"]],
                         ["a", "d"])
        dev = report["deviation"]
        self.assertEqual(dev["candidate_pool_parts_in_excluded"], 2)
        self.assertEqual(dev["candidate_pool_rows_in_excluded"], 2)
        self.assertEqual(dev["train_rows_in_excluded"], 1)
        self.assertFalse(dev["applied_in_corrected_run"])
        self.assertEqual(self.train.read_bytes(), self.train_before)
        revised_rows = [json.loads(l) for l in
                        revised.read_text().splitlines() if l]
        self.assertEqual([r["part"] for r in revised_rows], ["a"])

    def test_expect_kept_mismatch_fails(self):
        res = run_cli("h005_dedup_audit.py", *self._args(
            self.dir / "audit.json", self.dir / "revised.jsonl", 3))
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("kept 2 != expected 3", res.stderr)

    def test_committed_audit_report(self):
        path = ROOT / "runs/h005/dedup_audit_1000.json"
        if not path.exists():
            self.skipTest("runs/h005/dedup_audit_1000.json not present")
        report = json.loads(path.read_text())
        self.assertEqual(report["counts"]["excluded"], 19)
        self.assertEqual(report["counts"]["kept"], 981)
        self.assertEqual(report["counts"]["excluded_by_split"],
                         {"heldout50": 0, "confirm36": 11, "fresh24": 8})
        self.assertEqual(report["deviation"]["train_rows_in_excluded"], 18)
        self.assertEqual(
            report["deviation"]["candidate_pool_parts_in_excluded"], 19)
        self.assertFalse(report["deviation"]["applied_in_corrected_run"])


class PairedStatisticsExtraTest(unittest.TestCase):
    """#23: all-tie, missing sample, 35/36 renderable, single severe drop."""

    def test_all_ties(self):
        stats = paired_statistics([0.9, 0.8, 0.7], [0.9, 0.8, 0.7],
                                  n_boot=100, seed=42)
        self.assertEqual((stats["wins"], stats["losses"], stats["ties"]),
                         (0, 0, 3))
        self.assertEqual(stats["sign_p"], 1.0)
        self.assertEqual(stats["severe_degradation"], 0)
        gate = mechanical_gate(stats, 1.0, True)
        self.assertEqual(gate["verdict"], "failure")

    def test_missing_sample_raises(self):
        with self.assertRaises(ValueError):
            paired_statistics([0.9, 0.8], [0.9])
        empty_stats = {"rft_f1_mean": 0.95, "wins": 20, "losses": 2,
                       "severe_degradation": 0, "sign_p": 0.001}
        self.assertEqual(
            mechanical_gate(empty_stats, 1.0, True, n=35)["verdict"],
            "uncertain")
        self.assertEqual(
            mechanical_gate(empty_stats, 1.0, False, n=36)["verdict"],
            "uncertain")

    def test_35_of_36_renderable_is_failure(self):
        stats = {"rft_f1_mean": 0.95, "wins": 20, "losses": 2,
                 "severe_degradation": 0, "sign_p": 0.001}
        gate = mechanical_gate(stats, 35 / 36, True, 36)
        self.assertEqual(gate["verdict"], "failure")
        self.assertFalse(gate["checks"]["renderable"])

    def test_single_severe_degradation_is_failure(self):
        stats = paired_statistics([1.0] + [0.9] * 35,
                                  [0.5] + [0.93] * 35, n_boot=100, seed=42)
        self.assertEqual(stats["severe_degradation"], 1)
        gate = mechanical_gate(stats, 1.0, True, 36)
        self.assertEqual(gate["verdict"], "failure")
        self.assertFalse(gate["checks"]["no_severe_degradation"])


class FrozenSourceContractTest(unittest.TestCase):
    """#23/#30: frozen scripts (not editable post-freeze) retain key contracts."""

    @classmethod
    def setUpClass(cls):
        cls.eval_src = (ROOT / "scripts/h005_eval.py").read_text(
            encoding="utf-8")
        cls.train_src = (ROOT / "scripts/h005_train.py").read_text(
            encoding="utf-8")

    def test_eval_arms_use_different_model_paths(self):
        self.assertIn('load_model(\n        "base", BASE_MODEL, '
                      'BASE_MODEL_REVISION)', self.eval_src)
        self.assertIn('load_model(\n        str(adapter_dir), BASE_MODEL, '
                      'BASE_MODEL_REVISION)', self.eval_src)
        self.assertIn('f"{PROTOCOL}:adapter-{adapter_sha256}"',
                      self.eval_src)
        self.assertIn('run_arm("base_retest"', self.eval_src)

    def test_eval_rejects_wrong_weights(self):
        for msg in ("h005_eval: missing adapter binding",
                    "h005_eval: adapter hash differs from training binding",
                    "h005_eval: adapter base model/revision mismatch",
                    "h005_eval: routed-expert adapter is not registrable",
                    "h005_eval: training data missing or hash mismatch",
                    "h005_eval: loaded adapter failed LoRA path assertion"):
            self.assertIn(msg, self.eval_src)
        self.assertIn('"status": "pending_human"', self.eval_src)

    def test_train_guards_and_binding(self):
        for needle in (
                'gradient_checkpointing_kwargs={"use_reentrant": False}',
                "model.enable_input_require_grads()",
                "remove_unused_columns=False",
                "assert vision_trainable == 0",
                'raise FloatingPointError(f"non-finite loss at step '
                '{state.global_step}")',
                "control.should_training_stop = True",
                'cfg["max_steps"] = smoke_steps',
                'cfg["max_samples"] = smoke_samples',
                'max_steps=cfg.get("max_steps", -1)',
                '"routed_expert_target_count": 0',
                "assert not any(\".mlp.experts.\" in name for name in targets)",
                'model.save_pretrained(str(adapter_dir))',
                '(adapter_dir / "binding.json").write_text'):
            self.assertIn(needle, self.train_src)


def safetensors_keys(path):
    with open(path, "rb") as handle:
        size = struct.unpack("<Q", handle.read(8))[0]
        header = json.loads(handle.read(size))
    return [k for k in header if k != "__metadata__"]


@unittest.skipUnless((ROOT / "_tmp/h005-loss-1000.json").exists(),
                     "h005 evidence files not present locally")
class TrainingEvidenceTest(unittest.TestCase):
    """#30: real 85-step run evidence and frozen-chain integrity."""

    def test_loss_guard_report(self):
        loss = json.loads((ROOT / "_tmp/h005-loss-1000.json").read_text())
        self.assertEqual(loss["n_logged_steps"], 85)
        self.assertTrue(loss["finite"])
        self.assertTrue(loss["decreased"])
        self.assertFalse(loss["stopped_by_guard"])
        self.assertEqual(loss["last_window_20"],
                         min(loss["last_window_20"],
                             loss["first_window_20"]))

    def test_smoke_pre_post(self):
        smoke = json.loads((ROOT / "_tmp/h005-smoke-1000.json").read_text())
        self.assertEqual(smoke["n"], 8)
        for arm in ("pre", "post"):
            self.assertEqual(smoke[arm]["n"], 8)
            self.assertTrue(smoke[arm]["guard_pass"])
            self.assertGreaterEqual(smoke[arm]["renderable_rate"], 0.970)

    def test_binding_and_adapter_weights(self):
        binding = json.loads(
            (ROOT / "_tmp/h005-binding-1000.json").read_text())
        self.assertEqual(binding["routed_expert_target_count"], 0)
        self.assertFalse(any(".mlp.experts." in name
                             for name in binding["target_modules"]))
        self.assertTrue(any(".mlp.shared_experts." in name
                            for name in binding["target_modules"]))
        adapter = ROOT / "_tmp/h005-adapter-1000.safetensors"
        if adapter.exists():
            keys = safetensors_keys(adapter)
            self.assertEqual(len(keys), 162)
            self.assertEqual(sum(".mlp.experts." in k for k in keys), 0)
            self.assertEqual(sum("shared_experts" in k for k in keys), 66)

    def test_frozen_chain_intact(self):
        try:
            import h005_closeout
        except Exception as exc:  # scipy unavailable
            self.skipTest(f"h005_closeout import failed: {exc}")
        manifest, receipt = h005_closeout.verify_frozen_chain()
        self.assertEqual(receipt.get("signed_off_by"), "Sato")
        self.assertEqual(manifest["prereg_sha256"], receipt["file_sha256"])


if __name__ == "__main__":
    unittest.main()
