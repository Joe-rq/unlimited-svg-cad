#!/usr/bin/env python3
"""h005: paired HF N=1 evaluation on the frozen confirm 36 split."""
import argparse
import gc
import hashlib
import json
import random
import sys
import time
from pathlib import Path

import modal

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from h005_common import mechanical_gate, paired_statistics  # noqa: E402

VOLUME_NAME = "unlimited-svg-cad"
BASE_MODEL = "baidu/Unlimited-SVG"
BASE_MODEL_REVISION = "b639846504cd82058351bd2db65da17c4a848b6c"
PROTOCOL = "hf-greedy-30000_512px_2px_ink200_v1"

image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("libcairo2", "libpango-1.0-0")
    .pip_install_from_requirements("requirements.txt")
    .add_local_dir(".", remote_path="/root",
                   ignore=["data", "resources", ".git",
                           "__pycache__", "*.png", "*.svg",
                           ".modal.toml", ".env", "_build", "_tmp",
                           "_archive"])
    .add_local_file("_tmp/20261206-confirm36/confirm36.jsonl",
                    remote_path="/root/data/confirm36.jsonl")
)
app = modal.App("usvg-h005-eval")
volume = modal.Volume.from_name(VOLUME_NAME, create_if_missing=True)


def _sha_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _adapter_sha(adapter_dir):
    digest = hashlib.sha256()
    for name in ("adapter_model.safetensors", "adapter_config.json"):
        path = Path(adapter_dir) / name
        digest.update(name.encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()


def _read_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines()
            if line.strip()]


@app.function(image=image, gpu="L4", volumes={"/data": volume},
              timeout=21600, cpu=4, memory=32768)
def evaluate(adapter, data="data/confirm36.jsonl", n=36,
             out="/data/runs/h005-eval-1000/eval_report.json",
             image_root="/data/cadvg"):
    import torch
    from scipy.stats import wilcoxon

    sys.path.insert(0, "/root/scripts")
    from eval_render import generate_svg, load_model, score_one
    from eval_vector_metrics import metrics_for_svg

    out_path = Path(out)
    if not out_path.is_relative_to("/data"):
        raise SystemExit("h005_eval: output must be on the /data Volume")
    out_dir = out_path.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    data_path = Path(data)
    rows = _read_jsonl(data_path)[:n]
    if not rows or len(rows) != n:
        raise SystemExit(f"h005_eval: requested {n} rows, found {len(rows)}")
    if len({Path(row["image"]).stem for row in rows}) != n:
        raise SystemExit("h005_eval: duplicate confirm part ids")

    adapter_dir = Path(adapter)
    binding_path = adapter_dir / "binding.json"
    if not binding_path.is_file():
        raise SystemExit(f"h005_eval: missing adapter binding: {binding_path}")
    binding = json.loads(binding_path.read_text())
    adapter_sha256 = _adapter_sha(adapter_dir)
    if binding.get("adapter_sha256") != adapter_sha256:
        raise SystemExit("h005_eval: adapter hash differs from training binding")
    if binding.get("base_model") != BASE_MODEL or \
            binding.get("base_model_revision") != BASE_MODEL_REVISION:
        raise SystemExit("h005_eval: adapter base model/revision mismatch")
    if binding.get("routed_expert_target_count") != 0 or any(
            ".mlp.experts." in name for name in binding.get("target_modules", [])):
        raise SystemExit("h005_eval: routed-expert adapter is not registrable")
    train_data_path = Path(binding.get("data", ""))
    if not train_data_path.is_file() or \
            _sha_file(train_data_path) != binding.get("data_sha256"):
        raise SystemExit("h005_eval: training data missing or hash mismatch")

    smoke_path = Path(binding.get("smoke_report", ""))
    loss_path = Path(binding.get("loss_report", ""))
    smoke = json.loads(smoke_path.read_text()) if smoke_path.is_file() else None
    loss = json.loads(loss_path.read_text()) if loss_path.is_file() else None
    smoke_ok = bool(smoke and smoke.get("pre", {}).get("guard_pass")
                    and smoke.get("post", {}).get("guard_pass"))
    loss_ok = bool(loss and loss.get("finite") and loss.get("decreased")
                   and not loss.get("stopped_by_guard"))

    def run_arm(label, model, tokenizer, signature):
        arm_path = out_dir / f"{label}_rows.jsonl"
        gen_dir = out_dir / f"gen_{label}"
        gen_dir.mkdir(parents=True, exist_ok=True)
        terminal = {}
        if arm_path.exists():
            for rec in _read_jsonl(arm_path):
                if rec.get("status") in ("ok", "unrenderable") and \
                        rec.get("signature") == signature:
                    terminal[rec["part"]] = rec
        results = []
        for row in rows:
            part = Path(row["image"]).stem
            image_path = Path(image_root) / row["image"]
            if not image_path.is_file():
                rec = {"part": part, "status": "missing_data",
                       "signature": signature}
                results.append(rec)
                continue
            image_sha256 = _sha_file(image_path)
            target_sha256 = _sha_text(row["target"])
            old = terminal.get(part)
            if old and old.get("image_sha256") == image_sha256 and \
                    old.get("target_sha256") == target_sha256:
                results.append(old)
                print(f"{label} {part}: resumed", flush=True)
                continue
            started = time.monotonic()
            gen, error = None, None
            for attempt in range(2):
                try:
                    gen = generate_svg(model, tokenizer, image_path)
                    error = None
                    break
                except Exception as exc:
                    error = f"{type(exc).__name__}: {exc}"
                    print(f"{label} {part}: attempt {attempt + 1} failed: "
                          f"{error}", flush=True)
            rec = {"part": part, "image": row["image"],
                   "image_sha256": image_sha256,
                   "target_sha256": target_sha256,
                   "signature": signature,
                   "seconds": round(time.monotonic() - started, 3),
                   "error": error,
                   "gen_sha256": _sha_text(gen) if gen else None}
            if gen:
                (gen_dir / f"{part}.svg").write_text(gen)
            try:
                scored = score_one(gen, row["target"], 512, 2.0, 200)
                rec.update(scored)
                rec["status"] = "ok" if gen and error is None else \
                    "unrenderable" if gen is None and error is None else "uncertain"
            except Exception as exc:
                rec.update({"status": "uncertain", "renderable": False,
                            "line_f1": None,
                            "error": f"score: {type(exc).__name__}: {exc}"})
            rec.update({"vector_ok": False, "dup_seg_len_ratio": None,
                        "node_redundancy": None})
            if gen:
                try:
                    vector = metrics_for_svg(gen)
                    rec.update({"vector_ok": vector["vector_ok"],
                                "dup_seg_len_ratio": vector["dup_seg_len_ratio"],
                                "node_redundancy": vector["node_redundancy"]})
                except Exception:
                    pass
            results.append(rec)
            with arm_path.open("a") as handle:
                handle.write(json.dumps(rec, ensure_ascii=False) + "\n")
            volume.commit()
            print(f"{label} {part}: status={rec['status']} "
                  f"renderable={rec.get('renderable')} "
                  f"f1={rec.get('line_f1')}", flush=True)
        return results

    base_model, base_tokenizer, _ = load_model(
        "base", BASE_MODEL, BASE_MODEL_REVISION)
    base_rows = run_arm("base", base_model, base_tokenizer, PROTOCOL)
    del base_model, base_tokenizer
    gc.collect()
    torch.cuda.empty_cache()

    rft_model, rft_tokenizer, _ = load_model(
        str(adapter_dir), BASE_MODEL, BASE_MODEL_REVISION)
    lora_names = [name for name, _ in rft_model.named_parameters()
                  if "lora_" in name]
    if not lora_names or any(".mlp.experts." in name for name in lora_names):
        raise SystemExit("h005_eval: loaded adapter failed LoRA path assertion")
    rft_rows = run_arm("rft", rft_model, rft_tokenizer,
                       f"{PROTOCOL}:adapter-{adapter_sha256}")
    del rft_model, rft_tokenizer
    gc.collect()
    torch.cuda.empty_cache()

    retest_model, retest_tokenizer, _ = load_model(
        "base", BASE_MODEL, BASE_MODEL_REVISION)
    retest_rows = run_arm("base_retest", retest_model, retest_tokenizer,
                          PROTOCOL)
    del retest_model, retest_tokenizer
    gc.collect()
    torch.cuda.empty_cache()

    def f1(rec):
        value = rec.get("line_f1")
        return float(value) if value is not None else 0.0

    base_f1 = [f1(rec) for rec in base_rows]
    rft_f1 = [f1(rec) for rec in rft_rows]
    stats = paired_statistics(base_f1, rft_f1, n_boot=10000, seed=42)
    stats["rft_renderable_rate"] = sum(
        bool(rec.get("renderable")) for rec in rft_rows) / n
    stats["base_renderable_rate"] = sum(
        bool(rec.get("renderable")) for rec in base_rows) / n
    differences = [r - b for b, r in zip(base_f1, rft_f1)]
    stats["wilcoxon_p"] = float(wilcoxon(
        rft_f1, base_f1, zero_method="wilcox", alternative="greater"
    ).pvalue) if any(d != 0 for d in differences) else 1.0

    retest_mismatches = [base["part"] for base, retest in
                         zip(base_rows, retest_rows)
                         if base.get("gen_sha256") != retest.get("gen_sha256")
                         or base.get("status") != retest.get("status")]
    incomplete = [rec["part"] for arm in (base_rows, rft_rows, retest_rows)
                  for rec in arm if rec.get("status") not in ("ok", "unrenderable")]
    integrity = (n == 36 and not retest_mismatches and not incomplete
                 and smoke_ok and loss_ok)

    def dup_values(arm):
        return [rec["dup_seg_len_ratio"] for rec in arm
                if rec.get("vector_ok") and rec.get("dup_seg_len_ratio") is not None]

    base_dup, rft_dup = dup_values(base_rows), dup_values(rft_rows)
    dup_summary = {
        "base_measurable": len(base_dup), "rft_measurable": len(rft_dup),
        "base_unmeasurable": n - len(base_dup),
        "rft_unmeasurable": n - len(rft_dup),
        "base_mean": sum(base_dup) / len(base_dup) if base_dup else None,
        "rft_mean": sum(rft_dup) / len(rft_dup) if rft_dup else None,
    }
    gate = mechanical_gate(stats, stats["rft_renderable_rate"], integrity, n)
    review_indices = sorted(random.Random(42).sample(range(n), (n + 9) // 10))
    report = {
        "protocol": PROTOCOL,
        "data": str(data_path), "data_sha256": _sha_file(data_path),
        "adapter": str(adapter_dir), "adapter_sha256": adapter_sha256,
        "adapter_binding": binding,
        "n": n,
        "summary": stats,
        "dup_summary": dup_summary,
        "base_retest_exact": not retest_mismatches,
        "base_retest_mismatches": retest_mismatches,
        "incomplete_parts": incomplete,
        "smoke_ok": smoke_ok, "loss_ok": loss_ok,
        "integrity": integrity,
        "mechanical_gate": gate,
        "manual_review": {
            "status": "pending_human",
            "parts": [rows[i]["image"] for i in review_indices],
            "sampling": "ceil(n/10), random.Random(42), sorted indices",
        },
        "rows": [{"part": base["part"], "base": base, "rft": rft,
                  "base_retest": retest,
                  "paired_f1_diff": r - b}
                 for base, rft, retest, b, r in
                 zip(base_rows, rft_rows, retest_rows, base_f1, rft_f1)],
    }
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False))
    volume.commit()
    return {"out": str(out_path), "n": n, "integrity": integrity,
            "mechanical_verdict": gate["verdict"],
            "renderable_rate": stats["rft_renderable_rate"],
            "line_f1_all_mean": stats["rft_f1_mean"],
            "base_f1_all_mean": stats["base_f1_mean"],
            "wins": stats["wins"], "losses": stats["losses"],
            "ties": stats["ties"], "sign_p": stats["sign_p"],
            "severe_degradation": stats["severe_degradation"],
            "manual_review": "pending_human"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--adapter", required=True)
    parser.add_argument("--data", default="data/confirm36.jsonl")
    parser.add_argument("--n", type=int, default=36)
    parser.add_argument("--out", default="/data/runs/h005-eval-1000/eval_report.json")
    parser.add_argument("--image-root", default="/data/cadvg")
    args = parser.parse_args()
    result = evaluate.remote(adapter=args.adapter, data=args.data, n=args.n,
                             out=args.out, image_root=args.image_root)
    print(json.dumps(result))
