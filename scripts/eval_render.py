#!/usr/bin/env python3
"""Evaluate a (LoRA) Unlimited-SVG checkpoint on held-out CAD drawings.

For each held-out PNG:
  1. Generate SVG with the base model (+ LoRA adapter if given) — greedy,
     temp 0, max 30k tokens (CAD needs exact geometry; the model's own
     infer() default caps at 8k tokens, which truncates long SVGs).
  2. Score the generated SVG against the ground-truth SVG.

Metrics (DRAFT — these are the h002 candidates; the prereg freezes them):
  * renderable_rate — fraction of outputs that (a) contain an
    <svg>...</svg> match, (b) parse as XML, (c) render via CairoSVG
    without error. A model that emits broken SVG scores 0 here.
  * line_f1 — distance-tolerant F1 on binary ink masks. Both SVGs are
    rasterised to --eval-size px, thresholded to ink (dark pixels), and
    compared with a tolerance of --tol px: precision = fraction of
    generated ink within tol of a ground-truth ink pixel, recall =
    the reverse. Full-image pixel error is NOT the main metric: these
    drawings are mostly white background, so a mean pixel error hides
    a missing hole or a broken contour.
  * Secondary diagnostics: pixel_mae, pixel_within_tol, n_text,
    n_paths, token_len (legacy SVG character count). Generation diagnostics
    are generated_tokens (including EOS when emitted), hit_token_limit,
    and generation_seconds. Older cached SVGs have null diagnostics.

The aggregate line_f1 is reported two ways: mean over renderable
samples only (accuracy given the output parses), and mean over all
samples with unrenderable scored 0 (accuracy including the render
failure). The continue-threshold in the baseline-first plan uses the
renderable-only mean plus renderable_rate.

The +5-point line-F1 improvement in the plan is a REFERENCE value, not
a hard gate (issue #6 review): a base model already near 0.97 caps the
possible gain at ~3 points, and a missed small hole barely moves a
full-image F1. After the baseline, one error class is picked from the
overlays and the denominator / judgement / continue-criteria are fixed
for that class. To support that analysis each row records its part_id
and its ink-pixel counts (ink_gt / ink_gen): a large ink drop points
at missing lines or holes.

Mismatch control (--mismatch): pair each image with the NEXT row's
target (cyclic shift) and score the same way. If the model is really
reading the image, the mismatched line_f1 should be far below the
matched one. This is the cheap image-causality check h001 does not
cover.

Modes:
  * generate + score (default, needs a CUDA GPU): loads the model,
    generates, scores, writes the report.
  * --score-only: scores SVGs already in --gen-dir (one <stem>.svg per
    held-out row) without loading a model. Used to test the metric
    pipeline on a CPU-only machine and to re-score old generations.

The generated SVGs are saved to <out_dir>/gen/<stem>.svg as they are
produced, so a preemption does not lose them; --score-only can resume
from that directory.

Usage:
    # base model only (baseline), first 5 held-out images:
    python scripts/eval_render.py --adapter base --data data/cadvg/heldout.jsonl --n 5
    # LoRA adapter, full held-out set:
    python scripts/eval_render.py --adapter runs/pilot --data data/cadvg/heldout.jsonl --n 50
    # score already-generated SVGs without a GPU:
    python scripts/eval_render.py --score-only --gen-dir runs/pilot/gen --data data/cadvg/heldout.jsonl
    # mismatched-image control:
    python scripts/eval_render.py --adapter base --data data/cadvg/heldout.jsonl --n 5 --mismatch

Notes:
  * --adapter base (the default) means the base model only. Any other
    value is a path to a LoRA adapter directory (adapter_model.safetensors
    + adapter_config.json, as saved by train_lora.py --smoke / train).
  * The base model revision is pinned to the h001 freeze (b6398465...);
    override with --base-model-revision only for a deliberate new version.
  * The data path follows the ReJev rule: on Modal (/data mounted) a
    relative data/... path maps to the Volume and the Volume copy is
    REQUIRED — a missing copy fails loudly, and artifacts always land
    on the Volume (a run that would write to the ephemeral container
    raises instead). This is the fix for the 2026-12-02 probe, whose
    report + SVGs were lost because a shadow copy of data/ inside the
    container made the output fall back to /root. Locally (no /data)
    the path is used as given, so the same command works on the PC and
    inside a Modal container. The default --data is heldout.jsonl for
    this round; modal/app.py::evaluate calls this script without --data,
    so the default is what the Modal run reads. (A --data pass-through
    on evaluate() would mean editing modal/app.py, which is frozen for
    h001 — not done; the default + resolver is the mechanism instead,
    and the report records the data path actually used.)
"""
import argparse
import io
import json
import re
import sys
import time
from pathlib import Path
from tempfile import mkdtemp
from xml.etree import ElementTree

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "cadvg"
MAX_NEW_TOKENS = 30000
PROMPT = "<image> SVG:"
BASE_MODEL = "baidu/Unlimited-SVG"
BASE_MODEL_REVISION = "b639846504cd82058351bd2db65da17c4a848b6c"
SVG_RE = re.compile(r"<svg\b.*?</svg>", re.DOTALL)


def resolve_data(path_str: str) -> Path:
    """Resolve a data path. On Modal the Volume copy is authoritative.

    ReJev rule: data and artifact paths are absolute Volume literals
    on Modal. A relative data/... path is only a local-testing
    convenience. The 2026-12-02 probe proved a shadow copy of data/
    can appear inside the container (the add_local_dir ignore list
    is not a reliable control), so on Modal a relative path is never
    trusted: it maps to the Volume and the Volume copy is required.
    A missing Volume copy fails loudly instead of silently reading
    the shadow copy. Locally (no /data) the path is used as given.
    """
    p = Path(path_str)
    if Path("/data").is_dir() and str(p).startswith("data/"):
        vol = Path("/data") / str(p)[len("data/"):]
        if not vol.is_file():
            raise FileNotFoundError(
                f"on Modal (/data mounted) but Volume copy missing: {vol} "
                f"(relative path {p} is not trusted on Modal)")
        return vol
    return p


def load_rows(data_path: Path, n: int):
    rows = [json.loads(l) for l in data_path.read_text(
        encoding="utf-8").splitlines() if l.strip()][:n]
    if not rows:
        raise SystemExit(f"eval: no rows in {data_path}")
    return rows


def image_path_for(row, data_path: Path) -> Path:
    """Held-out PNG for a row. On Modal the Volume copy wins (see
    resolve_data); locally, the data file's own directory wins."""
    rel = Path(row["image"])
    bases = (Path("/data/cadvg"), data_path.parent, DATA) \
        if Path("/data").is_dir() else (data_path.parent, DATA)
    for base in bases:
        p = base / rel.name
        if p.is_file():
            return p
        p2 = base / rel
        if p2.is_file():
            return p2
    return data_path.parent / rel


# ---------------------------------------------------------------- scoring

def svg_to_mask(svg_text: str, size: int, ink_threshold: int):
    """Rasterise an SVG to a boolean ink mask (True = ink)."""
    import cairosvg
    from PIL import Image
    png = cairosvg.svg2png(bytestring=svg_text.encode("utf-8"),
                           output_width=size, output_height=size,
                           background_color="white")
    with Image.open(io.BytesIO(png)) as im:
        grey = np.asarray(im.convert("L"))
    return grey < ink_threshold


def line_f1(mask_gen: np.ndarray, mask_gt: np.ndarray, tol: float) -> float:
    """Distance-tolerant F1 on two boolean ink masks.

    precision = fraction of generated ink within tol px of a
    ground-truth ink pixel; recall = the reverse. Both masks empty
    counts as a perfect match (a blank drawing vs a blank drawing);
    exactly one empty counts as 0.
    """
    from scipy.ndimage import distance_transform_edt
    gen_has = bool(mask_gen.any())
    gt_has = bool(mask_gt.any())
    if not gen_has and not gt_has:
        return 1.0
    if not gen_has or not gt_has:
        return 0.0
    d_to_gt = distance_transform_edt(~mask_gt)
    d_to_gen = distance_transform_edt(~mask_gen)
    precision = float((d_to_gt[mask_gen] <= tol).mean())
    recall = float((d_to_gen[mask_gt] <= tol).mean())
    if precision + recall == 0:
        return 0.0
    return 2.0 * precision * recall / (precision + recall)


def score_one(gen_svg, gt_svg, size: int, tol: float, ink_threshold: int):
    """Score one generated SVG against its ground-truth SVG.

    Returns a dict; line_f1 is None when the output is not renderable.
    """
    row = {"xml_valid": False, "renderable": False, "line_f1": None,
           "pixel_mae": None, "pixel_within_tol": None,
           "n_text": 0, "n_paths": 0, "token_len": None,
           "ink_gt": None, "ink_gen": None}
    if gen_svg is None:
        return row
    row["token_len"] = len(gen_svg)
    try:
        ElementTree.fromstring(gen_svg)
    except ElementTree.ParseError:
        return row
    row["xml_valid"] = True
    row["n_text"] = len(re.findall(r"<text\b", gen_svg))
    row["n_paths"] = len(re.findall(r"<path\b", gen_svg))
    try:
        mask_gen = svg_to_mask(gen_svg, size, ink_threshold)
        mask_gt = svg_to_mask(gt_svg, size, ink_threshold)
    except Exception:
        return row
    row["renderable"] = True
    row["line_f1"] = line_f1(mask_gen, mask_gt, tol)
    row["ink_gt"] = int(mask_gt.sum())
    row["ink_gen"] = int(mask_gen.sum())
    # Secondary diagnostics on the same renders (not the main metric).
    from PIL import Image
    import cairosvg
    def grey_of(svg):
        png = cairosvg.svg2png(bytestring=svg.encode("utf-8"),
                               output_width=size, output_height=size,
                               background_color="white")
        with Image.open(io.BytesIO(png)) as im:
            return np.asarray(im.convert("L"), dtype=np.float32)
    a, b = grey_of(gen_svg), grey_of(gt_svg)
    row["pixel_mae"] = float(np.abs(a - b).mean())
    row["pixel_within_tol"] = float((np.abs(a - b) <= 10).mean())
    return row


# ---------------------------------------------------------------- generation

class GenerationTokenCounter:
    """Count greedy decoding steps for one image, including the final token."""

    def __init__(self):
        self.count = 0

    def __call__(self, input_ids, scores):
        self.count += 1
        return scores


def load_model(adapter: str, base_model: str, base_revision: str):
    """Load the base model (Baidu's infer path) and wrap generate() so
    long SVGs are not truncated at infer()'s 8k-token default.

    The generate wrapper is applied to the BASE model before the LoRA
    adapter is attached: model.infer() calls self.generate() on the
    base model, so wrapping the PeftModel afterwards would be bypassed.
    """
    from pathlib import Path as _P
    import torch
    from huggingface_hub import snapshot_download
    from safetensors import safe_open
    from safetensors.torch import load_file
    from transformers import AutoModel, AutoTokenizer

    model_path = snapshot_download(base_model, revision=base_revision)
    tokenizer = AutoTokenizer.from_pretrained(model_path, trust_remote_code=True)
    options = {"low_cpu_mem_usage": True}
    weights = list(_P(model_path).glob("model*.safetensors"))
    if len(weights) == 1:
        with safe_open(weights[0], framework="pt", device="cpu") as shard:
            metadata = shard.metadata()
        if metadata is None:
            options = {"low_cpu_mem_usage": False,
                       "state_dict": load_file(weights[0])}
    model = AutoModel.from_pretrained(
        model_path, trust_remote_code=True, use_safetensors=True,
        torch_dtype=torch.bfloat16, attn_implementation="eager",
        **options).eval().cuda()
    # Greedy, long-form generation (mirrors resources/Unlimited-SVG/infer_hf.py).
    orig_generate = model.generate
    counter = GenerationTokenCounter()

    def generate(*args, **kwargs):
        kwargs.pop("temperature", None)
        kwargs["logits_processor"] = [*(kwargs.get("logits_processor") or []), counter]
        kwargs.update(max_new_tokens=MAX_NEW_TOKENS, no_repeat_ngram_size=0,
                      do_sample=False, repetition_penalty=1)
        return orig_generate(*args, **kwargs)

    model.generate = generate
    if adapter and adapter != "base":
        from peft import PeftModel
        model = PeftModel.from_pretrained(model, adapter).eval()
    return model, tokenizer, counter


def generate_svg(model, tokenizer, image_path: Path) -> str | None:
    """Generate raw text for one image; return the extracted SVG or None."""
    import tempfile
    import torch
    from PIL import Image, ImageOps

    def flatten_alpha(image):
        if image.mode not in ("RGBA", "LA", "PA") and \
                "transparency" not in image.info:
            return image.convert("RGB")
        rgba = image.convert("RGBA")
        white = Image.new("RGB", rgba.size, (255, 255, 255))
        white.paste(rgba, mask=rgba.getchannel("A"))
        return white

    with tempfile.TemporaryDirectory() as directory:
        prepared = Path(directory) / "input.png"
        with Image.open(image_path) as image:
            ImageOps.pad(flatten_alpha(ImageOps.exif_transpose(image)),
                         (2048, 2048), method=Image.Resampling.BICUBIC,
                         color=(127, 127, 127)).save(prepared)
        with torch.inference_mode():
            raw = model.infer(tokenizer, prompt=PROMPT,
                              image_file=str(prepared), output_path=directory,
                              base_size=2048, image_size=2048,
                              crop_mode=False, eval_mode=True)
    match = SVG_RE.search(raw or "")
    return match.group(0) if match else None


# ---------------------------------------------------------------- main

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--adapter", default="base",
                    help="'base' = base model only, else a LoRA adapter dir")
    ap.add_argument("--data", default="data/cadvg/heldout.jsonl")
    ap.add_argument("--n", type=int, default=50)
    ap.add_argument("--out", default=None,
                    help="report path (default <adapter>/eval_report.json, "
                         "a fresh /data/runs/h002-baseline/base-* directory for "
                         "base runs on Volume data, or ./eval_report.json locally)")
    ap.add_argument("--eval-size", type=int, default=512,
                    help="raster size (px) for the line-F1 comparison")
    ap.add_argument("--tol", type=float, default=2.0,
                    help="line-F1 position tolerance (px at --eval-size)")
    ap.add_argument("--ink-threshold", type=int, default=200,
                    help="greyscale value below which a pixel counts as ink")
    ap.add_argument("--mismatch", action="store_true",
                    help="pair each image with the NEXT row's target "
                         "(image-causality control)")
    ap.add_argument("--score-only", action="store_true",
                    help="score SVGs already in --gen-dir, no model load")
    ap.add_argument("--gen-dir", default=None,
                    help="directory of <stem>.svg files for --score-only, "
                         "or where generations are saved")
    ap.add_argument("--from-report", default=None,
                    help="score-only: copy identity/device/attempt fields from "
                         "the original generation report")
    ap.add_argument("--attempt-id", default=None,
                    help="registered attempt id written by modal/app.py")
    ap.add_argument("--registered", action="store_true",
                    help="this run is the registered attempt (verdict eligible)")
    ap.add_argument("--base-model", default=BASE_MODEL)
    ap.add_argument("--base-model-revision", default=BASE_MODEL_REVISION)
    args = ap.parse_args()

    data_path = resolve_data(args.data)
    if not data_path.exists() and Path("/data").exists() \
            and str(args.data).startswith("data/"):
        # On Modal the repo has no data/ (image excludes it); the frozen
        # inputs live on the Volume at /data.
        data_path = Path("/data") / str(args.data)[len("data/"):]
    rows = load_rows(data_path, args.n)
    if args.mismatch:
        targets = [rows[(i + 1) % len(rows)]["target"] for i in range(len(rows))]
    else:
        targets = [r["target"] for r in rows]

    if args.out:
        out_dir = Path(args.out).parent
    elif Path("/data").is_dir():
        # On Modal, artifacts ALWAYS go on the Volume (ReJev rule).
        # A run whose output would land in the ephemeral container is
        # a bug: fail loudly instead of silently losing the report +
        # SVGs (the 2026-12-02 probe lost exactly this way).
        # NOTE: compare RESOLVED paths on both sides — /data is a
        # symlink in the Modal container, so a literal "/data" prefix
        # check misfires on genuine Volume paths (2026-12-02 probe 2).
        vol_root = Path("/data").resolve()
        if not data_path.resolve().is_relative_to(vol_root):
            raise RuntimeError(
                f"on Modal (/data mounted, resolves to {vol_root}) but "
                f"data resolved off-Volume: {data_path} "
                f"(-> {data_path.resolve()}) — refusing to write "
                f"artifacts to the ephemeral container")
        if args.adapter == "base":
            # evaluate() commits this Volume. Isolate each run's report
            # and SVG cache.
            root = Path("/data/runs/h002-baseline")
            root.mkdir(parents=True, exist_ok=True)
            out_dir = Path(mkdtemp(prefix="base-", dir=root))
        else:
            adapter_path = Path(args.adapter)
            if not adapter_path.resolve().is_relative_to(vol_root):
                raise RuntimeError(
                    f"on Modal but adapter resolved off-Volume: "
                    f"{args.adapter} (-> {adapter_path.resolve()}) — "
                    f"refusing to write artifacts to the ephemeral "
                    f"container")
            out_dir = adapter_path
    else:
        out_dir = Path(args.adapter) if args.adapter != "base" else Path(".")
    gen_dir = Path(args.gen_dir) if args.gen_dir else out_dir / "gen"
    gen_dir.mkdir(parents=True, exist_ok=True)
    report_path = Path(args.out) if args.out else out_dir / "eval_report.json"

    print(f"eval: artifacts -> {out_dir.resolve()}", flush=True)
    model = tokenizer = counter = None
    if not args.score_only:
        print(f"eval: loading {args.base_model}@{args.base_model_revision[:8]} "
              f"adapter={args.adapter}", flush=True)
        model, tokenizer, counter = load_model(
            args.adapter, args.base_model, args.base_model_revision)

    results = []
    t0 = time.time()
    for i, row in enumerate(rows):
        stem = Path(row["image"]).stem
        gen_path = gen_dir / f"{stem}.svg"
        metadata_path = gen_path.with_suffix(".generation.json")
        diagnostics = dict(generated_tokens=None, hit_token_limit=None,
                           generation_seconds=None, gen_status=None,
                           svg_written=None)
        if args.score_only or gen_path.is_file():
            if metadata_path.is_file():
                diagnostics.update(json.loads(metadata_path.read_text(encoding="utf-8")))
            gen_svg = gen_path.read_text(encoding="utf-8") \
                if gen_path.is_file() else None
        else:
            img = image_path_for(row, data_path)
            counter.count = 0
            t1 = time.perf_counter()
            gen_svg = generate_svg(model, tokenizer, img)
            diagnostics.update(generated_tokens=counter.count,
                               hit_token_limit=counter.count >= MAX_NEW_TOKENS,
                               generation_seconds=round(time.perf_counter() - t1, 3))
            print(f"[{i + 1}/{len(rows)}] {stem}: "
                  f"gen {diagnostics['generation_seconds']:.1f}s "
                  f"{'svg ' + str(len(gen_svg)) + ' chars' if gen_svg else 'NO SVG'}",
                  flush=True)
            if gen_svg is not None:
                gen_path.write_text(gen_svg, encoding="utf-8")
            diagnostics.update(gen_status="ok" if gen_svg else "empty",
                               svg_written=gen_svg is not None)
            metadata_path.write_text(json.dumps(diagnostics), encoding="utf-8")
        scored = score_one(gen_svg, targets[i], args.eval_size, args.tol,
                           args.ink_threshold)
        scored.update(diagnostics)
        scored["svg_present"] = gen_path.is_file()
        scored["image"] = row["image"]
        scored["part_id"] = Path(row["image"]).stem.rsplit("_", 1)[0]
        scored["gen_svg"] = str(gen_path)
        results.append(scored)
        f1 = scored["line_f1"]
        print(f"[{i + 1}/{len(rows)}] {stem}: "
              f"renderable={scored['renderable']} "
              f"line_f1={f1 if f1 is None else round(f1, 4)}", flush=True)

    renderable = [r for r in results if r["renderable"]]
    f1s = [r["line_f1"] for r in renderable]
    import hashlib

    def _sha(p):
        return hashlib.sha256(Path(p).read_bytes()).hexdigest()

    def _adapter_sha(a):
        if a == "base":
            return "base"
        h = hashlib.sha256()
        for name in ("adapter_model.safetensors", "adapter_config.json"):
            f = Path(a) / name
            if f.is_file():
                h.update(name.encode())
                h.update(f.read_bytes())
        return h.hexdigest()

    binding = None
    if args.adapter != "base":
        bpath = Path(args.adapter) / "binding.json"
        if not bpath.is_file():
            raise RuntimeError(
                f"adapter {args.adapter} has no binding.json — refusing to "
                "evaluate an adapter whose training run is not identified")
        binding = json.loads(bpath.read_text())
        if binding.get("adapter_sha256") != _adapter_sha(args.adapter):
            raise RuntimeError(
                f"adapter {args.adapter} files do not match binding.json "
                "(adapter changed after training)")

    device_name = None
    model_dtype = None
    src = json.loads(Path(args.from_report).read_text()) \
        if args.from_report else {}
    if args.from_report:
        args.attempt_id = args.attempt_id or src.get("attempt_id")
        args.registered = args.registered or bool(src.get("registered"))
        device_name = src.get("device_name")
        model_dtype = src.get("model_dtype")
    if model is not None:
        try:
            import torch
            device_name = (torch.cuda.get_device_name(0)
                           if torch.cuda.is_available() else "cpu")
            model_dtype = str(next(model.parameters()).dtype)
        except Exception:
            pass
    summary = {
        "adapter": args.adapter, "data": str(data_path), "n": len(results),
        "attempt_id": args.attempt_id, "registered": bool(args.registered),
        "scored_only": bool(args.score_only),
        "training_attempt_id": ((binding or {}).get("attempt_id")
                                or src.get("training_attempt_id")),
        "device_name": device_name, "model_dtype": model_dtype,
        "adapter_sha256": _adapter_sha(args.adapter),
        "adapter_binding": binding,
        "base_model": args.base_model,
        "base_model_revision": args.base_model_revision,
        "data_sha256": _sha(data_path),
        "max_new_tokens": MAX_NEW_TOKENS,
        "mismatch": args.mismatch, "eval_size": args.eval_size,
        "tol": args.tol, "ink_threshold": args.ink_threshold,
        "renderable_rate": len(renderable) / len(results),
        "line_f1_mean_renderable": float(np.mean(f1s)) if f1s else None,
        "line_f1_mean_all": float(np.mean(
            [r["line_f1"] if r["line_f1"] is not None else 0.0
             for r in results])) if results else None,
        "pixel_mae_mean": float(np.mean(
            [r["pixel_mae"] for r in renderable
             if r["pixel_mae"] is not None])) if renderable else None,
        "elapsed_s": round(time.time() - t0, 1),
        "rows": results,
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"eval: n={len(results)} renderable_rate="
          f"{summary['renderable_rate']:.3f} "
          f"line_f1(renderable)={summary['line_f1_mean_renderable']} "
          f"line_f1(all)={summary['line_f1_mean_all']} "
          f"elapsed={summary['elapsed_s']}s -> {report_path}")


if __name__ == "__main__":
    main()
