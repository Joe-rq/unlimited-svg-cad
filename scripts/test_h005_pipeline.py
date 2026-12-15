#!/usr/bin/env python3
"""h005 protocol regression tests (stdlib-only, no model downloads)."""
import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from h005_common import (exact_sign_p, mechanical_gate, paired_statistics,  # noqa: E402
                         _select_lora_targets)


class TargetSelectionTest(unittest.TestCase):
    def test_only_attention_and_shared_experts(self):
        names = [
            "model.layers.0.self_attn.q_proj",
            "model.layers.0.mlp.gate_proj",
            "model.layers.1.mlp.experts.0.down_proj",
            "model.layers.1.mlp.experts.63.up_proj",
            "model.layers.1.mlp.shared_experts.gate_proj",
            "model.layers.1.mlp.shared_experts.up_proj",
            "model.vision_model.transformer.layers.0.self_attn.q_proj",
        ]
        got = _select_lora_targets(names, lambda n: "vision" in n)
        self.assertEqual(got, [
            "model.layers.0.self_attn.q_proj",
            "model.layers.1.mlp.shared_experts.gate_proj",
            "model.layers.1.mlp.shared_experts.up_proj",
        ])
        self.assertFalse(any(".mlp.experts." in n for n in got))
    def test_model_patch_io_is_utf8(self):
        source = (ROOT / "scripts/h005_train.py").read_text()
        self.assertIn('model_file.read_text(encoding="utf-8")', source)
        self.assertIn('model_file.write_text(source, encoding="utf-8")', source)


class PairedStatisticsTest(unittest.TestCase):
    def test_exact_sign_p(self):
        self.assertAlmostEqual(exact_sign_p(8, 2), 56 / 1024)
        self.assertAlmostEqual(exact_sign_p(9, 1), 11 / 1024)
        self.assertEqual(exact_sign_p(0, 0), 1.0)

    def test_ties_and_severe_degradation(self):
        stats = paired_statistics([0.9, 0.8, 0.7, 0.6],
                                  [0.906, 0.795, 0.5, 0.604],
                                  n_boot=100, seed=42)
        self.assertEqual(stats["wins"], 1)
        self.assertEqual(stats["losses"], 1)
        self.assertEqual(stats["ties"], 2)
        self.assertEqual(stats["severe_degradation"], 1)
        self.assertTrue(math.isfinite(stats["sign_p"]))
        self.assertEqual(len(stats["bootstrap_ci95"]), 2)

    def test_mechanical_gate(self):
        stats = {"rft_f1_mean": 0.95, "wins": 20, "losses": 2,
                 "severe_degradation": 0, "sign_p": 0.001}
        self.assertEqual(mechanical_gate(stats, 1.0, True)["verdict"],
                         "success")
        self.assertEqual(mechanical_gate(stats, 35 / 36, True)["verdict"],
                         "failure")
        weak = dict(stats, sign_p=0.2)
        self.assertEqual(mechanical_gate(weak, 1.0, True)["verdict"],
                         "uncertain")
        self.assertEqual(mechanical_gate(stats, 1.0, False)["verdict"],
                         "uncertain")


if __name__ == "__main__":
    unittest.main()
