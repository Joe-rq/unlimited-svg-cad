#!/usr/bin/env python3
"""h007 (#25): reusable inference-service core for h004 adaptive Best-of-N.

Frozen policy (from h004, tau=0.90):
  1. first batch: n=4, seed=42, samples 0..3 (T=0.7, top_p=0.95, top_k=0,
     repetition_penalty=1, max_tokens=12288);
  2. stop if the best valid candidate selector >= tau; best = max(selector,
     tie -> lowest sample id);
  3. otherwise supplement: n=4, seed=47, samples 4..7; select best of up to
     8 valid candidates (tie -> lowest sample id);
  4. lazy greedy base fallback: n=1, seed=42, sample 99 (T=0) only when no
     valid candidate exists (valid = SVG present and selector not None);
     if the base is also unusable, the request fails with an explicit reason;
  5. request failures: one fixed retry (h004 ask()); timeouts are reported
     separately from other request errors.

Preprocessing / scoring / sampling constants are fixed here and match
scripts/deploy_bestofn.py + modal/h004_vllm_cost.py. This module does not
import torch / modal / cairosvg at import time; GPU/HTTP work lives in
VLLMBackend / HFBackend / modal/h007_infer.py.

Interface: convert_one(backend, image_bytes, filename) -> result dict
(schema usvg-infer-v1); run_batch / retry_failed for batch + per-item retry.

CLI (HF compatible entry; vLLM server also accepted with --base-url):
  python scripts/infer_service.py --backend hf --image in.png --out out.json
  python scripts/infer_service.py --backend vllm --base-url http://127.0.0.1:10000/v1 \
      --image in.png --out out.json
  python scripts/infer_service.py --backend hf --manifest items.jsonl --out batch.json
"""
import argparse
import base64
import hashlib
import io
import json
import re
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = "usvg-infer-v1"
BASE_MODEL = "baidu/Unlimited-SVG"
BASE_MODEL_REVISION = "b639846504cd82058351bd2db65da17c4a848b6c"
PROTOCOL = "vllm-early4-8-tau0.90-v1"
TAU = 0.90
SIZE = 512
TOL = 2.0
INK = 200
SEVERE_DROP = 0.10
MAX_NEW_TOKENS = 12288
REQUEST_TIMEOUT_S = 120.0
MAX_RETRIES = 1
PROMPT = "<image> SVG:"
SVG_RE = re.compile(r"<svg\b.*?</svg>", re.DOTALL)
FIRST_BATCH = {"stage": "first_batch", "n": 4, "seed": 42, "start_index": 0,
               "temperature": 0.7, "top_p": 0.95, "top_k": 0,
               "repetition_penalty": 1.0, "max_tokens": MAX_NEW_TOKENS}
SUPPLEMENT_BATCH = {"stage": "supplement", "n": 4, "seed": 47,
                    "start_index": 4, "temperature": 0.7, "top_p": 0.95,
                    "top_k": 0, "repetition_penalty": 1.0,
                    "max_tokens": MAX_NEW_TOKENS}
GREEDY = {"stage": "greedy_base", "n": 1, "seed": 42, "start_index": 99,
          "temperature": 0.0, "top_p": None, "top_k": 0,
          "repetition_penalty": 1.0, "max_tokens": MAX_NEW_TOKENS}


def _code_sha256():
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


SERVICE_CODE_SHA256 = _code_sha256()


class BackendError(RuntimeError):
    """Non-timeout generation/transport failure."""


class BackendTimeout(BackendError):
    """Generation/transport timeout."""


def version_info():
    return {"model": BASE_MODEL, "revision": BASE_MODEL_REVISION,
            "protocol": PROTOCOL, "service_code_sha256": SERVICE_CODE_SHA256}


def select_best(candidates):
    """Highest selector; ties pick the lowest sample id (h004 key)."""
    valid = [c for c in candidates if c.get("selector") is not None]
    if not valid:
        return None
    return max(valid, key=lambda c: (c["selector"], -c["sample"]))


def decide(first_choices, supplement_choices=None, greedy_choice=None,
           tau=TAU):
    """Pure h004 policy over already-scored choice lists (offline replay)."""
    first_valid = [c for c in first_choices
                   if c.get("selector") is not None]
    best_first = select_best(first_valid)
    if best_first is not None and best_first["selector"] >= tau:
        return {
            "status": "ok", "selected": best_first,
            "selected_sample": best_first["sample"],
            "selected_selector": best_first["selector"],
            "source": "candidate", "stopped_at_4": True,
            "fallback_to_base": False,
            "generated_candidates": len(first_choices),
            "basis": "first_batch_ge_tau"}
    pool = list(first_choices) + list(supplement_choices or [])
    best = select_best(pool)
    generated = (len(first_choices) + len(supplement_choices)
                 if supplement_choices is not None else len(first_choices))
    if best is not None:
        return {
            "status": "ok", "selected": best,
            "selected_sample": best["sample"],
            "selected_selector": best["selector"],
            "source": "candidate", "stopped_at_4": False,
            "fallback_to_base": False, "generated_candidates": generated,
            "basis": ("best_of_8" if supplement_choices is not None
                      else "best_first_batch_after_supplement_failure")}
    if greedy_choice is not None and \
            greedy_choice.get("selector") is not None:
        return {
            "status": "ok", "selected": greedy_choice,
            "selected_sample": None,
            "selected_selector": greedy_choice["selector"],
            "source": "greedy_base", "stopped_at_4": False,
            "fallback_to_base": True, "generated_candidates": generated,
            "basis": "greedy_fallback"}
    return {
        "status": "failed", "selected": None, "selected_sample": None,
        "selected_selector": None, "source": None, "stopped_at_4": False,
        "fallback_to_base": greedy_choice is None,
        "generated_candidates": generated, "basis": None}


def retry_count_limit(max_retries):
    return max(0, int(max_retries))


def _generate_with_retry(backend, prepared, spec, max_retries=MAX_RETRIES):
    last = None
    for _ in range(retry_count_limit(max_retries) + 1):
        try:
            return backend.generate(prepared, spec)
        except BackendError as exc:
            last = exc
    raise last


def _score_batch(backend, prepared, raw, stage):
    choices = []
    scoring_s = 0.0
    for ch in raw["choices"]:
        svg = ch.get("svg")
        t0 = time.monotonic()
        selector = backend.score(prepared, svg) if svg else None
        scoring_s += time.monotonic() - t0
        choices.append({"sample": ch["sample"], "stage": stage,
                        "svg": svg, "has_svg": bool(svg),
                        "selector": selector})
    return choices, scoring_s


def _skeleton(image_sha, filename, item_id, attempt):
    return {
        "schema": SCHEMA,
        "id": item_id,
        "attempt": attempt,
        "status": "failed",
        "reason": None,
        "detail": None,
        "input_sha256": image_sha,
        "filename": filename,
        "svg": None,
        "selected": None,
        "candidates": [],
        "selection": {"basis": None, "stopped_at_4": False,
                      "candidates_generated": 0, "generations": 0,
                      "tau": TAU, "tie_break": "lowest_sample"},
        "fallback_reason": None,
        "warnings": [],
        "version": version_info(),
        "timings": {"preprocess_s": None, "generate_s": 0.0,
                    "scoring_s": 0.0, "total_s": None,
                    "stages": {"first_batch_s": None,
                               "supplement_s": None,
                               "greedy_s": None}},
    }


def failed_result(image_bytes, filename="input.png", reason="unknown",
                  detail=None, item_id=None, attempt=1):
    """Public helper: a contract-shaped failed result."""
    res = _skeleton(hashlib.sha256(image_bytes).hexdigest(), filename,
                    item_id, attempt)
    res.update(reason=reason, detail=detail)
    return res


def _public_candidate(c):
    return {"sample": c["sample"], "stage": c["stage"],
            "has_svg": bool(c.get("has_svg")),
            "selector": (None if c.get("selector") is None
                         else round(float(c["selector"]), 6))}


def convert_one(backend, image_bytes, filename="input.png", *,
                tau=TAU, max_retries=MAX_RETRIES, item_id=None,
                attempt=1):
    """Run the frozen h004 adaptive policy on one image.

    Backend contract:
      prepare(image_bytes, filename) -> prepared (raises on bad input)
      generate(prepared, spec) -> {"choices": [{"sample", "svg"}]} (may
          raise BackendTimeout / BackendError)
      score(prepared, svg) -> float | None (selector or None on failure)
    """
    t_start = time.monotonic()
    image_sha = hashlib.sha256(image_bytes).hexdigest()
    result = _skeleton(image_sha, filename, item_id, attempt)
    timings = result["timings"]

    t0 = time.monotonic()
    try:
        prepared = backend.prepare(image_bytes, filename)
    except Exception as exc:
        timings["preprocess_s"] = round(time.monotonic() - t0, 6)
        timings["total_s"] = round(time.monotonic() - t_start, 6)
        result.update(reason="preprocess_error",
                      detail=f"{type(exc).__name__}: {exc}")
        return result
    timings["preprocess_s"] = round(time.monotonic() - t0, 6)

    def _generate(spec, stage_key):
        nonlocal timings
        t_g = time.monotonic()
        raw = _generate_with_retry(backend, prepared, dict(spec),
                                   max_retries)
        elapsed = time.monotonic() - t_g
        timings["stages"][stage_key] = round(elapsed, 6)
        timings["generate_s"] += elapsed
        return raw, elapsed

    # ---- stage 1: first batch (4 candidates)
    try:
        raw1, _ = _generate(FIRST_BATCH, "first_batch_s")
        first_choices, score_s = _score_batch(
            backend, prepared, raw1, "first_batch")
        timings["scoring_s"] += score_s
    except BackendTimeout as exc:
        timings["total_s"] = round(time.monotonic() - t_start, 6)
        result.update(reason="first_batch_timeout",
                      detail=f"{type(exc).__name__}: {exc}")
        result["selection"]["generations"] = FIRST_BATCH["n"]
        return result
    except BackendError as exc:
        timings["total_s"] = round(time.monotonic() - t_start, 6)
        result.update(reason="first_batch_request_error",
                      detail=f"{type(exc).__name__}: {exc}")
        result["selection"]["generations"] = FIRST_BATCH["n"]
        return result

    generations = FIRST_BATCH["n"]
    all_candidates = list(first_choices)
    best_first = select_best(first_choices)
    stopped = bool(best_first is not None
                   and best_first["selector"] >= tau)

    selected = None
    source = None
    basis = None
    fallback_reason = None
    supplement_choices = None
    supplement_failed = None

    if stopped:
        selected, source = best_first, "candidate"
        basis = "first_batch_ge_tau"
    else:
        # ---- stage 2: supplement batch (4 candidates)
        try:
            raw2, _ = _generate(SUPPLEMENT_BATCH, "supplement_s")
            supplement_choices, score_s = _score_batch(
                backend, prepared, raw2, "supplement")
            timings["scoring_s"] += score_s
            generations += SUPPLEMENT_BATCH["n"]
        except BackendTimeout as exc:
            supplement_failed = "supplement_timeout"
            result["warnings"].append(
                f"supplement_timeout: {type(exc).__name__}: {exc}")
            generations += SUPPLEMENT_BATCH["n"]
        except BackendError as exc:
            supplement_failed = "supplement_request_error"
            result["warnings"].append(
                f"supplement_request_error: {type(exc).__name__}: {exc}")
            generations += SUPPLEMENT_BATCH["n"]
        if supplement_choices:
            all_candidates.extend(supplement_choices)
        best = select_best(all_candidates)
        if best is not None:
            selected, source = best, "candidate"
            basis = ("best_of_8" if supplement_failed is None
                     else "best_first_batch_after_supplement_failure")
        else:
            # ---- stage 3: lazy greedy base fallback
            try:
                rawg, _ = _generate(GREEDY, "greedy_s")
                greedy_choices, score_s = _score_batch(
                    backend, prepared, rawg, "greedy_base")
                timings["scoring_s"] += score_s
                generations += GREEDY["n"]
                all_candidates.extend(greedy_choices)
                greedy = select_best(greedy_choices)
            except BackendTimeout as exc:
                generations += GREEDY["n"]
                timings["total_s"] = round(time.monotonic() - t_start, 6)
                result["candidates"] = [_public_candidate(c)
                                        for c in all_candidates]
                result["selection"].update(
                    generations=generations,
                    candidates_generated=len(
                        [c for c in all_candidates
                         if c["sample"] != GREEDY["start_index"]]))
                result.update(reason="base_fallback_timeout",
                              fallback_reason="no_valid_candidate",
                              detail=f"{type(exc).__name__}: {exc}")
                return result
            except BackendError as exc:
                generations += GREEDY["n"]
                timings["total_s"] = round(time.monotonic() - t_start, 6)
                result["candidates"] = [_public_candidate(c)
                                        for c in all_candidates]
                result["selection"].update(
                    generations=generations,
                    candidates_generated=len(
                        [c for c in all_candidates
                         if c["sample"] != GREEDY["start_index"]]))
                result.update(reason="base_fallback_request_error",
                              fallback_reason="no_valid_candidate",
                              detail=f"{type(exc).__name__}: {exc}")
                return result
            if greedy is None:
                timings["total_s"] = round(time.monotonic() - t_start, 6)
                result["candidates"] = [_public_candidate(c)
                                        for c in all_candidates]
                result["selection"].update(
                    generations=generations,
                    candidates_generated=len(
                        [c for c in all_candidates
                         if c["sample"] != GREEDY["start_index"]]))
                result.update(reason="base_fallback_failed",
                              fallback_reason="no_valid_candidate")
                return result
            selected, source = greedy, "greedy_base"
            basis = "greedy_fallback"
            fallback_reason = "no_valid_candidate"

    timings["total_s"] = round(time.monotonic() - t_start, 6)
    cand_count = len([c for c in all_candidates
                      if c["sample"] != GREEDY["start_index"]])
    result["status"] = "ok"
    result["svg"] = selected.get("svg")
    result["selected"] = {
        "sample": (None if source == "greedy_base"
                   else selected["sample"]),
        "selector": (None if selected.get("selector") is None
                     else round(float(selected["selector"]), 6)),
        "has_svg": bool(selected.get("has_svg")),
        "source": source,
        "stage": selected.get("stage"),
    }
    result["candidates"] = [_public_candidate(c) for c in all_candidates]
    result["selection"] = {
        "basis": basis, "stopped_at_4": stopped,
        "candidates_generated": cand_count, "generations": generations,
        "tau": tau, "tie_break": "lowest_sample",
    }
    result["fallback_reason"] = fallback_reason
    if supplement_failed:
        result["fallback_reason"] = result["fallback_reason"]
    return result


def greedy_reference(backend, image_bytes, filename="input.png",
                     max_retries=MAX_RETRIES):
    """Run only the frozen greedy base request (benchmark reference arm)."""
    try:
        prepared = backend.prepare(image_bytes, filename)
    except Exception as exc:
        return {"status": "failed", "reason": "preprocess_error",
                "detail": f"{type(exc).__name__}: {exc}", "svg": None,
                "selector": None}
    t0 = time.monotonic()
    try:
        raw = _generate_with_retry(backend, prepared, dict(GREEDY),
                                   max_retries)
    except BackendTimeout as exc:
        return {"status": "failed", "reason": "greedy_timeout",
                "detail": f"{type(exc).__name__}: {exc}", "svg": None,
                "selector": None, "seconds": time.monotonic() - t0}
    except BackendError as exc:
        return {"status": "failed", "reason": "greedy_request_error",
                "detail": f"{type(exc).__name__}: {exc}", "svg": None,
                "selector": None, "seconds": time.monotonic() - t0}
    seconds = time.monotonic() - t0
    choices, score_s = _score_batch(backend, prepared, raw, "greedy_base")
    best = select_best(choices)
    if best is None:
        return {"status": "failed", "reason": "base_fallback_failed",
                "svg": None, "selector": None, "seconds": seconds,
                "scoring_s": score_s}
    return {"status": "ok", "reason": None, "svg": best["svg"],
            "selector": best["selector"], "seconds": seconds,
            "scoring_s": score_s}


def run_batch(backend, items, *, tau=TAU, max_retries=MAX_RETRIES):
    """items: [{"id": str, "filename": str, "image_bytes": bytes}].
    Each item is independent: a failure never aborts the batch."""
    results = []
    for item in items:
        iid = item.get("id", item.get("filename"))
        try:
            res = convert_one(
                backend, item["image_bytes"],
                filename=item.get("filename", "input.png"),
                tau=tau, max_retries=max_retries, item_id=iid)
        except Exception as exc:  # last-resort isolation per item
            res = _skeleton(
                hashlib.sha256(item.get("image_bytes", b"")).hexdigest(),
                item.get("filename", "input.png"), iid, 1)
            res.update(reason="unexpected_error",
                       detail=f"{type(exc).__name__}: {exc}")
        results.append(res)
    return results


def retry_failed(backend, results, items, *, tau=TAU,
                 max_retries=MAX_RETRIES):
    """Re-run only failed items independently; ok items are kept as-is."""
    by_id = {it.get("id", it.get("filename")): it for it in items}
    out = []
    for res in results:
        if res.get("status") == "ok":
            out.append(res)
            continue
        item = by_id.get(res.get("id"))
        if item is None:
            out.append(res)
            continue
        retried = convert_one(
            backend, item["image_bytes"],
            filename=item.get("filename", "input.png"), tau=tau,
            max_retries=max_retries, item_id=res.get("id"),
            attempt=int(res.get("attempt", 1)) + 1)
        out.append(retried)
    return out


# ----------------------------------------------------------------- backends

def _flatten_alpha(image):
    from PIL import Image
    if image.mode not in ("RGBA", "LA", "PA") and \
            "transparency" not in image.info:
        return image.convert("RGB")
    rgba = image.convert("RGBA")
    white = Image.new("RGB", rgba.size, (255, 255, 255))
    white.paste(rgba, mask=rgba.getchannel("A"))
    return white


class VLLMBackend:
    """OpenAI-compatible vLLM backend (deployed h004 server config)."""

    def __init__(self, base_url="http://127.0.0.1:10000/v1",
                 timeout=REQUEST_TIMEOUT_S, model_name="Unlimited-SVG"):
        from openai import OpenAI
        self.client = OpenAI(base_url=base_url, api_key="EMPTY",
                             timeout=timeout, max_retries=0)
        self.model_name = model_name

    def prepare(self, image_bytes, filename=None):
        import numpy as np
        from PIL import Image, ImageOps
        with Image.open(io.BytesIO(image_bytes)) as im:
            base = _flatten_alpha(ImageOps.exif_transpose(im))
            buf = io.BytesIO()
            ImageOps.pad(base, (2048, 2048),
                         method=Image.Resampling.BICUBIC,
                         color=(127, 127, 127)).save(buf, format="PNG")
            small = ImageOps.pad(base, (SIZE, SIZE),
                                 method=Image.Resampling.LANCZOS,
                                 color=(127, 127, 127))
            inp_mask = np.asarray(small.convert("L")) < INK
        return {"data_uri": "data:image/png;base64,"
                + base64.b64encode(buf.getvalue()).decode("ascii"),
                "inp_mask": inp_mask}

    def generate(self, prepared, spec):
        try:
            import openai
            timeout_types = (openai.APITimeoutError, TimeoutError)
        except ImportError:  # unit tests without the openai package
            timeout_types = (TimeoutError,)
        t0 = time.monotonic()
        try:
            resp = self.client.chat.completions.create(
                model=self.model_name,
                messages=[{"role": "user", "content": [
                    {"type": "image_url",
                     "image_url": {"url": prepared["data_uri"]}},
                    {"type": "text", "text": PROMPT}]}],
                temperature=spec["temperature"], top_p=spec["top_p"],
                max_tokens=spec["max_tokens"], seed=spec["seed"],
                n=spec["n"],
                extra_body={"top_k": spec["top_k"],
                            "repetition_penalty":
                                spec["repetition_penalty"]},
            )
        except timeout_types as exc:
            raise BackendTimeout(f"{type(exc).__name__}: {exc}")
        except Exception as exc:
            if "timeout" in type(exc).__name__.lower():
                raise BackendTimeout(f"{type(exc).__name__}: {exc}")
            raise BackendError(f"{type(exc).__name__}: {exc}")
        seconds = time.monotonic() - t0
        choices = []
        for i, choice in enumerate(resp.choices):
            idx = getattr(choice, "index", i)
            if not isinstance(idx, int) or idx < 0 or idx >= spec["n"]:
                raise BackendError(f"bad choice index {idx!r}")
            content = choice.message.content or ""
            match = SVG_RE.search(content)
            svg = match.group(0) if match else None
            choices.append({"sample": spec["start_index"] + idx,
                            "svg": svg})
        got = sorted(c["sample"] - spec["start_index"] for c in choices)
        if got != list(range(spec["n"])):
            raise BackendError(
                f"choice index set {got} != 0..{spec['n'] - 1}")
        return {"choices": choices, "seconds": seconds}

    def score(self, prepared, svg):
        if not svg:
            return None
        try:
            from deploy_bestofn import render_mask, selector_score
            return float(selector_score(render_mask(svg),
                                        prepared["inp_mask"], TOL))
        except Exception:
            return None


class HFBackend:
    """HF transformers compatible entry (slower; mirrors the same policy).

    Sampling runs sequentially per candidate through deploy_bestofn.run_one;
    seeds are per-sample (seed + sample index), so candidate draws are not
    bit-identical to the vLLM batch path (same caveat as h004 deployment).
    `preloaded=(model, tokenizer, model_path)` lets a caller (e.g. the
    ModelScope bench) load the model with its own revision fallback.
    """

    def __init__(self, model=BASE_MODEL, revision=BASE_MODEL_REVISION,
                 timeout_s=REQUEST_TIMEOUT_S, preloaded=None):
        from deploy_bestofn import wrap_generate
        if preloaded is not None:
            self.model, self.tokenizer, self.model_path = preloaded
        else:
            from deploy_bestofn import load_model
            self.model, self.tokenizer, self.model_path = load_model(
                model, revision)
        wrap_generate(self.model)
        self.timeout_s = timeout_s
        self._tmpdir = tempfile.mkdtemp(prefix="usvg-hf-")

    def prepare(self, image_bytes, filename=None):
        import numpy as np
        from PIL import Image, ImageOps
        from deploy_bestofn import input_mask
        path = Path(self._tmpdir) / (filename or "input.png")
        path.write_bytes(image_bytes)
        with Image.open(io.BytesIO(image_bytes)) as im:
            base = _flatten_alpha(ImageOps.exif_transpose(im))
            small = ImageOps.pad(base, (SIZE, SIZE),
                                 method=Image.Resampling.LANCZOS,
                                 color=(127, 127, 127))
            inp_mask = np.asarray(small.convert("L")) < INK
        return {"path": str(path), "inp_mask": inp_mask,
                "prepared_mask": input_mask(path)}

    def generate(self, prepared, spec):
        from deploy_bestofn import run_one
        t0 = time.monotonic()
        choices = []
        kind = "base" if spec["temperature"] == 0.0 else "sample"
        for i in range(spec["n"]):
            sample = spec["start_index"] + i
            seed = spec["seed"] + i
            rec = run_one(self.model, self.tokenizer, Path(prepared["path"]),
                          spec["max_tokens"], self.timeout_s, kind, seed,
                          spec["temperature"], spec["top_p"])
            if rec.get("timeout"):
                raise BackendTimeout("HF generation time limit hit")
            svg = rec.get("svg")
            choices.append({"sample": sample, "svg": svg})
        return {"choices": choices, "seconds": time.monotonic() - t0}

    def score(self, prepared, svg):
        if not svg:
            return None
        try:
            from deploy_bestofn import render_mask, selector_score
            return float(selector_score(render_mask(svg),
                                        prepared["inp_mask"], TOL))
        except Exception:
            return None


# ---------------------------------------------------------------------- CLI

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", choices=("hf", "vllm"), default="hf")
    ap.add_argument("--base-url",
                    default="http://127.0.0.1:10000/v1")
    ap.add_argument("--revision", default=BASE_MODEL_REVISION)
    ap.add_argument("--tau", type=float, default=TAU)
    ap.add_argument("--image", default=None)
    ap.add_argument("--manifest", default=None,
                    help="JSONL of {id, path} or {id, image_base64}")
    ap.add_argument("--out", default=None)
    ap.add_argument("--svg-out", default=None)
    args = ap.parse_args()
    if not args.image and not args.manifest:
        ap.error("--image or --manifest is required")
    if args.backend == "vllm":
        backend = VLLMBackend(base_url=args.base_url)
    else:
        backend = HFBackend(revision=args.revision)
    if args.image:
        path = Path(args.image)
        res = convert_one(backend, path.read_bytes(), filename=path.name,
                          tau=args.tau, item_id=path.stem)
        if args.svg_out and res.get("svg"):
            Path(args.svg_out).write_text(res["svg"] + "\n", encoding="utf-8")
        payload = json.dumps(res, ensure_ascii=False, indent=2)
        if args.out:
            Path(args.out).write_text(payload + "\n", encoding="utf-8")
        print(payload)
        return
    items = []
    for line in Path(args.manifest).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if "path" in row:
            path = Path(row["path"])
            image_bytes = path.read_bytes()
            filename = path.name
        else:
            image_bytes = base64.b64decode(row["image_base64"])
            filename = row.get("filename", row["id"] + ".png")
        items.append({"id": row["id"], "filename": filename,
                      "image_bytes": image_bytes})
    results = run_batch(backend, items, tau=args.tau)
    out = {"schema": "usvg-infer-batch-v1",
           "version": version_info(), "n": len(results),
           "n_ok": sum(1 for r in results if r["status"] == "ok"),
           "results": results}
    payload = json.dumps(out, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(payload + "\n", encoding="utf-8")
    print(json.dumps({k: out[k] for k in ("schema", "n", "n_ok",
                                          "version")},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
