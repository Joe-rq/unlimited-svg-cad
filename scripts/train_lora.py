#!/usr/bin/env python3
"""LoRA SFT for baidu/Unlimited-SVG on CAD image->SVG pairs.

Design (see docs/MODAL_EVAL.md for the cost reasoning):
- Load with trust_remote_code=True (custom UnlimitedSVGForCausalLM).
- Freeze the vision encoder (DeepEncoder: SAM + CLIP branches).
  Only the language decoder gets LoRA adapters.
- Loss on the SVG target tokens only (prompt + vision tokens masked).
- BF16, gradient checkpointing, AdamW fused. Single GPU, batch 1-2
  with accumulation to effective batch 8.

Forward contract — read from the model's own code, not guessed
(resources/Unlimited-SVG/modeling_unlimitedsvg.py, MIT, HF baidu/Unlimited-SVG):
- UnlimitedSVGForCausalLM.forward(input_ids, attention_mask, labels,
  images, images_seq_mask, images_spatial_crop, ...) computes a
  standard shifted-CE loss on labels (:540-602). Trainer-style
  training works; the smoke run still confirms it empirically.
- The image input is NOT pixel_values. It is three pieces (:372-515):
  images = [(images_crop, images_ori)] per batch item,
  images_seq_mask = bool mask over the sequence marking image-token
  positions, images_spatial_crop = [[w_crop, h_crop]] per item.
- With crop_mode=False and image_size=2048, each image is 1057
  image tokens: num_queries = ceil((2048//16)/4) = 32, and the token
  block is ([img]*32 + [img])*32 + [img].
- The vision path runs under torch.no_grad() inside forward, so the
  SAM/CLIP encoder (and the projector) receive no gradients even if
  left unfrozen. We freeze them explicitly anyway.
- Prompt format: the 'plain' conversation template
  (resources/Unlimited-SVG/conversation.py:229) has empty roles and
  empty separators, so the formatted prompt is literally "<image> SVG:".

Usage:
    python scripts/train_lora.py --config configs/lora_pilot.yaml
    python scripts/train_lora.py --config configs/lora_pilot.yaml --smoke
    python scripts/train_lora.py --config configs/lora_pilot.yaml --smoke --smoke-steps 10 --smoke-samples 8
"""
import argparse
import json
import math
import time
from pathlib import Path

import torch
import yaml
from PIL import Image, ImageOps
from torch.utils.data import Dataset

TARGET_SUBSTRINGS = ("q_proj", "k_proj", "v_proj", "o_proj",
                     "gate_proj", "up_proj", "down_proj")

# Token ids from modeling_unlimitedsvg.py: text_encode() uses bos=0, eos=1,
# and infer() uses image_token_id = 128815.
BOS_ID, EOS_ID, IMAGE_TOKEN_ID = 0, 1, 128815
IMAGE_SIZE = 2048          # no-crop global view, matches infer_hf.py
NUM_IMAGE_TOKENS = 1057    # (32+1)*32+1, see module docstring


def flatten_alpha(image):
    if image.mode not in ("RGBA", "LA", "PA") and "transparency" not in image.info:
        return image.convert("RGB")
    rgba = image.convert("RGBA")
    white = Image.new("RGB", rgba.size, (255, 255, 255))
    white.paste(rgba, mask=rgba.getchannel("A"))
    return white


def image_to_tensor(img):
    """Mirror infer()'s no-crop global view: pad to 2048x2048 on grey,
    then (x/255 - 0.5) / 0.5 (BasicImageTransform mean/std 0.5)."""
    from torchvision import transforms
    padded = ImageOps.pad(flatten_alpha(ImageOps.exif_transpose(img)),
                          (IMAGE_SIZE, IMAGE_SIZE),
                          method=Image.Resampling.BICUBIC,
                          color=(127, 127, 127))
    return transforms.Compose([
        transforms.ToTensor(),
        transforms.Normalize(mean=(0.5, 0.5, 0.5), std=(0.5, 0.5, 0.5)),
    ])(padded).to(torch.bfloat16)


class SvgDataset(Dataset):
    def __init__(self, jsonl, root, max_samples=None):
        rows = [json.loads(l) for l in Path(jsonl).read_text().splitlines() if l.strip()]
        if max_samples:
            rows = rows[:max_samples]
        self.rows, self.root = rows, Path(root)

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, i):
        r = self.rows[i]
        with Image.open(self.root / r["image"]) as im:
            img = im.copy()
        return {"image": img, "prompt": r["prompt"], "target": r["target"]}


class SvgCollator:
    """Build exactly the batch forward() expects.

    Sequence: [BOS] + prompt tokens (with '<image>' expanded to
    NUM_IMAGE_TOKENS image-token ids) + target tokens + [EOS].
    labels: -100 everywhere except the target tokens (incl. EOS).
    images: [(zeros crop, global view)] per item; spatial crop [[1,1]].
    """
    def __init__(self, tokenizer, max_len):
        self.tok, self.max_len = tokenizer, max_len
        self.truncated = 0

    def _encode_prompt(self, prompt):
        # Prompt contains exactly one '<image>' placeholder (prepare_data
        # writes "<image> SVG:"). Split on it, encode the text parts.
        parts = prompt.split("<image>")
        ids, mask = [], []
        for j, part in enumerate(parts):
            if j > 0:
                ids += [IMAGE_TOKEN_ID] * NUM_IMAGE_TOKENS
                mask += [True] * NUM_IMAGE_TOKENS
            if part:
                t = self.tok.encode(part, add_special_tokens=False)
                ids += t
                mask += [False] * len(t)
        return ids, mask

    def __call__(self, features):
        import torch.nn.functional as F
        batch_ids, batch_labels, batch_mask = [], [], []
        images, crops = [], []
        maxlen = 0
        for f in features:
            p_ids, p_mask = self._encode_prompt(f["prompt"])
            t_ids = self.tok.encode(f["target"], add_special_tokens=False)
            ids = [BOS_ID] + p_ids + t_ids + [EOS_ID]
            labels = [-100] * (1 + len(p_ids)) + t_ids + [EOS_ID]
            seq_mask = [False] + p_mask + [False] * (len(t_ids) + 1)
            if len(ids) > self.max_len:
                # Keep prompt + image tokens intact; truncate target tail.
                keep = self.max_len - (1 + len(p_ids) + 1)
                t_ids = t_ids[:max(keep, 0)]
                ids = [BOS_ID] + p_ids + t_ids + [EOS_ID]
                labels = [-100] * (1 + len(p_ids)) + t_ids + [EOS_ID]
                seq_mask = [False] + p_mask + [False] * (len(t_ids) + 1)
                self.truncated += 1
            batch_ids.append(ids)
            batch_labels.append(labels)
            batch_mask.append(seq_mask)
            maxlen = max(maxlen, len(ids))
            images.append((torch.zeros((1, 3, IMAGE_SIZE, IMAGE_SIZE),
                                       dtype=torch.bfloat16),
                           image_to_tensor(f["image"])))
            crops.append([1, 1])
        pad_id = EOS_ID
        input_ids = torch.full((len(features), maxlen), pad_id, dtype=torch.long)
        labels_t = torch.full((len(features), maxlen), -100, dtype=torch.long)
        attn = torch.zeros((len(features), maxlen), dtype=torch.long)
        seq_mask_t = torch.zeros((len(features), maxlen), dtype=torch.bool)
        for i, (ids, lab, m) in enumerate(zip(batch_ids, batch_labels, batch_mask)):
            input_ids[i, :len(ids)] = torch.tensor(ids)
            labels_t[i, :len(lab)] = torch.tensor(lab)
            attn[i, :len(ids)] = 1
            seq_mask_t[i, :len(m)] = torch.tensor(m)
        return {
            "input_ids": input_ids,
            "attention_mask": attn,
            "labels": labels_t,
            "images": images,
            "images_seq_mask": seq_mask_t,
            "images_spatial_crop": torch.tensor(crops, dtype=torch.long),
        }


class SmokeCallback:
    """Records per-step loss and prints the canonical lines that
    runs/r001-pilot-smoke/check.sh parses: 'step N loss X.XXXX'."""
    def __init__(self):
        self.losses = []

    def on_log(self, args, state, control, logs=None, **kw):
        if logs and "loss" in logs:
            loss = float(logs["loss"])
            self.losses.append(loss)
            print(f"step {state.global_step} loss {loss:.4f}", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--resume", default=None)
    ap.add_argument("--smoke", action="store_true",
                    help="10-step forward() smoke (exp001): tiny sample, "
                         "prints SMOKE_PASS/SMOKE_FAIL, saves adapter.")
    ap.add_argument("--smoke-steps", type=int, default=10)
    ap.add_argument("--smoke-samples", type=int, default=8)
    args = ap.parse_args()
    cfg = yaml.safe_load(Path(args.config).read_text())
    print("config:", json.dumps(cfg, indent=2))
    t0 = time.time()

    data_path = Path(cfg["data"])
    if not data_path.exists():
        print(f"SMOKE_FAIL: data file missing: {data_path}\n"
              "Run first: python scripts/prepare_data.py --split pilot --n 5000 "
              "--view FrontTopRight  (needs CAD-VGDrawing under data/cadvg/svg_raw/)")
        raise SystemExit(2)

    from transformers import AutoModel, AutoTokenizer, Trainer, TrainingArguments
    from peft import LoraConfig, get_peft_model

    tok = AutoTokenizer.from_pretrained(cfg["base_model"], trust_remote_code=True)
    model = AutoModel.from_pretrained(
        cfg["base_model"], trust_remote_code=True, use_safetensors=True,
        torch_dtype=torch.bfloat16, attn_implementation="eager",
    ).cuda()
    model.config.use_cache = False

    # Freeze vision encoder if the attribute exists; log what we froze.
    frozen, trainable, vision_trainable = 0, 0, 0
    for name, p in model.named_parameters():
        is_vision = ("vision" in name.lower() or "deepencoder" in name.lower()
                     or "sam_model" in name.lower()
                     or ("encoder" in name.lower() and "language" not in name.lower()))
        if cfg.get("freeze_vision") and is_vision:
            p.requires_grad = False
            frozen += p.numel()
        else:
            trainable += p.numel()
            if is_vision:
                vision_trainable += p.numel()
    print(f"params frozen~{frozen/1e6:.0f}M trainable(base)~{trainable/1e6:.0f}M "
          f"(before LoRA; LoRA will freeze the rest)")
    print(f"vision trainable params: {vision_trainable}")

    linear_names = [n for n, m in model.named_modules() if isinstance(m, torch.nn.Linear)]
    print("Linear modules (first 40):", linear_names[:40])
    targets = sorted({n.split(".")[-1] for n in linear_names
                      if any(s in n for s in TARGET_SUBSTRINGS)})
    print("LoRA target modules:", targets)
    if not targets:
        raise SystemExit("No LoRA targets found — inspect linear_names above "
                         "and edit TARGET_SUBSTRINGS.")

    peft_cfg = LoraConfig(r=cfg["lora_r"], lora_alpha=cfg["lora_alpha"],
                          lora_dropout=cfg["lora_dropout"], bias="none",
                          task_type="CAUSAL_LM", target_modules=list(targets))
    model = get_peft_model(model, peft_cfg)
    model.print_trainable_parameters()
    if cfg.get("gradient_checkpointing"):
        model.gradient_checkpointing_enable(
            gradient_checkpointing_kwargs={"use_reentrant": False})
        model.enable_input_require_grads()

    ds = SvgDataset(cfg["data"], root=Path(cfg["data"]).parent,
                    max_samples=args.smoke_samples if args.smoke else cfg.get("n_samples"))
    collator = SvgCollator(tok, cfg.get("max_seq_len", 3072))
    print(f"dataset: {len(ds)} samples from {cfg['data']}")

    smoke_cb = SmokeCallback()
    targs = TrainingArguments(
        output_dir=args.resume or cfg.get("output_dir", "runs/pilot"),
        per_device_train_batch_size=cfg.get("per_device_train_batch_size", 1),
        gradient_accumulation_steps=cfg.get("gradient_accumulation_steps", 8),
        learning_rate=cfg.get("learning_rate", 1e-4),
        num_train_epochs=1 if args.smoke else cfg.get("epochs", 1),
        max_steps=args.smoke_steps if args.smoke else -1,
        logging_steps=1 if args.smoke else cfg.get("logging_steps", 20),
        save_strategy="no" if args.smoke else "steps",
        save_steps=cfg.get("save_steps", 500),
        bf16=cfg.get("bf16", True),
        optim=cfg.get("optim", "adamw_torch_fused"),
        gradient_checkpointing=cfg.get("gradient_checkpointing", True),
        remove_unused_columns=False,
        label_names=["labels"],
        report_to=[],
        seed=42,
    )
    trainer = Trainer(model=model, args=targs, train_dataset=ds,
                      data_collator=collator, callbacks=[smoke_cb])
    trainer.train()
    print(f"collator truncated {collator.truncated} sample(s) to max_seq_len")

    out_dir = Path(targs.output_dir)
    adapter_dir = out_dir / "adapter"
    model.save_pretrained(adapter_dir)
    tok.save_pretrained(adapter_dir)
    print(f"adapter saved to {adapter_dir}")

    secs = time.time() - t0
    gpu = torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu"
    print(f"gpu={gpu} secs={secs:.0f}")
    if args.smoke:
        losses = smoke_cb.losses
        # L4 $0.80/h GPU + ~$0.45/h CPU/mem overhead (docs/MODAL_EVAL.md).
        est = secs / 3600 * 1.25
        report = {"losses": losses, "first": losses[0] if losses else None,
                  "last": losses[-1] if losses else None, "steps": len(losses),
                  "gpu": gpu, "secs": round(secs, 1), "est_cost_usd": round(est, 4),
                  "truncated": collator.truncated}
        (out_dir / "smoke_report.json").write_text(json.dumps(report, indent=2))
        print("smoke_report:", json.dumps(report))
        ok = (len(losses) >= 1 and all(math.isfinite(x) for x in losses)
              and len(losses) > 1 and losses[-1] < losses[0])
        if ok:
            print(f"SMOKE_PASS loss {losses[0]:.4f} -> {losses[-1]:.4f} "
                  f"steps={len(losses)} gpu={gpu} secs={secs:.0f} est_cost=${est:.4f}")
        else:
            print("SMOKE_FAIL: loss did not decrease over the smoke steps "
                  f"(losses={losses})")
            raise SystemExit(1)
    else:
        print(f"train done in {secs:.0f}s; adapter at {adapter_dir}")


if __name__ == "__main__":
    main()
