"""h006 Phase 2: OOD blind evaluation on 20 open-source Voron drawings.

Base model generation (HF path, same as eval_render) on the prepared OOD
PNGs, scored against the pdftocairo GT SVGs (line_f1, 512px/2px).
Generated SVGs are returned inline so the local side can run the vector
metrics and the text-editability check.

Usage (from the project root, Modal logged in):
    modal run modal/h006_ood_eval.py

Budget: one L4 for roughly 15 minutes (~$0.2), inside the approved $1.
"""
import json
import time
from pathlib import Path

import modal

VOLUME_NAME = "unlimited-svg-cad"

image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("libcairo2", "libpango-1.0-0")
    .pip_install_from_requirements("requirements.txt")
    .add_local_dir(".", remote_path="/root",
                   ignore=["data", "resources", ".git",
                           "__pycache__", "*.png", "*.svg",
                           ".modal.toml", ".env", "_build", "_tmp",
                           "_archive"])
    .add_local_dir("_tmp/20261209-issue18/ood", remote_path="/root/ood")
)
app = modal.App("unlimited-svg-cad")
volume = modal.Volume.from_name(VOLUME_NAME, create_if_missing=True)


@app.function(image=image, gpu="L4", volumes={"/data": volume},
              timeout=1800, cpu=4, memory=32768)
def eval_ood() -> dict:
    import signal
    import sys
    sys.path.insert(0, "/root/scripts")
    import eval_render
    from eval_render import (BASE_MODEL, BASE_MODEL_REVISION, generate_svg,
                             load_model, score_one)

    # deployment口径: deploy_bestofn's 12k cap; 30k greedy on CAD-heavy
    # OOD drawings can stall for many minutes per image
    eval_render.MAX_NEW_TOKENS = 12000
    PER_ITEM_TIMEOUT = 240  # seconds; a stalled item is recorded, not fatal

    ood = Path("/root/ood")
    pngs = sorted((ood / "png").glob("*.png"))
    if not pngs:
        raise SystemExit("no OOD pngs found")
    model, tokenizer, _ = load_model("base", BASE_MODEL,
                                     BASE_MODEL_REVISION)
    rows = []
    gen_svgs = {}

    class _Timeout(Exception):
        pass

    def _on_alarm(signum, frame):
        raise _Timeout()

    old_alarm = signal.signal(signal.SIGALRM, _on_alarm)
    for png in pngs:
        stem = png.stem
        t0 = time.time()
        timed_out = False
        try:
            signal.alarm(PER_ITEM_TIMEOUT)
            gen = generate_svg(model, tokenizer, png)
        except _Timeout:
            gen = None
            timed_out = True
        finally:
            signal.alarm(0)
        gt = (ood / "svg" / f"{stem}.svg").read_text(encoding="utf-8")
        scored = score_one(gen, gt, 512, 2.0, 200)
        scored["part"] = stem
        scored["seconds"] = round(time.time() - t0, 1)
        scored["timed_out"] = timed_out
        if gen:
            gen_svgs[stem] = gen
        rows.append(scored)
        print(f"[{len(rows)}/{len(pngs)}] {stem}: "
              f"renderable={scored['renderable']} "
              f"line_f1={scored['line_f1']} {scored['seconds']}s"
              f"{' TIMEOUT' if timed_out else ''}",
              flush=True)
    signal.signal(signal.SIGALRM, old_alarm)
    out_dir = Path("/data/runs/h006-ood") / f"attempt-{int(time.time())}"
    out_dir.mkdir(parents=True, exist_ok=True)
    report = {"n": len(rows), "rows": rows,
              "base_model": BASE_MODEL,
              "base_model_revision": BASE_MODEL_REVISION}
    (out_dir / "report.json").write_text(json.dumps(report, indent=2),
                                         encoding="utf-8")
    volume.commit()
    return {"out_dir": str(out_dir), "rows": rows,
            "gen_svgs": gen_svgs}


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
    (out / "report.json").write_text(json.dumps(report, indent=2),
                                     ensure_ascii=False)
    ok = [r for r in result["rows"] if r.get("renderable")]
    f1s = [r["line_f1"] for r in ok if r.get("line_f1") is not None]
    print(json.dumps({
        "n": len(result["rows"]), "renderable": len(ok),
        "line_f1_renderable_mean":
            round(sum(f1s) / len(f1s), 4) if f1s else None,
        "out_dir": str(out)}))
