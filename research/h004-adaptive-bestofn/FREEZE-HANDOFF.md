# h004 冻结交接（给 Sato）

> 日期：2026-12-08 ｜ 状态：第 4 轮双谱系评审通过后使用
> 纪律：`foreknowledge.human` 与 receipt 签名只能 Sato 填/签；下列涉及签名的步骤请本人执行。

## 冻结前状态

- `research/h004-adaptive-bestofn/prereg.md`：部署一致新采样版；`foreknowledge.human` 留空。
- 预冻结探索（不进入 manifest）：`runs/h004-bestofn/h004-gate/v2_pilot_*`（vLLM `4@42 → 4@47 → 1@42`，tau=0.90）。
- smoke：`runs/h004-bestofn/h004-gate/vllm_smoke_{off,on}_final.json`（逐请求判据均 pass）。
- 第 1–3 轮评审与响应：`research/h004-adaptive-bestofn/review/`。
- **正式 freeze-manifest 尚未生成**，必须按下列顺序在 prereg commit 后生成。

## 冻结步骤（Sato 执行）

1. **填 `foreknowledge.human`**（1–8，prereg.md 第 5 行），不要动其他内容。
2. **格式闸**：
   ```bash
   cd /Users/qrq/AI/code/02-work/unlimited-svg-cad
   uv run --no-project python3 ~/.claude/skills/rd-prereg/scripts/check_prereg.py check research/h004-adaptive-bestofn/prereg.md
   ```
   必须 exit 0。
3. **prereg 单独 commit**：
   ```bash
   git add research/h004-adaptive-bestofn/prereg.md
   git commit -m "docs: freeze h004 prereg (deployment-consistent adaptive early stop)"
   PREREG_COMMIT=$(git rev-parse --short HEAD)
   ```
4. **正式 pilot 标定（commit 之后重跑）**：
   ```bash
   modal run modal/h004_vllm_cost.py --dataset pilot --mode base --attempt final
   mkdir -p runs/h004-bestofn/h004-gate/final
   for f in pilot_base_report.json pilot_base_summary.json pilot_base_rows.jsonl; do
     modal volume get unlimited-svg-cad "runs/h004-vllm/pilot/final/$f" "runs/h004-bestofn/h004-gate/final/$f" --force
   done
   python3 scripts/h004_early_stop.py calibrate \
     --report runs/h004-bestofn/h004-gate/final/pilot_base_report.json \
     --report-sha "$(shasum -a 256 runs/h004-bestofn/h004-gate/final/pilot_base_report.json | cut -d' ' -f1)" \
     --expected-parts 24 \
     --out runs/h004-bestofn/h004-gate/final/pilot_calibration.json
   ```
5. **生成最终 manifest**（强制绑定 commit、pilot rows/summary、smoke）：
   ```bash
   python3 scripts/h004_freeze_manifest.py \
     --calibration runs/h004-bestofn/h004-gate/final/pilot_calibration.json \
     --calibration-report runs/h004-bestofn/h004-gate/final/pilot_base_report.json \
     --pilot-rows runs/h004-bestofn/h004-gate/final/pilot_base_rows.jsonl \
     --pilot-summary runs/h004-bestofn/h004-gate/final/pilot_base_summary.json \
     --smoke-on runs/h004-bestofn/h004-gate/vllm_smoke_on_final.json \
     --smoke-off runs/h004-bestofn/h004-gate/vllm_smoke_off_final.json \
     --prereg-commit "$PREREG_COMMIT" \
     --out research/h004-adaptive-bestofn/freeze-manifest.json
   ```
6. **生成 receipt 并签名**（签名只能本人；review 用第 4 轮两份）：
   ```bash
   uv run --no-project python3 ~/.claude/skills/rd-prereg/scripts/check_prereg.py receipt \
     research/h004-adaptive-bestofn/prereg.md \
     --signed-off-by "Sato" \
     --review research/h004-adaptive-bestofn/review/rd-prereg-round4-<ts>-gpt-6.2-sol.md \
     --review research/h004-adaptive-bestofn/review/rd-prereg-round4-<ts>-step-5.md \
     --commit "$PREREG_COMMIT"
   ```
   补 manifest 哈希（Gate 强制）：
   ```bash
   python3 - <<'PY'
   import hashlib, json
   from pathlib import Path
   manifest = Path('research/h004-adaptive-bestofn/freeze-manifest.json')
   receipt = Path('research/h004-adaptive-bestofn/prereg.receipt.json')
   data = json.loads(receipt.read_text())
   data['manifest_sha256'] = hashlib.sha256(manifest.read_bytes()).hexdigest()
   receipt.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
   PY
   ```
7. **receipt 另 commit**（manifest + receipt）：
   ```bash
   git add research/h004-adaptive-bestofn/freeze-manifest.json research/h004-adaptive-bestofn/prereg.receipt.json
   git commit -m "docs: seal h004 freeze receipt"
   git push origin main
   ```

## 冻结后跑 Gate（预计 $1.0–1.2，上限 $3）

先读冻结 tau，不要手写：

```bash
TAU=$(python3 -c "import json;print(json.load(open('research/h004-adaptive-bestofn/freeze-manifest.json'))['calibration']['tau'])")
```

按 标定 → 质量 → 成本 顺序。质量明确失败时，Gate 允许成本缺失并直接判 failure，不必启动 66 分钟的 HF 基线。

```bash
# 质量臂（confirm 36，vLLM early + eval base；约 5–8 分钟）
modal run modal/h004_vllm_cost.py --dataset confirm --mode early --tau "$TAU" --eval-base --attempt gate

# 若质量通过，再跑成本两臂：
# 当前 HF 串行 N=8 基线（pilot 24；约 66 分钟）
modal run modal/h004_cost.py --dataset pilot --mode base --attempt gate
# vLLM 早停成本臂（pilot 24；约 2 分钟）
modal run modal/h004_vllm_cost.py --dataset pilot --mode early --tau "$TAU" --attempt gate
```

下载（注意 HF summary 文件名是 `base_summary.json`）：

```bash
mkdir -p runs/h004-bestofn/h004-gate/final
for f in confirm_early_report.json confirm_early_summary.json confirm_early_rows.jsonl; do
  modal volume get unlimited-svg-cad "runs/h004-vllm/confirm/gate/$f" "runs/h004-bestofn/h004-gate/final/quality_$f" --force
done
for f in pilot_base_report.json base_summary.json pilot_base_rows.jsonl; do
  modal volume get unlimited-svg-cad "runs/h004/pilot/gate/$f" "runs/h004-bestofn/h004-gate/final/hf_$f" --force
done
for f in pilot_early_report.json pilot_early_summary.json pilot_early_rows.jsonl; do
  modal volume get unlimited-svg-cad "runs/h004-vllm/pilot/gate/$f" "runs/h004-bestofn/h004-gate/final/cost_$f" --force
done
```

机械终判（`--spend-usd` 必填，填 Modal 实际账单或上界）：

```bash
python3 scripts/h004_gate.py \
  --manifest research/h004-adaptive-bestofn/freeze-manifest.json \
  --receipt research/h004-adaptive-bestofn/prereg.receipt.json \
  --pilot-rows runs/h004-bestofn/h004-gate/final/pilot_base_rows.jsonl \
  --pilot-summary runs/h004-bestofn/h004-gate/final/pilot_base_summary.json \
  --hf-rows runs/h004-bestofn/h004-gate/final/hf_pilot_base_rows.jsonl \
  --hf-summary runs/h004-bestofn/h004-gate/final/hf_base_summary.json \
  --vllm-rows runs/h004-bestofn/h004-gate/final/cost_pilot_early_rows.jsonl \
  --vllm-summary runs/h004-bestofn/h004-gate/final/cost_pilot_early_summary.json \
  --quality-rows runs/h004-bestofn/h004-gate/final/quality_confirm_early_rows.jsonl \
  --quality-summary runs/h004-bestofn/h004-gate/final/quality_confirm_early_summary.json \
  --spend-usd <实际花费> \
  --out runs/h004-bestofn/h004-gate/final/verdict.json
```

判决为 `success` / `failure` / `uncertain`，证据哈希写入 verdict。若 `uncertain`，按 prereg 的完整性规则处理，不事后改判据。

## 注意

- 冻结后任何脚本/prereg/manifest 修改都会使哈希失效；Gate 会判 `uncertain`。
- 正式 pilot 标定必须在 prereg commit 之后；v2 只作预冻结探索，不进入 manifest。
- 若 Gate 运行中断，保留已写 rows；重跑同一 attempt 会 resume，但 Gate 仍要求完整 24/36 件。
- 本轮验证对象是 vLLM early harness 策略，不声称生产部署命令已验证。
- 实际花费会记入 `state/board.md` 与 issue #16 评论。
