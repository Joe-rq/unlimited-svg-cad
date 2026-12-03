# Modal $30/month evaluation — Unlimited-SVG CAD LoRA

Date: 2026-12-01. Prices checked against Modal's pricing page
(Starter: $0/mo + $30/mo free credits, 250 containers, 10 GPU
concurrency) and secondary rate cards re-verified Oct 2026.
Modal bills per second: GPU + CPU + memory separately. Official page
does not render GPU per-second rates in plain text; the per-hour
figures below are the published per-second rates × 3,600 from
continuumcode / budgetforge / dupple, all agreeing.

## Verdict

**$30/month covers the pilot (5k) and eval — it does NOT cover a
20k run in one month, and the full 157k × 1 epoch is ~$271, not ~$27.**

Measured 2026-12-01 (exp001 exploratory smoke, L4): **4.95 s/sample**
(0.202 samples/s, train_runtime 396 s for 8 samples × 10 steps), not
the 0.50 s/sample estimated before. Cost at $1.244/h all-in (L4 $0.80 +
CPU/mem $0.444):

- Pilot (5k samples, L4): **~$8.55 total, ~6.9 h** (was estimated $0.90)
- 20k samples (L4): **~$34 total, ~27.5 h** — over the $30/mo budget
- 50k samples (L4): **~$86 total, ~68.8 h**
- Full 157,591 × 1 epoch (L4): **~$270 total, ~217 h** — ~9 months of
  free credits at $30/mo, or a paid tier
- A100-40GB (unmeasured): even at 2× L4 throughput, ~$277 for the full
  run ($2.55/h all-in × ~108 h) — faster wall time, same cost. A100
  only helps cost if throughput scales better than 2× (bigger batch,
  less checkpointing).

Recommended split (revised from measured values):

- **Month 1 ($30):** pilot 5k (~$8.55) + eval + retries. Learn the
  pilot's true sec/sample and eval quality before committing further.
- **After Month 1, decide:** (a) 20k split across two months' credits
  (~$17/mo), (b) pay-as-you-go beyond $30, (c) optimize throughput
  (batch size, A100 with bigger batch, shorter seq), or (d) reduce
  scope (20k single-view as the real run instead of 157k).

## Per-GPU table (training only, seq ~2,500 tokens, LoRA, frozen encoder)

Measured (2026-12-01 exp001 smoke): **L4 4.95 s/sample**. All other
GPUs below are still the old estimates — the L4 measurement came in
~10× the original estimate, so do not budget from them; measure before
committing. CPU+memory overhead assumed 4 CPU cores + 32 GiB:
$0.047/core-h × 4 + $0.008/GiB-h × 32 ≈ $0.45/h on top of GPU.

| GPU | VRAM | $/h GPU | h for $30 (GPU only) | 5k | 20k | 50k | 157k (GPU only) |
|---|---|---|---|---|---|---|---|
| T4 | 16 GB | $0.59 | 50.8 h | — | — | — | — |
| L4 | 24 GB | $0.80 | 37.5 h | $5.50 | $22.00 | $55.00 | $173.35 |
| A10 | 24 GB | $1.10 | 27.2 h | $0.69 | $2.75 | $6.88 | $21.67 |
| L40S | 48 GB | $1.95 | 15.4 h | $0.81 | $3.25 | $8.12 | $25.61 |
| A100 40GB | 40 GB | $2.10 | 14.3 h | $0.73 | $2.92 | $7.29 | $22.98 |
| A100 80GB | 80 GB | $2.50 | 12.0 h | — | — | — | — |
| H100 | 80 GB | $3.95 | 7.6 h | — | — | — | — |

(The L4 column is GPU-only; all-in at $1.244/h: 5k $8.55, 20k $34.21,
50k $85.55, 157k $269.56. The A10/L40S/A100/H100 columns still use the
old pre-measurement sec/sample estimates.)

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
  done in one sitting, use this. **Unmeasured** — the 2× figure is an
  assumption; verify on a short A100 run before budgeting the full run
  on it.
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

1. **sec/sample is now measured for L4: 4.95 s/sample** (exp001 smoke,
   2026-12-01). Why ~10× the 0.50 estimate: 2048×2048 image → 1057
   vision tokens + SVG target truncated at max_seq_len 3072 (12.5% of
   micro-batches truncated), gradient checkpointing on, MoE routing,
   frozen vision encoder still run every step. The pilot 5k run will
   confirm whether 4.95 holds at 500 steps; if batch size or A100
   changes throughput, re-measure before budgeting larger runs.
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
