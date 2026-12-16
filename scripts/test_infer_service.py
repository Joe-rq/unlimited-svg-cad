#!/usr/bin/env python3
"""Regression tests for scripts/infer_service.py (h007 / #25).

Covers the frozen h004 policy edge cases: stop at 4, tie-break, supplement,
no valid candidate, greedy fallback, fallback failure, timeouts, request
retries, batch isolation/retry, result contract fields, and the offline
replay against h004's frozen evidence rows.

Run: .venv/bin/python scripts/test_infer_service.py
"""
import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import infer_service as svc  # noqa: E402


def ch(sample, selector, has_svg=True):
    return {"sample": sample, "selector": selector, "has_svg": has_svg}


class DecidePolicyTest(unittest.TestCase):
    def test_stop_at_4_when_best_ge_tau(self):
        d = svc.decide([ch(0, 0.5), ch(1, 0.95), ch(2, 0.9), ch(3, 0.8)])
        self.assertTrue(d["stopped_at_4"])
        self.assertEqual(d["selected_sample"], 1)
        self.assertEqual(d["basis"], "first_batch_ge_tau")
        self.assertEqual(d["generated_candidates"], 4)
        self.assertFalse(d["fallback_to_base"])

    def test_tau_is_inclusive(self):
        d = svc.decide([ch(0, 0.5), ch(1, 0.90), ch(2, 0.8), ch(3, 0.7)])
        self.assertTrue(d["stopped_at_4"])
        self.assertEqual(d["selected_sample"], 1)

    def test_tie_breaks_lowest_sample(self):
        d = svc.decide([ch(0, 0.95), ch(1, 0.95), ch(2, 0.2), ch(3, 0.1)])
        self.assertEqual(d["selected_sample"], 0)
        # tie in the supplement pool across stages still prefers lowest id
        d2 = svc.decide(
            [ch(0, 0.8), ch(1, 0.85), ch(2, 0.8), ch(3, 0.8)],
            [ch(4, 0.85), ch(5, 0.85), ch(6, 0.8), ch(7, 0.8)])
        self.assertFalse(d2["stopped_at_4"])
        self.assertEqual(d2["selected_sample"], 1)
        self.assertEqual(d2["generated_candidates"], 8)
        self.assertEqual(d2["basis"], "best_of_8")

    def test_supplement_when_below_tau(self):
        d = svc.decide(
            [ch(0, 0.8), ch(1, 0.7), ch(2, None), ch(3, None)],
            [ch(4, 0.82), ch(5, 0.93), ch(6, 0.7), ch(7, None)])
        self.assertFalse(d["stopped_at_4"])
        self.assertEqual(d["selected_sample"], 5)
        self.assertEqual(d["selected_selector"], 0.93)
        self.assertEqual(d["generated_candidates"], 8)

    def test_no_valid_candidates_falls_back_to_greedy(self):
        d = svc.decide(
            [ch(0, None, False), ch(1, None, False), ch(2, None),
             ch(3, None)],
            [ch(4, None), ch(5, None), ch(6, None), ch(7, None)],
            greedy_choice=ch(99, 0.81))
        self.assertTrue(d["fallback_to_base"])
        self.assertEqual(d["source"], "greedy_base")
        self.assertIsNone(d["selected_sample"])
        self.assertEqual(d["basis"], "greedy_fallback")
        self.assertEqual(d["selected_selector"], 0.81)

    def test_greedy_fallback_failure(self):
        d = svc.decide([ch(0, None)], [ch(4, None)], ch(99, None))
        self.assertEqual(d["status"], "failed")
        self.assertIsNone(d["selected"])


class MockBackend:
    """Selector-scripted backend; script maps stage -> list of selectors or
    exception factory; callable entries receive (prepared, spec)."""

    def __init__(self, script=None, score_by_svg=None, prepare_error=None,
                 score_exception=False):
        self.script = script or {}
        self.score_by_svg = score_by_svg or {}
        self.prepare_error = prepare_error
        self.score_exception = score_exception
        self.calls = []

    def prepare(self, image_bytes, filename=None):
        if self.prepare_error:
            raise self.prepare_error
        return {"bytes": image_bytes, "filename": filename,
                "tag": image_bytes.decode("utf-8", "replace")}

    def generate(self, prepared, spec):
        self.calls.append((prepared["tag"], spec["stage"], spec["n"],
                           spec["seed"], spec["start_index"]))
        action = self.script.get((prepared["tag"], spec["stage"]), None)
        if action is None:
            action = self.script.get(spec["stage"])
        if isinstance(action, BaseException):
            raise action
        if callable(action):
            action = action(prepared, spec)
        if isinstance(action, BaseException):
            raise action
        selectors = action
        if selectors is None:
            selectors = [0.80] * spec["n"]
        choices = []
        for i in range(spec["n"]):
            sample = spec["start_index"] + i
            sel = selectors[i]
            svg = None if sel is None else f"<svg>{prepared['tag']}-{sample}</svg>"
            if svg is not None:
                self.score_by_svg.setdefault(svg, sel)
            choices.append({"sample": sample, "svg": svg})
        return {"choices": choices, "seconds": 0.01}

    def score(self, prepared, svg):
        if self.score_exception:
            raise RuntimeError("scorer exploded")
        if svg is None:
            return None
        return self.score_by_svg.get(svg)


class ConvertOneTest(unittest.TestCase):
    def test_result_contract_and_stop_at_4(self):
        backend = MockBackend(script={"first_batch": [0.95, 0.5, 0.2, 0.3]})
        res = svc.convert_one(backend, b"img-bytes", filename="a.png")
        self.assertEqual(res["schema"], svc.SCHEMA)
        self.assertEqual(res["status"], "ok")
        self.assertIsNone(res["reason"])
        self.assertEqual(res["input_sha256"],
                         hashlib.sha256(b"img-bytes").hexdigest())
        self.assertEqual(res["filename"], "a.png")
        self.assertIn("<svg>", res["svg"])
        self.assertEqual(res["selected"]["sample"], 0)
        self.assertEqual(res["selected"]["source"], "candidate")
        self.assertEqual(res["selected"]["stage"], "first_batch")
        self.assertEqual(len(res["candidates"]), 4)
        self.assertEqual([c["selector"] for c in res["candidates"]],
                         [0.95, 0.5, 0.2, 0.3])
        self.assertTrue(res["selection"]["stopped_at_4"])
        self.assertEqual(res["selection"]["basis"], "first_batch_ge_tau")
        self.assertEqual(res["selection"]["candidates_generated"], 4)
        self.assertEqual(res["selection"]["generations"], 4)
        self.assertIsNone(res["fallback_reason"])
        self.assertEqual(res["version"]["model"], svc.BASE_MODEL)
        self.assertEqual(res["version"]["revision"],
                         svc.BASE_MODEL_REVISION)
        self.assertEqual(res["version"]["protocol"], svc.PROTOCOL)
        self.assertIn("service_code_sha256", res["version"])
        for key in ("preprocess_s", "generate_s", "scoring_s", "total_s"):
            self.assertGreaterEqual(res["timings"][key], 0.0)
        self.assertNotIn("supplement_s", [k for k, v in
                                          res["timings"]["stages"].items()
                                          if v is not None])
        # only the first batch was requested
        self.assertEqual([c[1] for c in backend.calls], ["first_batch"])

    def test_supplement_when_below_tau(self):
        backend = MockBackend(script={
            "first_batch": [0.8, 0.7, 0.6, 0.5],
            "supplement": [0.85, 0.93, 0.7, 0.6]})
        res = svc.convert_one(backend, b"img")
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["selected"]["sample"], 5)
        self.assertEqual(res["selected"]["stage"], "supplement")
        self.assertFalse(res["selection"]["stopped_at_4"])
        self.assertEqual(res["selection"]["basis"], "best_of_8")
        self.assertEqual(len(res["candidates"]), 8)
        self.assertEqual(res["selection"]["generations"], 8)
        self.assertIsNotNone(res["timings"]["stages"]["supplement_s"])

    def test_first_batch_timeout_fails_with_reason(self):
        backend = MockBackend(script={"first_batch": svc.BackendTimeout("t")})
        res = svc.convert_one(backend, b"img")
        self.assertEqual(res["status"], "failed")
        self.assertEqual(res["reason"], "first_batch_timeout")
        self.assertIsNone(res["svg"])
        # one fixed retry: two attempts
        self.assertEqual(len([c for c in backend.calls
                              if c[1] == "first_batch"]), 2)

    def test_request_error_retry_once_then_success(self):
        state = {"n": 0}

        def flaky(prepared, spec):
            state["n"] += 1
            if state["n"] == 1:
                raise svc.BackendError("boom")
            return [0.95, 0.5, 0.2, 0.1]

        backend = MockBackend(script={"first_batch": flaky})
        res = svc.convert_one(backend, b"img")
        self.assertEqual(res["status"], "ok")
        self.assertEqual(state["n"], 2)

    def test_supplement_timeout_uses_first_batch(self):
        backend = MockBackend(script={
            "first_batch": [0.85, 0.5, 0.4, 0.3],
            "supplement": svc.BackendTimeout("slow")})
        res = svc.convert_one(backend, b"img")
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["selected"]["sample"], 0)
        self.assertEqual(res["selection"]["basis"],
                         "best_first_batch_after_supplement_failure")
        self.assertFalse(res["selection"]["stopped_at_4"])
        self.assertTrue(any("supplement_timeout" in w
                            for w in res["warnings"]))
        self.assertIsNone(res["fallback_reason"])

    def test_supplement_timeout_no_valid_uses_greedy(self):
        backend = MockBackend(script={
            "first_batch": [None, None, None, None],
            "supplement": svc.BackendTimeout("slow"),
            "greedy_base": [0.77]})
        res = svc.convert_one(backend, b"img")
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["selected"]["source"], "greedy_base")
        self.assertIsNone(res["selected"]["sample"])
        self.assertEqual(res["fallback_reason"], "no_valid_candidate")
        self.assertEqual(res["selection"]["basis"], "greedy_fallback")
        self.assertEqual(res["selection"]["candidates_generated"], 4)
        self.assertEqual(res["selection"]["generations"], 9)

    def test_no_valid_candidate_greedy_fallback(self):
        backend = MockBackend(script={
            "first_batch": [None, None, None, None],
            "supplement": [None, None, None, None],
            "greedy_base": [0.88]})
        res = svc.convert_one(backend, b"img")
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["selected"]["source"], "greedy_base")
        self.assertEqual(res["selected"]["selector"], 0.88)
        self.assertEqual(res["fallback_reason"], "no_valid_candidate")
        self.assertEqual(res["selected"]["stage"], "greedy_base")
        self.assertEqual(res["candidates"][-1]["sample"], 99)
        self.assertEqual(res["candidates"][-1]["stage"], "greedy_base")

    def test_greedy_fallback_failed(self):
        backend = MockBackend(script={
            "first_batch": [None, None, None, None],
            "supplement": [None, None, None, None],
            "greedy_base": [None]})
        res = svc.convert_one(backend, b"img")
        self.assertEqual(res["status"], "failed")
        self.assertEqual(res["reason"], "base_fallback_failed")
        self.assertEqual(res["fallback_reason"], "no_valid_candidate")
        self.assertIsNone(res["svg"])
        self.assertEqual(res["selection"]["generations"], 9)

    def test_greedy_timeout_fails(self):
        backend = MockBackend(script={
            "first_batch": [None, None, None, None],
            "supplement": [None, None, None, None],
            "greedy_base": svc.BackendTimeout("slow")})
        res = svc.convert_one(backend, b"img")
        self.assertEqual(res["status"], "failed")
        self.assertEqual(res["reason"], "base_fallback_timeout")
        self.assertEqual(res["fallback_reason"], "no_valid_candidate")

    def test_preprocess_error_fails(self):
        backend = MockBackend(prepare_error=ValueError("bad image"))
        res = svc.convert_one(backend, b"junk")
        self.assertEqual(res["status"], "failed")
        self.assertEqual(res["reason"], "preprocess_error")
        self.assertIn("bad image", res["detail"])


class BatchTest(unittest.TestCase):
    def test_batch_isolates_failures_and_retry_failed(self):
        script = {
            ("A", "first_batch"): [0.95, 0.5, 0.2, 0.1],
            ("B", "first_batch"): svc.BackendTimeout("slow"),
            ("C", "first_batch"): [0.4, 0.3, 0.2, 0.1],
            ("C", "supplement"): [0.6, 0.7, 0.8, 0.9],
        }
        backend = MockBackend(script=script)
        items = [{"id": k, "filename": k + ".png",
                  "image_bytes": k.encode()} for k in ("A", "B", "C")]
        results = svc.run_batch(backend, items)
        self.assertEqual([r["status"] for r in results],
                         ["ok", "failed", "ok"])
        self.assertEqual(results[1]["reason"], "first_batch_timeout")
        self.assertEqual(results[0]["id"], "A")
        self.assertEqual(results[2]["selection"]["basis"], "best_of_8")
        # retry only the failed item with a backend where B succeeds
        script2 = dict(script)
        script2[("B", "first_batch")] = [0.99, 0.2, 0.1, 0.0]
        backend2 = MockBackend(script=script2)
        retried = svc.retry_failed(backend2, results, items)
        self.assertEqual([r["status"] for r in retried], ["ok", "ok", "ok"])
        self.assertEqual(retried[1]["attempt"], 2)
        self.assertEqual(retried[1]["selected"]["sample"], 0)
        self.assertEqual(retried[0]["attempt"], 1)
        # only B was re-run on the new backend
        self.assertEqual({c[0] for c in backend2.calls},
                         {"B"})

    def test_unexpected_exception_is_isolated(self):
        backend = MockBackend(script={
            ("A", "first_batch"): [0.95, 0.5, 0.2, 0.1]})
        # scorer explodes only for item B
        orig_score = backend.score

        def score(prepared, svg):
            if prepared["tag"] == "B":
                raise RuntimeError("scorer exploded")
            return orig_score(prepared, svg)

        backend.score = score
        items = [{"id": k, "filename": k + ".png",
                  "image_bytes": k.encode()} for k in ("A", "B")]
        results = svc.run_batch(backend, items)
        self.assertEqual([r["status"] for r in results], ["ok", "failed"])
        self.assertEqual(results[1]["reason"], "unexpected_error")


class VLLMBackendParseTest(unittest.TestCase):
    class _Choice:
        def __init__(self, index, content):
            self.index = index
            self.message = type("M", (), {"content": content})()
            self.finish_reason = "stop"

    class _Resp:
        def __init__(self, choices):
            self.choices = choices

    class _Completions:
        def __init__(self, resp=None, exc=None):
            self.resp = resp
            self.exc = exc

        def create(self, **kwargs):
            if self.exc:
                raise self.exc
            return self.resp

    def _backend(self, completions):
        b = object.__new__(svc.VLLMBackend)
        b.model_name = "Unlimited-SVG"
        b.client = type("C", (), {"chat": type("Chat", (), {
            "completions": completions})()})()
        return b

    def test_generate_parses_choices_and_svg(self):
        comp = self._Completions(resp=self._Resp([
            self._Choice(1, "prefix <svg>a</svg>"),
            self._Choice(0, "no svg here"),
            self._Choice(2, "<svg>b</svg>"),
            self._Choice(3, "plain"),
        ]))
        b = self._backend(comp)
        raw = b.generate({"data_uri": "data:x"},
                         dict(svc.FIRST_BATCH))
        self.assertEqual([c["sample"] for c in raw["choices"]], [1, 0, 2, 3])
        self.assertEqual(raw["choices"][0]["svg"], "<svg>a</svg>")
        self.assertIsNone(raw["choices"][1]["svg"])
        self.assertEqual(raw["choices"][3]["svg"], None)

    def test_generate_timeout_and_bad_indices(self):
        b = self._backend(self._Completions(exc=TimeoutError("t")))
        with self.assertRaises(svc.BackendTimeout):
            b.generate({"data_uri": "x"}, dict(svc.FIRST_BATCH))
        b2 = self._backend(self._Completions(resp=self._Resp([
            self._Choice(0, "<svg>a</svg>")])))
        with self.assertRaises(svc.BackendError):
            b2.generate({"data_uri": "x"}, dict(svc.FIRST_BATCH))
        b3 = self._backend(self._Completions(resp=self._Resp([
            self._Choice(5, "<svg>a</svg>")])))
        with self.assertRaises(svc.BackendError):
            b3.generate({"data_uri": "x"}, dict(svc.FIRST_BATCH))


class PolicyReplayTest(unittest.TestCase):
    def test_replay_matches_h004_frozen_rows(self):
        import h007_policy_replay as replay
        for rel in replay.DEFAULT_FILES:
            path = ROOT / rel
            if not path.exists():
                self.skipTest(f"missing evidence {rel}")
            rows = [json.loads(line) for line in
                    path.read_text(encoding="utf-8").splitlines()
                    if line.strip()]
            replayed = [replay.replay_row(r) for r in rows]
            bad = [r for r in replayed if not r["match"]]
            self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
