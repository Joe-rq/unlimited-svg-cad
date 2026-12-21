#!/usr/bin/env python3
"""h009 (#35): LoRA SFT probe on the frozen train-split single-view subset (ModelScope A10).

Run on the 24 GB ModelScope GPU from inside the verified bundle directory, bytecode off:
  python -B h009_train_probe.py --bundle . --out /mnt/workspace/usvg-h009-probe/train-out
  (short pre-flight: add --max-steps 2 and a fresh --out)

Protocol (frozen in research/h009-dimensioned-svg/prereg.md):
  base = ModelScope local snapshot (work copy with the exp001 inputs_embeds clone patch;
         the snapshot itself is never written)
  LoRA r=16 alpha=32 dropout=0.05 on h005 targets (attention q/k/v/o + shared experts;
         routed experts asserted 0); vision frozen; bf16; gradient checkpointing
         (use_reentrant=False); AdamW fused; seed 42; batch 1 x grad_accum 8; 1 epoch
  length: every training row must fit max_seq_len (loud fail, no truncation)
  stopping: a non-finite loss of any microbatch raises BEFORE its backward / optimizer step:
            the run fails, no adapter/binding is written, loss_report/summary record the failure
            (a failed run cannot pass the report's training-identity checks -> uncertain).
            There is no plateau early stop and no --resume: the registered run is one fresh
            125-step attempt (seed set before model/LoRA initialization).
  outputs under --out: heartbeat.json, length_report.json, loss_report.json, train/ (Trainer),
            adapter/ (adapter_model.safetensors, adapter_config.json, binding.json), pid, run.lock
"""
import argparse
import gc
import hashlib
import json
import math
import os
import statistics
import sys
import time
import uuid
from pathlib import Path

HEAVY_IMPORTS = ("deploy_bestofn", "train_lora", "h005_common", "h009_probe_common",
                 "h009_modelscope_infer")


def _adapter_sha(adapter_dir: Path) -> str:
    digest = hashlib.sha256()
    for name in ("adapter_model.safetensors", "adapter_config.json"):
        digest.update(name.encode("utf-8"))
        digest.update((adapter_dir / name).read_bytes())
    return digest.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", default=".")
    ap.add_argument("--out", default="/mnt/workspace/usvg-h009-probe/train-out")
    ap.add_argument("--snapshot", default=None)
    ap.add_argument("--max-steps", type=int, default=None,
                    help="override config max_steps (pre-flight smoke only; use a fresh --out)")
    ap.add_argument("--attempt-id", default=None)
    args = ap.parse_args()

    bundle = Path(args.bundle).resolve()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(bundle))
    import h009_probe_common as pc  # noqa: E402
    pc.verify_bundle_files(bundle)             # before any bundle module is imported
    import h009_modelscope_infer as base_infer  # noqa: E402
    import torch  # noqa: E402
    import deploy_bestofn  # noqa: E402
    import h005_common  # noqa: E402
    import train_lora  # noqa: E402
    from transformers import (Trainer, TrainerCallback, TrainingArguments,  # noqa: E402
                              set_seed)
    from peft import LoraConfig, get_peft_model  # noqa: E402

    for mod_name in HEAVY_IMPORTS:
        filename = mod_name + ".py"
        if Path(sys.modules[mod_name].__file__).resolve() != (bundle / filename).resolve():
            raise SystemExit(f"{mod_name} was imported from {sys.modules[mod_name].__file__}, "
                             f"not from the verified copy {bundle / filename}")
    if Path(__file__).resolve() != (bundle / "h009_train_probe.py").resolve():
        raise SystemExit(f"entry script {Path(__file__).resolve()} is not the verified bundle copy")

    cfg = json.loads((bundle / "config.json").read_text(encoding="utf-8"))
    attempt_id = args.attempt_id or uuid.uuid4().hex
    t_start = time.monotonic()
    lock_fd = pc.acquire_lock(out)
    try:
        (out / "pid").write_text(f"{os.getpid()}\n")
        pc.beat(out, status="starting", attempt_id=attempt_id)
        set_seed(cfg["seed"])                    # before model / LoRA initialization

        import importlib.metadata
        versions = {}
        for dist in ("torch", "transformers", "peft", "safetensors", "accelerate"):
            try:
                versions[dist] = importlib.metadata.version(dist)
            except importlib.metadata.PackageNotFoundError:
                versions[dist] = None
        snapshot = base_infer.local_snapshot(args.snapshot)
        if snapshot is None:
            raise SystemExit("no ModelScope local snapshot found — K3: populate it first")
        work = pc.prepare_model_dir(snapshot, out / "model-work")

        data_path = bundle / cfg["train_jsonl"]
        data_sha256 = pc.sha256_file(data_path)
        if cfg.get("data_sha256") and data_sha256 != cfg["data_sha256"]:
            raise SystemExit(f"train.jsonl sha256 {data_sha256[:16]} != config {cfg['data_sha256'][:16]}")
        dataset = train_lora.SvgDataset(str(data_path), root=str(bundle))
        if len(dataset) != cfg["n_samples"]:
            raise SystemExit(f"dataset has {len(dataset)} rows, config says {cfg['n_samples']}")

        print(f"loading base from work copy of {snapshot}", flush=True)
        model, tokenizer, model_path = deploy_bestofn.load_model(work["work_model_dir"], None)
        model.config.use_cache = False
        gpu = torch.cuda.get_device_name(0)

        frozen, trainable_base, vision_trainable = 0, 0, 0
        for name, parameter in model.named_parameters():
            is_vision = train_lora._is_vision(name)
            if cfg.get("freeze_vision", True) and is_vision:
                parameter.requires_grad = False
                frozen += parameter.numel()
            else:
                trainable_base += parameter.numel()
                vision_trainable += parameter.numel() if is_vision else 0
        if cfg.get("freeze_vision", True) and vision_trainable:
            raise SystemExit(f"vision encoder not fully frozen: {vision_trainable} trainable params")
        print(f"params frozen~{frozen / 1e6:.0f}M trainable(base)~{trainable_base / 1e6:.0f}M",
              flush=True)

        linear_names = [n for n, m in model.named_modules() if isinstance(m, torch.nn.Linear)]
        targets = h005_common._select_lora_targets(linear_names, train_lora._is_vision)
        assert targets, "no LoRA targets found"
        assert not any(".mlp.experts." in n for n in targets), "routed expert in LoRA targets"
        assert any(".mlp.shared_experts." in n for n in targets), "shared expert missing"
        assert {n.rsplit(".", 1)[-1] for n in targets if ".self_attn." in n} == {
            "q_proj", "k_proj", "v_proj", "o_proj"}
        model = get_peft_model(model, LoraConfig(r=cfg["lora_r"], lora_alpha=cfg["lora_alpha"],
                                                 lora_dropout=cfg["lora_dropout"], bias="none",
                                                 task_type="CAUSAL_LM", target_modules=targets))
        lora_names = [n for n, _ in model.named_parameters() if "lora_" in n]
        assert lora_names and not any(".mlp.experts." in n for n in lora_names)
        model.print_trainable_parameters()
        if cfg.get("gradient_checkpointing", True):
            model.gradient_checkpointing_enable(
                gradient_checkpointing_kwargs={"use_reentrant": False})
            model.enable_input_require_grads()

        pc.patch_train_lora_image_fn()          # torch-only image_to_tensor (no torchvision)
        collator = train_lora.SvgCollator(tokenizer, max_len=cfg["max_seq_len"])
        lengths = []
        for row in dataset.rows:
            prompt_ids, _ = collator._encode_prompt(row["prompt"])
            target_ids = tokenizer.encode(row["target"], add_special_tokens=False)
            lengths.append(1 + len(prompt_ids) + len(target_ids) + 1)
        length_report = {"n": len(lengths), "min": min(lengths), "max": max(lengths),
                         "median": statistics.median(lengths), "max_seq_len": collator.max_len,
                         "n_overlength": sum(n > collator.max_len for n in lengths)}
        pc.atomic_write_json(out / "length_report.json", length_report, indent=1)
        if length_report["n_overlength"]:
            pc.beat(out, status="error", error="overlength targets")
            raise SystemExit(f"overlength targets (loud fail, no truncation): {length_report}")
        print("length_report:", json.dumps(length_report), flush=True)

        class ProbeTrainer(Trainer):
            """Checks the raw loss of every microbatch BEFORE backward/optimizer: a non-finite
            value raises FloatingPointError instead of being silently filtered from logs."""
            def compute_loss(self, model, inputs, return_outputs=False, *args, **kwargs):
                out = super().compute_loss(model, inputs, return_outputs=True, *args, **kwargs)
                loss, outputs = out if isinstance(out, tuple) else (out, None)
                value = float(loss.detach().float().cpu())
                if not math.isfinite(value):
                    raise FloatingPointError(f"non-finite training loss: {value!r}")
                return (loss, outputs) if return_outputs else loss

        class ProbeCallbacks(TrainerCallback):
            def __init__(self):
                self.losses = []
                self.non_finite_seen = False

            def on_log(self, args_, state, control, logs=None, **kwargs):
                if not logs or "loss" not in logs:
                    return
                self.losses.append((state.global_step, float(logs["loss"])))

            def on_step_end(self, args_, state, control, **kwargs):
                last = self.losses[-1][1] if self.losses else None
                pc.beat(out, status="training", step=state.global_step,
                        max_steps=args_.max_steps, last_loss=last,
                        elapsed_s=round(time.monotonic() - t_start, 1))

        callbacks = ProbeCallbacks()
        max_steps = args.max_steps if args.max_steps is not None else cfg["max_steps"]
        targs = TrainingArguments(
            output_dir=str(out / "train"),
            per_device_train_batch_size=cfg["per_device_train_batch_size"],
            gradient_accumulation_steps=cfg["gradient_accumulation_steps"],
            num_train_epochs=cfg["epochs"],
            max_steps=max_steps,
            learning_rate=cfg["learning_rate"],
            lr_scheduler_type=cfg["lr_scheduler"],
            warmup_ratio=cfg["warmup_ratio"],
            logging_steps=cfg.get("logging_steps", 1),
            save_strategy="steps",
            save_steps=cfg["save_steps"],
            save_total_limit=cfg["save_total_limit"],
            bf16=cfg.get("bf16", True),
            optim=cfg.get("optim", "adamw_torch_fused"),
            gradient_checkpointing=cfg.get("gradient_checkpointing", True),
            gradient_checkpointing_kwargs={"use_reentrant": False},
            remove_unused_columns=False,
            label_names=["labels"],
            report_to=[],
            seed=cfg["seed"],
        )
        trainer = ProbeTrainer(model=model, args=targs, train_dataset=dataset,
                               data_collator=collator, callbacks=[callbacks])
        train_error = None
        try:
            trainer.train()
        except FloatingPointError as exc:
            callbacks.non_finite_seen = True
            train_error = str(exc)
        except Exception as exc:  # noqa: BLE001 — persist evidence before failing
            train_error = f"{type(exc).__name__}: {exc}"
        global_step = int(trainer.state.global_step)
        loss_values = [v for _, v in callbacks.losses]
        first_window = statistics.fmean(loss_values[:20]) if loss_values else None
        last_window = statistics.fmean(loss_values[-20:]) if loss_values else None
        loss_report = {
            "n_logged_steps": len(loss_values),
            "first_window_20": first_window, "last_window_20": last_window,
            "finite": (bool(loss_values) and all(math.isfinite(v) for v in loss_values)
                       and not callbacks.non_finite_seen),
            "decreased": bool(loss_values) and last_window is not None
            and first_window is not None and last_window < first_window,
            "non_finite": callbacks.non_finite_seen, "train_error": train_error,
            "losses": callbacks.losses,
        }
        pc.atomic_write_json(out / "loss_report.json", loss_report, indent=1)
        if train_error is not None or global_step != max_steps or not loss_report["finite"]:
            summary = {"status": "failed", "attempt_id": attempt_id,
                       "global_step": global_step, "max_steps": max_steps,
                       "train_error": train_error,
                       "elapsed_s": round(time.monotonic() - t_start, 1)}
            pc.atomic_write_json(out / "summary.json", summary, indent=1)
            pc.beat(out, status="failed", error=train_error or "incomplete", step=global_step)
            print("TRAIN_FAILED " + json.dumps(summary, ensure_ascii=False), flush=True)
            return 1

        adapter_dir = out / "adapter"
        model.save_pretrained(str(adapter_dir))
        tokenizer.save_pretrained(str(adapter_dir))
        del trainer, model
        gc.collect()
        torch.cuda.empty_cache()
        adapter_sha256 = _adapter_sha(adapter_dir)
        model_files = base_infer.model_digest(work["work_model_dir"])
        binding = {
            "schema": "h009-probe-binding-v1",
            "attempt_id": attempt_id,
            "base_model": "baidu/Unlimited-SVG",
            "snapshot": str(snapshot),
            "snapshot_files_sha256": base_infer.model_digest(str(snapshot)),
            "work_model_files_sha256": model_files,
            "patched_model_sha256": work["patched_model_sha256"],
            "train_jsonl_sha256": data_sha256,
            "n_samples": len(dataset),
            "max_seq_len": collator.max_len,
            "lora_r": cfg["lora_r"], "lora_alpha": cfg["lora_alpha"],
            "lora_dropout": cfg["lora_dropout"],
            "target_modules": targets, "routed_expert_target_count": 0,
            "learning_rate": cfg["learning_rate"], "lr_scheduler": cfg["lr_scheduler"],
            "warmup_ratio": cfg["warmup_ratio"],
            "per_device_train_batch_size": cfg["per_device_train_batch_size"],
            "gradient_accumulation_steps": cfg["gradient_accumulation_steps"],
            "epochs": cfg["epochs"], "seed": cfg["seed"], "max_steps": max_steps,
            "global_step": global_step, "adapter_sha256": adapter_sha256,
            "config_sha256": pc.sha256_file(bundle / "config.json"),
            "bundle_manifest_sha256": pc.sha256_file(bundle / "manifest.json"),
            "versions": versions, "gpu": gpu,
            "elapsed_s": round(time.monotonic() - t_start, 1),
            "length_report_sha256": pc.sha256_file(out / "length_report.json"),
            "loss_report_sha256": pc.sha256_file(out / "loss_report.json"),
        }
        pc.atomic_write_json(adapter_dir / "binding.json", binding, indent=1)
        summary = {"status": "finished", "attempt_id": attempt_id,
                   "global_step": global_step, "adapter_sha256": adapter_sha256,
                   "loss_decreased": loss_report["decreased"],
                   "elapsed_s": binding["elapsed_s"]}
        pc.atomic_write_json(out / "summary.json", summary, indent=1)
        pc.beat(out, status="finished", step=global_step, elapsed_s=binding["elapsed_s"])
        print("TRAIN_RESULT " + json.dumps(summary, ensure_ascii=False), flush=True)
        return 0
    finally:
        os.close(lock_fd)


if __name__ == "__main__":
    sys.exit(main())
