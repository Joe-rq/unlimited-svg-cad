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
    # Modal 1.x `modal run` uploads only app.py itself; without this the
    # container has no scripts/ or configs/ and forward_smoke dies with
    # "can't open file '/root/scripts/train_lora.py'". Mount the project
    # tree (code only) at /root so functions run from the project root.
    # copy=False (default): mounted at container startup, not baked in.
    # NOTE: "runs" is deliberately NOT ignored — forward_smoke runs
    # runs/r001-pilot-smoke/check.sh from the mounted tree.
    .add_local_dir(".", remote_path="/root",
                   ignore=["data", "resources", ".git",
                           "__pycache__", "*.png", "*.svg",
                           ".modal.toml", ".env", "_build", "_tmp",
                           "_archive"])
)
app = modal.App("unlimited-svg-cad")
volume = modal.Volume.from_name(VOLUME_NAME, create_if_missing=True)


def _gpu(name: str):
    # Modal 1.6.4 dropped the modal.gpu.* class API; gpu is now a plain
    # string ("L4", "A100-40GB", ...). Kept as a helper so the train()
    # docstring's "edit the gpu= line" workflow still has one place to edit.
    return {"L4": "L4", "A10": "A10G",
            "L40S": "L40S", "A100-40GB": "A100-40GB",
            "A100-80GB": "A100-80GB"}[name]


@app.function(image=image, gpu="L4", volumes={"/data": volume},
              timeout=1 * 3600, cpu=4, memory=32768)
def forward_smoke():
    """exp001: 10-step forward() smoke (runs/r001-pilot-smoke) — the
    REGISTERED run. No arguments: 10 steps, 8 samples, r=16 and
    configs/lora_pilot_modal.yaml are pinned by the h001 prereg, so
    this function takes none of them. Any run with different parameters
    is exploratory by definition and needs a different entry point.
        modal run modal/app.py::forward_smoke
    Needs data/cadvg/pilot.jsonl on the Volume (see
    scripts/prepare_data.py); fails clearly if it is missing.

    The verdict chain runs INSIDE this function: train_lora.py --smoke
    writes adapter + smoke_report.json + smoke.log under
    /data/runs/r001-pilot-smoke/attempt-NN/ (a fresh attempt directory
    per try, so no attempt overwrites another), then verify_smoke.py
    (7 hard constraints) and check.sh (negative patterns) both run
    against those artifacts. All three must pass; any one failing
    fails the whole run."""
    import os, re, subprocess, sys, hashlib
    from pathlib import Path
    base = "/data/runs/r001-pilot-smoke"
    os.makedirs(base, exist_ok=True)
    # --- retry gate: begin ---
    # (fixtures in scripts/verify_gate.py exec this exact block.)
    nums = [int(m.group(1)) for d in os.listdir(base)
            if (m := re.match(r"attempt-(\d+)$", d))]
    # Single-attempt (scope narrowed 2026-12-01): the prereg caps
    # registered verification at 1 attempt total; the entry point
    # enforces it (a 2nd call exits without running). The old retry
    # classification block was removed with the narrowing; re-adding
    # a retry decision needs a re-review.
    if max(nums, default=0) >= 1:
        print("attempt cap reached: 1 registered attempt already exists; "
              "a 2nd needs a new version (new prereg, re-review, re-freeze)")
        raise SystemExit(2)
    # (Single-attempt: no retry classification. The old block was
    # removed 2026-12-01 when the scope narrowed to one attempt.
    # Re-adding a retry decision needs a re-review.)
    # --- retry gate: end ---
    n = max(nums, default=0) + 1
    while True:
        attempt = f"attempt-{n:02d}"
        out_dir = f"{base}/{attempt}"
        try:
            os.makedirs(out_dir)
            break
        except FileExistsError:
            n += 1
            if n > 1:
                print("attempt cap reached: 1 registered attempt already exists; "
                      "a 2nd needs a new version (new prereg, re-review, re-freeze)")
                raise SystemExit(2)
    # Commit the empty attempt dir immediately: if the container is
    # preempted mid-run, the attempt still exists durably and counts
    # toward the cap (otherwise a preempted attempt could be silently
    # retried without limit).
    volume.commit()
    # Identity of the mounted code, printed BEFORE training so the log
    # itself shows what ran (Modal mounts the live worktree, not the
    # frozen commit; the report's code_sha256 is the same hashes).
    for rel in ("scripts/train_lora.py", "modal/app.py",
                "scripts/verify_smoke.py", "runs/r001-pilot-smoke/check.sh",
                "runs/r001-pilot-smoke/standard.md",
                "runs/r001-pilot-smoke/negatives.md",
                "configs/lora_pilot_modal.yaml"):
        p = Path(rel)
        h = hashlib.sha256(p.read_bytes()).hexdigest()[:16] if p.is_file() else "MISSING"
        print(f"mounted code {rel}: {h}")
    log_path = f"{out_dir}/smoke.log"
    report_path = f"{out_dir}/smoke_report.json"
    adapter_dir = f"{out_dir}/adapter"
    print(f"attempt: {attempt}")
    with open(log_path, "w") as logf:
        r = subprocess.run(
            [sys.executable, "scripts/train_lora.py", "--config",
             "configs/lora_pilot_modal.yaml",
             "--smoke", "--smoke-steps", "10",
             "--smoke-samples", "8",
             "--output-dir", out_dir],
            stdout=logf, stderr=subprocess.STDOUT)
        print("train exit:", r.returncode, flush=True)
    # Round 8 (P0-2a): commit right after train so smoke.log is durable
    # before verify/check run — if preempted after train, the gate can
    # still see a loss SMOKE_FAIL and refuse a retry.
    volume.commit()
    # verify + check run against the same artifacts (log/report/adapter).
    # Their full output is persisted (verify.log / check.log) so the
    # verdict can be replayed independently of this function's stdout.
    v = subprocess.run([sys.executable, "scripts/verify_smoke.py",
                        "--log", log_path, "--report", report_path,
                        "--adapter-dir", adapter_dir, "--steps", "10"],
                       capture_output=True, text=True)
    Path(f"{out_dir}/verify.log").write_text(v.stdout + v.stderr)
    print("verify exit:", v.returncode, flush=True)
    c = subprocess.run(["bash", "runs/r001-pilot-smoke/check.sh", log_path],
                       capture_output=True, text=True)
    Path(f"{out_dir}/check.log").write_text(c.stdout + c.stderr)
    print("check exit:", c.returncode, flush=True)
    volume.commit()
    raise SystemExit(0 if (r.returncode == 0 and v.returncode == 0
                           and c.returncode == 0) else 1)


@app.function(image=image, gpu="L4", volumes={"/data": volume},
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


@app.function(image=image, gpu="L4", volumes={"/data": volume},
              timeout=24 * 3600, cpu=4, memory=32768)
def train(config: str = "configs/lora_pilot_modal.yaml", resume: str | None = None):
    """LoRA train. GPU is overridden per run by editing the decorator
    or by passing --gpu via `modal run` env — simplest is to edit the
    gpu= line to A100-40GB for the full run (see docs/MODAL_EVAL.md).
    The first gate is scripts/train_lora.py's forward-signature
    smoke test: do not launch a full run until it prints a
    decreasing loss on 10 steps.

    Checkpoints go under /data/runs/pilot (the Volume) so
    volume.commit() persists them across preemption; --resume paths
    are Volume paths too (e.g. /data/runs/pilot)."""
    import subprocess, sys
    cmd = [sys.executable, "scripts/train_lora.py", "--config", config,
           "--output-dir", "/data/runs/pilot"]
    if resume:
        cmd += ["--resume", resume]
    print("running:", " ".join(cmd))
    r = subprocess.run(cmd)
    volume.commit()
    raise SystemExit(r.returncode)


@app.function(image=image, gpu="L4", volumes={"/data": volume},
              timeout=4 * 3600, cpu=4, memory=32768)
def evaluate(adapter: str, n: int = 100):
    import subprocess, sys
    r = subprocess.run([sys.executable, "scripts/eval_render.py",
                        "--adapter", adapter, "--n", str(n)])
    volume.commit()
    raise SystemExit(r.returncode)
