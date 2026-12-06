#!/usr/bin/env python3
"""h004 step 1: Best-of-N sampling on a ModelScope Notebook (free 24GB GPU).

Self-contained: upload this file + fresh24.jsonl + images/ to the notebook.
Install deps first (see STEP1-MODELSCOPE.md):

  python step1_modelscope.py --smoke --data fresh24.jsonl --image-root images \
      --out /mnt/workspace/usvg-step1
  python step1_modelscope.py --data fresh24.jsonl --image-root images \
      --out /mnt/workspace/usvg-step1 --n 8 --temperature 0.7 \
      --max-new-tokens 12288 --max-seconds 90

Outputs (resume-safe):
  <out>/base.jsonl       one greedy sample per image
  <out>/samples.jsonl    N sampled candidates per image
  <out>/renders/*.png    optional 512px renders (cairosvg)
  <out>/run_meta.json    environment / model path / args

The generate() wrapper overrides infer()'s hardcoded greedy call; N
samples are drawn as N separate infer() calls with different seeds.
"""
import argparse
import json
import os
import random
import re
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

SVG_RE = re.compile(r"<svg\b.*?</svg>", re.DOTALL)
PROMPT = "<image> SVG:"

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
    from PIL import Image
    if image.mode not in ("RGBA", "LA", "PA") and "transparency" not in image.info:
        return image.convert("RGB")
    rgba = image.convert("RGBA")
    white = Image.new("RGB", rgba.size, (255, 255, 255))
    white.paste(rgba, mask=rgba.getchannel("A"))
    return white


def prepare_image(src: Path, dst: Path):
    from PIL import Image, ImageOps
    with Image.open(src) as image:
        ImageOps.pad(
            flatten_alpha(ImageOps.exif_transpose(image)), (2048, 2048),
            method=Image.Resampling.BICUBIC, color=(127, 127, 127),
        ).save(dst)


def load_model(model_name: str):
    import torch
    from modelscope import snapshot_download
    from safetensors import safe_open
    from safetensors.torch import load_file
    from transformers import AutoModel, AutoTokenizer

    model_path = snapshot_download(model_name)
    tokenizer = AutoTokenizer.from_pretrained(model_path, trust_remote_code=True)
    options = {"low_cpu_mem_usage": True}
    weights = sorted(Path(model_path).glob("model*.safetensors"))
    if len(weights) == 1:
        with safe_open(weights[0], framework="pt", device="cpu") as shard:
            metadata = shard.metadata()
        if metadata is None:
            # Baidu's single-file checkpoint has no __metadata__; bypass
            # transformers' metadata check (same workaround as h002).
            options = {"low_cpu_mem_usage": False,
                       "state_dict": load_file(str(weights[0]))}
    model = AutoModel.from_pretrained(
        model_path, trust_remote_code=True, use_safetensors=True,
        torch_dtype=torch.bfloat16, attn_implementation="eager",
        **options).eval().cuda()
    return model, tokenizer, model_path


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


def run_one(model, tokenizer, image_path: Path, args, sample_kind: str,
            seed: int):
    import torch
    with tempfile.TemporaryDirectory() as directory:
        prepared = Path(directory) / "input.png"
        prepare_image(image_path, prepared)
        random.seed(seed)
        np.random.seed(seed % (2 ** 32))
        torch.manual_seed(seed)
        torch.cuda.manual_seed_all(seed)
        counter = TokenCounter()
        GEN["counter"] = counter
        GEN["time_limit"] = make_time_limit(args.max_seconds)
        GEN["max_new_tokens"] = args.max_new_tokens
        if sample_kind == "base":
            GEN.update(do_sample=False, temperature=None, top_p=None)
        else:
            GEN.update(do_sample=True, temperature=args.temperature,
                       top_p=args.top_p)
        t0 = time.time()
        raw = model.infer(
            tokenizer, prompt=PROMPT, image_file=str(prepared),
            output_path=directory, base_size=2048, image_size=2048,
            crop_mode=False, eval_mode=True)
        seconds = time.time() - t0
    raw = raw or ""
    match = SVG_RE.search(raw)
    svg = match.group(0) if match else None
    return {
        "raw": raw,
        "svg": svg,
        "seconds": round(seconds, 1),
        "tokens": int(counter.count),
        "hit_limit": bool(counter.count >= args.max_new_tokens),
        "timeout": bool(seconds >= args.max_seconds * 0.98),
        "error": None if svg else "no_svg",
    }


def render_svg(svg: str, path: Path, size: int = 512):
    import cairosvg
    png = cairosvg.svg2png(bytestring=svg.encode("utf-8"),
                           output_width=size, output_height=size,
                           background_color="white")
    path.write_bytes(png)


def load_done(path: Path, keys):
    done = set()
    if not path.exists():
        return done
    with path.open() as f:
        for line in f:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            done.add(tuple(row.get(k) for k in keys))
    return done


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="fresh24.jsonl")
    ap.add_argument("--image-root", default="images")
    ap.add_argument("--out", default="/mnt/workspace/usvg-step1")
    ap.add_argument("--model", default="baidu/Unlimited-SVG")
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--temperature", type=float, default=0.7)
    ap.add_argument("--top-p", type=float, default=0.95)
    ap.add_argument("--max-new-tokens", type=int, default=12288)
    ap.add_argument("--max-seconds", type=float, default=90.0)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--smoke", action="store_true",
                    help="first image only, 2 samples, separate out dir")
    ap.add_argument("--render", action="store_true",
                    help="render SVGs to 512px PNGs (needs cairosvg/libcairo)")
    args = ap.parse_args()

    if args.smoke:
        args.n = 2
        args.out = str(Path(args.out) / "smoke")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    rows = [json.loads(line) for line in Path(args.data).read_text().splitlines()
            if line.strip()]
    if args.smoke:
        rows = rows[:1]

    model, tokenizer, model_path = load_model(args.model)
    wrap_generate(model)

    import torch
    meta = {
        "args": vars(args), "model_path": model_path,
        "modelscope": _version("modelscope"), "torch": torch.__version__,
        "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
        "started": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    (out / "run_meta.json").write_text(json.dumps(meta, ensure_ascii=False,
                                                  indent=2) + "\n")

    base_path = out / "base.jsonl"
    samples_path = out / "samples.jsonl"
    base_done = load_done(base_path, ("part",))
    sample_done = load_done(samples_path, ("part", "sample"))
    renders = out / "renders"
    if args.render:
        renders.mkdir(exist_ok=True)

    with base_path.open("a") as f_base, samples_path.open("a") as f_samp:
        for row in rows:
            image_rel = row["image"]
            part = Path(image_rel).stem.split("_")[0]
            image_path = Path(args.image_root) / Path(image_rel).name
            if not image_path.exists():
                print(f"SKIP {part}: {image_path} missing", flush=True)
                continue
            if part not in base_done:
                t0 = time.time()
                rec = run_one(model, tokenizer, image_path, args, "base",
                              args.seed)
                rec.update({"part": part, "kind": "base",
                            "wall_seconds": round(time.time() - t0, 1)})
                f_base.write(json.dumps(rec, ensure_ascii=False) + "\n")
                f_base.flush()
                print(f"{part} base tokens={rec['tokens']} "
                      f"seconds={rec['seconds']} ok={bool(rec['svg'])}",
                      flush=True)
                if args.render and rec["svg"]:
                    try:
                        render_svg(rec["svg"], renders / f"{part}_base.png")
                    except Exception as exc:
                        print(f"render failed: {exc}", flush=True)
            for i in range(args.n):
                if (part, i) in sample_done:
                    continue
                t0 = time.time()
                rec = run_one(model, tokenizer, image_path, args, "sample",
                              args.seed + 1 + i)
                rec.update({"part": part, "kind": "sample", "sample": i,
                            "wall_seconds": round(time.time() - t0, 1)})
                f_samp.write(json.dumps(rec, ensure_ascii=False) + "\n")
                f_samp.flush()
                print(f"{part} s{i} tokens={rec['tokens']} "
                      f"seconds={rec['seconds']} ok={bool(rec['svg'])} "
                      f"hit={rec['hit_limit']} timeout={rec['timeout']}",
                      flush=True)
                if args.render and rec["svg"]:
                    try:
                        render_svg(rec["svg"], renders / f"{part}_s{i}.png")
                    except Exception as exc:
                        print(f"render failed: {exc}", flush=True)
            if args.render:
                try:
                    render_svg(row["target"], renders / f"{part}_gt.png")
                except Exception as exc:
                    print(f"gt render failed: {exc}", flush=True)

    print(f"done -> {out}", flush=True)


def _version(pkg):
    try:
        mod = __import__(pkg)
        return getattr(mod, "__version__", "unknown")
    except Exception:
        return None


if __name__ == "__main__":
    main()
