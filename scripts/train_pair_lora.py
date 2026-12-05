#!/usr/bin/env python3
"""h003-B: pairwise LoRA training (chosen=clean, rejected=corrupted).

loss = -logsigmoid(beta*(logp_chosen - logp_rejected)) + aux*CE(chosen)
using the model's own per-sequence CE (mean over target tokens):
  logp ~= -loss.
New file: does not modify the frozen h002 training path.

Smoke: --steps 20 (exploratory, not a registered run).
Registered (later): --steps 500, save checkpoints 100..500 under --output-dir.

Usage:
  python3 scripts/train_pair_lora.py --config configs/lora_h003_pair.yaml --steps 20
"""
import argparse
import json
import time
from pathlib import Path

import torch
import yaml
from PIL import Image

import train_lora as tl


def load_model(cfg):
    from transformers import AutoModel, AutoTokenizer
    from peft import LoraConfig, get_peft_model

    tok = AutoTokenizer.from_pretrained(cfg["base_model"],
                                        revision=cfg.get("base_model_revision"),
                                        trust_remote_code=True)
    from huggingface_hub import snapshot_download
    from safetensors.torch import load_file as _load
    local_dir = Path(snapshot_download(cfg["base_model"],
                                       revision=cfg.get("base_model_revision")))
    mf = local_dir / "modeling_unlimitedsvg.py"
    src = mf.read_text()
    anchor = "            for image, crop_shape in zip(images, images_spatial_crop):"
    clone = ("            # exp001: clone so the in-place masked_scatter_ below\n"
             "            # targets a non-leaf (inputs_embeds is a grad leaf).\n"
             "            inputs_embeds = inputs_embeds.clone()\n")
    if (clone + anchor) not in src:
        assert anchor in src, "modeling patch anchor not found"
        mf.write_text(src.replace(anchor, clone + anchor, 1))
    ckpt = sorted(local_dir.glob("*.safetensors"))
    assert len(ckpt) == 1, ckpt
    sd = _load(str(ckpt[0]))
    model = AutoModel.from_pretrained(str(local_dir), state_dict=sd,
                                      trust_remote_code=True,
                                      torch_dtype=torch.bfloat16,
                                      attn_implementation="eager").cuda()
    del sd
    model.config.use_cache = False
    for name, p in model.named_parameters():
        if cfg.get("freeze_vision") and tl._is_vision(name):
            p.requires_grad = False
    linears = [n for n, m in model.named_modules() if isinstance(m, torch.nn.Linear)]
    targets = sorted({n.split(".")[-1] for n in linears
                      if any(s in n for s in tl.TARGET_SUBSTRINGS)
                      and not tl._is_vision(n)})
    assert targets, "no LoRA targets"
    model = get_peft_model(model, LoraConfig(
        r=cfg["lora_r"], lora_alpha=cfg["lora_alpha"],
        lora_dropout=cfg["lora_dropout"], bias="none",
        task_type="CAUSAL_LM", target_modules=targets))
    model.gradient_checkpointing_enable(
        gradient_checkpointing_kwargs={"use_reentrant": False})
    model.enable_input_require_grads()
    model.print_trainable_parameters()
    return tok, model


class PairDataset(torch.utils.data.Dataset):
    def __init__(self, path, root, max_samples=None):
        self.rows = [json.loads(l) for l in Path(path).read_text().splitlines()
                     if l.strip()]
        if max_samples:
            self.rows = self.rows[:max_samples]
        self.root = Path(root)
        self.pairs = [(Path(root) / r["image"], r) for r in self.rows]

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, i):
        p, r = self.pairs[i]
        with Image.open(p) as im:
            img = im.copy()
        return {"image": img, "prompt": r["prompt"], "r": r}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--steps", type=int, default=None)
    ap.add_argument("--output-dir", default=None)
    a = ap.parse_args()
    cfg = yaml.safe_load(Path(a.config).read_text())
    import random
    import numpy as np
    seed = int(cfg.get("seed", 42))
    random.seed(seed); np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)
    data = Path(cfg["data"])
    if not data.exists() and Path("/data").exists() and str(cfg["data"]).startswith("data/"):
        data = Path("/data") / str(cfg["data"])[len("data/"):]
    assert data.exists(), data
    steps = a.steps or cfg.get("max_steps", 500)
    out = Path(a.output_dir or cfg.get("output_dir", "runs/h003-pair"))
    out.mkdir(parents=True, exist_ok=True)
    tok, model = load_model(cfg)
    coll = tl.SvgCollator(tok, cfg.get("max_seq_len", 3072))
    ds = PairDataset(data, data.parent)
    opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad],
                            lr=cfg.get("learning_rate", 1e-4))
    beta, aux = cfg.get("beta", 0.1), cfg.get("aux_ce", 0.1)
    accum = cfg.get("gradient_accumulation_steps", 8)
    model.train()
    torch.manual_seed(seed)
    t0 = time.time()
    g = torch.Generator(); g.manual_seed(seed)
    it = iter(torch.utils.data.DataLoader(ds, batch_size=1, shuffle=True,
                                          generator=g,
                                          collate_fn=lambda x: x[0]))
    for step in range(1, steps + 1):
        loss_sum = 0.0
        opt.zero_grad()
        for _ in range(accum):
            try:
                item = next(it)
            except StopIteration:
                it = iter(torch.utils.data.DataLoader(
                    ds, batch_size=1, shuffle=True, generator=g,
                    collate_fn=lambda x: x[0]))
                item = next(it)
            chosen = coll([{"image": item["image"], "prompt": item["prompt"],
                            "target": item["r"]["chosen"]}])
            rejected = coll([{"image": item["image"], "prompt": item["prompt"],
                              "target": item["r"]["rejected"]}])
            lc = model(**{k: (v.cuda() if torch.is_tensor(v) else
                              [(a.cuda(), b.cuda()) for a, b in v]
                              if k == "images" else v)
                          for k, v in chosen.items()}).loss
            lr_ = model(**{k: (v.cuda() if torch.is_tensor(v) else
                               [(a.cuda(), b.cuda()) for a, b in v]
                               if k == "images" else v)
                           for k, v in rejected.items()}).loss
            margin = lr_ - lc
            loss = (-torch.nn.functional.logsigmoid(beta * margin)
                    + aux * lc) / accum
            loss.backward()
            loss_sum += float(loss) * accum
        torch.nn.utils.clip_grad_norm_(
            [p for p in model.parameters() if p.requires_grad], 1.0)
        opt.step()
        if step == 1 or step % 5 == 0 or step == steps:
            print(json.dumps({"step": step, "loss": round(loss_sum / accum, 4),
                              "chosen_ce": round(float(lc), 4),
                              "rejected_ce": round(float(lr_), 4),
                              "margin": round(float(margin.detach()), 4)}), flush=True)
    adapter = out / "adapter"
    model.save_pretrained(adapter)
    tok.save_pretrained(adapter)
    import hashlib
    h = hashlib.sha256()
    for name in ("adapter_model.safetensors", "adapter_config.json"):
        f = adapter / name
        if f.is_file():
            h.update(name.encode()); h.update(f.read_bytes())
    (adapter / "binding.json").write_text(json.dumps({
        "adapter_sha256": h.hexdigest(),
        "checkpoint": "smoke" if steps < cfg.get("max_steps", 500) else
                      f"checkpoint-{steps}",
        "step": steps, "seed": cfg.get("seed", 42),
        "base_model": cfg["base_model"],
        "base_model_revision": cfg.get("base_model_revision"),
        "config_sha256": hashlib.sha256(Path(a.config).read_bytes()).hexdigest(),
        "data_sha256": hashlib.sha256(data.read_bytes()).hexdigest(),
    }, indent=2))
    print(json.dumps({"adapter": str(adapter), "secs": round(time.time() - t0, 1)}))


if __name__ == "__main__":
    main()
