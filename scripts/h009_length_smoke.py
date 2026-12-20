#!/usr/bin/env python3
"""h009 (#35): length smoke — peak GPU memory and per-sample step time at max_seq_len
3072 (reference), 4096, 8192 on the 24 GB GPU.

Run from inside the verified bundle directory, bytecode off:
  python -B h009_length_smoke.py --bundle . --out /mnt/workspace/usvg-h009-probe/smoke
Each case runs in a fresh subprocess so a CUDA OOM in one case cannot poison another.

One case = base model + LoRA (r=16, alpha=32, dropout=0.05, h005 target set: attention
q/k/v/o + shared experts, routed experts asserted 0) in training mode, gradient checkpointing
(use_reentrant=False + input require grads + the exp001 inputs_embeds clone patch), bf16,
AdamW fused, batch 1 — the planned #35 training state. The batch is one real train-split
view whose target fills the budget (sequence length == max_seq_len). One optimizer step
processes one sample. Step 1 allocates the optimizer state; then `--repeats` timed steps are
measured and the peak counters are read from those steps.

Writes <out>/length_smoke.json with one entry per case:
  case / status (ok | oom | error) / seq_len / step_seconds / step_seconds_median /
  tokens_per_second / peak_allocated_gib / peak_reserved_gib / gpu / versions / error
"""
import argparse
import json
import statistics
import subprocess
import sys
import time
from pathlib import Path

CASES = (3072, 4096, 8192)


def _versions():
    import importlib.metadata
    out = {}
    for dist in ("torch", "transformers", "peft", "safetensors", "accelerate"):
        try:
            out[dist] = importlib.metadata.version(dist)
        except importlib.metadata.PackageNotFoundError:
            out[dist] = None
    return out


def _pick_item(bundle: Path, case: int) -> dict:
    rows = [json.loads(l) for l in (bundle / "length_smoke_items.jsonl").read_text(
        encoding="utf-8").splitlines() if l.strip()]
    for r in rows:
        if r.get("max_seq_len") == case:
            return r
    raise SystemExit(f"length_smoke_items.jsonl has no item for max_seq_len {case}")


def run_case(args) -> int:
    bundle = Path(args.bundle).resolve()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(bundle))
    import h009_modelscope_infer as base_infer  # noqa: E402
    base_infer.verify_bundle(bundle)           # before any bundle module is imported
    import torch  # noqa: E402
    import deploy_bestofn  # noqa: E402
    import h005_common  # noqa: E402
    import h009_probe_common as pc  # noqa: E402
    import train_lora  # noqa: E402
    from h007_modelscope_bench import _version  # noqa: E402
    for mod_name, filename in (("deploy_bestofn", "deploy_bestofn.py"),
                               ("train_lora", "train_lora.py"),
                               ("h005_common", "h005_common.py"),
                               ("h009_probe_common", "h009_probe_common.py"),
                               ("h009_modelscope_infer", "h009_modelscope_infer.py")):
        if Path(sys.modules[mod_name].__file__).resolve() != (bundle / filename).resolve():
            raise SystemExit(f"{mod_name} was imported from {sys.modules[mod_name].__file__}, "
                             f"not from the verified copy {bundle / filename}")
    if Path(__file__).resolve() != (bundle / "h009_length_smoke.py").resolve():
        raise SystemExit(f"entry script {Path(__file__).resolve()} is not the verified bundle copy")

    case = args.case
    result = {"case": case, "status": "error", "error": None, "seq_len": None,
              "step_seconds": [], "step_seconds_median": None, "tokens_per_second": None,
              "peak_allocated_gib": None, "peak_reserved_gib": None,
              "load_seconds": None, "gpu": None, "versions": _versions()}
    try:
        snapshot = base_infer.local_snapshot(args.snapshot)
        if snapshot is None:
            raise SystemExit("no ModelScope local snapshot found — K3: populate it first")
        work = pc.prepare_model_dir(snapshot, out / "model-work")
        print(f"case {case}: snapshot {snapshot}; patched sha {work['patched_model_sha256'][:16]}",
              flush=True)
        t_load = time.monotonic()
        model, tokenizer, model_path = deploy_bestofn.load_model(work["work_model_dir"], None)
        result["load_seconds"] = round(time.monotonic() - t_load, 2)
        result["gpu"] = torch.cuda.get_device_name(0)
        result["gpu_total_gib"] = round(torch.cuda.get_device_properties(0).total_memory / 2**30, 2)
        model.config.use_cache = False

        for name, parameter in model.named_parameters():
            if train_lora._is_vision(name):
                parameter.requires_grad = False
        linear_names = [n for n, m in model.named_modules() if isinstance(m, torch.nn.Linear)]
        targets = h005_common._select_lora_targets(linear_names, train_lora._is_vision)
        assert targets, "no LoRA targets found"
        assert not any(".mlp.experts." in n for n in targets), "routed expert in LoRA targets"
        assert any(".mlp.shared_experts." in n for n in targets), "shared expert missing"
        assert {n.rsplit(".", 1)[-1] for n in targets if ".self_attn." in n} == {
            "q_proj", "k_proj", "v_proj", "o_proj"}
        from peft import LoraConfig, get_peft_model
        model = get_peft_model(model, LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05,
                                                 bias="none", task_type="CAUSAL_LM",
                                                 target_modules=targets))
        model.gradient_checkpointing_enable(
            gradient_checkpointing_kwargs={"use_reentrant": False})
        model.enable_input_require_grads()
        model.train()
        trainable = [p for p in model.parameters() if p.requires_grad]
        result["trainable_params"] = sum(p.numel() for p in trainable)
        result["lora_targets"] = len(targets)

        item = _pick_item(bundle, case)
        from PIL import Image
        with Image.open(bundle / item["image"]) as im:
            image = im.copy()
        pc.patch_train_lora_image_fn()
        collator = train_lora.SvgCollator(tokenizer, max_len=case)
        batch = collator([{"image": image, "prompt": item["prompt"], "target": item["target"]}])
        seq_len = int(batch["input_ids"].shape[1])
        result["seq_len"] = seq_len
        result["target_tokens"] = int(item["tokens_view"])
        if collator.truncated:
            raise SystemExit(f"case {case}: smoke target was truncated by the collator")
        if seq_len > case:
            raise SystemExit(f"case {case}: built sequence {seq_len} exceeds max_seq_len")
        batch = pc.to_device(batch)
        optimizer = torch.optim.AdamW(trainable, lr=args.lr, fused=True)

        def step():
            optimizer.zero_grad(set_to_none=True)
            t0 = time.monotonic()
            out_ = model(**batch)
            loss = out_.loss
            loss.backward()
            optimizer.step()
            torch.cuda.synchronize()
            return time.monotonic() - t0, float(loss.detach())

        torch.cuda.synchronize()
        warm_dt, warm_loss = step()               # allocates the optimizer state
        torch.cuda.reset_peak_memory_stats()
        times, losses = [], []
        for _ in range(max(1, args.repeats)):
            dt, loss = step()
            times.append(round(dt, 3))
            losses.append(round(loss, 6))
        peak_alloc = torch.cuda.max_memory_allocated() / 2**30
        peak_res = torch.cuda.max_memory_reserved() / 2**30
        med = statistics.median(times)
        result.update(status="ok", step_seconds=times, losses=losses,
                      warmup_seconds=round(warm_dt, 3), step_seconds_median=round(med, 3),
                      tokens_per_second=round(seq_len / med, 2) if med > 0 else None,
                      peak_allocated_gib=round(peak_alloc, 3),
                      peak_reserved_gib=round(peak_res, 3))
    except Exception as exc:  # noqa: BLE001 — OOM is a reading, not a crash
        msg = f"{type(exc).__name__}: {exc}"
        result["error"] = msg[:400]
        if "out of memory" in str(exc).lower():
            result["status"] = "oom"
        print(f"case {case}: {result['status']} — {result['error']}", flush=True)
    out_file = out / f"case_{case}.json"
    out_file.write_text(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=1) + "\n",
                        encoding="utf-8")
    print("CASE_RESULT " + json.dumps(result, ensure_ascii=False, allow_nan=False), flush=True)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", default=".")
    ap.add_argument("--out", default="/mnt/workspace/usvg-h009-probe/smoke")
    ap.add_argument("--snapshot", default=None)
    ap.add_argument("--case", type=int, default=None, choices=CASES)
    ap.add_argument("--cases", default="3072,4096,8192")
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--subprocess-timeout", type=float, default=2400.0)
    args = ap.parse_args()
    if args.case is not None:
        return run_case(args)

    bundle = Path(args.bundle).resolve()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(bundle))
    import h009_modelscope_infer as base_infer  # noqa: E402
    base_infer.verify_bundle(bundle)
    cases = [int(c) for c in args.cases.split(",") if c.strip()]
    results = []
    for case in cases:
        cmd = [sys.executable, "-B", str(bundle / "h009_length_smoke.py"),
               "--bundle", str(bundle), "--out", str(out), "--case", str(case),
               "--repeats", str(args.repeats), "--lr", str(args.lr)]
        if args.snapshot:
            cmd += ["--snapshot", args.snapshot]
        t0 = time.monotonic()
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True,
                                  timeout=args.subprocess_timeout)
            res, stdout_tail = None, proc.stdout
            for line in reversed(proc.stdout.splitlines()):
                if line.startswith("CASE_RESULT "):
                    res = json.loads(line[len("CASE_RESULT "):])
                    break
            if res is None:
                res = {"case": case, "status": "error",
                       "error": f"rc={proc.returncode} stderr={proc.stderr[-400:]}"}
        except subprocess.TimeoutExpired:
            res = {"case": case, "status": "error", "error": "subprocess timeout"}
        res["wall_seconds"] = round(time.monotonic() - t0, 1)
        results.append(res)
        print(f"case {case}: {res['status']} "
              f"peak_alloc={res.get('peak_allocated_gib')} GiB "
              f"peak_reserved={res.get('peak_reserved_gib')} GiB "
              f"median={res.get('step_seconds_median')} s/step", flush=True)
    report = {"schema": "h009-length-smoke-v1",
              "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
              "repeats": args.repeats, "lr": args.lr,
              "cases": results}
    report_path = out / "length_smoke.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, allow_nan=False, indent=1) + "\n",
                           encoding="utf-8")
    print(f"-> {report_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
