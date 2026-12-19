#!/usr/bin/env python3
"""Regression tests for scripts/h009_fetch_draftforge.py (#32).

Run: uv run --no-project python scripts/test_h009_fetch.py
"""
import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import h009_fetch_draftforge as fd  # noqa: E402

SHA = "a" * 64


def pointer(sha=SHA, size=1208084):
    return f"version https://git-lfs.github.com/spec/v1\noid sha256:{sha}\nsize {size}\n"


class PointerTests(unittest.TestCase):
    def test_valid_pointer(self):
        self.assertEqual(fd.parse_pointer(pointer()), {"sha256": SHA, "size": 1208084})

    def test_null_or_malformed_hash_raises(self):
        """A pointer whose hash cannot be read must raise, not yield a null expected value."""
        for bad in ("", "version https://git-lfs.github.com/spec/v1\noid sha256:\nsize 4\n",
                    "version https://git-lfs.github.com/spec/v1\noid sha256:abc\nsize 4\n",
                    pointer(sha="A" * 64), pointer(sha="g" * 64),
                    pointer().replace("git-lfs", "other"), "404: Not Found"):
            with self.assertRaises(ValueError, msg=bad[:50]):
                fd.parse_pointer(bad)

    def test_size_must_be_numeric(self):
        with self.assertRaises(ValueError):
            fd.parse_pointer("version https://git-lfs.github.com/spec/v1\n"
                             f"oid sha256:{SHA}\nsize 12x\n")


class WhitelistTests(unittest.TestCase):
    def test_only_test_shard_of_known_family(self):
        self.assertEqual(fd.shard_path("key"), "data/key/test-00000-of-00001.parquet")

    def test_dirty_train_and_traversal_are_refused(self):
        for bad in ("dirty", "extra", "../plate", "plate/train-00000-of-00001.parquet", ""):
            with self.assertRaises(ValueError, msg=bad):
                fd.shard_path(bad)
        self.assertEqual(len(fd.FAMILIES), 20)
        self.assertNotIn("dirty", fd.FAMILIES)
        self.assertTrue(all("train" not in fd.shard_path(f) for f in fd.FAMILIES))

    def test_local_path_drops_hub_data_prefix(self):
        self.assertEqual(str(fd.local_rel("data/plate/test-00000-of-00001.parquet")),
                         "plate/test-00000-of-00001.parquet")
        with self.assertRaises(ValueError):
            fd.local_rel("train/plate.parquet")


class VerifyTests(unittest.TestCase):
    def test_matching_digests_pass(self):
        fd.verify_sha(SHA, SHA)

    def test_mismatch_raises(self):
        with self.assertRaises(ValueError):
            fd.verify_sha(SHA, "b" * 64)

    def test_none_or_short_expected_raises(self):
        """The failure mode that produced a false 'all 7 shards differ' on 2026-12-19."""
        for bad in (None, "", "a" * 63, "a" * 65, 12345, "A" * 64):
            with self.assertRaises(ValueError, msg=repr(bad)):
                fd.verify_sha(SHA, bad)
            with self.assertRaises(ValueError, msg=repr(bad)):
                fd.verify_sha(bad, SHA)

    def test_sha256_file_matches_hashlib(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.bin"
            payload = os.urandom(3_000_000)   # spans several read chunks
            p.write_bytes(payload)
            fd.verify_sha(fd.sha256_file(p), hashlib.sha256(payload).hexdigest())


class ObtainTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_seed_is_reused_only_when_hash_matches(self):
        payload = os.urandom(4096)
        digest = hashlib.sha256(payload).hexdigest()
        expected = {"sha256": digest, "size": len(payload)}
        seed_dir, out = self.base / "seed", self.base / "out"
        seed_dir.mkdir()
        (seed_dir / "key-test.parquet").write_bytes(payload)
        self.assertEqual(fd.obtain("key", out, seed_dir, expected), "copy")
        local = out / "v2.0" / "key" / "test-00000-of-00001.parquet"
        self.assertEqual(fd.sha256_file(local), digest)
        # second call: file already there and still correct
        self.assertEqual(fd.obtain("key", out, seed_dir, expected), "kept")

    def test_corrupt_existing_file_is_replaced_from_the_seed(self):
        payload = os.urandom(2048)
        expected = {"sha256": hashlib.sha256(payload).hexdigest(), "size": len(payload)}
        seed_dir, out = self.base / "seed", self.base / "out"
        seed_dir.mkdir()
        (seed_dir / "key-test.parquet").write_bytes(payload)
        dest = out / fd.TAG / "key" / "test-00000-of-00001.parquet"
        dest.parent.mkdir(parents=True)
        dest.write_bytes(b"corrupt")
        self.assertEqual(fd.obtain("key", out, seed_dir, expected), "copy")
        self.assertEqual(fd.sha256_file(dest), expected["sha256"])

    def test_wrong_seed_is_rejected_before_any_download(self):
        (self.base / "seed").mkdir()
        (self.base / "seed" / "key-test.parquet").write_bytes(b"not the shard")
        with self.assertRaises(ValueError):
            fd.obtain("key", self.base / "out", self.base / "seed",
                      {"sha256": "c" * 64, "size": 14})
        self.assertFalse((self.base / "out").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
