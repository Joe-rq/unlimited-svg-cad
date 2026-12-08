"""h004 vLLM bench: baseline / early stop, with GT line-F1.

Runs one vLLM server (prefix caching on, max-num-seqs 8) and walks the
dataset JSONL:

  base : greedy base (n=1, temperature=0) + n=8 sampled candidates
  early: greedy base only when --eval-base; n=4 first; keep sampling n=4 more
         only when the best selector of the first four is below tau; greedy
         base lazily only when no candidate is usable.

Every candidate is rendered at 512px and scored against the GT target SVG from
the JSONL (line_f1); the selector uses the padded 512px input, same as
deployment. Outputs:

  --report  pilot report for h004_early_stop.py calibrate
  --rows    append-only per-part JSONL (resume after interruption)

Usage:
  modal run modal/h004_vllm_cost.py --dataset pilot --mode base
  modal run modal/h004_vllm_cost.py --dataset pilot --mode early --tau 0.93
  modal run modal/h004_vllm_cost.py --dataset confirm --mode early --tau 0.93 --eval-base
"""
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import modal

VOLUME_NAME = "unlimited-svg-cad"
HF_REPO = "baidu/Unlimited-SVG"
HF_REVISION = "b639846504cd82058351bd2db65da17c4a848b6c"
SEVERE_DROP = 0.10

image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("libcairo2", "libpango-1.0-0")
    .pip_install(
        "vllm==0.33.0", "torch==2.14.0", "nvidia-cudnn-cu13==9.24.0.43",
        "openai==3.60.0", "pillow==13.0.0", "cairosvg", "numpy", "scipy",
    )
    .add_local_file("modal/patch_vllm_processor.py",
                    remote_path="/root/patch_vllm_processor.py", copy=True)
    .run_commands("python /root/patch_vllm_processor.py")
    .add_local_file("scripts/deploy_bestofn.py",
                    remote_path="/root/scripts/deploy_bestofn.py")
    .add_local_file("scripts/eval_render.py",
                    remote_path="/root/scripts/eval_render.py")
    .add_local_file("_tmp/20261206-bestofn/fresh24.jsonl",
                    remote_path="/root/data/fresh24.jsonl")
    .add_local_file("_tmp/20261206-confirm36/confirm36.jsonl",
                    remote_path="/root/data/confirm36.jsonl")
)

app = modal.App("usvg-h004-vllm-cost")
volume = modal.Volume.from_name(VOLUME_NAME, create_if_missing=True)

SERVER_CMD = [
    "vllm", "serve", HF_REPO,
    "--served-model-name", "Unlimited-SVG",
    "--trust-remote-code",
    "--limit-mm-per-prompt", '{"image":1}',
    "--max-model-len", "32768",
    "--max-num-seqs", "8",
    "--gpu-memory-utilization", "0.8",
    "--mm-processor-cache-gb", "0",
    "--compilation-config",
    '{"cudagraph_mode":"FULL_DECODE_ONLY","cudagraph_capture_sizes":[1,2,4,8]}',
    "--host", "127.0.0.1", "--port", "10000",
    "--revision", HF_REVISION,
]


def _wait_ready(proc, log_path, deadline_s=600):
    t0 = time.time()
    while time.time() - t0 < deadline_s:
        if proc.poll() is not None:
            tail = log_path.read_text(errors="replace")[-4000:]
            raise RuntimeError(f"vLLM server exited early:\n{tail}")
        try:
            with urllib.request.urlopen(
                    "http://127.0.0.1:10000/v1/models", timeout=5) as r:
                if r.status == 200:
                    return time.time() - t0
        except Exception:
            pass
        time.sleep(5)
    raise RuntimeError("vLLM server not ready")


def _prepare_image(path):
    import base64
    import io

    from PIL import Image, ImageOps

    def flatten_alpha(image):
        if image.mode not in ("RGBA", "LA", "PA") and \
                "transparency" not in image.info:
            return image.convert("RGB")
        rgba = image.convert("RGBA")
        white = Image.new("RGB", rgba.size, (255, 255, 255))
        white.paste(rgba, mask=rgba.getchannel("A"))
        return white

    buffer = io.BytesIO()
    with Image.open(path) as image:
        ImageOps.pad(flatten_alpha(ImageOps.exif_transpose(image)),
                     (2048, 2048), method=Image.Resampling.BICUBIC,
                     color=(127, 127, 127)).save(buffer, format="PNG")
    return ("data:image/png;base64,"
            + base64.b64encode(buffer.getvalue()).decode("ascii"))


def _svg_mask(svg):
    import io

    import cairosvg
    import numpy as np
    from PIL import Image
    png = cairosvg.svg2png(bytestring=svg.encode("utf-8"),
                           output_width=512, output_height=512,
                           background_color="white")
    with Image.open(io.BytesIO(png)) as im:
        grey = np.asarray(im.convert("L"))
    return grey < 200


def _gt_mask(target_svg):
    return _svg_mask(target_svg)


def _f1(svg, gt_mask):
    import sys
    sys.path.insert(0, "/root/scripts")
    from eval_render import line_f1
    if not svg or gt_mask is None:
        return None
    try:
        return float(line_f1(_svg_mask(svg), gt_mask, 2.0))
    except Exception:
        return None


def _load_done(path):
    done = set()
    path = Path(path)
    if not path.exists():
        return done
    for line in path.read_text().splitlines():
        try:
            done.add(json.loads(line)["part"])
        except Exception:
            continue
    return done


@app.function(image=image, gpu="L4", volumes={"/data": volume},
              timeout=3600, cpu=4, memory=32768)
def bench(mode="base", tau=0.0, dataset="pilot", parts="",
          out_root="/data/runs/h004-vllm",
          revision=HF_REVISION, eval_base=False, max_minutes=45.0,
          attempt="a1"):
    tau = float(tau)
    eval_base = str(eval_base).lower() in ("1", "true", "yes")
    mode = str(mode)
    dataset = str(dataset)
    attempt = str(attempt)
    sys.path.insert(0, "/root/scripts")
    from deploy_bestofn import (SVG_RE, input_mask, render_mask,
                                selector_score)

    from openai import OpenAI

    jsonl = f"/root/data/{'fresh24' if dataset == 'pilot' else 'confirm36'}.jsonl"
    rows_in = [json.loads(line) for line in Path(jsonl).read_text().splitlines()
               if line.strip()]
    wanted = {p.strip() for p in parts.split(",") if p.strip()} or None
    if wanted:
        rows_in = [r for r in rows_in
                   if Path(r["image"]).stem.split("_")[0] in wanted]
    if not rows_in:
        raise SystemExit("no dataset rows selected")

    out = Path(f"{out_root}/{dataset}/{attempt}")
    out.mkdir(parents=True, exist_ok=True)
    rows_path = out / f"{dataset}_{mode}_rows.jsonl"
    log_path = out / f"server_{mode}.log"

    import hashlib
    h = hashlib.sha256()
    for src in ("/root/scripts/deploy_bestofn.py",
                "/root/scripts/eval_render.py",
                "/root/h004_vllm_cost.py",
                "/root/patch_vllm_processor.py"):
        h.update(Path(src).read_bytes())
    code_sha = h.hexdigest()

    env = os.environ.copy()
    env["HF_HOME"] = "/data/hf-cache"
    env["VLLM_USE_V2_MODEL_RUNNER"] = "0"
    env["TRITON_ALLOW_NON_CONSTEXPR_GLOBALS"] = "1"
    import sysconfig
    purelib = Path(sysconfig.get_path("purelib"))
    env["LD_LIBRARY_PATH"] = str(purelib / "nvidia/cudnn/lib") + (
        ":" + env["LD_LIBRARY_PATH"] if env.get("LD_LIBRARY_PATH") else "")
    env["PATH"] = str(purelib / "nvidia/cuda_nvcc/bin") + ":" + env.get(
        "PATH", "")
    env["CUDA_HOME"] = str(purelib / "nvidia/cuda_nvcc")
    env["VLLM_USE_FLASHINFER_SAMPLER"] = "0"

    log_file = log_path.open("w")
    cmd = list(SERVER_CMD)
    if revision != HF_REVISION:
        cmd[cmd.index("--revision") + 1] = revision
    proc = subprocess.Popen(cmd, env=env, stdout=log_file,
                            stderr=subprocess.STDOUT)
    t_run = time.monotonic()
    complete = True
    try:
        ready_s = _wait_ready(proc, log_path)
        client = OpenAI(base_url="http://127.0.0.1:10000/v1",
                        api_key="EMPTY", timeout=120, max_retries=0)
        done = _load_done(rows_path)
        rows = []
        if rows_path.exists():
            for line in rows_path.read_text().splitlines():
                try:
                    rows.append(json.loads(line))
                except Exception:
                    continue

        def ask(url, inp, gt_mask, n, seed, temperature=0.7, start_index=0):
            t0 = time.monotonic()
            first_error = None
            try:
                resp = client.chat.completions.create(
                    model="Unlimited-SVG",
                    messages=[{"role": "user", "content": [
                        {"type": "image_url", "image_url": {"url": url}},
                        {"type": "text", "text": "<image> SVG:"}]}],
                    temperature=temperature, top_p=0.95,
                    max_tokens=12288, seed=seed, n=n,
                    extra_body={"top_k": 0, "repetition_penalty": 1},
                )
            except Exception as exc:
                # one fixed retry for infrastructure/request failures
                first_error = f"{type(exc).__name__}: {exc}"
                resp = client.chat.completions.create(
                    model="Unlimited-SVG",
                    messages=[{"role": "user", "content": [
                        {"type": "image_url", "image_url": {"url": url}},
                        {"type": "text", "text": "<image> SVG:"}]}],
                    temperature=temperature, top_p=0.95,
                    max_tokens=12288, seed=seed, n=n,
                    extra_body={"top_k": 0, "repetition_penalty": 1},
                )
            seconds = time.monotonic() - t0
            usage = resp.usage
            details = getattr(usage, "prompt_tokens_details", None)
            choices = []
            for i, choice in enumerate(resp.choices):
                idx = getattr(choice, "index", i)
                if not isinstance(idx, int) or idx < 0 or idx >= n:
                    raise RuntimeError(f"bad choice index {idx!r} for n={n}")
                content = choice.message.content or ""
                match = SVG_RE.search(content)
                svg = match.group(0) if match else None
                selector = None
                if svg:
                    try:
                        selector = selector_score(render_mask(svg), inp)
                    except Exception:
                        selector = None
                choices.append({
                    "sample": start_index + idx,
                    "index": idx,
                    "has_svg": bool(svg),
                    "selector": selector,
                    "f1": _f1(svg, gt_mask),
                    "finish_reason": getattr(choice, "finish_reason", None),
                })
            got = sorted(c["sample"] - start_index for c in choices)
            if got != list(range(n)):
                raise RuntimeError(
                    f"choice index set {got} != 0..{n - 1}")
            return {
                "n": n, "seed": seed, "warm": temperature == 0.7,
                "temperature": temperature, "seconds": float(seconds),
                "first_error": first_error,
                "cached_tokens": (getattr(details, "cached_tokens", None)
                                  if details else None),
                "choices": choices,
            }

        with rows_path.open("a") as f_rows:
            for row_in in rows_in:
                part = Path(row_in["image"]).stem.split("_")[0]
                if part in done:
                    continue
                if (time.monotonic() - t_run) / 60 > max_minutes:
                    print(f"TIME LIMIT {max_minutes} min; partial rows kept",
                          flush=True)
                    complete = False
                    break
                image_path = Path(f"/data/cadvg/images/{part}_FrontTopRight.png")
                if not image_path.exists():
                    print(f"SKIP {part}: missing image", flush=True)
                    continue
                url = _prepare_image(image_path)
                inp = input_mask(image_path)
                gt_mask = _gt_mask(row_in["target"]) if row_in.get("target") \
                    else None
                t_part = time.time()
                requests = []

                if mode == "base":
                    # same candidate sequence as the formal early-stop policy:
                    # two independent n=4 batches, then the greedy base.
                    requests.append(ask(url, inp, gt_mask, 4, 42,
                                        start_index=0))
                    requests.append(ask(url, inp, gt_mask, 4, 47,
                                        start_index=4))
                    requests.append(ask(url, inp, gt_mask, 1, 42,
                                        temperature=0.0, start_index=99))
                else:
                    if tau <= 0:
                        raise SystemExit("early mode needs --tau")
                    first = ask(url, inp, gt_mask, 4, 42, start_index=0)
                    requests.append(first)
                    valid = [c for c in first["choices"]
                             if c["selector"] is not None]
                    best = max(valid,
                               key=lambda c: (c["selector"], -c["sample"])) \
                        if valid else None
                    stopped = bool(best is not None
                                   and best["selector"] >= tau)
                    if not stopped:
                        requests.append(ask(url, inp, gt_mask, 4, 47,
                                            start_index=4))
                    if eval_base:
                        requests.append(ask(url, inp, gt_mask, 1, 42,
                                            temperature=0.0,
                                            start_index=99))

                cands = [c for r in requests for c in r["choices"]
                         if c["sample"] != 99]
                base_choice = next((c for r in requests for c in r["choices"]
                                    if c["sample"] == 99), None)
                base_f1 = base_choice["f1"] if base_choice else None
                base_selector = (base_choice["selector"] if base_choice
                                 else None)
                valid = [c for c in cands if c["selector"] is not None]
                best = max(valid,
                           key=lambda c: (c["selector"], -c["sample"])) \
                    if valid else None
                fallback = False
                if best is None:
                    fallback = True
                    if base_choice is None:
                        fb = ask(url, inp, gt_mask, 1, 42,
                                 temperature=0.0, start_index=99)
                        requests.append(fb)
                        base_choice = fb["choices"][0]
                    base_f1 = base_choice["f1"]
                    base_selector = base_choice["selector"]
                    selected = {"sample": None, "selector": base_selector,
                                "f1": base_f1,
                                "has_svg": base_choice["has_svg"]}
                else:
                    selected = {"sample": best["sample"],
                                "selector": best["selector"],
                                "f1": best["f1"], "has_svg": True}

                gen_seconds = 0.0
                for rec in requests:
                    if rec["n"] == 1:
                        if mode == "base" or fallback:
                            gen_seconds += rec["seconds"]
                    else:
                        gen_seconds += rec["seconds"]
                severe = None
                if base_f1 is not None and selected["f1"] is not None:
                    severe = bool(base_f1 - selected["f1"] > SEVERE_DROP)

                row = {
                    "part": part, "mode": mode, "tau": tau,
                    "dataset": dataset,
                    "generations": sum(r["n"] for r in requests),
                    "generated_candidates": len(cands),
                    "stopped_at_4": bool(mode == "early" and not fallback
                                         and len(requests) > 0
                                         and len(cands) <= 4),
                    "fallback_to_base": fallback,
                    "gpu_seconds": float(gen_seconds),
                    "wall_seconds": float(time.time() - t_part),
                    "base_seconds": (sum(r["seconds"] for r in requests
                                         if r["n"] == 1) or None),
                    "base_f1": base_f1, "base_selector": base_selector,
                    "selected_sample": selected["sample"],
                    "selected_selector": selected["selector"],
                    "selected_f1": selected["f1"],
                    "selected_has_svg": selected["has_svg"],
                    "severe": severe,
                    "input_sha256": __import__("hashlib").sha256(
                        image_path.read_bytes()).hexdigest(),
                    "requests": requests,
                    "env": {"gpu": __import__("torch").cuda.get_device_name(0),
                            "revision": revision,
                            "prefix_caching_enabled": True,
                            "max_num_seqs": 8,
                            "code_sha256": code_sha},
                }
                rows.append(row)
                f_rows.write(json.dumps(row, ensure_ascii=False) + "\n")
                f_rows.flush()
                print(json.dumps({k: row[k] for k in (
                    "part", "generations", "gpu_seconds", "stopped_at_4",
                    "base_f1", "selected_f1", "severe")}), flush=True)

        report_parts = [{
            "part": r["part"], "base_f1": r["base_f1"],
            "input_sha256": r["input_sha256"],
            "revision": r["env"]["revision"],
            "candidates": [
                {"sample": c["sample"], "f1": c["f1"],
                 "exists": c["has_svg"], "selector": c["selector"]}
                for req in r["requests"] for c in req["choices"]
                if c["sample"] != 99],
        } for r in rows]
        Path(out / f"{dataset}_{mode}_report.json").write_text(
            json.dumps({"parts": report_parts,
                        "provenance": {
                            "dataset": dataset, "mode": mode, "tau": tau,
                            "revision": revision,
                            "prefix_caching_enabled": True,
                            "max_num_seqs": 8,
                            "flashinfer_sampler": False,
                            "n_parts": len(report_parts)}},
                       ensure_ascii=False, indent=2) + "\n")

        n = len(rows)
        mean_gpu = sum(r["gpu_seconds"] for r in rows) / n if n else None
        summary = {
            "mode": mode, "tau": tau, "dataset": dataset, "n_parts": n,
            "n_parts_expected": len(rows_in),
            "complete": complete,
            "mean_gpu_seconds": mean_gpu,
            "mean_gpu_seconds_display": round(mean_gpu, 3) if mean_gpu else None,
            "mean_generations": (sum(r["generations"] for r in rows) / n
                                 if n else None),
            "stop_rate": (sum(1 for r in rows if r["stopped_at_4"]) / n
                          if n else None),
            "fallbacks": sum(1 for r in rows if r["fallback_to_base"]),
            "mean_f1": (sum(r["selected_f1"] for r in rows
                            if r["selected_f1"] is not None)
                        / max(1, sum(1 for r in rows
                                     if r["selected_f1"] is not None))),
            "severe": sum(1 for r in rows if r["severe"] is True),
            "server_ready_seconds": round(ready_s, 2),
            "revision": revision,
            "prefix_caching_enabled": True,
            "max_num_seqs": 8,
        }
        Path(out / f"{dataset}_{mode}_summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
        print("SUMMARY", json.dumps(summary, ensure_ascii=False), flush=True)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=60)
        except subprocess.TimeoutExpired:
            proc.kill()
        log_file.close()
        volume.commit()


@app.local_entrypoint()
def main(dataset="pilot", mode="base", tau=0.0, eval_base=False,
         attempt="a1"):
    jsonl = ("_tmp/20261206-bestofn/fresh24.jsonl"
             if dataset == "pilot" else
             "_tmp/20261206-confirm36/confirm36.jsonl")
    rows = [json.loads(line) for line in Path(jsonl).read_text().splitlines()
            if line.strip()]
    parts = [Path(r["image"]).stem.split("_")[0] for r in rows]
    bench.remote(mode, tau, dataset, ",".join(parts),
                 eval_base=eval_base, attempt=attempt)
