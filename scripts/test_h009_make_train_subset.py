#!/usr/bin/env python3
"""Regression tests for scripts/h009_make_train_subset.py (#35).

Run: uv run --no-project python scripts/test_h009_make_train_subset.py
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import h009_make_train_subset as mt  # noqa: E402


def cand(drawing, view, family, part=None, tokens=100, eligible=True):
    return {"drawing_id": drawing, "view": view, "family": family,
            "part_id": part or drawing.rsplit("-d", 1)[0], "tokens_view": tokens,
            "eligible": eligible, "box": [0, 0, 10, 10], "gt_gt_f1": 1.0,
            "foreign_ink": 0.0, "crop_wh": [10, 10], "upscale": 1.0}


class BudgetTests(unittest.TestCase):
    def test_budget_values(self):
        self.assertEqual(mt.budget_for(3072), 2011)
        self.assertEqual(mt.budget_for(4096), 3035)
        self.assertEqual(mt.budget_for(8192), 7131)

    def test_unknown_max_seq_len_raises(self):
        for bad in (2048, 0, -1):
            with self.assertRaises(ValueError):
                mt.budget_for(bad)


class SampleDrawingsTests(unittest.TestCase):
    def test_deterministic_and_input_order_independent(self):
        rows = [{"id": f"plate-{i}-d0"} for i in range(30)]
        a = [r["id"] for r in mt.sample_drawings(list(rows), 7, 10)]
        b = [r["id"] for r in mt.sample_drawings(list(reversed(rows)), 7, 10)]
        self.assertEqual(a, b)
        self.assertEqual(len(a), 10)
        self.assertEqual(len(set(a)), 10)

    def test_cap_bigger_than_pool_keeps_everything(self):
        rows = [{"id": "a-d0"}, {"id": "b-d0"}]
        self.assertEqual(len(mt.sample_drawings(rows, 1, 10)), 2)
        self.assertEqual(mt.sample_drawings(rows, 1, 0), [])


class SelectViewsTests(unittest.TestCase):
    def test_filters_budget_and_ineligible(self):
        cands = [cand("a-d0", "front", "plate", tokens=500),
                 cand("b-d0", "front", "plate", tokens=900),
                 cand("c-d0", "front", "plate", tokens=200),
                 cand("d-d0", "front", "plate", tokens=100, eligible=False)]
        chosen, _ = mt.select_views(cands, 2, 1, budget=500)
        self.assertEqual({c["drawing_id"] for c in chosen}, {"a-d0", "c-d0"})

    def test_one_view_per_drawing_and_part_once(self):
        cands = [cand("a-d0", "front", "plate", tokens=100),
                 cand("a-d0", "top", "plate", tokens=100),       # same drawing, other view
                 cand("b-d0", "front", "plate", part="a-d0", tokens=100),  # same part_id
                 cand("c-d0", "front", "plate", tokens=100)]
        chosen, quota = mt.select_views(cands, 2, 1, budget=500)
        self.assertEqual(len(chosen), 2)
        self.assertEqual(len({c["part_id"] for c in chosen}), 2)
        self.assertEqual(len({c["drawing_id"] for c in chosen}), 2)

    def test_family_stratified_quota(self):
        cands = [cand(f"p{i}-d0", "front", "plate", tokens=100) for i in range(5)]
        cands += [cand(f"k{i}-d0", "front", "key", tokens=100) for i in range(5)]
        chosen, quota = mt.select_views(cands, 4, 1, budget=500)
        self.assertEqual(quota, {"key": 2, "plate": 2})
        self.assertEqual(sum(c["family"] == "key" for c in chosen), 2)
        self.assertEqual(sum(c["family"] == "plate" for c in chosen), 2)

    def test_order_is_deterministic_and_seed_dependent(self):
        cands = [cand(f"p{i}-d0", "front", "plate", tokens=100) for i in range(20)]
        a, _ = mt.select_views(cands, 5, 42, budget=500)
        b, _ = mt.select_views(list(reversed(cands)), 5, 42, budget=500)
        c, _ = mt.select_views(cands, 5, 43, budget=500)
        self.assertEqual([x["drawing_id"] for x in a], [x["drawing_id"] for x in b])
        self.assertNotEqual({x["drawing_id"] for x in a}, {x["drawing_id"] for x in c})

    def test_short_pool_returns_fewer_than_requested(self):
        cands = [cand("a-d0", "front", "plate", tokens=100)]
        chosen, _ = mt.select_views(cands, 3, 1, budget=500)
        self.assertEqual(len(chosen), 1)


class CheckTrainRowTests(unittest.TestCase):
    GOOD = {"id": "plate-1-d0", "part_id": "plate-1", "family": "plate", "split": "train",
            "dirty": False, "meta": "{}"}

    def test_good_row_passes(self):
        mt.check_train_row(dict(self.GOOD), "plate", {"plate-999"})

    def test_bad_rows_raise(self):
        cases = [{"split": "test"}, {"family": "key"}, {"dirty": True}, {"dirty": None},
                 {"part_id": "plate-999"}, {"meta": '{"canary": "x"}'}]
        for patch in cases:
            row = dict(self.GOOD, **patch)
            with self.assertRaises(SystemExit, msg=str(patch)):
                mt.check_train_row(row, "plate", {"plate-999"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
