# h005 结论：质量 Gate failure（带复测完整性限制收口）

- 日期：2026-12-16
- 状态：**quality_failure / closed_with_integrity_limit**
- Sato 决策：按现有证据收口，不再为剩余 12 件 base-retest 追加 GPU 预算。
- 冻结：code `8c0c86d7660089…` / manifest `53ae54c538d2cb36…` / receipt `b78486f5e8e367…`（Sato 签署）
- 送评 adapter：attempt `1e1fa3736fe84eea83950a2209cac049`，85 step，SHA `9edee6eeca726587…`
- 交付：收口 commit `ce45d61` 已推送 `main`；GitHub issue #17 已评论并关闭（COMPLETED，2026-12-16）

## 结果

confirm 36，HF N=1 greedy；不可渲染的全件 F1 记 0。

| 指标 | base | RFT | 冻结 Gate | 判定 |
|---|---:|---:|---:|---|
| 可渲染率 | 35/36 = 0.97222 | **33/36 = 0.91667** | ≥0.980，即 36/36 | **失败** |
| 全 36 件 F1 | 0.8548300591 | **0.8573235890** | ≥0.910 | **失败** |
| 严重退化 | — | **5/36** | 0/36 | **失败** |
| 胜 / 负 / 平（±0.005） | — | **21 / 8 / 7** | 胜>负 | 通过 |
| 单侧精确符号检验 | — | **p=0.01205977** | p<0.05 | 通过 |

配对平均 F1 差仅 **+0.00249353**；bootstrap 95% CI **[-0.079393, +0.069262]** 跨 0。Wilcoxon 补充检验 p=0.02947320。**改善件数占优，但少数严重崩坏抵消了平均收益，不能把符号检验通过解释成配方合格。**

RFT 不可渲染件：`00031336`、`00032221`、`00039347`。五件严重退化：

| part | base F1 | RFT F1 | 差值 |
|---|---:|---:|---:|
| 00032221 | 0.81328 | 不可渲染，记 0 | -0.81328 |
| 00039347 | 0.71958 | 不可渲染，记 0 | -0.71958 |
| 00006215 | 1.00000 | 0.52698 | -0.47302 |
| 00016981 | 0.93067 | 0.78113 | -0.14954 |
| 00035163 | 1.00000 | 0.87504 | -0.12496 |

自动 dup 指标在各自可测子集上的均值为 base 0.19951（35 件）/ RFT 0.21554（33 件）。两臂可测集合不同，只作描述，不作配对因果结论。固定抽样的 4 件人工结构复核未执行，清单保留在 closeout 报告。

## 数据与训练证据

- 来源 1,000 件，N=8 候选共 **8,000 个唯一键**；τ_dup=**0.21511091785582265**，全候选 dup 落选率 40.73%。
- 最终 **687 个正样本 / 687 独立件**；0/687 超过 3072 tokens。**源级双重去重未在纠正跑执行（后置审计更正，见下）。**
- 训练 85 step，train_loss 0.262075；20 步均值 0.263195→0.251970，有限且下降；首尾 smoke 均 8/8 可渲染。
- adapter 共 162 个 LoRA 权重键，**routed expert=0**、shared expert=66；binding、数据 SHA、smoke/loss/length 报告齐全。
- 早期 363 件子集、误挂 routed experts 的 29-step 探索跑不属于本次注册证据。

### 后置审计更正（2026-12-16，issue #22）

prereg design 要求按 part id 与**原始源目标 SVG SHA-256** 对 held-out 50 / confirm 36 / fresh 24 双重去重（19 行命中：confirm 11 行/5 目标、fresh 8 行/2 目标，剩 981 图），补样走同一检查。纠正跑实际采样全部 1,000 件，未执行该过滤：候选池含全部 19 个被排除源（152 候选），`train_rft_1000.jsonl` 687 条正样本中 **18 条**（18 个 part，2.62%）来自被排除源，涉及 7 个评估目标几何。有序列除清单与哈希在 `runs/h005/dedup_audit_1000.json`（`scripts/h005_dedup_audit.py` 可复算）；按清单另存修订训练集 `runs/h005/train_rft_1000_dedup.jsonl`（669 行），不覆盖原产物、未重新绑定或重跑。该偏差不改变 quality_failure：训练接触评估目标同源几何只会偏向 RFT，而完整 base/RFT 36 件仍三项硬 Gate 失败；但按 prereg `missing_data`「去重失败判 uncertain」，数据完整性协议未通过，不得再声称“去重通过”。

## 完整性与终判口径

base 36/36、RFT 36/36 已完成；base-retest 完成 **24/36**，这 24 件的 gen SHA/status 与 base 全部一致。任务停于第 25 件复测，随后续跑被 Modal `spend limit` 拒绝。Sato 决定不再补跑。

因此必须分开陈述：

1. **质量主 Gate 已确定失败**：renderable、F1、严重退化三项都由完整 base/RFT 36 件直接判定，剩余 base-retest 不可能逆转。
2. **冻结评测器的最终报告没有生成**：缺 12 件复测使 integrity=false；离线组装的机械闸因此显示 `uncertain`。本结论不是冒充完整注册终判，也不声称 supported。
3. **数据完整性协议另有偏差**：源级目标 SHA 去重未执行（18/687 正样本来自应排除源，见「后置审计更正」）；这是独立于 quality Gate 的协议缺陷，按 prereg 记数据完整性未通过/uncertain，不改变 quality_failure。

证据文件是 `runs/h005/eval_closeout_1000.json`，明确标记 `offline_closeout_not_frozen_evaluator_output`；由 `scripts/h005_closeout.py` 在硬校验冻结 manifest/receipt 的脚本、配置、prereg 哈希后从已下载原始行确定性重建。两次运行 SHA 均为 `90a7e5d4bc52934be370c3cac787d70b8ac4f03718095f440c9f5b9aaf7808da`。

## 解释与后续边界

- H1「该 RFT 配方把 Best-of-N 收益压回合格 N=1」**不受支持**。不扩 3k–5k、不叠加 DPO、不重复同类 recipe。
- 本实验没有随机自产对照，且 confirm 非盲、已反复使用；不能区分筛选机制、自增强偏差或选择器过拟合，也不作 fresh/OOD 泛化声明。
- h004 的 Best-of-N/早停结论不受影响；本结论只否定当前自蒸馏 RFT 配方。
- 若未来重启，应另立假设，先解决长尾不可渲染与严重退化，并预注册随机自产对照、独立评估集和尾部风险守卫；不在本次收口中继续调参。

## 产物

- 结论与离线证据：`research/h005-distill/conclusion.md`、`runs/h005/eval_closeout_1000.json`
- 原始三臂行：`_tmp/20261216-h005-eval/`；Volume：`runs/h005-eval-1000/`
- 训练产物：Volume `runs/h005-rft-1000/`（adapter、binding、smoke、loss、length、checkpoint-85）
- 训练/标定/去重：`runs/h005/train_rft_1000.jsonl`、`calibration-1000.json`、对应 proof 与 length 报告；源级去重审计 `runs/h005/dedup_audit_1000.json`、修订另存 `runs/h005/train_rft_1000_dedup.jsonl`（669 行）
- 过程与偏差：`research/h005-distill/implementation-notes.md`、`state/board.md`
