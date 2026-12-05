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


@app.function(image=image, volumes={"/data": volume},
              timeout=2 * 3600, cpu=4, memory=16384)
def recompute_baseline_f1():
    """Freeze-checklist step 1: re-score the frozen full-50 baseline
    generations with the official cairosvg pipeline (CPU only, no model)."""
    import subprocess, sys
    cmd = [sys.executable, "scripts/eval_render.py", "--adapter", "base",
           "--score-only", "--data", "data/cadvg/heldout.jsonl",
           "--gen-dir", "/data/runs/h002-baseline/base-for6faoe/gen",
           "--out", "/data/runs/h002-baseline/recompute/eval_report.json"]
    print("running:", " ".join(cmd))
    r = subprocess.run(cmd)
    volume.commit()
    raise SystemExit(r.returncode)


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
def train(config: str = "configs/lora_pilot_modal.yaml", resume: str | None = None,
          manifest_sha: str = ""):
    """LoRA train. GPU is overridden per run by editing the decorator
    or by passing --gpu via `modal run` env — simplest is to edit the
    gpu= line to A100-40GB for the full run (see docs/MODAL_EVAL.md).
    The first gate is scripts/train_lora.py's forward-signature
    smoke test: do not launch a full run until it prints a
    decreasing loss on 10 steps.

    Checkpoints go under /data/<output_dir from config> (the Volume) so
    volume.commit() persists them across preemption; --resume paths
    are Volume paths too (e.g. /data/runs/pilot).
    Single-attempt guard: if the config's final checkpoint already
    exists and --resume was not given, refuse to overwrite it."""
    import subprocess, sys
    import yaml
    from pathlib import Path
    if Path(config).name != "lora_h002_finetune.yaml":
        raise SystemExit(f"registered train requires the frozen config "
                         f"configs/lora_h002_finetune.yaml, got {config}")
    cfg = yaml.safe_load(Path(config).read_text())
    out = "/data/" + cfg.get("output_dir", "runs/pilot")
    max_steps = cfg.get("max_steps", -1)
    # Single-attempt gate: the registered run gets ONE launch. A marker is
    # written on first launch, so an early failure cannot be "retried from
    # zero" as if it were the registered attempt; only --resume continues
    # the same run (prereg: single registered run).
    attempt = Path(out, ".registered_attempt.json")
    if not resume:
        if attempt.exists():
            raise SystemExit(
                f"single-attempt gate: {attempt} exists -> this registered "
                "run was already launched. Continue it with --resume, or "
                "declare a NEW exploration run under a different output_dir.")
        if max_steps and max_steps > 0 and \
                Path(out, f"checkpoint-{max_steps}").exists():
            raise SystemExit(f"registered run already completed "
                             f"({out}/checkpoint-{max_steps} exists).")
        attempt.parent.mkdir(parents=True, exist_ok=True)
        attempt_id = __import__("uuid").uuid4().hex
        attempt.write_text(__import__("json").dumps(
            {"config": config, "max_steps": max_steps, "attempt_id": attempt_id,
             "started": __import__("time").strftime(
                 "%Y-%m-%dT%H:%M:%SZ", __import__("time").gmtime())}))
        volume.commit()  # persist the attempt marker before any work
    if resume:
        marker = Path(out, ".registered_attempt.json")
        if not marker.exists():
            raise SystemExit("resume without a registered attempt marker")
        attempt_id = __import__("json").loads(marker.read_text())["attempt_id"]
    cmd = [sys.executable, "scripts/train_lora.py", "--config", config,
           "--output-dir", out, "--attempt-id", attempt_id]
    # Runtime freeze check: the registered run must use exactly the frozen files.
    import os
    env = dict(os.environ, H002_MANIFEST_SHA=manifest_sha)
    v = subprocess.run([sys.executable, "scripts/h002_verify_freeze.py"], env=env)
    if v.returncode != 0:
        raise SystemExit("freeze verification failed — refusing to train")
    if resume:
        cmd += ["--resume", resume]
    print("running:", " ".join(cmd))
    r = subprocess.run(cmd)
    volume.commit()
    raise SystemExit(r.returncode)


@app.function(image=image, gpu="L4", volumes={"/data": volume},
              timeout=4 * 3600, cpu=4, memory=32768)
def evaluate(adapter: str, n: int = 100, allow_rerun: bool = False,
             resume: bool = False, manifest_sha: str = ""):
    """Registered evaluation gets ONE generation attempt per arm.

    allow_rerun is for exploration only; a registered verdict must come
    from the first attempt's artifacts (re-scoring the same artifacts with
    --score-only does not count as a new attempt)."""
    import subprocess, sys
    from pathlib import Path
    import hashlib
    if adapter == "base":
        slug, ahash = "base", "base"
    else:
        h = hashlib.sha256()
        for name in ("adapter_model.safetensors", "adapter_config.json"):
            f = Path(adapter, name)
            if f.is_file():
                h.update(name.encode()); h.update(f.read_bytes())
        slug, ahash = adapter.replace("/", "_").strip("_"), h.hexdigest()[:16]
    marker = Path("/data/runs/attempts", f"eval-{slug}-{ahash}-n{n}.json")
    if marker.exists() and not (allow_rerun or resume):
        raise SystemExit(
            f"single-attempt gate: {marker} exists -> this evaluation was "
            "already launched. Resume it with resume=True (same attempt id), "
            "or pass allow_rerun=True and declare the result exploratory.")
    marker.parent.mkdir(parents=True, exist_ok=True)
    if resume and marker.exists():
        attempt_id = __import__("json").loads(marker.read_text()).get("attempt_id")
        if not attempt_id:
            raise SystemExit("resume requested but marker has no attempt_id")
    else:
        attempt_id = __import__("uuid").uuid4().hex
        marker.write_text(__import__("json").dumps(
            {"attempt_id": attempt_id, "registered": not allow_rerun}))
    volume.commit()  # persist the attempt marker before any work: a preemption
    # must not leave a "rerun" window (review round 6).
    import os
    env = dict(os.environ, H002_MANIFEST_SHA=manifest_sha)
    v = subprocess.run([sys.executable, "scripts/h002_verify_freeze.py"], env=env)
    if v.returncode != 0:
        raise SystemExit("freeze verification failed — refusing to evaluate")
    cmd = [sys.executable, "scripts/eval_render.py",
           "--adapter", adapter, "--n", str(n),
           "--attempt-id", attempt_id]
    if not allow_rerun:
        cmd += ["--registered"]
    r = subprocess.run(cmd)
    volume.commit()
    raise SystemExit(r.returncode)
