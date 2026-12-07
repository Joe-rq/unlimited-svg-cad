# Best-of-N 部署接口（N=8）

> 脚本：`scripts/deploy_bestofn.py` ｜ 评估：`DEPLOY-EVAL.md` ｜ 确认：`CONFIRM-RESULT.md`
> 状态：接口已通过 **Modal L4 smoke**（N=2 + N=8，2026-12-07）；ModelScope 免费 GPU 池满未能启动，非代码问题。

## 用法

```bash
python scripts/deploy_bestofn.py \
  --image input.png --out out/ \
  --n 8 --temperature 0.7 --top-p 0.95 \
  --max-new-tokens 12288 --max-seconds 90 \
  --revision 7afd4592d56cfcf2a2a970afd4872567cfacf04f \
  --keep-candidates
```

- `--revision`：建议 pin 到 ModelScope 权重上传 commit `7afd4592…`；不传则用 master（不可复现，部署前必须补）。
- `--min-selector`（可选）：候选选择器分数低于该值时回退 base；阈值未在独立集校准，默认不启用。
- `--keep-candidates`：保存全部候选 SVG 到 `out/candidates/`，便于审计。

## 输入 / 输出

**输入**：单视图 PNG（自动 flatten/pad 到 2048×2048，灰底）。

**输出**：

- `out/result.svg`：选中的 SVG（或 base 兜底）。
- `out/result.json`：`selected_sample`、`selected_selector`、`fallback_to_base`、base 与 8 个候选的 `selector/seconds/tokens/hit_limit/timeout/has_svg`、模型与参数、创建时间。
- `out/candidates/`（可选）：base + 各候选 SVG。

**回退逻辑**：

1. 全部候选无有效 SVG → base 贪心兜底；
2. 设置了 `--min-selector` 且最佳候选低于阈值 → base 兜底；
3. base 也无 SVG → 退出码非 0（明确错误）。

## 选择器

- 候选渲染 512px；与**输入图**做线条 F1（512px / 2px 容差 / ink<200），再减墨量过绘惩罚：
  - `ratio = cand_ink / input_ink`；
  - `ratio>1.10` 罚 `0.5×(ratio−1.10)`；`ratio<0.60` 罚 `0.5×(0.60−ratio)`。
- 与确认集用的 `step1_score.py` 同一公式；不使用 GT，不依赖 A/C 仪器。
- 确认集读数：N=8 选择器捕获 99.1% 的 oracle 上界；最差单件 −0.055；0/36 严重退化。

## 延迟 / 成本（粗估）

- 确认集实测 ~12.4s/候选；N=8 约 100s/图（含准备/选择），Modal L4 约 $0.022/图（约 8× base）。
- 选择器 CPU 开销估计 <2s/图；未单独计时。
- 精确吞吐需一次专门计时 run（`DEPLOY-EVAL.md` 已登记）。

## 依赖

`torch`、`transformers==4.46.3`、`tokenizers==0.20.3`、`safetensors==0.8.0`、`modelscope`、`cairosvg`（需系统 libcairo）、`numpy`、`scipy`、`pillow`。

## Smoke 结果（2026-12-07，Modal L4）

样本：确认集 `00001014`（输入图来自 Volume `/cadvg/images`）。

**N=2**

- base：13.8s / 422 tokens / selector 0.724 / SVG 有效。
- s0：12.4s / 408 tokens / selector **0.797**（选中）。
- s1：11.6s / 374 tokens / selector 0.736。
- `fallback_to_base=false`；`result.svg`、`result.json`、`candidates/` 均生成。

**N=8**

- base：19.6s / 422 tokens / selector 0.724。
- 8 个候选：16.2–19.4s/个，合计 **146.2s**；全部 `has_svg=true`，无 `hit_limit`、无 `timeout`。
- 选中 s7（selector **0.978**）；`fallback_to_base=false`。
- 总生成时间 base + 8 候选 ≈ **165.8s**；L4 口径约 **$0.037/图**。

说明：N=2 第一次 `modal run` 的本地日志流被网络重置（`ConnectionResetError`），但远端函数已完成，Volume 产物可核对；N=8 重跑退出码 0。选择器分数是**输入图一致性**，不是 GT F1。

## 决策记录（2026-12-07）

- **主线：部署优先**；训练线（h002/h003）收口。
- **模型 revision：暂不 pin**（用户决定）。按 ModelScope/HF 的 master 运行；`result.json` 会记 `revision=null`。**不可复现**：模型仓一变，F1 读数可能漂移；这是已知风险，不是遗漏。
- **A/C：F1-only**。不得声称结构准确率或 A/C 结论；只声称线条 F1。
- **预算：冻结**。不再主动跑新实验；部署按需使用魔搭免费额度/现有环境。

## 部署前检查单

- [ ] pin 模型 revision：**用户决定暂不 pin**；风险见上。
- [x] 跑 1 张 N=2 smoke + 1 张 N=8 timing（Modal L4，通过）。
- [ ] 确定 `--min-selector` 阈值：未校准；默认不启用（仅全候选失败时回退 base）。
- [x] 接口内回退（全候选失败 → base → 错误）已实现；服务层接入仍待做。
- [x] A/C 叙事：用户决定 F1-only；不声称结构准确率。
