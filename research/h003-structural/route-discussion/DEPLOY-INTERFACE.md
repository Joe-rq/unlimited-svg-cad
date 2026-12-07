# Best-of-N 部署接口（N=8）

> 脚本：`scripts/deploy_bestofn.py` ｜ 评估：`DEPLOY-EVAL.md` ｜ 确认：`CONFIRM-RESULT.md`
> 状态：接口已写好并通过语法/CLI 检查；**GPU 上尚未 smoke**（需重开魔搭实例过一次滑块）。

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

## Smoke 计划（待执行）

在魔搭免费 24GB 上：

```bash
python scripts/deploy_bestofn.py --image images/<part>_FrontTopRight.png --out smoke/ \
  --n 2 --max-seconds 90 --keep-candidates
```

检查：

1. `result.svg` 可渲染、与输入图结构一致；
2. `result.json` 里 3 条（base + 2 候选）都有 `seconds/tokens`，`fallback_to_base` 合理；
3. 再跑 `--n 8` 一次，确认单图约 100s、输出稳定。

## 部署前检查单

- [ ] pin 模型 revision（`7afd4592…` 或新快照）并记录哈希；
- [ ] 跑 1 张 N=2 smoke + 1 张 N=8 timing；
- [ ] 确定 `--min-selector` 阈值（或明确不启用）；
- [ ] 确认失败回退（全候选失败 → base → 错误）在服务层有超时/重试；
- [ ] A/C 叙事另行补测（本接口只保证线条 F1 口径）。
