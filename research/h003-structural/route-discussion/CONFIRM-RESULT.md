# 确认集结果 · Best-of-N 在 36 张 fresh 图上通过

> 日期：2026-12-07 ｜ 协议：`CONFIRM-PROTOCOL.md`，receipt：`CONFIRM-RECEIPT.json`（冻结于 2026-12-06T22:59:56，先于任何输出）
> 平台：ModelScope Notebook 免费 24GB GPU（实例 `dsw-g5xtuwfgekyahg89kg`，已关闭）｜ 模型：`baidu/Unlimited-SVG`（ModelScope master）
> 数据：confirm36（与 50 heldout、1,000 训练集、24 pilot 去重）｜ 采样：N=8，T=0.7，top_p=0.95，max_new_tokens=12288，单样本 90s 硬顶
> 评分：`step1_score.py`（与 pilot 同一脚本）｜ 原始报告：`runs/h004-bestofn/confirm_score_report.json`

## 读数（36 张）

| 指标 | 值 |
|---|---:|
| base 平均 F1 | 0.8499 |
| oracle@8 | 0.9679 |
| selection@8 | 0.9669 |
| Δ(selection − base) | **+0.1170** |
| 配对 bootstrap 95% CI | **[+0.0763, +0.1625]** |
| oracle 捕获率 | **99.1%** |
| oracle 提升 ≥0.05 的件 | 20/36 |
| 严重退化（selected 比 base 低 >0.10） | **0/36** |
| base 可渲染 | 36/36 |
| selection 可渲染 | 36/36 |
| 候选完整（8/8） | 36/36 |

- selection 仅在 1 件上明显低于 oracle（00016981，差 0.03）。
- 324/324 采样候选 ok；无 base E、无截断、无超时。

## 判定：通过（confirm）

按冻结协议的四条：

1. fair selection−base ≥ +0.02：**+0.117**，CI 下界 **+0.076** → 通过。
2. selection 捕获率 ≥ 50%：**99.1%** → 通过。
3. 可渲染率不低：36/36 = 36/36 → 通过。
4. 严重退化 ≤2/36：**0/36** → 通过。

## 结论

- Best-of-N（N=8，T=0.7，输入图一致性选择）在 36 张独立 fresh 图上确认了 **约 +12 个 F1 点**的推理期收益；选择器捕获了 99% 的 oracle 上界，且没有严重退化。
- 这是**推理期选择**的收益，不是模型能力提升；不改变 base 权重，不需要训练。
- A/C 未单独测量；结论只声称线条 F1。
- A2（仪器）不是当前瓶颈：选择器不依赖 A/C 仪器。训练继续冻结。

## 限制

- 36 张单视图；不外推到真实机加工图纸或多视图。
- 选择器阈值/惩罚项沿用 pilot，未在确认集调参（协议要求）。
- 模型来自 ModelScope master，未 pin revision；正式部署需记录 revision/哈希。
- 推理成本 ×N（本次 N=8）；延迟与算力账本需在部署前补。
- base 与采样共用 90s cap；本次无 E，但不能假设永远无 E。

## 产物

- `CONFIRM-PROTOCOL.md` / `CONFIRM-RECEIPT.json`（冻结）
- `runs/h004-bestofn/confirm_score_report.json`
- `/mnt/workspace/usvg-confirm36/`（base.jsonl / samples.jsonl / renders / full.log / score_report.json）持久化保留

## 下一步

1. 部署侧决策：是否把 Best-of-N 作为推理候选；需要延迟/成本预算与 A/C 叙事。
2. 若继续研究：A/C-free 率、不同 N、或多视图；训练仍等独立确认后的新 prereg。
3. 写作：pilot + confirmation 已足够支撑一篇「推理期选择」的技术报告；论文账本另建。
