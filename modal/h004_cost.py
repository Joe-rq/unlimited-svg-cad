"""h004 deployment-consistent bench on Modal L4 (HF serial path).

Runs scripts/h004_cost_bench.py on pilot 24 or confirm 36:
  base  : 1 greedy base + 8 samples (cost baseline)
  early : 4 -> 8 adaptive early stop (tau frozen); --eval-base adds a base
          run for the severe-regression reference (time reported separately)

Datasets are shipped into the image from `_tmp` (not part of the repo):
  pilot   -> fresh24.jsonl
  confirm -> confirm36.jsonl

Usage:
  modal run modal/h004_cost.py --dataset pilot --mode base
  modal run modal/h004_cost.py --dataset pilot --mode early --tau 0.93
  modal run modal/h004_cost.py --dataset confirm --mode early --tau 0.93 --eval-base

Results persist under /data/runs/h004/<dataset>/.
"""
import json
import subprocess
import sys
from pathlib import Path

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
    .add_local_file("_tmp/20261206-bestofn/fresh24.jsonl",
                    remote_path="/root/data/fresh24.jsonl")
    .add_local_file("_tmp/20261206-confirm36/confirm36.jsonl",
                    remote_path="/root/data/confirm36.jsonl")
)
app = modal.App("usvg-h004-cost")
volume = modal.Volume.from_name(VOLUME_NAME, create_if_missing=True)


@app.function(image=image, gpu="L4", volumes={"/data": volume},
              timeout=7200, cpu=4, memory=32768)
def bench(mode: str = "base", tau: float = 0.0, dataset: str = "pilot",
          parts: str = "", out_root: str = "/data/runs/h004",
          revision: str = HF_REVISION, eval_base: bool = False,
          max_minutes: float = 90.0, attempt: str = "final"):
    tau = float(tau)
    eval_base = str(eval_base).lower() in ("1", "true", "yes")
    import os
    env = os.environ.copy()
    env["HF_HOME"] = "/data/hf-cache"
    jsonl = f"/root/data/{'fresh24' if dataset == 'pilot' else 'confirm36'}.jsonl"
    out = f"{out_root}/{dataset}/{attempt}"
    cmd = [
        sys.executable, "scripts/h004_cost_bench.py",
        "--jsonl", jsonl,
        "--image-root", "/data/cadvg/images",
        "--parts", parts,
        "--report", f"{out}/{dataset}_{mode}_report.json",
        "--rows", f"{out}/{dataset}_{mode}_rows.jsonl",
        "--resume",
        "--mode", mode,
        "--model", "baidu/Unlimited-SVG",
        "--revision", revision,
        "--n", "8", "--max-seconds", "90",
        "--expected-parts", str(24 if dataset == "pilot" else 36),
    ]
    if mode == "early":
        if tau <= 0:
            raise SystemExit("--tau required for early mode")
        cmd += ["--tau", str(tau)]
        if eval_base:
            cmd.append("--eval-base")
    print("RUN", " ".join(cmd), flush=True)
    try:
        proc = subprocess.run(cmd, cwd="/root", env=env, text=True,
                              timeout=max_minutes * 60)
        code = proc.returncode
    except subprocess.TimeoutExpired:
        print(f"TIME LIMIT {max_minutes} min reached; partial rows kept",
              flush=True)
        volume.commit()
        raise SystemExit("cost bench timed out; partial rows kept")
    volume.commit()
    if code != 0:
        raise SystemExit(f"cost bench failed: exit {code}")


@app.local_entrypoint()
def main(dataset: str = "pilot", mode: str = "base", tau: float = 0.0,
         eval_base: bool = False, attempt: str = "final"):
    jsonl = ("_tmp/20261206-bestofn/fresh24.jsonl"
             if dataset == "pilot" else
             "_tmp/20261206-confirm36/confirm36.jsonl")
    rows = [json.loads(line) for line in Path(jsonl).read_text().splitlines()
            if line.strip()]
    parts = [Path(r["image"]).stem.split("_")[0] for r in rows]
    bench.remote(mode, tau, dataset, ",".join(parts),
                 eval_base=eval_base, attempt=attempt)
