#!/usr/bin/env python3
"""Best-of-N deployment interface for Unlimited-SVG (single image).

Pipeline:
  1. greedy base SVG (fallback);
  2. N sampled SVGs (default N=8, T=0.7, top_p=0.95);
  3. render every candidate at 512px and score it against the INPUT image
     (line F1 + ink-ratio penalty; no ground truth);
  4. output the best candidate, or fall back to base when no candidate is
     usable / below --min-selector.

Usage (GPU machine with the model deps):
  python scripts/deploy_bestofn.py --image input.png --out out/ --n 8
  python scripts/deploy_bestofn.py --image input.png --out out/ --min-selector 0.5
  python scripts/deploy_bestofn.py --image input.png --out out/ \
      --early-stop --tau 0.93

Early stop (h004 policy): sample 4 candidates first; if the best selector is
at least --tau, stop and use it; otherwise sample the remaining candidates.
The greedy base is only generated lazily when no candidate is usable (or when
--min-selector sends the choice back to base).

Outputs:
  out/result.svg       selected SVG (or base fallback)
  out/result.json      metadata: selector scores, per-candidate stats, fallback
  out/candidates/      optional (--keep-candidates): all SVGs and 512px PNGs

Requires: torch, transformers==4.46.3, tokenizers==0.20.3, safetensors,
modelscope, cairosvg, numpy, scipy, pillow.
"""
import argparse
import io
import json
import re
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from eval_render import line_f1  # noqa: E402

PROMPT = "<image> SVG:"
SVG_RE = re.compile(r"<svg\b.*?</svg>", re.DOTALL)
SIZE = 512
INK = 200
TOL = 2.0
GEN = {"do_sample": False, "temperature": None, "top_p": None,
       "max_new_tokens": 12288, "counter": None, "time_limit": None}


class TokenCounter:
    def __init__(self):
        self.count = 0

    def __call__(self, input_ids, scores):
        self.count += 1
        return scores


def make_time_limit(seconds):
    from transformers import StoppingCriteria

    class TimeLimit(StoppingCriteria):
        def __init__(self, s):
            self.deadline = time.time() + s

        def __call__(self, input_ids, scores, **kwargs):
            return time.time() > self.deadline

    return TimeLimit(seconds)


def flatten_alpha(image):
    if image.mode not in ("RGBA", "LA", "PA") and "transparency" not in image.info:
        return image.convert("RGB")
    rgba = image.convert("RGBA")
    white = Image.new("RGB", rgba.size, (255, 255, 255))
    white.paste(rgba, mask=rgba.getchannel("A"))
    return white


def prepare_image(src: Path, dst: Path):
    with Image.open(src) as image:
        ImageOps.pad(
            flatten_alpha(ImageOps.exif_transpose(image)), (2048, 2048),
            method=Image.Resampling.BICUBIC, color=(127, 127, 127),
        ).save(dst)


def input_mask(src: Path):
    with Image.open(src) as image:
        im = flatten_alpha(ImageOps.exif_transpose(image))
        im = ImageOps.pad(im, (SIZE, SIZE), method=Image.Resampling.LANCZOS,
                          color=(127, 127, 127))
        grey = np.asarray(im.convert("L"))
    return grey < INK


def render_mask(svg: str):
    import cairosvg
    png = cairosvg.svg2png(bytestring=svg.encode("utf-8"),
                           output_width=SIZE, output_height=SIZE,
                           background_color="white")
    with Image.open(io.BytesIO(png)) as im:
        grey = np.asarray(im.convert("L"))
    return grey < INK


def selector_score(cand, inp, tol=TOL):
    """No-GT selector: agreement with the input drawing, minus overdraw."""
    agree = line_f1(cand, inp, tol)
    ink_ratio = cand.sum() / max(int(inp.sum()), 1)
    over = max(0.0, ink_ratio - 1.10)
    under = max(0.0, 0.60 - ink_ratio)
    return float(agree - 0.5 * over - 0.5 * under)


def load_model(model: str, revision: str | None):
    import torch
    from safetensors import safe_open
    from safetensors.torch import load_file
    from transformers import AutoModel, AutoTokenizer

    model_path = model
    if not Path(model).is_dir():
        try:
            from modelscope import snapshot_download
            model_path = snapshot_download(model, revision=revision)
        except Exception:
            # Modal / non-ModelScope hosts: same repo id on Hugging Face.
            from huggingface_hub import snapshot_download
            model_path = snapshot_download(model, revision=revision)
    tokenizer = AutoTokenizer.from_pretrained(model_path, trust_remote_code=True)
    options = {"low_cpu_mem_usage": True}
    weights = sorted(Path(model_path).glob("model*.safetensors"))
    if len(weights) == 1:
        with safe_open(weights[0], framework="pt", device="cpu") as shard:
            metadata = shard.metadata()
        if metadata is None:
            options = {"low_cpu_mem_usage": False,
                       "state_dict": load_file(str(weights[0]))}
    model_obj = AutoModel.from_pretrained(
        model_path, trust_remote_code=True, use_safetensors=True,
        torch_dtype=torch.bfloat16, attn_implementation="eager",
        **options).eval()
    if not torch.cuda.is_available():
        raise SystemExit("CUDA is required for deployment inference")
    model_obj = model_obj.cuda()
    return model_obj, tokenizer, str(model_path)


def wrap_generate(model):
    orig = model.generate

    def generate(*args, **kwargs):
        kwargs.pop("temperature", None)
        kwargs.pop("do_sample", None)
        kwargs.pop("top_p", None)
        kwargs.update(max_new_tokens=GEN["max_new_tokens"],
                      no_repeat_ngram_size=0, repetition_penalty=1,
                      do_sample=GEN["do_sample"])
        if GEN["do_sample"]:
            kwargs["temperature"] = GEN["temperature"]
            kwargs["top_p"] = GEN["top_p"]
        lps = list(kwargs.get("logits_processor") or [])
        if GEN["counter"] is not None:
            lps.append(GEN["counter"])
        kwargs["logits_processor"] = lps
        sc = list(kwargs.get("stopping_criteria") or [])
        if GEN["time_limit"] is not None:
            sc.append(GEN["time_limit"])
        kwargs["stopping_criteria"] = sc
        return orig(*args, **kwargs)

    model.generate = generate


def run_one(model, tokenizer, image_path: Path, n_tokens: int, max_seconds: float,
            kind: str, seed: int, temperature: float, top_p: float):
    import torch
    with tempfile.TemporaryDirectory() as directory:
        prepared = Path(directory) / "input.png"
        prepare_image(image_path, prepared)
        import random
        random.seed(seed)
        np.random.seed(seed % (2 ** 32))
        torch.manual_seed(seed)
        if torch.cuda.is_available():
            torch.cuda.manual_seed_all(seed)
        counter = TokenCounter()
        GEN["counter"] = counter
        GEN["time_limit"] = make_time_limit(max_seconds)
        GEN["max_new_tokens"] = n_tokens
        if kind == "base":
            GEN.update(do_sample=False, temperature=None, top_p=None)
        else:
            GEN.update(do_sample=True, temperature=temperature, top_p=top_p)
        t0 = time.monotonic()
        raw = model.infer(
            tokenizer, prompt=PROMPT, image_file=str(prepared),
            output_path=directory, base_size=2048, image_size=2048,
            crop_mode=False, eval_mode=True)
        seconds = time.monotonic() - t0
    raw = raw or ""
    match = SVG_RE.search(raw)
    return {
        "svg": match.group(0) if match else None,
        "seconds": round(seconds, 1),
        "seconds_raw": seconds,
        "tokens": int(counter.count),
        "hit_limit": bool(counter.count >= n_tokens),
        "timeout": bool(seconds >= max_seconds * 0.98),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--model", default="baidu/Unlimited-SVG")
    ap.add_argument("--revision", default=None,
                    help="pin the ModelScope revision before deployment")
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--temperature", type=float, default=0.7)
    ap.add_argument("--top-p", type=float, default=0.95)
    ap.add_argument("--max-new-tokens", type=int, default=12288)
    ap.add_argument("--max-seconds", type=float, default=90.0)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--min-selector", type=float, default=None,
                    help="fallback to base below this selector score")
    ap.add_argument("--early-stop", action="store_true",
                    help="stop after 4 candidates when the best selector >= --tau")
    ap.add_argument("--tau", type=float, default=None,
                    help="early-stop selector threshold (required with --early-stop)")
    ap.add_argument("--keep-candidates", action="store_true")
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    image_path = Path(args.image).resolve()
    if not image_path.exists():
        raise SystemExit(f"image not found: {image_path}")

    model, tokenizer, model_path = load_model(args.model, args.revision)
    wrap_generate(model)
    inp = input_mask(image_path)

    if args.early_stop and args.tau is None:
        raise SystemExit("--early-stop requires --tau")

    base = None
    base_score = None

    def gen_base():
        nonlocal base, base_score
        if base is not None:
            return
        base = run_one(model, tokenizer, image_path, args.max_new_tokens,
                       args.max_seconds, "base", args.seed,
                       args.temperature, args.top_p)
        if base["svg"]:
            try:
                base_score = selector_score(render_mask(base["svg"]), inp)
            except Exception:
                base_score = None

    cands = []

    def gen_range(start, end):
        for i in range(start, end):
            rec = run_one(model, tokenizer, image_path, args.max_new_tokens,
                          args.max_seconds, "sample", args.seed + 1 + i,
                          args.temperature, args.top_p)
            score = None
            if rec["svg"]:
                try:
                    score = selector_score(render_mask(rec["svg"]), inp)
                except Exception:
                    score = None
            rec.update({"sample": i, "selector": score})
            cands.append(rec)

    if not args.early_stop:
        gen_base()

    first = min(4, args.n) if args.early_stop else args.n
    stop_tau = args.tau
    if args.early_stop and args.min_selector is not None:
        stop_tau = max(args.tau, args.min_selector)
    gen_range(0, first)
    valid = [c for c in cands if c["svg"] and c["selector"] is not None]
    best = max(valid, key=lambda c: c["selector"]) if valid else None
    stopped = bool(args.early_stop and best is not None
                   and best["selector"] >= stop_tau)
    if args.early_stop and not stopped and first < args.n:
        gen_range(first, args.n)
        valid = [c for c in cands if c["svg"] and c["selector"] is not None]
        best = max(valid, key=lambda c: c["selector"]) if valid else None

    fallback = False
    selected = best
    if selected is None:
        fallback = True
        gen_base()
        selected = {"svg": base["svg"], "sample": None,
                    "selector": base_score, "seconds": base["seconds"],
                    "tokens": base["tokens"], "hit_limit": base["hit_limit"],
                    "timeout": base["timeout"]}
    elif args.min_selector is not None and selected["selector"] < args.min_selector:
        gen_base()
        if base["svg"] and base_score is not None:
            fallback = True
            selected = {"svg": base["svg"], "sample": None,
                        "selector": base_score, "seconds": base["seconds"],
                        "tokens": base["tokens"], "hit_limit": base["hit_limit"],
                        "timeout": base["timeout"]}

    if not selected.get("svg"):
        raise SystemExit("no usable SVG from samples or base")
    if selected.get("sample") is None and base_score is None:
        raise SystemExit("base SVG is not renderable")

    (out / "result.svg").write_text(selected["svg"] + "\n")
    if args.keep_candidates:
        cdir = out / "candidates"
        cdir.mkdir(exist_ok=True)
        if base and base["svg"]:
            (cdir / "base.svg").write_text(base["svg"] + "\n")
        for c in cands:
            if c["svg"]:
                (cdir / f"s{c['sample']}.svg").write_text(c["svg"] + "\n")

    meta = {
        "input": str(image_path), "model": args.model, "revision": args.revision,
        "model_path": model_path, "n": args.n,
        "temperature": args.temperature, "top_p": args.top_p,
        "max_new_tokens": args.max_new_tokens, "max_seconds": args.max_seconds,
        "selected_sample": selected.get("sample"),
        "selected_selector": selected.get("selector"),
        "fallback_to_base": fallback,
        "early_stop": {
            "enabled": bool(args.early_stop), "tau": args.tau,
            "stop_tau": stop_tau,
            "stopped": stopped, "generated_candidates": len(cands)},
        "base": {
            "selector": base_score,
            "seconds": base["seconds"] if base else None,
            "tokens": base["tokens"] if base else None,
            "hit_limit": base["hit_limit"] if base else None,
            "timeout": base["timeout"] if base else None,
            "has_svg": bool(base and base["svg"] is not None)},
        "candidates": [
            {"sample": c["sample"], "selector": c["selector"],
             "seconds": c["seconds"], "tokens": c["tokens"],
             "hit_limit": c["hit_limit"], "timeout": c["timeout"],
             "has_svg": c["svg"] is not None}
            for c in cands
        ],
        "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    (out / "result.json").write_text(json.dumps(meta, ensure_ascii=False,
                                                indent=2) + "\n")
    print(json.dumps({k: v for k, v in meta.items() if k != "candidates"},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
