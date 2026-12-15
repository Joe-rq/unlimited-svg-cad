"""h005: protocol-bound RFT LoRA training on self-produced SVGs."""
import argparse
import gc
import hashlib
import json
import math
import statistics
import sys
import time
import uuid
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
    .add_local_file("_tmp/20261206-bestofn/fresh24.jsonl",
                    remote_path="/root/data/fresh24.jsonl")
    .add_local_file("_tmp/20261206-confirm36/confirm36.jsonl",
                    remote_path="/root/data/confirm36.jsonl")
)
app = modal.App("usvg-h005-train")
volume = modal.Volume.from_name(VOLUME_NAME, create_if_missing=True)


def _sha_file(path, full=False):
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    return digest if full else digest[:16]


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
              timeout=10800, cpu=4, memory=32768)
def train_rft(config=None, output_dir=None, attempt_id=None,
              smoke=False, smoke_steps=10, smoke_samples=8):
    import torch
    import yaml
    from transformers import (AutoModel, AutoTokenizer, Trainer,
                              TrainerCallback, TrainingArguments)
    from peft import LoraConfig, get_peft_model
    from huggingface_hub import snapshot_download
    from safetensors.torch import load_file as safetensors_load

    sys.path.insert(0, "/root/scripts")
    from train_lora import SvgCollator, SvgDataset, _is_vision
    from h005_common import _select_lora_targets
    from eval_render import generate_svg, load_model as eval_load_model, score_one

    cfg = yaml.safe_load(Path(config).read_text())
    if output_dir:
        cfg["output_dir"] = output_dir
    if smoke:
        cfg["max_steps"] = smoke_steps
        cfg["max_samples"] = smoke_samples
    attempt_id = attempt_id or uuid.uuid4().hex
    out_dir = Path(cfg.get("output_dir", "/data/runs/h005-rft-1000"))
    out_dir.mkdir(parents=True, exist_ok=True)
    print("config:", json.dumps(cfg, indent=2))
    print("attempt_id:", attempt_id)

    data_path = Path(cfg["data"])
    if not data_path.exists() and str(cfg["data"]).startswith("data/"):
        data_path = Path("/data") / str(cfg["data"])[len("data/"):]
    if not data_path.is_file():
        raise SystemExit(f"h005_train: data file missing: {data_path}")

    smoke_rows = _read_jsonl(cfg.get("smoke_data", "data/fresh24.jsonl"))[:8]
    confirm_rows = _read_jsonl(cfg.get("confirm_data", "data/confirm36.jsonl"))
    train_rows = _read_jsonl(data_path)
    if len(smoke_rows) != 8 or len(confirm_rows) != 36:
        raise SystemExit("h005_train: frozen smoke/confirm split size mismatch")
    smoke_parts = {Path(r["image"]).stem for r in smoke_rows}
    confirm_parts = {Path(r["image"]).stem for r in confirm_rows}
    train_parts = {r.get("part") or Path(r["image"]).stem for r in train_rows}
    if smoke_parts & confirm_parts or smoke_parts & train_parts:
        raise SystemExit("h005_train: smoke split is not independent")
    smoke_targets = {hashlib.sha256(r["target"].encode("utf-8")).hexdigest()
                     for r in smoke_rows}
    other_targets = {hashlib.sha256(r["target"].encode("utf-8")).hexdigest()
                     for r in [*confirm_rows, *train_rows]}
    if smoke_targets & other_targets:
        raise SystemExit("h005_train: smoke target geometry is not independent")

    def run_smoke(adapter, label):
        model, tokenizer, _ = eval_load_model(
            adapter, cfg["base_model"], cfg.get("base_model_revision"))
        rows = []
        gen_dir = out_dir / label
        gen_dir.mkdir(parents=True, exist_ok=True)
        try:
            for row in smoke_rows:
                part = Path(row["image"]).stem
                started = time.monotonic()
                gen = generate_svg(model, tokenizer,
                                   Path(cfg["image_root"]) / row["image"])
                scored = score_one(gen, row["target"], 512, 2.0, 200)
                scored.update({
                    "part": part,
                    "seconds": round(time.monotonic() - started, 3),
                    "gen_sha256": hashlib.sha256(
                        gen.encode("utf-8")).hexdigest() if gen else None,
                })
                if gen:
                    (gen_dir / f"{part}.svg").write_text(gen)
                rows.append(scored)
                print(f"{label} {part}: renderable={scored['renderable']} "
                      f"f1={scored['line_f1']}", flush=True)
        finally:
            del model, tokenizer
            gc.collect()
            torch.cuda.empty_cache()
        rate = sum(r["renderable"] for r in rows) / len(rows)
        return {"n": len(rows), "renderable_rate": rate,
                "guard_pass": rate >= 0.970, "rows": rows}

    smoke_path = out_dir / "smoke_report.json"
    pre = run_smoke("base", "smoke_pre")
    smoke_report = {"attempt_id": attempt_id, "n": 8, "pre": pre,
                    "post": None}
    smoke_path.write_text(json.dumps(smoke_report, indent=2))
    volume.commit()
    if not pre["guard_pass"]:
        raise SystemExit("h005_train: pre-train smoke guard failed; training not started")

    tok = AutoTokenizer.from_pretrained(cfg["base_model"],
                                        revision=cfg.get("base_model_revision"),
                                        trust_remote_code=True)
    local_dir = Path(snapshot_download(cfg["base_model"],
                                       revision=cfg.get("base_model_revision")))
    model_file = local_dir / "modeling_unlimitedsvg.py"
    source = model_file.read_text(encoding="utf-8")
    anchor = "            for image, crop_shape in zip(images, images_spatial_crop):"
    clone = ("            # h005: clone so the in-place masked_scatter_ below\n"
             "            # targets a non-leaf (inputs_embeds is a grad leaf).\n"
             "            inputs_embeds = inputs_embeds.clone()\n")
    if (clone + anchor) not in source:
        assert anchor in source, "modeling patch anchor not found"
        source = source.replace(anchor, clone + anchor, 1)
        model_file.write_text(source, encoding="utf-8")
        print("patched modeling_unlimitedsvg.py: clone inputs_embeds")
    patched_model_sha256 = _sha_file(model_file)
    checkpoints = sorted(local_dir.glob("*.safetensors"))
    assert len(checkpoints) == 1, f"expected 1 safetensors file, got {checkpoints}"
    state_dict = safetensors_load(str(checkpoints[0]))
    model = AutoModel.from_pretrained(
        str(local_dir), state_dict=state_dict, trust_remote_code=True,
        torch_dtype=torch.bfloat16, attn_implementation="eager",
    ).cuda()
    del state_dict
    model.config.use_cache = False

    frozen, trainable, vision_trainable = 0, 0, 0
    for name, parameter in model.named_parameters():
        is_vision = _is_vision(name)
        if cfg.get("freeze_vision", True) and is_vision:
            parameter.requires_grad = False
            frozen += parameter.numel()
        else:
            trainable += parameter.numel()
            vision_trainable += parameter.numel() if is_vision else 0
    if cfg.get("freeze_vision", True):
        assert vision_trainable == 0
    print(f"params frozen~{frozen/1e6:.0f}M trainable(base)~{trainable/1e6:.0f}M")

    linear_names = [name for name, module in model.named_modules()
                    if isinstance(module, torch.nn.Linear)]
    targets = _select_lora_targets(linear_names, _is_vision)
    assert targets, "No LoRA targets found"
    assert not any(".mlp.experts." in name for name in targets)
    assert any(".mlp.shared_experts." in name for name in targets)
    assert {name.rsplit(".", 1)[-1] for name in targets
            if ".self_attn." in name} == {"q_proj", "k_proj", "v_proj", "o_proj"}
    print(f"LoRA full-path targets: {len(targets)}; routed expert targets: 0")

    peft_cfg = LoraConfig(r=cfg["lora_r"], lora_alpha=cfg["lora_alpha"],
                          lora_dropout=cfg["lora_dropout"], bias="none",
                          task_type="CAUSAL_LM", target_modules=targets)
    model = get_peft_model(model, peft_cfg)
    lora_names = [name for name, _ in model.named_parameters() if "lora_" in name]
    assert lora_names and not any(".mlp.experts." in name for name in lora_names)
    model.print_trainable_parameters()
    if cfg.get("gradient_checkpointing", True):
        model.gradient_checkpointing_enable(
            gradient_checkpointing_kwargs={"use_reentrant": False})
        model.enable_input_require_grads()

    dataset = SvgDataset(str(data_path), root=cfg["image_root"],
                         max_samples=cfg.get("max_samples"))
    if not len(dataset):
        raise SystemExit("h005_train: empty training dataset")
    collator = SvgCollator(tok, max_len=cfg.get("max_seq_len", 3072))
    lengths = []
    for row in dataset.rows:
        prompt_ids, _ = collator._encode_prompt(row["prompt"])
        target_ids = tok.encode(row["target"], add_special_tokens=False)
        lengths.append(1 + len(prompt_ids) + len(target_ids) + 1)
    length_report = {"n": len(lengths), "max": max(lengths),
                     "max_seq_len": collator.max_len,
                     "n_overlength": sum(n > collator.max_len for n in lengths)}
    (out_dir / "length_report.json").write_text(json.dumps(length_report, indent=2))
    if length_report["n_overlength"]:
        volume.commit()
        raise SystemExit(f"h005_train: overlength targets require uncertain: {length_report}")

    class LossGuard(TrainerCallback):
        def __init__(self):
            self.losses = []
            self.best_window = math.inf
            self.last_improvement = 0
            self.stopped = False

        def on_log(self, args, state, control, logs=None, **kwargs):
            if not logs or "loss" not in logs:
                return
            loss = float(logs["loss"])
            if not math.isfinite(loss):
                raise FloatingPointError(f"non-finite loss at step {state.global_step}")
            self.losses.append((state.global_step, loss))
            if len(self.losses) >= 20:
                window = statistics.fmean(v for _, v in self.losses[-20:])
                if window < self.best_window - 1e-12:
                    self.best_window = window
                    self.last_improvement = state.global_step
                elif state.global_step - self.last_improvement >= 50:
                    self.stopped = True
                    control.should_training_stop = True

    loss_guard = LossGuard()
    train_args = TrainingArguments(
        output_dir=str(out_dir),
        per_device_train_batch_size=cfg.get("batch_size", 1),
        gradient_accumulation_steps=cfg.get("grad_accum", 8),
        num_train_epochs=cfg.get("epochs", 1),
        learning_rate=cfg.get("lr", 1.5e-5),
        lr_scheduler_type=cfg.get("lr_scheduler", "cosine"),
        warmup_ratio=cfg.get("warmup_ratio", 0.05),
        logging_steps=1,
        save_steps=cfg.get("save_steps", 125),
        save_total_limit=cfg.get("save_total_limit", 2),
        bf16=True,
        gradient_checkpointing=cfg.get("gradient_checkpointing", True),
        remove_unused_columns=False,
        report_to=[],
        max_steps=cfg.get("max_steps", -1),
    )
    trainer = Trainer(model=model, args=train_args, train_dataset=dataset,
                      data_collator=collator, callbacks=[loss_guard])
    trainer.train()
    global_step = trainer.state.global_step
    loss_values = [v for _, v in loss_guard.losses]
    first_window = statistics.fmean(loss_values[:20]) if loss_values else None
    last_window = statistics.fmean(loss_values[-20:]) if loss_values else None
    loss_report = {
        "n_logged_steps": len(loss_values),
        "first_window_20": first_window,
        "last_window_20": last_window,
        "finite": bool(loss_values) and all(math.isfinite(v) for v in loss_values),
        "decreased": bool(loss_values) and last_window < first_window,
        "stopped_by_guard": loss_guard.stopped,
        "losses": loss_guard.losses,
    }
    (out_dir / "loss_report.json").write_text(json.dumps(loss_report, indent=2))

    adapter_dir = out_dir / "adapter"
    model.save_pretrained(str(adapter_dir))
    tok.save_pretrained(str(adapter_dir))
    adapter_sha256 = _adapter_sha(adapter_dir)
    del trainer, model
    gc.collect()
    torch.cuda.empty_cache()

    post = run_smoke(str(adapter_dir), "smoke_post")
    smoke_report["post"] = post
    smoke_path.write_text(json.dumps(smoke_report, indent=2))
    binding = {
        "attempt_id": attempt_id,
        "base_model": cfg["base_model"],
        "base_model_revision": cfg.get("base_model_revision"),
        "data": str(data_path),
        "data_sha256": _sha_file(data_path, full=True),
        "n_samples": len(dataset),
        "lora_r": cfg["lora_r"], "lora_alpha": cfg["lora_alpha"],
        "lora_dropout": cfg["lora_dropout"],
        "target_modules": targets,
        "routed_expert_target_count": 0,
        "lr": cfg.get("lr", 1.5e-5),
        "epochs": cfg.get("epochs", 1),
        "max_samples": cfg.get("max_samples"),
        "max_seq_len": collator.max_len,
        "patched_model_sha256": patched_model_sha256,
        "global_step": global_step,
        "adapter_sha256": adapter_sha256,
        "smoke_report": str(smoke_path),
        "loss_report": str(out_dir / "loss_report.json"),
    }
    (adapter_dir / "binding.json").write_text(json.dumps(binding, indent=2))
    volume.commit()
    guard_pass = (post["guard_pass"] and loss_report["finite"]
                  and loss_report["decreased"] and not loss_guard.stopped)
    return {"out_dir": str(out_dir), "step": global_step,
            "attempt_id": attempt_id, "guard_pass": guard_pass,
            "smoke_post_renderable": post["renderable_rate"],
            "loss_decreased": loss_report["decreased"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--attempt-id", default=None)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--smoke-steps", type=int, default=10)
    parser.add_argument("--smoke-samples", type=int, default=8)
    args = parser.parse_args()
    result = train_rft.remote(config=args.config, output_dir=args.output_dir,
                              attempt_id=args.attempt_id, smoke=args.smoke,
                              smoke_steps=args.smoke_steps,
                              smoke_samples=args.smoke_samples)
    print(json.dumps(result))
