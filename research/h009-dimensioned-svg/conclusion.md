# h009 结论：无法判定（完整性失败：LoRA 臂有效输出不足）

- 日期：2026-12-21
- 状态：**inconclusive（无法判定；report verdict=uncertain）**
- 冻结：prereg commit `e962990`（SHA `a2eba0cc…`）→ Sato 签 receipt `87b41e0` → freeze manifest `a32dba3`
- 送评 adapter：attempt `a5c36331726f47fe82ed169d6e67dac3`，125 step，SHA `3b57d83a16f5a335c741c5015c649fb6731dd2268678043ba45e9ac90fe5c7ad`
- 机械报告：`docs/experiments/exp006-training-probe/report.json`（`scripts/h009_probe_report.py`，2026-12-21T08:25:02Z，SHA `b9a7d234…`）
- 交付：分支 `h009-training-probe`；PR #40 已合并（`e7c3fd3`）；issue #35 已先评论后关闭

## 终判

`verdict = uncertain`，`verdict_reasons = ["integrity check failed"]`。冻结规则（prereg `verdict_rules` / `missing_data`）：
**L1 有效件数 <90 或 L2 <18 → 完整性失败 → 无法判定**。

| 完整性项 | base | base 复测 | LoRA | 门槛 | 结果 |
|---|---:|---:|---:|---:|---|
| L1 有效输出（合法 sidecar + status=ok + SVG sha 相符） | 100 | 100 | **70** | ≥90 | **失败** |
| L2 有效输出 | 20 | 20 | **14** | ≥18 | **失败** |

其余完整性检查全过（见 `report.json.integrity`）：冻结链（prereg→receipt→freeze manifest→磁盘）、训练身份（binding/receipt/train-out：
快照摘要、config、train.jsonl、bundle manifest、adapter SHA、global_step=125、125 条 loss 有限、0 超长）、三臂 env（快照摘要一致且等于
freeze manifest 与 binding；max_seconds 900、max_tokens 12,288、limits 0/0；推理代码 SHA；base / 复测 adapter 为空、LoRA adapter
等于 binding）、逐臂 sidecar 重建与评分 / dim-scores 行交叉复算、base 复测 120/120 SVG sha256 与 #32 冻结 manifest 一致率 **1.0**
（≥0.99）。失败项只有上述两条「有效件数不足」。

按 prereg 三态定义，「证伪」要求完整性通过；本次完整性失败，只能判「无法判定」，不能把下面的描述性读数改称「证伪」。

## 描述性读数（不改变三态判决）

L1（n=100，LoRA 对 base；失败件按 0 计、不剔除）：

| 指标 | base（= 复测） | LoRA | 预注册门槛 | 结果 |
|---|---:|---:|---|---|
| 可渲染件数（守卫） | 99 | **49** | LoRA ≥ base | 未过（49 < 99） |
| 严重退化件数（逐件 F1 差 <−0.10，守卫） | — | **80** | 0 | 未过 |
| line F1 全样本均值（P1） | 0.863329 | **0.198647** | 均值差 ≥+0.03 且单侧精确符号检验 p<0.05 | 差 −0.664683；胜/负/平 5/92/3；p=1.0；bootstrap 95% CI [−0.734, −0.592] → 未过 |
| #33 一致性率（P2） | 189/290 = 0.651724 | **18/290 = 0.062069** | Δ>0 且按件聚类 bootstrap 95% CI 下限 >0 | fail→pass 4、pass→fail 175，Δ=−0.589655，CI [−0.6645, −0.5073] → 未过 |

（line F1 显示 6 位；LoRA 原始均值 0.1986465，`h009_score` 记 0.198646、`primary` 记 0.198647，差 −0.664683 按 micro 整数和计。）

- 敏感性臂（对 base 复测）读数完全相同。
- 尾部：L1 line F1 p10 base 0.69152 → LoRA **0.0**；最差 3 件 `key-1800091-d0__front`（−0.999739）、
  `plate-600267-d0__front`（−0.996082）、`key-1800314-d0__right`（−0.987181）；LoRA 不可渲染 **51/100**（30 empty + 21 ok 但不可渲染），
  base 1/100（`locknut-1400281-d0__front`）。
- L2（n=20，描述性）：line F1 0.907642 → 0.146005（胜/负/平 1/19/0）；一致性 56/96 = 0.583333 → 5/96 = 0.052083。
- 生成行为：LoRA 120 件中 **36 件 `empty`**（生成到 12,288 token 上限仍未闭合出合法 SVG；单件 464–489 s），L1 30 件、L2 6 件；
  `rows.jsonl` 全部 attempts=1（按计划不重试）。生成 token 中位（L1）694 /（L2）918（全 120 件 719）、最大 12,288。
- Voron 20 张（OOD 诊断臂，不进判决，描述性）：base 复测 20/20 ok、可渲染 1.0、line F1（cairo，全 20 零填）0.844816 /
  PyMuPDF 0.844044、token recall（pdftotext）0.937085、numeric recall 0.958625；LoRA 16/20 ok（4 empty：`trident-buildplate-300`、
  `trident-buildplate-350`、`v0-hotend-mount`、`v2-buildplate-350`）、可渲染 0.55、line F1 0.442769 / 0.439199（n_valid 11）、
  token recall 0.588145、numeric recall 0.6。

## 训练与 GPU 执行记录

- 长度冒烟（冻结规则选定）：3072 ok（12.682 / 14.760 GiB，2.093 s）· 4096 ok（14.476 / 17.234 GiB，2.557 s）· 8192 OOM
  （要 3.94 GiB、总 22.30 GiB）→ 选 **4096**（budget 3,035）。
- 训练：1,000 视图、125/125 步、elapsed 2,303.4 s、loss 20 步窗口均值 1.7617 → 0.6439（全部有限）、长度 min 1654 / median 3127 /
  max 4096、0 超长；adapter_sha256 `3b57d83a…`。
- base 复测（`base-retest-v2`）：120/120 ok、120/120 与 #32 冻结输出逐字节一致（wall 2,111.4 s）。
- LoRA 评测：120/120 跑完（84 ok / 36 empty），attempts 全 1。
- GPU：魔搭免费 24GB（NVIDIA A10），三段实例会话（单次上限 4 h）：12-20 11:07–14:55 UTC（冒烟、base 复测首跑与 v2、训练 125 步、
  LoRA 评测跑到 38/120 后在到点前手动关闭）；12-21 02:46–06:47 UTC（续跑 38→112，到点自动停止）；12-21 07:08–08:24 UTC
  （续跑 112→120 + Voron 两臂，手动关闭；此后额度 17h45m）。续跑均为同一 `--out`、同一命令、同一 bundle / adapter 断点续跑
  （跳过已完成件、每件 attempts=1）。

## 解释与后续边界

- 按 prereg，三态判决是「无法判定」，**不是「证伪」**：完整性门槛（L1 ≥90、L2 ≥18）未达，直接原因是 LoRA 使 36/120 件输出陷入长串 runaway
  （12,288 token 上限仍不闭合合法 SVG）。
- L1 全 100 件（失败件按 0 计、不剔除）的 line F1 0.1986 与一致性 0.0621 都远低于 base（0.8633 / 0.6517），且可渲染件数 49 < 99、
  严重退化 80 件；即使在 49 件可渲染输出上，LoRA line F1 均值也仅 0.405401（base 0.87205）。这些读数只描述本次干预的破坏性表现，按冻结规则
  不构成「证伪」。训练 loss 1.76→0.64 与评测崩坏并存，本轮没有预注册消融，不能分辨是过拟合、学习率还是 targets 选择（shared experts）导致。
- **不叠加 DPO、不做第二轮 RFT**（#35 验收口径，跑前已定）。任何改配方（lr、数据量、targets 等）的后续都必须另立假设、另写 prereg。
- 归因限制同 prereg limitations：没有随机自产对照（训练目标是外部真值）；训练数据只含预算内单视图（选择偏差同 #32）；非盲。

## 产物

- 机械报告：`docs/experiments/exp006-training-probe/report.json`
- 冻结：`research/h009-dimensioned-svg/prereg.md`（`e962990`）、`prereg.receipt.json`（`87b41e0`）、`freeze-manifest.json`（`a32dba3`）
- 实验记录：`docs/experiments/exp006-training-probe/README.md`（结果 / 复跑记录）
- 原始读数（不入库）：`_tmp/20261220-issue35/probe-results/`（`lora-scores.json`、`lora-dim.json`、`base-retest-scores.json`、
  `base-retest-dim.json`）与 `_tmp/20261220-issue35/modelscope/`（三臂 results zip 与解包）
- 过程与偏差：`research/h009-dimensioned-svg/implementation-notes.md`（#35 段 D34–D43）、`research/h009-dimensioned-svg/MODELSCOPE-PROBE.md` §4–§5
