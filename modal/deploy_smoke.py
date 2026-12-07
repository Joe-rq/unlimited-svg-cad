"""One-image smoke for the Best-of-N deployment interface, on Modal L4.

    modal run modal/deploy_smoke.py --part 00001014 --n 2
    modal run modal/deploy_smoke.py --part 00001014 --n 8 --out /data/runs/deploy-smoke8

Reuses the h002 Modal image (torch/transformers/cairosvg/scipy). The input
image comes from the Volume (`/data/cadvg/images/...`); outputs persist under
`/data/runs/deploy-smoke*`. The deploy script falls back to Hugging Face
`snapshot_download` when `modelscope` is absent (Modal image has no modelscope).
"""
import modal

VOLUME_NAME = "unlimited-svg-cad"
HF_REVISION = "b639846504cd82058351bd2db65da17c4a848b6c"

image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("libcairo2", "libpango-1.0-0")
    .pip_install_from_requirements("requirements.txt")
    .add_local_dir(".", remote_path="/root",
                   ignore=["data", "resources", ".git",
                           "__pycache__", "*.png", "*.svg",
                           ".modal.toml", ".env", "_build", "_tmp",
                           "_archive"])
)
app = modal.App("usvg-deploy-smoke")
volume = modal.Volume.from_name(VOLUME_NAME, create_if_missing=True)


@app.function(image=image, gpu="L4", volumes={"/data": volume},
              timeout=1800, cpu=4, memory=32768)
def smoke(part: str = "00001014", n: int = 2,
          out: str = "/data/runs/deploy-smoke",
          revision: str = HF_REVISION):
    import subprocess
    import sys
    from pathlib import Path

    cmd = [
        sys.executable, "scripts/deploy_bestofn.py",
        "--image", f"/data/cadvg/images/{part}_FrontTopRight.png",
        "--out", out, "--model", "baidu/Unlimited-SVG",
        "--revision", revision, "--n", str(n),
        "--max-seconds", "90", "--keep-candidates",
    ]
    print("RUN", " ".join(cmd), flush=True)
    proc = subprocess.run(cmd, cwd="/root", text=True,
                          capture_output=True)
    print("STDOUT\n" + proc.stdout[-8000:], flush=True)
    print("STDERR\n" + proc.stderr[-4000:], flush=True)
    print("EXIT", proc.returncode, flush=True)
    result = Path(out) / "result.json"
    if result.exists():
        print("RESULT\n" + result.read_text(), flush=True)
    else:
        print("NO result.json", flush=True)


@app.local_entrypoint()
def main(part: str = "00001014", n: int = 2,
         out: str = "/data/runs/deploy-smoke",
         revision: str = HF_REVISION):
    smoke.remote(part, n, out, revision)
