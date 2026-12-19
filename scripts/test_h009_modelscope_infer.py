#!/usr/bin/env python3
"""Regression tests for scripts/h009_modelscope_infer.py (#32), no GPU and no model.

A fake backend stands in for infer_service.HFBackend; deploy_bestofn.GEN["counter"] is driven
the way deploy_bestofn.run_one drives it.

Run: uv run --no-project python scripts/test_h009_modelscope_infer.py
"""
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import deploy_bestofn  # noqa: E402
import h009_modelscope_infer as inf  # noqa: E402
import infer_service as svc  # noqa: E402


class FakeCounter:
    def __init__(self, n):
        self.count = n

    def __call__(self, input_ids, scores):
        self.count += 1
        return scores


class FakeBackend:
    timeout_s = 900.0

    def __init__(self, svg="<svg xmlns='http://www.w3.org/2000/svg'></svg>", tokens=1200,
                 seconds=0.0, raises=None):
        self.svg, self.tokens, self.seconds, self.raises = svg, tokens, seconds, raises
        self.calls = []
        self.prepare_raises = False

    def prepare(self, image_bytes, filename=None):
        if self.prepare_raises:
            raise RuntimeError("bad image")
        return {"path": "/dev/null"}

    def generate(self, prepared, spec):
        self.calls.append(dict(spec))
        time.sleep(self.seconds)
        deploy_bestofn.GEN["counter"] = FakeCounter(self.tokens)
        deploy_bestofn.GEN["max_new_tokens"] = spec["max_tokens"]
        if self.raises:
            raise self.raises
        return {"choices": [{"sample": spec["start_index"], "svg": self.svg}], "seconds": self.seconds}


class InferOneTests(unittest.TestCase):
    def test_ok_records_tokens_and_limit_flag(self):
        deploy_bestofn.GEN["counter"] = None
        out = inf.infer_one(FakeBackend(tokens=1200), b"png", "a.png")
        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["generated_tokens"], 1200)
        self.assertIs(out["hit_token_limit"], False)
        self.assertIs(out["timeout"], False)
        self.assertTrue(out["svg"].startswith("<svg"))

    def test_greedy_spec_is_the_h007_reference_request(self):
        backend = FakeBackend()
        inf.infer_one(backend, b"png", "a.png")
        spec = backend.calls[0]
        self.assertEqual(spec["temperature"], 0.0)
        self.assertEqual(spec["seed"], 42)
        self.assertEqual(spec["max_tokens"], 12288)
        self.assertEqual(spec["n"], 1)

    def test_token_limit_is_flagged_at_the_cap(self):
        out = inf.infer_one(FakeBackend(tokens=12288), b"png", "a.png")
        self.assertIs(out["hit_token_limit"], True)
        self.assertEqual(out["status"], "ok")            # a complete SVG is still a result

    def test_empty_output_is_not_an_error(self):
        out = inf.infer_one(FakeBackend(svg=None), b"png", "a.png")
        self.assertEqual(out["status"], "empty")
        self.assertIsNone(out["svg"])

    def test_timeout_is_reported_with_its_token_count(self):
        out = inf.infer_one(FakeBackend(tokens=3100, raises=svc.BackendTimeout("time limit")), b"png", "a.png")
        self.assertEqual(out["status"], "timeout")
        self.assertEqual(out["generated_tokens"], 3100)
        self.assertIsNone(out["svg"])

    def test_other_failure_is_an_error(self):
        out = inf.infer_one(FakeBackend(raises=RuntimeError("CUDA out of memory")), b"png", "a.png")
        self.assertEqual(out["status"], "error")
        self.assertIn("CUDA out of memory", out["detail"])
        self.assertIs(out["hit_token_limit"], False)     # tokens counted so far are kept

    def test_prepare_failure_is_an_error_record(self):
        backend = FakeBackend()
        backend.prepare_raises = True
        out = inf.infer_one(backend, b"png", "a.png")
        self.assertEqual(out["status"], "error")
        self.assertIn("bad image", out["detail"])
        self.assertIsNone(out["svg"])
        self.assertIsNone(out["generated_tokens"])

    def test_stale_counter_from_the_previous_item_is_not_read(self):
        backend = FakeBackend()
        backend.prepare_raises = True
        deploy_bestofn.GEN["counter"] = FakeCounter(5000)      # left over from item N-1
        out = inf.infer_one(backend, b"png", "a.png")
        self.assertIsNone(out["generated_tokens"])
        self.assertIsNone(out["hit_token_limit"])

    def test_slow_but_complete_result_flags_timeout_and_is_kept(self):
        """deploy_bestofn.run_one flags `timeout` purely by wall time (>= 0.98 * limit). A request
        that returns on its own just under the limit still holds a complete SVG: keep it (ok) and
        let the flag show it ran close to the limit. A request actually cut off arrives as
        BackendTimeout (no closing tag), which is the timeout status above. Note: the frozen
        HFBackend.generate raises BackendTimeout whenever run_one reports timeout=True
        (infer_service.py:606-610), so a real run never returns ok with timeout=True — this test
        pins the flag arithmetic only."""
        slow = FakeBackend(tokens=900, seconds=0.08)
        slow.timeout_s = 0.05
        out = inf.infer_one(slow, b"png", "a.png")
        self.assertIs(out["timeout"], True)
        self.assertEqual(out["status"], "ok")
        self.assertIsNotNone(out["svg"])


class PickItemsTests(unittest.TestCase):
    def items(self):
        rows = [{"item_id": f"s{i}", "layer": "smoke"} for i in range(3)]
        rows += [{"item_id": f"a{i}", "layer": "L1"} for i in range(5)]
        rows += [{"item_id": f"b{i}", "layer": "L2"} for i in range(4)]
        return rows

    def test_layer_filter_keeps_file_order(self):
        self.assertEqual([it["item_id"] for it in inf.pick_items(self.items(), {"smoke", "L1"}, {})],
                         ["s0", "s1", "s2", "a0", "a1", "a2", "a3", "a4"])
        self.assertEqual(inf.pick_items(self.items(), set(), {}), [])

    def test_limit_takes_the_first_n_of_a_layer_only(self):
        got = inf.pick_items(self.items(), {"L1", "L2"}, {"L1": 2, "L2": 1})
        self.assertEqual([it["item_id"] for it in got], ["a0", "a1", "b0"])
        got = inf.pick_items(self.items(), {"L1", "L2"}, {"L1": 0, "L2": 99})   # 0 = no cap
        self.assertEqual(len(got), 9)


class BundleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def make_bundle(self, tamper=None):
        (self.base / "images").mkdir()
        (self.base / "items.jsonl").write_text('{"item_id": "a"}\n')
        (self.base / "images" / "a.png").write_bytes(b"png-bytes")
        (self.base / "tool.py").write_text("print(1)\n")
        files = {rel: inf.sha256_file(self.base / rel)
                 for rel in ("items.jsonl", "images/a.png", "tool.py")}
        (self.base / "manifest.json").write_text(json.dumps({"files": files}))
        if tamper:
            tamper(self.base)
        return self.base

    def test_intact_bundle_passes(self):
        manifest = inf.verify_bundle(self.make_bundle())
        self.assertEqual(len(manifest["files"]), 3)

    def test_one_changed_byte_is_refused(self):
        def tamper(base):
            p = base / "images" / "a.png"
            p.write_bytes(b"png-bytex")
        with self.assertRaises(SystemExit) as ctx:
            inf.verify_bundle(self.make_bundle(tamper))
        self.assertIn("images/a.png: sha256 differs", str(ctx.exception))

    def test_missing_file_is_refused(self):
        def tamper(base):
            (base / "tool.py").unlink()
        with self.assertRaises(SystemExit) as ctx:
            inf.verify_bundle(self.make_bundle(tamper))
        self.assertIn("tool.py: missing", str(ctx.exception))

    def test_truncated_upload_is_refused(self):
        def tamper(base):
            (base / "items.jsonl").write_text("")          # e.g. a half-uploaded file
        with self.assertRaises(SystemExit):
            inf.verify_bundle(self.make_bundle(tamper))

    def test_extra_file_not_in_the_manifest_is_refused(self):
        def tamper(base):
            (base / "sitecustomize.py").write_text("print('hi')\n")
        with self.assertRaises(SystemExit) as ctx:
            inf.verify_bundle(self.make_bundle(tamper))
        self.assertIn("not in the manifest", str(ctx.exception))

    def test_bytecode_cache_from_importing_bundle_modules_is_ignored(self):
        def tamper(base):
            (base / "__pycache__").mkdir()
            (base / "__pycache__" / "tool.cpython-312.pyc").write_bytes(b"pyc")
        manifest = inf.verify_bundle(self.make_bundle(tamper))
        self.assertEqual(len(manifest["files"]), 3)

    def test_unsafe_manifest_path_is_refused(self):
        def tamper(base):
            m = json.loads((base / "manifest.json").read_text())
            m["files"]["../escape.txt"] = "0" * 64
            (base / "manifest.json").write_text(json.dumps(m))
        with self.assertRaises(SystemExit) as ctx:
            inf.verify_bundle(self.make_bundle(tamper))
        self.assertIn("unsafe path", str(ctx.exception))


class ResumeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name)
        (self.out / "gen").mkdir()
        self.item = {"item_id": "fam-1-d0__front", "input_sha256": "in-sha"}

    def tearDown(self):
        self.tmp.cleanup()

    def write_rec(self, svg_text, **over):
        rec = {"item_id": self.item["item_id"], "input_sha256": "in-sha", "status": "ok",
               "generated_tokens": 100, "generation_seconds": 1.0, "svg_sha256": None}
        if svg_text is not None:
            (self.out / "gen" / f"{self.item['item_id']}.svg").write_text(svg_text)
            rec["svg_sha256"] = inf.sha256_file(self.out / "gen" / f"{self.item['item_id']}.svg")
        rec.update(over)
        (self.out / "gen" / f"{self.item['item_id']}.json").write_text(json.dumps(rec))

    def test_complete_item_is_resumed(self):
        self.write_rec("<svg></svg>")
        self.assertIsNotNone(inf.load_done(self.out, self.item, False))

    def test_corrupt_sidecar_counts_as_not_done(self):
        (self.out / "gen" / f"{self.item['item_id']}.json").write_text('{"status": "ok", "gen')
        self.assertIsNone(inf.load_done(self.out, self.item, False))

    def test_missing_svg_or_hash_mismatch_counts_as_not_done(self):
        self.write_rec("<svg></svg>")
        (self.out / "gen" / f"{self.item['item_id']}.svg").unlink()
        self.assertIsNone(inf.load_done(self.out, self.item, False))
        (self.out / "gen" / f"{self.item['item_id']}.svg").write_text("<svg>other</svg>")
        self.assertIsNone(inf.load_done(self.out, self.item, False))

    def test_sidecar_of_another_input_is_not_trusted(self):
        self.write_rec("<svg></svg>", input_sha256="other")
        self.assertIsNone(inf.load_done(self.out, self.item, False))

    def test_retry_failed_reruns_timeout_and_error(self):
        self.write_rec(None, status="timeout")
        self.assertIsNotNone(inf.load_done(self.out, self.item, False))
        self.assertIsNone(inf.load_done(self.out, self.item, True))


class LockTests(unittest.TestCase):
    def test_second_run_is_refused_and_a_stale_lock_is_taken_over(self):
        import os
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            lock = inf.acquire_lock(out)
            self.assertEqual(lock.read_text().strip(), str(os.getpid()))
            with self.assertRaises(SystemExit):
                inf.acquire_lock(out)                      # this process is alive
            lock.unlink()
            (out / "run.lock").write_text("999999999\n")  # a dead pid
            lock = inf.acquire_lock(out)
            self.assertEqual(lock.read_text().strip(), str(os.getpid()))
            lock.unlink()


class ModelDigestTests(unittest.TestCase):
    def test_digest_walks_subdirectories_and_skips_dot_files(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "sub").mkdir()
            (root / "a.bin").write_bytes(b"a")
            (root / "sub" / "b.json").write_text("{}")
            (root / ".hidden").write_text("x")
            self.assertEqual(sorted(inf.model_digest(str(root))), ["a.bin", "sub/b.json"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
