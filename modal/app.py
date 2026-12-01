"""Modal app for unlimited-svg-cad.

Run by Sato, from a machine where he is already logged in to Modal
(`modal setup` once; token never leaves that machine — see
modal/README-modal.md). Muse cannot run these functions from its host.

    modal run modal/app.py::train --config configs/lora_pilot.yaml
    modal run modal/app.py::train --config configs/lora_pilot.yaml --resume runs/pilot
    modal run modal/app.py::evaluate --adapter runs/pilot --n 100
    modal run modal/app.py::smoke --image data/cadvg/pilot/00001.png

Functions (not Sandboxes): preemptible by default, so train()
checkpoints to the Volume every 500 steps and supports --resume.
"""
import modal

VOLUME_NAME = "unlimited-svg-cad"

image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("libcairo2", "libpango-1.0-0")
    .pip_install_from_requirements("requirements.txt")
)
app = modal.App("unlimited-svg-cad")
volume = modal.Volume.from_name(VOLUME_NAME, create_if_missing=True)


def _gpu(name: str):
    return {"L4": modal.gpu.L4(), "A10": modal.gpu.A10G(),
            "L40S": modal.gpu.L40S(), "A100-40GB": modal.gpu.A100(size="40GB"),
            "A100-80GB": modal.gpu.A100(size="80GB")}[name]


@app.function(image=image, gpu=modal.gpu.L4(), volumes={"/data": volume},
              timeout=1 * 3600, cpu=4, memory=32768)
def forward_smoke(config: str = "configs/lora_pilot.yaml", steps: int = 10,
                  samples: int = 8):
    """exp001: 10-step forward() smoke (runs/r001-pilot-smoke).
    Verifies the Trainer-style forward path on 8 samples and prints
    SMOKE_PASS/SMOKE_FAIL. Run this BEFORE any real training spend:
        modal run modal/app.py::forward_smoke
    Needs data/cadvg/pilot.jsonl on the Volume (see
    scripts/prepare_data.py); fails clearly if it is missing."""
    import subprocess, sys
    cmd = [sys.executable, "scripts/train_lora.py", "--config", config,
           "--smoke", "--smoke-steps", str(steps), "--smoke-samples", str(samples)]
    print("running:", " ".join(cmd))
    r = subprocess.run(cmd)
    volume.commit()
    raise SystemExit(r.returncode)


@app.function(image=image, gpu=modal.gpu.L4(), volumes={"/data": volume},
              timeout=4 * 3600, cpu=4, memory=32768)
def smoke(image_path: str):
    """1-image inference smoke: base model only, no training.
    Confirms the image, weights download and generate() work before
    any training spend."""
    import subprocess, sys
    print("smoke image:", image_path)
    r = subprocess.run([sys.executable, "scripts/eval_render.py",
                        "--adapter", "base", "--n", "1"],
                       capture_output=True, text=True)
    print(r.stdout, r.stderr)


@app.function(image=image, gpu=modal.gpu.L4(), volumes={"/data": volume},
              timeout=24 * 3600, cpu=4, memory=32768)
def train(config: str = "configs/lora_pilot.yaml", resume: str | None = None):
    """LoRA train. GPU is overridden per run by editing the decorator
    or by passing --gpu via `modal run` env — simplest is to edit the
    gpu= line to A100-40GB for the full run (see docs/MODAL_EVAL.md).
    The first gate is scripts/train_lora.py's forward-signature
    smoke test: do not launch a full run until it prints a
    decreasing loss on 10 steps."""
    import subprocess, sys
    cmd = [sys.executable, "scripts/train_lora.py", "--config", config]
    if resume:
        cmd += ["--resume", resume]
    print("running:", " ".join(cmd))
    r = subprocess.run(cmd)
    volume.commit()
    raise SystemExit(r.returncode)


@app.function(image=image, gpu=modal.gpu.L4(), volumes={"/data": volume},
              timeout=4 * 3600, cpu=4, memory=32768)
def evaluate(adapter: str, n: int = 100):
    import subprocess, sys
    r = subprocess.run([sys.executable, "scripts/eval_render.py",
                        "--adapter", adapter, "--n", str(n)])
    volume.commit()
    raise SystemExit(r.returncode)
