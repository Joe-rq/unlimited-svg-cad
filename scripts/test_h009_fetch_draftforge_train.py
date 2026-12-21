#!/usr/bin/env python3
"""Regression tests for scripts/h009_fetch_draftforge_train.py (#35).

Run: uv run --no-project --with pyarrow python scripts/test_h009_fetch_draftforge_train.py
"""
import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import h009_fetch_draftforge_train as ft  # noqa: E402


def entry(path, kind="file"):
    return {"type": kind, "path": path, "size": 10}


class TrainShardPathsTests(unittest.TestCase):
    def test_keeps_only_train_parquet_of_the_family(self):
        listing = [
            entry("data/plate/test-00000-of-00001.parquet"),
            entry("data/plate/train-00001-of-00005.parquet"),
            entry("data/plate/train-00000-lead.parquet"),
            entry("data/plate", "directory"),
        ]
        self.assertEqual(ft.train_shard_paths("plate", listing), [
            "data/plate/train-00000-lead.parquet",
            "data/plate/train-00001-of-00005.parquet",
        ])

    def test_unknown_family_and_bad_listing_are_refused(self):
        for fam in ("dirty", "extra", "../plate", "", "raygun"):
            with self.assertRaises(ValueError, msg=fam):
                ft.train_shard_paths(fam, [entry("data/x/train-00000-of-00001.parquet")])
        with self.assertRaises(ValueError):
            ft.train_shard_paths("plate", {"not": "a list"})

    def test_only_train_names_survive(self):
        for bad in (
            "data/plate/train-0000-of-1.parquet",         # wrong digit count
            "data/plate/train-00001-of-00005.json",
            "data/plate/dirty-00000-of-00001.parquet",
            "data/plate/extra.parquet",
            "data/plate/train-00001-of-00005.parquet/x",
            "data/key/train-00000-of-00001.parquet",     # another family's file
        ):
            with self.assertRaises(ValueError, msg=bad):
                ft.train_shard_paths("plate", [entry(bad)])
        with self.assertRaises(ValueError):
            ft.train_shard_paths("plate", [entry("data/other/x.parquet")])

    def test_empty_and_duplicate_listings_are_refused(self):
        with self.assertRaises(ValueError):
            ft.train_shard_paths("plate", [entry("data/plate/test-00000-of-00001.parquet")])
        one = entry("data/plate/train-00001-of-00005.parquet")
        with self.assertRaises(ValueError):
            ft.train_shard_paths("plate", [one, dict(one)])


class DescribeShardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, rows):
        import pyarrow as pa
        import pyarrow.parquet as pq
        table = pa.table({
            "id": [r[0] for r in rows], "part_id": [r[1] for r in rows],
            "family": [r[2] for r in rows], "split": [r[3] for r in rows],
            "dirty": [r[4] for r in rows], "svg": ["<svg/>"] * len(rows),
        })
        path = self.base / "train.parquet"
        pq.write_table(table, path)
        return path

    def test_train_shard_counts_rows_and_parts(self):
        path = self._write([("plate-1-d0", "plate-1", "plate", "train", False),
                            ("plate-1-d1", "plate-1", "plate", "train", False),
                            ("plate-2-d0", "plate-2", "plate", "train", False)])
        info = ft.describe_shard(path, "plate")
        self.assertEqual(info["rows"], 3)
        self.assertEqual(info["part_ids"], 2)
        self.assertIn("svg", info["columns"])

    def test_wrong_split_or_dirty_or_family_raises(self):
        good = [("plate-1-d0", "plate-1", "plate", "train", False)]
        for bad in ([("plate-1-d0", "plate-1", "plate", "test", False)],
                    [("plate-1-d0", "plate-1", "plate", "train", True)],
                    [("key-1-d0", "key-1", "key", "train", False)]):
            path = self._write(bad)
            with self.assertRaises(ValueError, msg=str(bad)):
                ft.describe_shard(path, "plate")
        self.assertEqual(ft.describe_shard(self._write(good), "plate")["rows"], 1)


class ObtainTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.payload = os.urandom(4096)
        self.expected = {"sha256": hashlib.sha256(self.payload).hexdigest(),
                         "size": len(self.payload)}

    def tearDown(self):
        self.tmp.cleanup()

    def _fake_get(self, url, dest=None):
        Path(dest).write_bytes(self.payload)
        return hashlib.sha256(self.payload).hexdigest(), len(self.payload)

    def test_downloads_verifies_and_keeps(self):
        with mock.patch.object(ft, "_get", side_effect=self._fake_get) as get:
            self.assertEqual(ft.obtain("data/key/train-00000-of-00001.parquet",
                                       self.base, self.expected), "download")
            self.assertEqual(get.call_count, 1)
            self.assertEqual(ft.obtain("data/key/train-00000-of-00001.parquet",
                                       self.base, self.expected), "kept")
            self.assertEqual(get.call_count, 1)
        local = self.base / "v2.0" / "key" / "train-00000-of-00001.parquet"
        self.assertEqual(ft.sha256_file(local), self.expected["sha256"])

    def test_corrupt_existing_file_is_refetched(self):
        dest = self.base / "v2.0" / "key" / "train-00000-of-00001.parquet"
        dest.parent.mkdir(parents=True)
        dest.write_bytes(b"corrupt")
        with mock.patch.object(ft, "_get", side_effect=self._fake_get):
            self.assertEqual(ft.obtain("data/key/train-00000-of-00001.parquet",
                                       self.base, self.expected), "download")
        self.assertEqual(ft.sha256_file(dest), self.expected["sha256"])

    def test_wrong_size_or_hash_leaves_no_file(self):
        bad_cases = ({"sha256": "c" * 64, "size": len(self.payload)},
                     {"sha256": self.expected["sha256"], "size": len(self.payload) + 1})
        for expected in bad_cases:
            with mock.patch.object(ft, "_get", side_effect=self._fake_get), \
                    self.assertRaises(ValueError):
                ft.obtain("data/key/train-00000-of-00001.parquet", self.base, expected)
        dest_dir = self.base / "v2.0" / "key"
        self.assertEqual(list(dest_dir.glob("*")) if dest_dir.exists() else [], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
