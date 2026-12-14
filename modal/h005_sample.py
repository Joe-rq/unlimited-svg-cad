"""h005: vLLM base sampling for the RFT candidate pool (tau_dup calibration).

Same vLLM image/config as h004. For each of the 1,000 training images:
  n=8 sampled candidates (T=0.7, top_p=0.95, max_tokens=12288, seed=42).
For every candidate: selector (512px input agreement), GT line_f1, and the
vector metrics (dup_seg_len_ratio etc.). Outputs per-candidate JSONL with
SVG text so the local calibration step can compute tau_dup.

Usage (from the project root, Modal logged in):
    modal run modal/h005_sample.py --n 1000 --out /data/runs/h005-sample

Budget: ~1,000 images * ~7s each on L4 (~$2), inside the approved pilot budget.
"""
import base64
import io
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
    .add_local_file("scripts/eval_vector_metrics.py",
                    remote_path="/root/scripts/eval_vector_metrics.py")
    .add_local_file("scripts/h003_vector_ac2.py",
                    remote_path="/root/scripts/h003_vector_ac2.py")
    .add_local_file("_tmp/20261204-ac-overlays/data/h002_finetune_1000.jsonl",
                    remote_path="/root/data/train1000.jsonl")
)

app = modal.App("usvg-h005-sample")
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


@app.function(image=image, gpu="L4", volumes={"/data": volume},
              timeout=7200, cpu=4, memory=32768)
def sample(num: int = 1000, out: str = "/data/runs/h005-sample",
           resume: bool = True) -> dict:
    sys.path.insert(0, "/root/scripts")
    from deploy_bestofn import SVG_RE, input_mask, render_mask, selector_score
    from eval_render import line_f1
    from eval_vector_metrics import metrics_for_svg
    from openai import OpenAI

    train_path = Path("/root/data/train1000.jsonl")
    rows_in = [json.loads(line) for line in train_path.read_text().splitlines()
               if line.strip()][:num]
    out_dir = Path(out)
    out_dir.mkdir(parents=True, exist_ok=True)
    rows_path = out_dir / "candidates.jsonl"
    log_path = out_dir / "server.log"

    done = set()
    if resume and rows_path.exists():
        for line in rows_path.read_text().splitlines():
            try:
                rec = json.loads(line)
                done.add((rec["part"], rec["sample"]))
            except Exception:
                continue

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
    proc = subprocess.Popen(SERVER_CMD, env=env, stdout=log_file,
                            stderr=subprocess.STDOUT)
    try:
        _wait_ready(proc, log_path)
        client = OpenAI(base_url="http://127.0.0.1:10000/v1",
                        api_key="EMPTY", timeout=300, max_retries=0)
        n_done = 0
        for row in rows_in:
            stem = Path(row["image"]).stem
            # local PNG resolution: the JSONL's relative image path
            png_path = Path("/data/cadvg/images") / Path(row["image"]).name
            if not png_path.is_file():
                print(f"skip {stem}: image missing", flush=True)
                continue
            gt_svg = row["target"]
            inp = input_mask(png_path)
            gt_mask = render_mask(gt_svg)
            url = _prepare_image(png_path)
            for sample_idx in range(8):
                if (stem, sample_idx) in done:
                    continue
                t0 = time.monotonic()
                err = None
                try:
                    resp = client.chat.completions.create(
                        model="Unlimited-SVG",
                        messages=[{"role": "user", "content": [
                            {"type": "image_url", "image_url": {"url": url}},
                            {"type": "text", "text": "<image> SVG:"}]}],
                        temperature=0.7, top_p=0.95, max_tokens=12288,
                        seed=42 + sample_idx, n=1,
                        extra_body={"top_k": 0, "repetition_penalty": 1},
                    )
                except Exception as exc:
                    err = f"{type(exc).__name__}: {exc}"
                    resp = None
                seconds = round(time.monotonic() - t0, 2)
                svg = None
                if resp is not None:
                    content = resp.choices[0].message.content or ""
                    match = SVG_RE.search(content)
                    svg = match.group(0) if match else None
                selector = None
                f1 = None
                if svg:
                    try:
                        selector = selector_score(render_mask(svg), inp)
                    except Exception:
                        selector = None
                    try:
                        f1 = float(line_f1(render_mask(svg), gt_mask, 2.0))
                    except Exception:
                        f1 = None
                vec = {}
                if svg:
                    try:
                        vm = metrics_for_svg(svg)
                        vec = {"dup_seg_len_ratio": vm["dup_seg_len_ratio"],
                               "node_redundancy": vm["node_redundancy"]}
                    except Exception:
                        vec = {}
                rec = {"part": stem, "sample": sample_idx, "svg": svg,
                       "selector": selector, "f1": f1, "seconds": seconds,
                       "error": err, **vec}
                with rows_path.open("a") as f:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                n_done += 1
            print(f"[{n_done}] {stem}: done", flush=True)
        volume.commit()
        return {"out_dir": str(out_dir), "n_candidates": n_done}
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=30)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--num", type=int, default=1000)
    ap.add_argument("--out", default="/data/runs/h005-sample")
    ap.add_argument("--no-resume", action="store_true")
    args = ap.parse_args()
    result = sample.remote(n=args.num, out=args.out,
                           resume=not args.no_resume)
    print(json.dumps(result))
