#!/usr/bin/env python3
"""LoRA SFT for baidu/Unlimited-SVG on CAD image->SVG pairs.

Design (see docs/MODAL_EVAL.md for the cost reasoning):
- Load with trust_remote_code=True (custom UnlimitedSVGForCausalLM).
- Freeze the vision encoder (DeepEncoder: SAM + CLIP branches).
  Only the language decoder gets LoRA adapters.
- Loss on the SVG target tokens only (prompt + vision tokens masked).
- BF16, gradient checkpointing, AdamW fused. Single GPU, batch 1-2
  with accumulation to effective batch 8.

Caveats, stated plainly:
- The model's custom modelling code was written for inference
  (model.infer / model.generate). Its forward() signature for
  Trainer-style (input_ids, labels, pixel_values) training is NOT
  guaranteed by Baidu. The pilot's first job is to find the exact
  forward call that works; if `model(**batch)` fails, adapt
  `build_batch()` below to the modelling file's forward signature
  (read modeling_unlimitedsvg.py in the HF cache) rather than
  assuming a standard VLM forward.
- LoRA target modules are resolved at runtime from the decoder's
  Linear layers whose names contain q_proj/k_proj/v_proj/o_proj
  or gate/up/down_proj. If the custom code names them differently,
  print them (the script logs all Linear names on start) and edit
  TARGET_SUBSTRINGS.

Usage:
    python scripts/train_lora.py --config configs/lora_pilot.yaml [--resume runs/pilot]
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


def flatten_alpha(image):
    if image.mode not in ("RGBA", "LA", "PA") and "transparency" not in image.info:
        return image.convert("RGB")
    rgba = image.convert("RGBA")
    white = Image.new("RGB", rgba.size, (255, 255, 255))
    white.paste(rgba, mask=rgba.getchannel("A"))
    return white


class SvgDataset(Dataset):
    def __init__(self, jsonl, root, tokenizer, max_len):
        self.rows = [json.loads(l) for l in Path(jsonl).read_text().splitlines() if l.strip()]
        self.root, self.tok, self.max_len = Path(root), tokenizer, max_len

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, i):
        r = self.rows[i]
        with Image.open(self.root / r["image"]) as im:
            img = ImageOps.pad(flatten_alpha(ImageOps.exif_transpose(im)),
                               (2048, 2048), method=Image.Resampling.BICUBIC,
                               color=(127, 127, 127))
        # Tokenizer call shape depends on the custom processor; the
        # pilot must confirm it against modeling_unlimitedsvg.py.
        # We return raw pieces and let the collator build the batch.
        return {"image": img, "prompt": r["prompt"], "target": r["target"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--resume", default=None)
    args = ap.parse_args()
    cfg = yaml.safe_load(Path(args.config).read_text())
    print("config:", json.dumps(cfg, indent=2))

    from transformers import AutoModel, AutoTokenizer
    from peft import LoraConfig, get_peft_model

    tok = AutoTokenizer.from_pretrained(cfg["base_model"], trust_remote_code=True)
    model = AutoModel.from_pretrained(
        cfg["base_model"], trust_remote_code=True, use_safetensors=True,
        torch_dtype=torch.bfloat16, attn_implementation="eager",
    ).eval().cuda()

    # Freeze vision encoder if the attribute exists; log what we froze.
    frozen, trainable = 0, 0
    for name, p in model.named_parameters():
        if cfg.get("freeze_vision") and ("vision" in name.lower() or "deepencoder" in name.lower()
                                         or "encoder" in name.lower() and "language" not in name.lower()):
            p.requires_grad = False
            frozen += p.numel()
        else:
            trainable += p.numel()
    print(f"params frozen~{frozen/1e6:.0f}M trainable(base)~{trainable/1e6:.0f}M "
          f"(before LoRA; LoRA will freeze the rest)")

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
        model.gradient_checkpointing_enable()
        model.enable_input_require_grads()

    # NOTE: the collator / Trainer wiring is intentionally minimal here.
    # The pilot run must first verify, in a 10-step smoke run, how
    # this custom model consumes (pixel_values, input_ids, labels).
    # Do NOT launch the full run until that smoke run prints a
    # decreasing loss. See README "Pilot" and modal/app.py::smoke.
    print("MODEL LOADED. Next: verify forward() with one batch "
          "(see smoke test in modal/app.py), then wire Trainer.")
    print("Resume dir:", args.resume or "(fresh)")
    t0 = time.time()
    print(f"setup took {time.time()-t0:.0f}s; no training steps run in this scaffold "
          f"until the forward signature is confirmed — that is the pilot's first gate.")


if __name__ == "__main__":
    main()
