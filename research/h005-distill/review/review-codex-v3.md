**第三轮结论：退回修订，h005 当前不可冻结。** 本地复算确认了 19 行训练数据与评估目标重合，但现稿仍允许同一份证据得到不同终态，也允许同一候选池产出不同训练集。`check_prereg.py check` 实测只报告 `foreknowledge.human: null` 这一项格式错误。Sato 补填后还需解决下列实质问题。此次评审只读，未修改文件或启动付费任务。

## P0 · 冻结阻塞

1. **去重计数成立，冻结清单尚未落地。** 我对零件 ID 和目标 SVG 原始字节分别做 SHA-256 比对。按零件 ID，训练源与三个评估集均无命中。按目标 SVG，held-out 命中 0 行，confirm 命中 11 行、5 个目标，fresh 命中 8 行、2 个目标。两批排除行无交集，剩 981 行、932 个不同目标哈希。当前只有计数声明。冻结时应绑定源文件、三份排除参照、逐行排除依据和最终有序输入清单。有补样时走同一检查。 [prereg.md](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h005-distill/prereg.md:10)

2. **主检验和三态仍会冲突。** YAML 的 `hypothesis` 与假设卡仍写 Wilcoxon，`inference_criteria` 写单侧精确符号检验。构造 8 胜 2 负、其余平局，且两个负差的绝对值最小，单侧精确 Wilcoxon 得 `p=0.00488`，符号检验得 `p=0.05469`。其余门槛全过时，现稿的 `failure` 和 `uncertain` 又同时命中。另一个反例是 9 件各升 `0.01`、1 件降 `0.11`、其余平局，符号检验 `p=0.01074`，如果沿用 h004 的严重退化定义，主 Gate 失败，但 `failure` 没列这条。冻结前要统一检验、写出严重退化的精确定义，并用一张互斥且有优先级的判定表覆盖显著性不足、严重退化和守卫触发后提前结束。 [prereg 主检验](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h005-distill/prereg.md:23) · [三态规则](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h005-distill/prereg.md:27) · [假设卡](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h005-distill/hypothesis.md:26)

3. **终态分类文字已改善，现有评分链仍会把目标故障记成模型失败。** 我用现有 `score_one` 注入目标渲染异常。生成 SVG 合法时，结果仍是 `renderable=False, line_f1=None`，而汇总会把 `None` 补成 0。生成 SVG 先解析失败时，函数甚至不会检查目标。评估入口需要独立验证目标，并区分已完成但不可渲染、缺终态凭据、目标渲染故障。按现稿口径，前者记 0，后两者进入完整性判定。 [逐件评分](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/eval_render.py:195) · [全件汇总](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/eval_render.py:535)

4. **冻结正文仍有循环，落选分母只修了一半。** 正文要求先标定 `τ_dup`、签 receipt，再采样，标定却依赖同一批采样。顺序应写成采样前绑定输入、请求槽位和种子、评分及标定代码与预算授权 → 一次采样并封存候选池 → 复算阈值、绑定训练清单并签收 → 训练与评估。落选分母虽写了“全部采样候选数”，仍应要求每图 8 个唯一槽位都有终态凭据。以 1,000 图为例，若缺 200 槽、收到的候选中有 3,901 个落选，直接计算会得到 `3,901/7,800 > 50%` 或 `3,901/8,000 < 50%`。缺槽应先进入完整性判定，并明确有效候选的落选分子是否包含空 dup、长度不合格及同图未入选。 [数据与标定规则](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h005-distill/prereg.md:10) · [冻结顺序](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h005-distill/prereg.md:61)

5. **采样规模、训练规模和 LoRA 实现仍未锁定。** Issue #17 要求从 2,000–3,000 张图采样，再用 1,000 条高分自产样本训练。当前去重后有 981 张图，若每图最多取 1 条，训练最多 981 条。若保留多个合格候选，训练条数和每图权重都会变。需要登记规模变更，并锁定每图入选数、排序与并列规则、正样本不足时的终态、具体学习率和训练序列上限。LoRA 文档已有正确方向，但现有 trainer 仍按 `gate_proj/up_proj/down_proj` 等末级名称匹配，无法保证排除 routed experts。应核验 PEFT 注入后实际可训练模块的完整路径。 [Issue #17](/https://github.com/Joe-rq/unlimited-svg-cad/issues/17) · [样本量](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h005-distill/prereg.md:18) · [LoRA 注入](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/train_lora.py:385)

## P1 · 实验口径与执行

- **功效数字算对了，8.6% 仍未写入现稿。** 真胜率 0.65、恰有 10 个非平局时，需要至少 9 胜，条件功效是 **8.60%**。36 个非平局时是 **49.32%**。h004 的 vLLM 记录也复算出 23 件满分、10 件有超过 `0.005` 的改善空间。这个天花板属于历史 vLLM 基线，h005 的 HF 基线要单独报告。 [prereg.md](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h005-distill/prereg.md:43) · [h004 逐件结果](/Users/qrq/AI/code/02-work/unlimited-svg-cad/runs/h004-bestofn/h004-gate/final/quality_confirm_early_rows.jsonl)
- **8 件 smoke 实际要求 8/8，首尾两次只能检出开跑前或完训后的问题。** `7/8 = 0.875` 会触发守卫。若保留首尾检查，应写明首检失败是否禁止开跑、末检失败如何处置。loss 还需固定按优化步记录、滑窗比较对象、相等及短轨迹的处理，以及最终“下降”的定义。现有非 smoke 配置默认每 20 步记录一次，无法直接复算逐步守卫。 [守卫](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h005-distill/prereg.md:23) · [训练日志配置](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/train_lora.py:435)
- **假设卡仍承诺平均 F1 和可渲染率同时提升，当前 Gate 只要求绝对门槛与胜数显著。** 反例是 10 件各升 `0.006`、3 件各降 `0.09`、23 件平局。处理臂全可渲染、均值 `0.99139`、无超过 `0.10` 的单件退化、符号检验 `p=0.04614`，但平均 F1 差是 **−0.00583**。保留当前 Gate 时应同步收窄假设卡，连同 h004 历史归因、h005 专属 HF base 和 DPO 后续安排一起对齐。HF base 的“逐位一致”也要指定比较字段，避免把运行耗时等元数据纳入。 [假设卡](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h005-distill/hypothesis.md:13) · [HF 评估输出](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/eval_render.py:520)
- **容器小时费率的换算成立，总预算仍待核实。** `$1.186/h → 约 3,035 秒/$` 对应 L4 `$0.000206/s` 加 4 核和 32 GiB。Modal 的价目快照也显示过 `$0.000222/s`，同资源下约为 `$1.244/h`、`2,895 秒/$`。预算应绑定实际计费档位和各阶段容器规格，并明确 HF base 建档、复测、RFT、首尾 smoke、启动及重试各计几次。当前 `$1` 与额外预算授权仍由 Sato 处理。 [预算草稿](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h005-distill/prereg.md:42) · [Modal 价格页](https://modal.com/pricing)

## P2 / P3 · 保存与报告

- **P2 保存。** 125 步周期保存或最终保存解决了“短跑没有周期 checkpoint”的问题。仍需指定唯一送评 adapter，并用实际 `global_step`、训练清单哈希和 attempt ID 绑定。现有 trainer 在按 epoch 结束且未设正数 `max_steps` 时，会在 binding 中写 `checkpoint: smoke, step: 0`。 [adapter binding](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/train_lora.py:491)
- **P2 结构退化。** 固定分母 36 已修。仍需定义两臂任一侧 `dup_seg_len_ratio` 为空时的配对摘要，并写死 36 件人工抽检的取整规则、输入排序及自产样本 10% 的抽样算法。现有指标还有总段长过小、比值为空的分支，仅检查 `vector_ok` 不足以覆盖。 [报告规则](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h005-distill/prereg.md:36) · [向量指标](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/eval_vector_metrics.py:914)
- **P3 报告边界已修。** `35/36 = 0.97222 < 0.980`，所以通过必须 **36/36 可渲染**。`0/36` 的单侧 95% 精确上界为 **7.98%**。报告结论限于已见 confirm 集上的这次 RFT 配方效果。 [prereg.md](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h005-distill/prereg.md:38)

Issue #17 写明双谱系评审最多三轮。本轮结论应记录为**第三轮未通过**。后续流程按该约束由 Sato 决定，`foreknowledge.human`、预算解冻和 receipt 均由 Sato 完成。 [Issue #17](https://github.com/Joe-rq/unlimited-svg-cad/issues/17)
