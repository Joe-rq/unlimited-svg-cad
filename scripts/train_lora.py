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
import sys
import time
from pathlib import Path

import torch
import yaml
from PIL import Image, ImageOps
from torch.utils.data import Dataset
from transformers import TrainerCallback

TARGET_SUBSTRINGS = ("q_proj", "k_proj", "v_proj", "o_proj",
                     "gate_proj", "up_proj", "down_proj")


def _is_vision(name: str) -> bool:
    """True for vision-encoder params (DeepEncoder/SAM/CLIP vision).

    Used both by the freeze loop and by the LoRA target filter, so the
    two can never drift apart: vision is frozen AND gets no LoRA."""
    n = name.lower()
    return ("vision" in n or "deepencoder" in n or "sam_model" in n
            or ("encoder" in n and "language" not in n))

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


def _file_sha(p):
    import hashlib
    pp = Path(p)
    if not pp.exists():
        return None
    return hashlib.sha256(pp.read_bytes()).hexdigest()[:16]


def _versions():
    import importlib.metadata
    out = {"torch": torch.__version__}
    for dist in ("transformers", "peft", "safetensors", "accelerate"):
        try:
            out[dist] = importlib.metadata.version(dist)
        except importlib.metadata.PackageNotFoundError:
            out[dist] = None
    return out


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
        self.audit = None       # first-batch audit (keys, tokens, labels), set once
        self._audited = False

    def _encode_prompt(self, prompt):
        # Prompt contains exactly one '<image>' placeholder (prepare_data
        # writes "<image> SVG:"). Split on it, encode the text parts.
        if prompt.count("<image>") != 1:
            raise ValueError("prompt must contain exactly one <image>, got "
                             f"{prompt.count('<image>')}: {prompt!r}")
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
        prompt_lens = []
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
            # Per-batch invariant (every item, not just the first):
            # a construction defect in any batch must fail loudly here.
            # The audit log only records batch 0; these asserts are what
            # make standard.md constraints 4-5 hold for all batches.
            if ids.count(IMAGE_TOKEN_ID) != NUM_IMAGE_TOKENS:
                raise ValueError(
                    f"batch image tokens {ids.count(IMAGE_TOKEN_ID)} != "
                    f"{NUM_IMAGE_TOKENS}")
            if [i for i, v in enumerate(seq_mask) if v] != [
                    i for i, t in enumerate(ids) if t == IMAGE_TOKEN_ID]:
                raise ValueError("images_seq_mask misaligned with image tokens")
            _plen = 1 + len(p_ids)
            if any(v != -100 for v in labels[:_plen]) or any(
                    v == -100 for v in labels[_plen:]):
                raise ValueError("labels not -100 exactly on the prompt span")
            batch_ids.append(ids)
            batch_labels.append(labels)
            batch_mask.append(seq_mask)
            prompt_lens.append(1 + len(p_ids))
            maxlen = max(maxlen, len(ids))
            # Both views must be 4D: infer() stacks images into
            # (B, 3, H, W). A 3D ori view breaks SAM's PatchEmbed
            # (Conv2d passes 3D through, then permute(0, 2, 3, 1)
            # fails with input.dim() = 3 != len(dims) = 4).
            images.append((torch.zeros((1, 3, IMAGE_SIZE, IMAGE_SIZE),
                                       dtype=torch.bfloat16),
                           image_to_tensor(f["image"]).unsqueeze(0)))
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
        ret = {
            "input_ids": input_ids,
            "attention_mask": attn,
            "labels": labels_t,
            "images": images,
            "images_seq_mask": seq_mask_t,
            "images_spatial_crop": torch.tensor(crops, dtype=torch.long),
        }
        if not self._audited:
            # First batch only: log the audit trail verify_smoke.py checks.
            # Additive logging — does not change the batch itself.
            # Token/crop counts are MEASURED from the built batch, not the
            # module constants, so a collator bug cannot self-certify.
            self._audited = True
            nonmasked = int((labels_t != -100).sum())
            total = int(labels_t.numel())
            first_labels = batch_labels[0]
            first_nonmasked = next((i for i, v in enumerate(first_labels)
                                    if v != -100), None)
            first_nonmasked_n = sum(1 for v in first_labels if v != -100)
            # images_seq_mask must mark exactly the image-token positions:
            # its True positions must equal the IMAGE_TOKEN_ID positions
            # in input_ids (both lists include the BOS offset).
            first_mask = batch_mask[0]
            mask_true_pos = [i for i, v in enumerate(first_mask) if v]
            img_pos = [i for i, t in enumerate(batch_ids[0])
                       if t == IMAGE_TOKEN_ID]
            seq_mask_aligned = (mask_true_pos == img_pos)
            self.audit = {"batch_keys": sorted(ret.keys()),
                          "image_tokens_per_image": NUM_IMAGE_TOKENS,
                          "image_tokens_counted": sum(
                              1 for t in batch_ids[0] if t == IMAGE_TOKEN_ID),
                          "spatial_crop": crops,
                          "seq_mask_true_count": len(mask_true_pos),
                          "seq_mask_aligned": seq_mask_aligned,
                          "prompt_len": prompt_lens[0],
                          "labels_len": len(first_labels),
                          "labels_first_nonmasked": first_nonmasked,
                          "labels_nonmasked_first": first_nonmasked_n,
                          "labels_nonmasked": nonmasked,
                          "labels_total": total}
            print(f"audit batch: keys={','.join(self.audit['batch_keys'])} "
                  f"image_tokens_counted={self.audit['image_tokens_counted']} "
                  f"crop={crops} seq_mask_aligned={seq_mask_aligned} "
                  f"prompt_len={prompt_lens[0]} "
                  f"labels_first_nonmasked={first_nonmasked} "
                  f"labels_nonmasked={nonmasked}/{total}", flush=True)
        return ret


class SmokeCallback(TrainerCallback):
    """Records per-step loss and prints the canonical lines that
    scripts/verify_smoke.py parses: 'step N loss X.XXXX'."""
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
    ap.add_argument("--output-dir", default=None,
                    help="override config output_dir (Modal smoke writes "
                         "under /data so volume.commit() persists it)")
    ap.add_argument("--attempt-id", default=None,
                    help="registered attempt id (from modal/app.py)")
    ap.add_argument("--smoke", action="store_true",
                    help="10-step forward() smoke (exp001): tiny sample, "
                         "prints SMOKE_PASS/SMOKE_FAIL, saves adapter.")
    ap.add_argument("--smoke-steps", type=int, default=10)
    ap.add_argument("--smoke-samples", type=int, default=8)
    args = ap.parse_args()

    if args.smoke and (args.smoke_steps < 1 or args.smoke_samples < 1):
        print(f"SMOKE_FAIL: --smoke-steps and --smoke-samples must be >= 1 "
              f"(got steps={args.smoke_steps} samples={args.smoke_samples})")
        raise SystemExit(2)
    cfg = yaml.safe_load(Path(args.config).read_text())
    print("config:", json.dumps(cfg, indent=2))
    t0 = time.time()

    data_path = Path(cfg["data"])
    if not data_path.exists() and Path("/data").exists() \
            and str(cfg["data"]).startswith("data/"):
        data_path = Path("/data") / str(cfg["data"])[len("data/"):]
    if not data_path.exists():
        print(f"SMOKE_FAIL: data file missing: {data_path}\n"
              "Run first: python scripts/prepare_data.py --split pilot --n 5000 "
              "--view FrontTopRight  (needs CAD-VGDrawing under data/cadvg/svg_raw/)")
        raise SystemExit(2)

    from transformers import AutoModel, AutoTokenizer, Trainer, TrainingArguments
    from peft import LoraConfig, get_peft_model

    tok = AutoTokenizer.from_pretrained(cfg["base_model"],
                                        revision=cfg.get("base_model_revision"),
                                        trust_remote_code=True)
    # Baidu's model-00001-of-000001.safetensors ships WITHOUT a
    # __metadata__ section, so transformers<=4.47 crashes in
    # load_state_dict (metadata is None -> AttributeError on .get()).
    # Workaround: load the state dict ourselves with safetensors
    # (which does not need __metadata__) and hand it to from_pretrained,
    # which then skips its own checkpoint loading. Keeps the official
    # transformers==4.46.3 pin. (The official infer_hf.py hits the same
    # crash with 4.46.3; this is a model-file defect, not our code.)
    from huggingface_hub import snapshot_download
    from safetensors.torch import load_file as _safetensors_load
    local_dir = Path(snapshot_download(cfg["base_model"],
                                       revision=cfg.get("base_model_revision")))
    # Training patch (exp001): the model's forward() does an in-place
    # masked_scatter_ on a view of inputs_embeds. With
    # enable_input_require_grads() on (needed for checkpointing),
    # inputs_embeds is a grad-requiring leaf and that in-place op is
    # illegal. Clone once before the vision loop so the scatter
    # targets a non-leaf; values are identical, math unchanged.
    # Applied to the cached copy (trust_remote_code loads from here);
    # idempotent, fails loudly if the anchor line moves.
    _model_file = local_dir / "modeling_unlimitedsvg.py"
    _src = _model_file.read_text()
    _anchor = "            for image, crop_shape in zip(images, images_spatial_crop):"
    _clone = ("            # exp001: clone so the in-place masked_scatter_ below\n"
              "            # targets a non-leaf (inputs_embeds is a grad leaf).\n"
              "            inputs_embeds = inputs_embeds.clone()\n")
    # The check must be for the patch AT its anchor, not for the string
    # anywhere in the file: if the string already appears in a comment
    # or elsewhere, the required patch would silently never be inserted.
    if (_clone + _anchor) not in _src:
        assert _anchor in _src, "modeling patch anchor not found"
        _src = _src.replace(_anchor, _clone + _anchor, 1)
        _model_file.write_text(_src)
        print("patched modeling_unlimitedsvg.py: clone inputs_embeds before vision loop")
    patched_model_sha256 = _file_sha(_model_file)
    ckpt = sorted(local_dir.glob("*.safetensors"))
    assert len(ckpt) == 1, f"expected 1 safetensors file, got {ckpt}"
    print(f"loading state dict directly from {ckpt[0].name} "
          "(bypasses transformers metadata check)")
    sd = _safetensors_load(str(ckpt[0]))
    model = AutoModel.from_pretrained(
        str(local_dir), state_dict=sd, trust_remote_code=True,
        torch_dtype=torch.bfloat16, attn_implementation="eager",
    ).cuda()
    del sd
    model.config.use_cache = False

    # Freeze vision encoder if the attribute exists; log what we froze.
    frozen, trainable, vision_trainable = 0, 0, 0
    for name, p in model.named_parameters():
        is_vision = _is_vision(name)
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
        raise SystemExit("No LoRA targets found — inspect linear_names above "
                         "and edit TARGET_SUBSTRINGS.")

    peft_cfg = LoraConfig(r=cfg["lora_r"], lora_alpha=cfg["lora_alpha"],
                          lora_dropout=cfg["lora_dropout"], bias="none",
                          task_type="CAUSAL_LM", target_modules=list(targets))
    model = get_peft_model(model, peft_cfg)
    model.print_trainable_parameters()
    lora_vision_trainable = sum(p.numel() for n, p in model.named_parameters()
                                if p.requires_grad and _is_vision(n))
    print(f"lora vision trainable params: {lora_vision_trainable}")
    if cfg.get("gradient_checkpointing"):
        model.gradient_checkpointing_enable(
            gradient_checkpointing_kwargs={"use_reentrant": False})
        model.enable_input_require_grads()
        # Required: without this, checkpointing swallows the graph
        # (loss has no grad_fn). It makes inputs_embeds a
        # grad-requiring leaf, which would make the model's in-place
        # masked_scatter_ illegal — but the runtime patch above
        # clones inputs_embeds first, so the scatter targets a
        # non-leaf and is legal. Values are identical.

    ds = SvgDataset(str(data_path), root=data_path.parent,
                    max_samples=args.smoke_samples if args.smoke else cfg.get("n_samples"))
    if len(ds) == 0:
        print("SMOKE_FAIL: dataset is empty (0 samples) — check data file")
        raise SystemExit(2)
    if args.smoke and len(ds) < args.smoke_samples:
        # The registered run is 8 samples; fewer means the data is not
        # ready, not that forward() failed. Fail fast before training.
        print(f"SMOKE_FAIL: dataset has {len(ds)} samples, need "
              f"{args.smoke_samples} — check data file")
        raise SystemExit(2)
    collator = SvgCollator(tok, cfg.get("max_seq_len", 3072))
    print(f"dataset: {len(ds)} samples from {cfg['data']}")

    smoke_cb = SmokeCallback()
    targs = TrainingArguments(
        output_dir=args.output_dir or args.resume
        or cfg.get("output_dir", "runs/pilot"),
        per_device_train_batch_size=cfg.get("per_device_train_batch_size", 1),
        gradient_accumulation_steps=cfg.get("gradient_accumulation_steps", 8),
        learning_rate=cfg.get("learning_rate", 1e-4),
        num_train_epochs=1 if args.smoke else cfg.get("epochs", 1),
        max_steps=args.smoke_steps if args.smoke else cfg.get("max_steps", -1),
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
    if args.resume:
        out_root = Path(args.output_dir) if args.output_dir else Path(
            cfg.get("output_dir", "runs/pilot"))
        marker = out_root / ".registered_attempt.json"
        if not marker.exists():
            print(f"SMOKE_FAIL: --resume given but no registered attempt marker "
                  f"at {marker} — resume must continue the SAME registered run")
            raise SystemExit(2)
        resume_path = Path(args.resume).resolve()
        if not resume_path.is_relative_to(out_root.resolve()):
            print(f"SMOKE_FAIL: --resume {resume_path} is outside the registered "
                  f"run dir {out_root.resolve()}")
            raise SystemExit(2)
    trainer.train(resume_from_checkpoint=args.resume)
    print(f"collator truncated {collator.truncated} sample(s) to max_seq_len")

    out_dir = Path(targs.output_dir)
    max_steps_cfg = cfg.get("max_steps", -1)
    if not args.smoke and max_steps_cfg and max_steps_cfg > 0:
        final_ckpt = out_dir / f"checkpoint-{max_steps_cfg}"
        if not final_ckpt.exists():
            print(f"SMOKE_FAIL: registered run did not produce {final_ckpt} "
                  f"(resumed run must reach step {max_steps_cfg})")
            raise SystemExit(2)
    adapter_dir = out_dir / "adapter"
    model.save_pretrained(adapter_dir)
    tok.save_pretrained(adapter_dir)
    # Binding: ties the saved adapter to this run's checkpoint/config/base.
    # eval_render.py verifies it; h002_tally.py requires it for the LoRA arm.
    import hashlib
    h = hashlib.sha256()
    for name in ("adapter_model.safetensors", "adapter_config.json"):
        f = adapter_dir / name
        if f.is_file():
            h.update(name.encode())
            h.update(f.read_bytes())
    max_steps_cfg = cfg.get("max_steps", -1)
    binding = {
        "adapter_sha256": h.hexdigest(),
        "checkpoint": (f"checkpoint-{max_steps_cfg}"
                       if max_steps_cfg and max_steps_cfg > 0 else "smoke"),
        "step": max_steps_cfg if max_steps_cfg and max_steps_cfg > 0 else 0,
        "seed": cfg.get("seed", 42),
        "base_model": cfg["base_model"],
        "base_model_revision": cfg.get("base_model_revision"),
        "attempt_id": args.attempt_id,
        "config_sha256": hashlib.sha256(
            Path(args.config).read_bytes()).hexdigest(),
        "data_sha256": hashlib.sha256(data_path.read_bytes()).hexdigest(),
    }
    (adapter_dir / "binding.json").write_text(json.dumps(binding, indent=2))
    print(f"adapter saved to {adapter_dir} (binding: {binding['checkpoint']})")

    secs = time.time() - t0
    gpu = torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu"
    print(f"gpu={gpu} secs={secs:.0f}")
    if args.smoke:
        losses = smoke_cb.losses
        # L4 $0.80/h GPU + ~$0.45/h CPU/mem overhead (docs/MODAL_EVAL.md).
        est = secs / 3600 * 1.25
        # Code traceability: sha256 of the files that decide the verdict,
        # so the run is auditable even where the worktree is not a git repo
        # (the PC copy is rsynced without .git).
        repo_root = Path(__file__).resolve().parent.parent
        audit = collator.audit or {}
        report = {"losses": losses, "first": losses[0] if losses else None,
                  "last": losses[-1] if losses else None, "steps": len(losses),
                  "gpu": gpu, "secs": round(secs, 1), "est_cost_usd": round(est, 4),
                  "truncated": collator.truncated,
                  "batch_keys": audit.get("batch_keys"),
                  "image_tokens_per_image": audit.get("image_tokens_per_image"),
                  "image_tokens_counted": audit.get("image_tokens_counted"),
                  "spatial_crop": audit.get("spatial_crop"),
                  "seq_mask_true_count": audit.get("seq_mask_true_count"),
                  "seq_mask_aligned": audit.get("seq_mask_aligned"),
                  "prompt_len": audit.get("prompt_len"),
                  "labels_len": audit.get("labels_len"),
                  "labels_first_nonmasked": audit.get("labels_first_nonmasked"),
                  "labels_nonmasked_first": audit.get("labels_nonmasked_first"),
                  "labels_nonmasked": audit.get("labels_nonmasked"),
                  "labels_total": audit.get("labels_total"),
                  "vision_trainable_params": vision_trainable,
                  "lora_vision_trainable": lora_vision_trainable,
                  "adapter_saved": adapter_dir.is_dir(),
                  "smoke_steps_requested": args.smoke_steps,
                  "smoke_samples": args.smoke_samples,
                  "samples_actual": len(ds),
                  "sample_images": [r["image"] for r in ds.rows],
                  "data_sha256": _file_sha(data_path),
                  "versions": _versions(),
                  "lora_r": cfg["lora_r"],
                  "config_sha256": _file_sha(Path(args.config)),
                  "model_revision": local_dir.name,
                  "patched_model_sha256": patched_model_sha256,
                  "argv": sys.argv,
                  "code_sha256": {
                      "scripts/train_lora.py": _file_sha(Path(__file__)),
                      "scripts/verify_smoke.py": _file_sha(repo_root / "scripts" / "verify_smoke.py"),
                      "modal/app.py": _file_sha(repo_root / "modal" / "app.py"),
                      "runs/r001-pilot-smoke/check.sh": _file_sha(
                          repo_root / "runs" / "r001-pilot-smoke" / "check.sh"),
                      "runs/r001-pilot-smoke/standard.md": _file_sha(
                          repo_root / "runs" / "r001-pilot-smoke" / "standard.md"),
                      "runs/r001-pilot-smoke/negatives.md": _file_sha(
                          repo_root / "runs" / "r001-pilot-smoke" / "negatives.md"),
                  }}
        (out_dir / "smoke_report.json").write_text(json.dumps(report, indent=2))
        print("smoke_report:", json.dumps(report))
        # Strict: exactly the requested number of steps, all finite,
        # last < first. A short run (crash, early exit) is NOT a pass.
        ok = (len(losses) >= 1 and len(losses) == args.smoke_steps
              and all(math.isfinite(x) for x in losses)
              and losses[-1] < losses[0])
        if ok:
            print(f"SMOKE_PASS loss {losses[0]:.4f} -> {losses[-1]:.4f} "
                  f"steps={len(losses)} gpu={gpu} secs={secs:.0f} est_cost=${est:.4f}")
        else:
            if len(losses) != args.smoke_steps:
                print(f"SMOKE_FAIL: only {len(losses)}/{args.smoke_steps} steps "
                      f"logged (losses={losses})")
            else:
                print("SMOKE_FAIL: loss did not decrease over the smoke steps "
                      f"(losses={losses})")
            raise SystemExit(1)
    else:
        print(f"train done in {secs:.0f}s; adapter at {adapter_dir}")


if __name__ == "__main__":
    main()
