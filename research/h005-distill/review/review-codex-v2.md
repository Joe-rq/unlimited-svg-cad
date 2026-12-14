## 第二轮结论：退回修订，暂不冻结

**剩余 5 项 P0、4 项 P1、2 项 P2、1 项 P3。** 本轮在本地数据里查到了实际的跨集目标重复。另有两处会让同一批评估数据得到不同 verdict：主检验写了两种，模型输出失败和证据缺失也没有分开判定。

我核对了仓库里的两份草案、issue #17、h004 冻结产物和现有训练／评分代码，并用离线数据复算。未修改文件或启动 GPU。复核覆盖了目标 SVG 字节级重复，尚未验证规范化后的近重复几何。 [预注册稿](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h005-distill/prereg.md) · [假设稿](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h005-distill/hypothesis.md) · [Issue #17](https://github.com/Joe-rq/unlimited-svg-cad/issues/17)

## P0 · 冻结前必须修

1. **训练源已有跨集重复，去重规则还缺可执行口径。** 我对 JSONL 解码后的 `target` 做 UTF-8 SHA-256，并核对了 confirm、fresh 文件与 h004 冻结哈希。三个评估集与训练源的 part ID 交集均为空，但 **11 条训练行命中 confirm 的 5 个目标，8 条命中 fresh 的 2 个目标**，held-out 50 为零。比如训练件 `00038900` 和 confirm 件 `00034086` 的目标 SVG 字节完全一致。按草案规则排除这 19 行后，现有来源最多剩 **981 张图**。冻结前应绑定去重后的清单及被排除行，补样时走同一套检查。目标字节哈希能抓到这批重复，属性重排、等价路径写法或重新栅格化仍可绕过它。把字节哈希、规范化输入像素哈希和几何重复检查各自覆盖的范围写清，并绑定运行时实际读取的文件。 [训练源](/Users/qrq/AI/code/02-work/unlimited-svg-cad/_tmp/20261204-ac-overlays/data/h002_finetune_1000.jsonl) · [h004 冻结清单](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h004-adaptive-bestofn/freeze-manifest.json)

2. **主检验、严重退化和三态判定需要归入一张判定表。** 反例是 6 个不同幅度的胜（`+0.010` 至 `+0.015`）、1 负（`−0.006`）、29 平。单侧精确符号检验 `p=0.0625`，精确 Wilcoxon 单侧 `p=0.015625`、双侧 `p=0.03125`。同一份结果会因读取不同段落而过闸或不过闸。另一个反例是 9 胜、1 个 `−0.11`、26 平，符号检验 `p≈0.01074`，但严重退化已触发，`success` 和 `failure` 仍未明确覆盖它。建议以单侧精确符号检验唯一决定主检验，明确 `p<0.05`、严格 `Δ>0.005`／`Δ<−0.005`、`W+L=0` 时 `p=1`，并固定阈值比较精度。判定表应明确：有证据的训练守卫触发或完整数据触及硬失败条件为 `failure`，无法验证的中断或证据缺失为 `uncertain`，其余硬条件通过但显著性不足也为 `uncertain`。删掉歧义句「配对胜负不显著为负」。 [主 Gate 与三态规则](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h005-distill/prereg.md:23)

3. **全 36 件记零的公式正确，现有评估链还会误分终态。** 一次完整推理产生空文本，对应模型不可渲染，应记 `F1=0`。任务超时且没有终态凭据，或目标 SVG 渲染报错，对应 `uncertain`。当前 `score_one()` 把生成 SVG 和目标 SVG 放在同一个异常捕获里，`--score-only` 遇到缺 SVG 文件也会传入 `None`。独立 attempt 目录能隔离产物，仍需校验每件的实际输入、目标、生成终态、模型／adapter 和配置，再决定是否可记零。h005 同配置 HF base 参照的方向成立，尚须冻结首次参照、复测时点、逐位比较的字段与失配判定。 [评分函数](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/eval_render.py:195) · [生成缓存与终态](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/eval_render.py:412) · [base 完整性要求](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h005-distill/prereg.md:23)

4. **τ_dup 的公式已补，冻结顺序仍跑不通。** 正文要求在采样前标定，设计要求在同一候选池采完后标定。应在任何付费采样前冻结输入、采样参数、评分代码和标定算法，并取得预算授权。采完后绑定候选池，机械计算 τ，再绑定筛选结果和训练 JSONL，之后才训练。还需写死落选比例的分母。例如在 20 条 `renderable && selector≥0.95` 候选里，10 条 dup 为 `0.01`、10 条为 `0.20`，得 `τ=0.10`。按这 20 条计落选 **50%**，按 80 条全池计则是 **87.5%**，会翻转判定。另需固定缺失 dup、模型无有效 SVG、候选记录丢失这三类状态及计数方式。 [标定设计](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h005-distill/prereg.md:10) · [冻结顺序](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h005-distill/prereg.md:58)

5. **训练样本量和 LoRA 配方还无法唯一复跑。** Issue #17 要求从 **2,000–3,000 张图**采样，凑 **1,000 条高分自产样本**跑 pilot。草案把 1,000 同时写成采样图数和训练条数，声称已补的「每图至多一条」与「合格零件下限」也没写进预注册。即使采用这条上限，现有来源去重后也至多产出 981 条，筛选后还会更少。应与 issue 对齐，或把缩小 pilot 作为显式变更登记，再锁定来源规模、最低合格零件数、同图胜出及平分规则、实际 epoch／步数。现有训练脚本还会**截断目标尾部**，并用通用投影层后缀匹配 LoRA；它可以在打印 `gate_proj` 等名称后挂到 routed experts。须用实际 collator 逐行验证零截断，注入 LoRA 后对完整模块路径作集合断言，并核验 DeepEncoder 冻结。训练入口还要固定学习率、调度、warmup 和最终 adapter 的取用规则。 [Issue #17](https://github.com/Joe-rq/unlimited-svg-cad/issues/17) · [训练长度处理](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/train_lora.py:163) · [LoRA 匹配](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/train_lora.py:384) · [训练参数](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/train_lora.py:428)

## P1 · 影响解释、停止规则或预算

| 项目 | 复核结果 |
|---|---|
| **P1-1 · 统计解释与功效** | h004 逐件记录复算为 base 均值 **0.9789188**，**23/36** 满分，**10/36** 能赢过 `0.005`。这些数字只适用于历史 vLLM base。约 **49.3%** 的符号检验功效假定 36 个非平局、条件胜率 0.65。若仅 10 个非平局，同假设下功效约 **8.6%**，至少要 9 胜。符号检验也允许均值下降。比如 9 件各 `+0.006`、1 件 `−0.099`，仍可显著且无严重退化，平均差却是 `−0.00125`。保留现 Gate 时，结论应表述为 confirm 上胜的件数占优，并同时报告平均差及 CI。0/36 的单侧 95% 精确上界 **7.98%** 计算正确，向总体解释时需要相应抽样假设。 [h004 逐件记录](/Users/qrq/AI/code/02-work/unlimited-svg-cad/runs/h004-bestofn/h004-gate/final/quality_confirm_early_rows.jsonl) |
| **P1-2 · smoke 守卫** | 锁定独立 smoke 集、样本数、检查时点、loss 统计窗口和下降定义。若 smoke 只有 8 件，1 件失败就是 0.875；若有 36 件，1 件失败仍是 0.97222。「连续 50 步不下降」也需要明确比较逐步 loss、滑动均值还是固定验证 loss。确认集和 smoke 的阈值应各自写成整数件数规则。 [停止规则](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h005-distill/prereg.md:20) |
| **P1-3 · 成本** | 子项相加 **$5.5–8.5** 正确，`$1≈4,854 L4 秒` 是纯 GPU 价。按现有采样容器的 4 CPU 核、32 GiB 及官方费率估算，约 **$1.186/容器小时**，`$1≈3,035 容器秒`。h004 两批 `n=4` 历史请求均值约 **9.03 秒/图**，外推 1,000 图约 **$2.97**，仅覆盖这段请求时间，无法验证整轮账单。评估预算须单列首次 HF base、base 复测、adapter arm、评分及固定重试。用获批子集测实际计费时间和正样本产率，再锁总美元上限和 A100 切换条件。 [Modal 官方费率](https://modal.com/pricing) · [采样容器规格](/Users/qrq/AI/code/02-work/unlimited-svg-cad/modal/h004_vllm_cost.py:161) · [h004 计时记录](/Users/qrq/AI/code/02-work/unlimited-svg-cad/runs/h004-bestofn/h004-gate/final/pilot_base_rows.jsonl) |
| **P1-4 · 两份文档仍会引导不同执行** | `hypothesis.md` 还要求比对 h004 冻结 base、允许复用 h006 校准、直接转纯 DPO，并保留旧历史对比。主稿也把 h002 的单一配方失败扩大成排除外部 CAD 数据。将假设稿的执行条款同步到唯一预注册规则，结论限定为本次 RFT 配方在已见 confirm 上的表现。DPO、机制归因、泛化和部署降本分别保留为待验证事项。 [假设稿判据](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h005-distill/hypothesis.md:25) · [预注册正文](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h005-distill/prereg.md:46) |

## P2 / P3

- **P2 · 结构退化。** 两臂同报已经写进主稿。还需固定共用的 36 件分母、dup 不可测的记法、配对摘要和人工抽检取样规则，并明确结构结果在本轮属于诊断还是 Gate。 [结构限制与抽检](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h005-distill/prereg.md:36)
- **P2 · 保存规则。** `save_steps=125` 修正了 1,000 条时原来的周期保存问题。过滤后可能达不到 125 步，应要求成功完成时始终保存并绑定最终 adapter，周期 checkpoint 可选。 [训练设计](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h005-distill/prereg.md:10)
- **P3 · 报告边界。** 直接写 confirm 通过要求 **36/36 可渲染**，因为 `35/36≈0.97222` 已低于 `0.980`。N=1 贪心写作「重新生成」。`foreknowledge.human` 和 cutoff 仍待冻结时填写。 [前见与判据](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h005-distill/prereg.md:4)

第三轮可以用四个离线验收结果收口：**绑定并复算去重后的清单、让上述 Gate 反例各自只有一个 verdict、证明采样到签收的顺序可执行、从最终训练 JSONL 核验零截断与实际 LoRA 模块集合**。这些检查都能在启动付费采样前完成，候选池与实际账单则留到获批后核验。
