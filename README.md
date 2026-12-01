# unlimited-svg-cad

LoRA post-training for Baidu `baidu/Unlimited-SVG` on mechanical CAD engineering drawings.

Base model: 3.3B MoE (0.5B activated / token), DeepSeek-OCR DeepEncoder, MIT.
Task: raster image → structured, editable SVG. This repo adapts it to
mechanical CAD: single-view orthographic / isometric drawings first,
then multi-view.

Dataset (primary): **CAD-VGDrawing** (Drawing2CAD, ACM MM 2025) —
157,591 SVG→CAD pairs, each model with 4 views (Front / Top / Right /
FrontTopRight), SVG pre-processed (path simplification, dedup, reordering,
200×200 viewBox). Source models are DeepCAD (178,238). No text /
dimension annotations in the SVG — geometry only (LineTo + CubicBézier).
See `docs/DATASET.md`.

## Plan (3 stages)

| Stage | Data | Goal |
|---|---|---|
| 0. Pilot | 5,000 single-view (isometric) | Prove the LoRA pipeline end-to-end on Modal L4, measure $/1k samples |
| 1. Single-view | 20,000–50,000 single-view | Real CAD contour quality; render-and-compare eval |
| 2. Full | 157,591 single-view (1 epoch) | Full pass; then 3-/4-view if Stage 1 holds |

Freeze the vision encoder (DeepEncoder). Train the language decoder
with LoRA only. Full fine-tuning is not attempted on a single GPU —
see `docs/MODAL_EVAL.md` for the arithmetic.

## Quickstart (Modal, Sato runs this — see below)

```bash
# 1. Get the data (manual: Drawing2CAD Google Drive link in docs/DATASET.md)
#    Extract under data/cadvg/ so that data/cadvg/svg_raw/ exists.
# 2. Prepare 5k pilot pairs (PNG 2048 + JSONL)
python scripts/prepare_data.py --split pilot --n 5000 --view FrontTopRight
# 3. Train on Modal (L4, ~$1 for the pilot)
modal run modal/app.py::train --config configs/lora_pilot.yaml
# 4. Eval: render + compare on 100 held-out drawings
modal run modal/app.py::evaluate --adapter runs/pilot --n 100
```

Local smoke test (no GPU, data prep only):

```bash
pip install -r requirements.txt
python scripts/prepare_data.py --split pilot --n 20 --view FrontTopRight --dry-run
```

## Layout

```
configs/            lora_pilot.yaml, lora_single_view.yaml
scripts/
  prepare_data.py   CAD-VGDrawing SVG -> PNG (2048) + JSONL (prompt "<image> SVG:")
  train_lora.py     HF Trainer + PEFT LoRA, freeze vision encoder
  eval_render.py    generate SVG -> render -> pixel / XML / token metrics
  estimate_cost.py  Modal $ estimator (GPU + CPU + mem)
modal/
  app.py            Modal App: train / evaluate / inference-smoke
  README-modal.md   Modal setup, incl. the login caveat
docs/
  DATASET.md        CAD screening: why CAD-VGDrawing, token budget
  MODAL_EVAL.md     $30/mo verdict, per-GPU table, risks
```

## Modal login caveat (important)

Muse cannot log in to Modal from this host: Modal auth is a two-part
token (ID + secret) that the secure vault cannot store, and the
`modal token new` web-login flow surfaces no confirmation link here.
**Do not paste a Modal token in chat.** Run `modal setup` on your own
machine once; the token never leaves that machine. All `modal run`
commands in this repo are meant to be run by you, from a machine where
you are already logged in to Modal.

## Licences / provenance

- Base model `baidu/Unlimited-SVG`: MIT.
- This repo: MIT (see LICENSE).
- CAD-VGDrawing: derived from DeepCAD. DeepCAD's data licence is not
  stated clearly — check before any commercial use. ArchCAD / Fusion 360
  Gallery / SVGX-SFT-1M are non-commercial only and are NOT used here.
- No training data is committed to this repo (`data/` is gitignored).
  Only code, configs and docs are pushed.
