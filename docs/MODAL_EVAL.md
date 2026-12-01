# Modal $30/month evaluation — Unlimited-SVG CAD LoRA

Date: 2026-12-01. Prices checked against Modal's pricing page
(Starter: $0/mo + $30/mo free credits, 250 containers, 10 GPU
concurrency) and secondary rate cards re-verified Oct 2026.
Modal bills per second: GPU + CPU + memory separately. Official page
does not render GPU per-second rates in plain text; the per-hour
figures below are the published per-second rates × 3,600 from
continuumcode / budgetforge / dupple, all agreeing.

## Verdict

**Yes — $30/month is enough for the pilot and a real single-view run,
not enough for the full 157k × 1 epoch in one month without splitting.**

- Pilot (5k samples, L4): **~$0.90 total, ~0.7 h**
- 20k samples (L4): **~$3.50 total, ~2.8 h**
- 50k samples (L4): **~$8.70 total, ~6.9 h**
- Full 157,591 × 1 epoch (L4): **~$27 total, ~21.9 h** — fits on paper,
  leaves ~$3 for image build, eval generation and retries. Too tight.
- Full run on A100-40GB: **~$28 total, ~10.9 h** — same cost, half the
  wall time, 40 GB VRAM lets you raise batch size and drop gradient
  checkpointing. Best single-month option for the full run.

Recommended split across the monthly renewal (credits renew, do not
roll over — verify in your workspace):

- **Month 1 ($30):** pilot 5k + 20k single-view + eval. Expected spend
  ~$5–8. Learn the true sec/sample on your data before committing.
- **Month 2 ($30):** full 157k on A100-40GB (~$28) OR L4 across two
  sessions (~$27). Keep $2–3 buffer for eval.

## Per-GPU table (training only, seq ~2,500 tokens, LoRA, frozen encoder)

Assumed throughput (estimate, NOT measured — measure in the pilot):
L4 0.50 s/sample, A10 0.45, L40S 0.30, A100-40GB 0.25.
CPU+memory overhead assumed 4 CPU cores + 32 GiB:
$0.047/core-h × 4 + $0.008/GiB-h × 32 ≈ $0.45/h on top of GPU.

| GPU | VRAM | $/h GPU | h for $30 (GPU only) | 5k | 20k | 50k | 157k (GPU only) |
|---|---|---|---|---|---|---|---|
| T4 | 16 GB | $0.59 | 50.8 h | — | — | — | — |
| L4 | 24 GB | $0.80 | 37.5 h | $0.56 | $2.22 | $5.56 | $17.51 |
| A10 | 24 GB | $1.10 | 27.2 h | $0.69 | $2.75 | $6.88 | $21.67 |
| L40S | 48 GB | $1.95 | 15.4 h | $0.81 | $3.25 | $8.12 | $25.61 |
| A100 40GB | 40 GB | $2.10 | 14.3 h | $0.73 | $2.92 | $7.29 | $22.98 |
| A100 80GB | 80 GB | $2.50 | 12.0 h | — | — | — | — |
| H100 | 80 GB | $3.95 | 7.6 h | — | — | — | — |

T4 is listed for completeness only: 16 GB is expected to OOM on
BF16 LoRA training for this model (weights 6.67 GB + activations for
2,500-token sequences + frozen encoder). Do not use T4 for training.

## Why L4 is the pilot GPU, A100 the full-run GPU

- **L4 (24 GB):** cheapest per hour that fits. Weights 6.67 GB BF16 +
  LoRA optimizer (small) + activations with gradient checkpointing
  fits in 24 GB at batch 1–2, seq ≤ 3,072. Slowest, but $30 buys
  37.5 GPU-hours — the most wall time per dollar.
- **A100-40GB:** ~2× the throughput of L4 at 2.6× the price, so
  cost per sample is similar, but wall time halves and 40 GB lets
  you use batch 4 and less checkpointing. If you want the full run
  done in one sitting, use this.
- **L40S (48 GB):** middle ground, $1.95/h, 15.4 h for $30. Use it
  if A100-40GB is unavailable in your region.

## What the $30 does NOT cover

- **Image build:** first `modal run` builds the CUDA image
  (~10–15 min of CPU time, a few $ at most if cached; rebuilds are
  cached — do not rebuild per run).
- **Eval generation:** Unlimited-SVG generates up to 10k+ tokens per
  drawing autoregressively. 100 eval drawings ≈ 1–1.5 h on L4
  (~$1–1.50). Budget it separately; eval on a 20-drawing subset
  first.
- **Data download:** CAD-VGDrawing is a Google Drive download
  (manual, outside Modal). Upload once to a Modal Volume; do not
  re-download per run. Volume: first 1 TiB free.
- **Retries / preemption:** Modal Functions are preemptible by
  default. Training must checkpoint to the Volume every N steps
  (this repo: every 500 steps) and resume with `--resume`. Do not
  run training in a Sandbox — Sandboxes bill at 3× non-preemptible
  rates.
- **Full fine-tuning:** not in budget. Full-param + AdamW for 3.3B
  needs 50 GB+ before activations. LoRA only on $30/mo.

## Risks / unknowns (measure in the pilot)

1. **sec/sample is an estimate.** True throughput depends on
   gradient checkpointing, MoE routing, vision-encoder forward
   (frozen but still run), and dataloading. The pilot's job is to
   measure it; if it is 2× slower, the full L4 run is ~$55 and
   must split across two months or move to A100.
2. **Modal GPU availability by region** varies; L4/A100 may queue.
   Set a region explicitly in `modal/app.py` if one is slow.
3. **Credits expire monthly** (Starter renews $30/mo; confirm
   rollover in your workspace — assume no rollover).
4. **Set a workspace budget** in Modal so a runaway job cannot
   exceed $30. The repo's configs cap steps; the budget is the
   backstop.

## Reproduce the numbers

```bash
python scripts/estimate_cost.py --gpu L4 --n 20000
python scripts/estimate_cost.py --gpu A100-40GB --n 157591
```
