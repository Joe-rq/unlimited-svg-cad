"""Modal app for h003 (pairwise training). Separate from the frozen h002 app."""
import modal

image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("libcairo2", "libpango-1.0-0")
    .pip_install_from_requirements("requirements.txt")
    .add_local_dir(".", remote_path="/root",
                   ignore=["data", "resources", ".git", "__pycache__",
                           "*.png", "*.svg", ".modal.toml", ".env",
                           "_build", "_tmp", "_archive"])
)
app = modal.App("unlimited-svg-h003")
volume = modal.Volume.from_name("unlimited-svg-cad", create_if_missing=True)


@app.function(image=image, gpu="L4", volumes={"/data": volume},
              timeout=4 * 3600, cpu=4, memory=32768)
def pair_smoke(steps: int = 20):
    """Exploratory pairwise smoke (not a registered run; no freeze gate)."""
    import subprocess, sys
    cmd = [sys.executable, "scripts/train_pair_lora.py",
           "--config", "configs/lora_h003_pair.yaml",
           "--steps", str(steps),
           "--output-dir", "/data/runs/h003-pair-smoke"]
    print("running:", " ".join(cmd))
    r = subprocess.run(cmd)
    volume.commit()
    raise SystemExit(r.returncode)
