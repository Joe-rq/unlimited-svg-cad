#!/usr/bin/env python3
"""h005: RFT LoRA training on self-produced high-scoring SVGs.

Reuses train_lora's components (SvgDataset, SvgCollator, image_to_tensor,
flatten_alpha, _is_vision, TARGET_SUBSTRINGS) read-only. The training data
is an independent RFT JSONL (image + prompt + self-produced target SVG).
The base model is loaded via the same patch path as train_lora (clone
inputs_embeds before the vision loop; direct state_dict load to bypass the
metadata check).

Usage (Modal):
    modal run modal/h005_train.py --config configs/h005_rft.yaml
"""
import argparse
import json
import math
import sys
import time
from pathlib import Path

import torch
import yaml
from PIL import Image, ImageOps
from torch.utils.data import Dataset

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from train_lora import (  # noqa: E402
    TARGET_SUBSTRINGS, SvgCollator, SvgDataset, _is_vision, flatten_alpha,
    image_to_tensor,
)


def _file_sha(p):
    import hashlib
    pp = Path(p)
    if not pp.exists():
        return None
    return hashlib.sha256(pp.read_bytes()).hexdigest()[:16]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--output-dir", default=None)
    ap.add_argument("--attempt-id", default=None)
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--smoke-steps", type=int, default=10)
    ap.add_argument("--smoke-samples", type=int, default=8)
    args = ap.parse_args()

    cfg = yaml.safe_load(Path(args.config).read_text())
    print("config:", json.dumps(cfg, indent=2))
    t0 = time.time()

    data_path = Path(cfg["data"])
    if not data_path.exists() and Path("/data").exists() \
            and str(cfg["data"]).startswith("data/"):
        data_path = Path("/data") / str(cfg["data"])[len("data/"):]
    if not data_path.exists():
        raise SystemExit(f"h005_train: data file missing: {data_path}")

    from transformers import AutoModel, AutoTokenizer, Trainer, TrainingArguments
    from peft import LoraConfig, get_peft_model

    tok = AutoTokenizer.from_pretrained(cfg["base_model"],
                                        revision=cfg.get("base_model_revision"),
                                        trust_remote_code=True)
    from huggingface_hub import snapshot_download
    from safetensors.torch import load_file as _safetensors_load
    local_dir = Path(snapshot_download(cfg["base_model"],
                                       revision=cfg.get("base_model_revision")))
    _model_file = local_dir / "modeling_unlimitedsvg.py"
    _src = _model_file.read_text()
    _anchor = "            for image, crop_shape in zip(images, images_spatial_crop):"
    _clone = ("            # h005: clone so the in-place masked_scatter_ below\n"
              "            # targets a non-leaf (inputs_embeds is a grad leaf).\n"
              "            inputs_embeds = inputs_embeds.clone()\n")
    if (_clone + _anchor) not in _src:
        assert _anchor in _src, "modeling patch anchor not found"
        _src = _src.replace(_anchor, _clone + _anchor, 1)
        _model_file.write_text(_src)
        print("patched modeling_unlimitedsvg.py: clone inputs_embeds")
    patched_model_sha256 = _file_sha(_model_file)
    ckpt = sorted(local_dir.glob("*.safetensors"))
    assert len(ckpt) == 1, f"expected 1 safetensors file, got {ckpt}"
    print(f"loading state dict directly from {ckpt[0].name}")
    sd = _safetensors_load(str(ckpt[0]))
    model = AutoModel.from_pretrained(
        str(local_dir), state_dict=sd, trust_remote_code=True,
        torch_dtype=torch.bfloat16, attn_implementation="eager",
    ).cuda()
    del sd
    model.config.use_cache = False

    frozen, trainable, vision_trainable = 0, 0, 0
    for name, p in model.named_parameters():
        is_vision = _is_vision(name)
        if cfg.get("freeze_vision", True) and is_vision:
            p.requires_grad = False
            frozen += p.numel()
        else:
            trainable += p.numel()
            if is_vision:
                vision_trainable += p.numel()
    print(f"params frozen~{frozen/1e6:.0f}M trainable(base)~{trainable/1e6:.0f}M")
    print(f"vision trainable params: {vision_trainable}")

    linear_names = [n for n, m in model.named_modules()
                    if isinstance(m, torch.nn.Linear)]
    print("Linear modules (first 40):", linear_names[:40])
    vision_excluded = sorted({n for n in linear_names
                              if any(s in n for s in TARGET_SUBSTRINGS)
                              and _is_vision(n)})
    if vision_excluded:
        print(f"LoRA targets exclude {len(vision_excluded)} vision linears:",
              vision_excluded[:10])
    targets = sorted({n.split(".")[-1] for n in linear_names
                      if any(s in n for s in TARGET_SUBSTRINGS)
                      and not _is_vision(n)})
    print("LoRA target modules:", targets)
    if not targets:
        raise SystemExit("No LoRA targets found")

    peft_cfg = LoraConfig(r=cfg["lora_r"], lora_alpha=cfg["lora_alpha"],
                          lora_dropout=cfg["lora_dropout"],
                          target_modules=targets, bias="none")
    model = get_peft_model(model, peft_cfg)

    dataset = SvgDataset(str(data_path), root=cfg["image_root"],
                         max_samples=cfg.get("max_samples"))
    collator = SvgCollator(tok, max_len=cfg.get("max_seq_len", 3072))
    train_args = TrainingArguments(
        output_dir=cfg.get("output_dir", "./runs/h005-rft"),
        per_device_train_batch_size=cfg.get("batch_size", 1),
        gradient_accumulation_steps=cfg.get("grad_accum", 8),
        num_train_epochs=cfg.get("epochs", 1),
        learning_rate=cfg.get("lr", 1.5e-5),
        lr_scheduler_type=cfg.get("lr_scheduler", "cosine"),
        warmup_ratio=cfg.get("warmup_ratio", 0.05),
        logging_steps=cfg.get("logging_steps", 20),
        save_steps=cfg.get("save_steps", 125),
        save_total_limit=cfg.get("save_total_limit", 2),
        bf16=True,
        gradient_checkpointing=True,
        report_to=[],
        max_steps=cfg.get("max_steps", -1),
    )
    trainer = Trainer(model=model, args=train_args,
                      train_dataset=dataset, data_collator=collator)
    trainer.train()

    out_dir = Path(cfg.get("output_dir", "./runs/h005-rft"))
    out_dir.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(str(out_dir / "adapter"))
    tok.save_pretrained(str(out_dir / "adapter"))
    binding = {
        "attempt_id": args.attempt_id,
        "base_model": cfg["base_model"],
        "base_model_revision": cfg.get("base_model_revision"),
        "data": str(data_path),
        "data_sha256": _file_sha(data_path),
        "lora_r": cfg["lora_r"], "lora_alpha": cfg["lora_alpha"],
        "lora_dropout": cfg["lora_dropout"],
        "target_modules": targets,
        "lr": cfg.get("lr", 1.5e-5),
        "epochs": cfg.get("epochs", 1),
        "max_samples": cfg.get("max_samples"),
        "patched_model_sha256": patched_model_sha256,
        "global_step": trainer.state.global_step,
    }
    (out_dir / "binding.json").write_text(json.dumps(binding, indent=2))
    print(f"h005_train: saved adapter to {out_dir}/adapter, step={trainer.state.global_step}")


if __name__ == "__main__":
    main()
