# Modal

## Setup (run once, on your own machine)

```bash
pip install modal
modal setup
```

`modal setup` opens a browser login and writes a two-part token
(ID + secret) to `~/.modal.toml` on that machine. **Do not paste
that token in chat, and do not send it to Muse.** Muse cannot log
in to Modal from its host — the vault cannot store a two-part
token and the web-login flow surfaces no confirmation link there.
All commands below are run by you, from a machine where you are
already logged in.

## Run

```bash
# Pilot train (L4, configs/lora_pilot.yaml)
modal run modal/app.py::train --config configs/lora_pilot.yaml

# Resume after preemption (checkpoints live on the Volume)
modal run modal/app.py::train --config configs/lora_pilot.yaml --resume runs/pilot

# Eval 100 held-out drawings
modal run modal/app.py::evaluate --adapter runs/pilot --n 100

# Inference smoke (1 drawing, no training)
modal run modal/app.py::smoke --image data/cadvg/pilot/00001.png
```

## What the app does

- Image: CUDA 12.4, Python 3.12, torch 2.6.0, transformers 4.46.3,
  peft, trl, datasets, cairosvg, pillow — pinned to match
  Unlimited-SVG's `infer_hf.py`.
- GPU: configurable per run (`--gpu L4` / `A100-40GB` / `L40S`).
  Default is L4. Functions (not Sandboxes) — preemptible by
  default, so training checkpoints to the Volume every 500 steps.
- Volume `unlimited-svg-cad`: `data/` (prepared pairs),
  `runs/` (adapters + checkpoints), `logs/`. First 1 TiB free.
- Timeout: set explicitly per function (train: 24 h max in code;
  Modal's default is shorter — do not rely on it).

## Cost control

- Set a workspace budget in Modal ($30) before the first run.
- The pilot exists to measure true sec/sample. Do not launch the
  full 157k run until the pilot's measured cost is in
  `runs/pilot/cost.json`.
