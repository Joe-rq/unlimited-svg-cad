"""h006 Phase 2: OOD blind evaluation via vLLM greedy (deployment口径).

Same vLLM image/config as the h004 cost harness (cached image, prefix
caching on). For each of the 20 prepared Voron drawings: one greedy request
(temperature 0, max 12288 tokens, deployment's cap), parse the SVG, score
line_f1 against the pdftocairo GT, return the SVGs inline for local vector
and text metrics.

Usage (from the project root, Modal logged in):
    modal run modal/h006_ood_vllm.py

Budget: one L4 for roughly 8-10 minutes (~$0.15).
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
    .add_local_dir("_tmp/20261209-issue18/ood", remote_path="/root/ood")
)

app = modal.App("usvg-h006-ood")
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
              timeout=1800, cpu=4, memory=32768)
def eval_ood() -> dict:
    sys.path.insert(0, "/root/scripts")
    from deploy_bestofn import SVG_RE, render_mask
    from eval_render import line_f1
    from openai import OpenAI

    ood = Path("/root/ood")
    pngs = sorted((ood / "png").glob("*.png"))
    if not pngs:
        raise SystemExit("no OOD pngs found")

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

    out_dir = Path("/data/runs/h006-ood") / f"vllm-{int(time.time())}"
    out_dir.mkdir(parents=True, exist_ok=True)
    log_path = out_dir / "server.log"
    log_file = log_path.open("w")
    proc = subprocess.Popen(SERVER_CMD, env=env, stdout=log_file,
                            stderr=subprocess.STDOUT)
    try:
        _wait_ready(proc, log_path)
        client = OpenAI(base_url="http://127.0.0.1:10000/v1",
                        api_key="EMPTY", timeout=300, max_retries=0)
        rows = []
        gen_svgs = {}
        for png in pngs:
            stem = png.stem
            url = _prepare_image(png)
            t0 = time.monotonic()
            err = None
            try:
                resp = client.chat.completions.create(
                    model="Unlimited-SVG",
                    messages=[{"role": "user", "content": [
                        {"type": "image_url", "image_url": {"url": url}},
                        {"type": "text", "text": "<image> SVG:"}]}],
                    temperature=0, top_p=0.95, max_tokens=12288,
                    seed=42, n=1,
                    extra_body={"top_k": 0, "repetition_penalty": 1},
                )
            except Exception as exc:
                err = f"{type(exc).__name__}: {exc}"
                resp = None
            seconds = round(time.monotonic() - t0, 1)
            svg = None
            content = ""
            finish = None
            if resp is not None:
                content = resp.choices[0].message.content or ""
                finish = getattr(resp.choices[0], "finish_reason", None)
                match = SVG_RE.search(content)
                svg = match.group(0) if match else None
            f1 = None
            if svg:
                try:
                    gt_svg = (ood / "svg" / f"{stem}.svg").read_text(
                        encoding="utf-8")
                    f1 = float(line_f1(render_mask(svg),
                                       render_mask(gt_svg), 2.0))
                except Exception:
                    f1 = None
                gen_svgs[stem] = svg
            rows.append({"part": stem, "has_svg": bool(svg),
                         "svg_chars": len(svg) if svg else 0,
                         "line_f1": f1, "seconds": seconds,
                         "finish_reason": finish, "error": err})
            print(f"[{len(rows)}/{len(pngs)}] {stem}: "
                  f"has_svg={bool(svg)} line_f1={f1} {seconds}s"
                  f"{' ERR ' + err if err else ''}", flush=True)
        report = {"n": len(rows), "rows": rows,
                  "base_model": HF_REPO,
                  "base_model_revision": HF_REVISION,
                  "mode": "vllm greedy temp=0 max_tokens=12288"}
        (out_dir / "report.json").write_text(
            json.dumps(report, indent=2), encoding="utf-8")
        volume.commit()
        return {"out_dir": str(out_dir), "rows": rows,
                "gen_svgs": gen_svgs}
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=30)
        except Exception:
            proc.kill()


@app.local_entrypoint()
def main():
    result = eval_ood.remote()
    out = Path("_tmp/20261209-issue18/ood-eval")
    out.mkdir(parents=True, exist_ok=True)
    (out / "gen").mkdir(exist_ok=True)
    for stem, svg in result["gen_svgs"].items():
        (out / "gen" / f"{stem}.svg").write_text(svg, encoding="utf-8")
    report = {"n": len(result["rows"]), "rows": result["rows"],
              "modal_out_dir": result["out_dir"]}
    (out / "report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    ok = [r for r in result["rows"] if r["line_f1"] is not None]
    f1s = [r["line_f1"] for r in ok]
    print(json.dumps({
        "n": len(result["rows"]),
        "generated": sum(1 for r in result["rows"] if r["has_svg"]),
        "line_f1_mean": round(sum(f1s) / len(f1s), 4) if f1s else None,
        "out_dir": str(out)}))
