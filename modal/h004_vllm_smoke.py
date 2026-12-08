"""h004 vLLM correctness + speed smoke on Modal L4.

Two modes, each in its own container:
  off: --no-enable-prefix-caching, --max-num-seqs 8
  on : prefix caching enabled (default), --max-num-seqs 8

Each mode starts the official vLLM server, then sends on part 00001014:
  A) n=4, seed=42   (first early-stop batch)
  B) n=4, seed=47   (top-up batch; should reuse the image prefill with
                     prefix caching on)
  C) n=8, seed=42   (single-request batch reference)
and one cross-image check D) n=4 on part 00005782.

Mechanical judgement (also written to the Volume):
  pass = at least 4 valid SVG outputs with finite selectors
         and max selector >= 0.958 (HF single-image best 0.978 - 0.02)
         and two_n4_seconds (A+B) < 166.0 (HF serial N=8 smoke)
         and no request/server exception.
Cache hits are recorded from usage.prompt_tokens_details.cached_tokens when
available; they are evidence, not a pass condition.

Usage:
  modal run modal/h004_vllm_smoke.py --modes off,on
"""
import hashlib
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
HF_SERIAL_BASELINE_S = 166.0
MAX_SELECTOR_FLOOR = 0.958
MIN_VALID = 4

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
)

app = modal.App("usvg-h004-vllm-smoke")
volume = modal.Volume.from_name(VOLUME_NAME, create_if_missing=True)


def _server_cmd(mode):
    cmd = [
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
    if mode == "off":
        cmd.append("--no-enable-prefix-caching")
    return cmd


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


def _request(client, url, n, seed, max_tokens):
    t0 = time.time()
    response = client.chat.completions.create(
        model="Unlimited-SVG",
        messages=[{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": url}},
            {"type": "text", "text": "<image> SVG:"},
        ]}],
        temperature=0.7, top_p=0.95, max_tokens=max_tokens, seed=seed,
        n=n, extra_body={"top_k": 0, "repetition_penalty": 1},
    )
    seconds = time.time() - t0
    usage = response.usage
    details = getattr(usage, "prompt_tokens_details", None)
    cached = getattr(details, "cached_tokens", None) if details else None
    return {
        "n": n, "seed": seed, "seconds": float(seconds),
        "prompt_tokens": getattr(usage, "prompt_tokens", None),
        "completion_tokens": getattr(usage, "completion_tokens", None),
        "cached_tokens": cached,
        "choices": [{
            "content": c.message.content or "",
            "finish_reason": getattr(c, "finish_reason", None),
            "index": getattr(c, "index", None),
        } for c in response.choices],
    }


@app.function(image=image, gpu="L4", volumes={"/data": volume},
              timeout=2400, cpu=4, memory=32768)
def run_smoke(mode="off", part="00001014", cross_part="00005782",
              out_root="/data/runs/h004-vllm-smoke"):
    sys.path.insert(0, "/root/scripts")
    from deploy_bestofn import SVG_RE, input_mask, render_mask, selector_score

    out = Path(out_root)
    out.mkdir(parents=True, exist_ok=True)
    log_path = out / f"server_{mode}.log"
    result_path = out / f"{mode}.json"
    result = {"mode": mode, "part": part, "model": HF_REPO,
              "revision": HF_REVISION,
              "prefix_caching_enabled": mode != "off",
              "hf_serial_baseline_seconds": HF_SERIAL_BASELINE_S,
              "requests": [], "error": None}

    image_path = Path(f"/data/cadvg/images/{part}_FrontTopRight.png")
    if not image_path.exists():
        raise SystemExit(f"missing image {image_path}")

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

    cmd = _server_cmd(mode)
    log_file = log_path.open("w")
    proc = subprocess.Popen(cmd, env=env, stdout=log_file,
                            stderr=subprocess.STDOUT)
    try:
        ready_s = _wait_ready(proc, log_path)
        result["server_ready_seconds"] = round(ready_s, 2)
        from openai import OpenAI
        client = OpenAI(base_url="http://127.0.0.1:10000/v1",
                        api_key="EMPTY", timeout=1200)
        url = _prepare_image(image_path)
        inp = input_mask(image_path)

        for name, n, seed in [("n4_a", 4, 42), ("n4_b", 4, 47),
                              ("n8", 8, 42)]:
            rec = _request(client, url, n, seed, 12288)
            for choice in rec["choices"]:
                idx = choice.get("index")
                if not isinstance(idx, int) or idx < 0 or idx >= n:
                    raise RuntimeError(f"bad choice index {idx!r}")
                match = SVG_RE.search(choice["content"] or "")
                selector = None
                if match:
                    try:
                        selector = selector_score(
                            render_mask(match.group(0)), inp)
                    except Exception:
                        selector = None
                choice.update({"has_svg": bool(match),
                               "svg_sha256": hashlib.sha256(
                                   match.group(0).encode()).hexdigest()
                               if match else None,
                               "selector": selector})
                choice.pop("content")
            slots = sorted(c["index"] for c in rec["choices"])
            if slots != list(range(n)):
                raise RuntimeError(f"choice slots {slots} != 0..{n-1}")
            rec["valid"] = sum(1 for c in rec["choices"]
                               if c["selector"] is not None)
            rec["max_selector"] = max(
                (c["selector"] for c in rec["choices"]
                 if c["selector"] is not None), default=None)
            rec["name"] = name
            result["requests"].append(rec)
            print(name, json.dumps({k: rec[k] for k in (
                "seconds", "valid", "max_selector", "cached_tokens")}),
                flush=True)

        # cross-image sanity check: a different drawing must also work
        cross_path = Path(f"/data/cadvg/images/{cross_part}_FrontTopRight.png")
        if cross_path.exists():
            cross_url = _prepare_image(cross_path)
            cross_inp = input_mask(cross_path)
            rec = _request(client, cross_url, 4, 42, 12288)
            for i, choice in enumerate(rec["choices"]):
                match = SVG_RE.search(choice["content"] or "")
                selector = None
                if match:
                    try:
                        selector = selector_score(
                            render_mask(match.group(0)), cross_inp)
                    except Exception:
                        selector = None
                choice.update({"index": i, "has_svg": bool(match),
                               "svg_sha256": hashlib.sha256(
                                   match.group(0).encode()).hexdigest()
                               if match else None,
                               "selector": selector})
                choice.pop("content")
            rec["valid"] = sum(1 for c in rec["choices"]
                               if c["selector"] is not None)
            rec["max_selector"] = max(
                (c["selector"] for c in rec["choices"]
                 if c["selector"] is not None), default=None)
            rec["name"] = f"cross_{cross_part}"
            result["requests"].append(rec)
            print(rec["name"], json.dumps(
                {k: rec[k] for k in ("seconds", "valid", "max_selector")}),
                flush=True)
    except Exception as exc:  # keep partial evidence
        result["error"] = f"{type(exc).__name__}: {exc}"
        print("ERROR", result["error"], flush=True)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=60)
        except subprocess.TimeoutExpired:
            proc.kill()
        log_file.close()

    per_req = {r["name"]: r for r in result["requests"]}
    reasons = []
    if result["error"]:
        reasons.append("exception")
    for name, need in (("n4_a", 4), ("n4_b", 4), ("n8", 8)):
        rec = per_req.get(name)
        if rec is None:
            reasons.append(f"{name} missing")
        elif rec["valid"] != need:
            reasons.append(f"{name} valid {rec['valid']} != {need}")
    cross_name = f"cross_{cross_part}"
    if cross_name not in per_req:
        reasons.append("cross-image request missing")
    elif per_req[cross_name]["valid"] != 4:
        reasons.append(f"{cross_name} valid "
                       f"{per_req[cross_name]['valid']} != 4")
    best = max((r["max_selector"] for r in result["requests"]
                if r["max_selector"] is not None), default=None)
    n4 = [per_req.get("n4_a"), per_req.get("n4_b")]
    two_n4 = (sum(r["seconds"] for r in n4)
              if all(r is not None for r in n4) else None)
    if best is None or best < MAX_SELECTOR_FLOOR:
        reasons.append(f"max selector {best} < {MAX_SELECTOR_FLOOR}")
    if two_n4 is None or two_n4 >= HF_SERIAL_BASELINE_S:
        reasons.append(f"two n4 seconds {two_n4} >= {HF_SERIAL_BASELINE_S}")
    result["judgement"] = {
        "pass": not reasons,
        "reasons": reasons,
        "per_request_valid": {r["name"]: r["valid"]
                              for r in result["requests"]},
        "max_selector": best,
        "two_n4_seconds": two_n4,
    }
    result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2)
                           + "\n")
    volume.commit()
    print("JUDGEMENT", json.dumps(result["judgement"], ensure_ascii=False),
          flush=True)
    return result


@app.local_entrypoint()
def main(modes="off,on"):
    for mode in [m.strip() for m in modes.split(",") if m.strip()]:
        print(f"=== mode {mode} ===", flush=True)
        run_smoke.remote(mode)
