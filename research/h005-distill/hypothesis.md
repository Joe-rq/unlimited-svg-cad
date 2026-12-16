# h005 假设：Best-of-N 自蒸馏（RFT/DPO）把 N=8 压回 N=1

> 状态：**quality_failure，已按现有证据收口**（2026-12-16；base-retest 24/36，机械完整性限制见 `conclusion.md`）
> 2026-12-12 ｜ 对应 issue #17

## 一句话

用 Best-of-N 自产的高分样本（RFT/DPO）微调 base 模型，把 N=8 的选择收益压回 N=1 单次贪心——
目标 confirm 36 上 `renderable_rate ≥ 0.980` 且 `line_f1 ≥ 0.910`。

## 背景

- h004 已证：Best-of-N N=8 + 选择器把 confirm 36 的 F1 从 0.8499 提到 0.9969；vLLM 早停把单图成本从 164s 降到 4.6s。但 N=8 推理成本仍是单次数倍。
- h002 教训：外部简化 SVG（200×200 viewBox）做常规 LoRA SFT，伤整体输出（F1 0.8565 → 0.7161，可渲染率 0.940）。**本方案只用模型自产的原生语法样本**。
- h006 教训：F1/selector 看不见「重复画线」——正样本必须加 `dup_seg_len_ratio` 上限过滤，阈值在该候选池上标定。

## 主假设与对立解释

| 角色 | 内容 |
|---|---|
| **H1（主）** | 自产高分样本做 RFT，N=1 在 confirm 36 达到 Gate：renderable ≥ 0.980、line_f1 ≥ 0.910，配对胜负比显著为正。 |
| **R1（自增强偏差说）** | 自产样本只是让模型更偏向自己已有的采样分布——N=1 的 renderable 可能上升，但 F1 不升甚至下降（模型把采样噪声当成真理）。 |
| **R2（选择器过拟合说）** | confirm 集被反复看过，Gate 通过只是选择器在 confirm 上的过拟合；换 fresh 集则提升消失。 |

**区分性预测（先于跑数冻结）**：
- 若 H1 对：N=1 的 renderable 与 F1 同时提升，且配对胜负比显著为正（Wilcoxon signed-rank p<0.05 且胜>负）。
- 若 R1 对：renderable 升但 F1 不升或下降（模型更敢输出，但几何更差）。
- 若 R2 对：confirm 集达标但 fresh/held-out 集不提升（必须保留独立评估口径，confirm 不用于调参）。

## 数据管线（草案）

1. 来源：`h002_finetune_1000.jsonl`（1,000 张训练图），与 held-out 50 / confirm 36 / fresh 24 按 part-level SHA-256 去重。
2. 每图 Best-of-N（T=0.7，N=8，vLLM 批量）。
3. RFT 正样本：`renderable == True` 且 `selector ≥ 0.95` 且 `dup_seg_len_ratio ≤ τ_dup`。
4. DPO 对（第二段可选）：同图 `winner − loser ≥ 0.10`，优先难例。
5. 阈值 τ_dup 在候选池上标定（分位数或复用 h006 的 36 件链路）；**未标定前不开跑**。

## 训练配置（草案）

- 基座 `baidu/Unlimited-SVG`，revision 必须在 prereg 声明。
- LoRA r=16 alpha=32 dropout=0.05，Attention q/k/v/o + Shared Experts，首轮不挂 routed experts。
- lr 1e-5~2e-5（cosine + warmup 5%）、batch 1 × accum 8、≤1 epoch、bf16、Modal L4。
- 先 pilot 1,000 条单轮；过 Gate 再扩 3k–5k 或叠加 DPO。

## 判据（冻结用）

- 主 Gate：confirm 36，N=1：`renderable ≥ 0.980` 且 `line_f1 ≥ 0.910` 且配对胜负显著为正。
- 守卫：`renderable_rate < 0.970` → 立即停训，改走纯 DPO。
- 完整性：base 复测与 h004 冻结基线逐位一致；adapter binding；去重证明。
- 统计：配对 bootstrap 95% CI（1e4 次，固定种子）；Wilcoxon signed-rank 补充；不做子群挑选。
- 守卫阈值与「胜负比」定义（F1 差 >0.005 记胜、< −0.005 记负）须在 prereg 写死。

## 成本与预算

| 项 | 估算 |
|---|---|
| 自产数据收集（1k 图 × N=8，vLLM 批量） | ~$4–6 |
| RFT 训练 pilot | ~$1–2 |
| 评测（confirm 36 × N=1 + base 复测） | ~$0.5 |
| 合计 | **~$6–8**（超出当前 $1 解冻；prereg 冻结前须 Sato 单独拍板） |

## 风险与限制

1. **F1 盲区**：正样本必须加 dup 上限（h006）；τ_dup 未标定前不开跑。
2. **自产循环偏差**：同模型自产样本可能放大既有缺陷；保留 10% 样本人工抽检。
3. **h002 外部域偏移教训**：本方案只用模型原生语法，不引入外部域。
4. **LoRA 稳定性**：先 pilot 1k 单轮，不直接放大。
5. **OOD 盲测发现**（2026-12-11）：base 模型在真实图纸上 20/20 保留文字、F1 0.885——h005 的 Gate 不必为文字能力预留豁免，但若未来在真实图域评估需单独阈值（待定）。
6. **第二谱系复核**（Kimi）：dup 指标当前 bug 已修但复杂重叠边界有登记限制；h005 的 dup 上限过滤在真实候选池验证前不执行。

## foreknowledge

- AI：默认第 7 档（预训练读过几乎所有已发表研究）。
- human：**待 Sato 填**（AI 不代填）。
