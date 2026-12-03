<!-- 评审留痕 · 谱系 step-5 · 端点 codex-on-lenovo-pc · 模型 step-5 · 2026-12-01 · 再审（已修复版） -->
> **本份评审由 `step-5`（codex-on-lenovo-pc）产出。**
> ⛔ 双谱系的分量全在「两边是不是不同家」——⭐ 以这一行为准，别看文件名。
>
> 转录说明（非评审正文）：模型除附件外还自行核对了 PC 工作区 `/home/joe/unlimited-svg-cad`；
> 该工作区在评审时尚未同步宿主机上的修复文件（PC 侧 train_lora.py 仍为旧版、缺 verify_smoke.py、非 git 仓库）。
> 因此正文中凡引用“当前工作区/实际版本”的段落，说的是 PC 侧未同步的状态，不是宿主机仓库的状态。

**评审口径**
- 只评预注册计划与仪器是否可被事后重新解释；不询问、不假探索性冒烟结果。
- 我同时核对了附件与当前工作区 `/home/joe/unlimited-svg-cad`。发现一个关键事实：**附件中的“修复版”并未完整落地为实际执行版本**。

**上一版问题闭合核对**

| 问题 | 结论 | 证据 |
|---|---|---|
| P0-A 判据无仪器 | ⛔ 未闭合 | 当前工作区没有 `scripts/verify_smoke.py`；实际 `scripts/train_lora.py:323` 仍只要求至少 2 步且 loss 下降；`modal/app.py:58` 只调用训练脚本，不调用 `verify_smoke.py` 或 `check.sh`。 |
| P0-B 核心失败可记 uncertain | ✅ 字面闭合 | 附件已把 TypeError、形状不匹配、labels/图像键错误明确归入 failure。但“以日志定性为准”仍非可执行映射，见 P0-6。 |
| P0-C 停止规则无上限 | ⛔ 未闭合 | 只有“同一失败模式最多重跑 2 次”，没有全局尝试上限；失败后仍允许改 collator/lr/mask/batch，且“失败模式”可被重新命名。 |
| P0-D 主自变量不对应 | ⛔ 未闭合 | 仍是单臂冒烟；“执行 vs 不执行”没有实际对照臂，也不是假设中的因果变量。 |
| P0-E 时间优先与冻结 | ✅ 预注册层面闭合 | 已明确当前冒烟为探索性、注册验证冻结后重跑、看到探索性结果需把 human foreknowledge 改为 7。但实际 runbook 未同步，见 P1-1；可信时间戳仍未闭合。 |
| P1-A 自然语言宣判 | ⛔ 未闭合 | `limitations` 明确承认 verdict_rules 尚未写成可执行函数；本评审将其升为 P0。 |
| P2-A 可信时间戳 | ⛔ 未闭合 | 当前目录不是 git 仓库；`git rev-parse` 失败。预注册也承认没有不可抵赖时间戳。 |
| P2-B report 字段 | △ 附件闭合，执行版本未闭合 | 附件版 report 已包含 verify 所需字段；但实际 `scripts/train_lora.py:317` 仍是旧 report，仅含 loss/GPU/耗时/费用/truncated。 |

**攻击清单**

| # | 结论 | 理由 |
|---|---|---|
| 1 | ⛔ 站不住 | **P0**。failure/uncertain 依赖“batch/forward 接线错误”“基础设施原因”“其余一切情况”等事后定性；standard 又说“判据只有一条：loss 下降”，与 prereg 的 7 条全过冲突。 |
| 2 | ⛔ 站不住 | **P0**。形式上有“其余一切情况”故字面穷尽，但 failure 与 uncertain 的边界不可执行判定；例如“坏 batch 导致 OOM”可同时被解释为接线错误或基础设施原因。 |
| 3 | 站得住 | uncertain 有真实可命中情形：基础设施中断，或 loss 通过但非 loss 约束失败；不是空档。 |
| 4 | ⛔ 站不住 | **P0**。单臂能力检查没有实际操纵的对照变量；“执行训练 vs 不执行”不是被测量效应，也没有“不执行”臂的数据。 |
| 5 | 站得住 | human=6、ai=7，未出现 ai<7 缺 cutoff；也明确探索性结果若已看则改为 7。 |
| 5b | 站得住 | 没有任何结果读数，foreknowledge 未填 8；当前冒烟被明确排除在三档之外。 |
| 6 | ⛔ 站不住 | **P0**。上限按“失败模式”而非按实验总尝试计数；改 lr/掩码/batch 后重跑仍被允许，可不断重分类失败模式。 |
| 7 | 站得住 | 29 个样本在数据准备期剔除并补足，不是分析阶段按结果剔点；训练阶段无额外排除。 |
| 8 | 站得住 | 8 样本/10 步是契约检查定额，不是效应量估计；理由虽不构成统计功效论证，但与本假设类型匹配。 |
| 9 | 站得住，仅对冻结后的注册重跑 | 文本声明分析脚本写于开跑前；但必须由冻结哈希/时间戳证明，当前实际版本不一致另见 P0-1。 |
| 10 | ⛔ 站不住 | **P1**。prereg 正文区分了探索性与确认性，但 `docs/experiments/exp001-forward-smoke/README.md:21` 仍让操作者看当前 run 的 verdict，`:41` 仍规定 PASS 即可启动 v1.b；standard 也保留“看日志后亲改”“标准随产出一起演化”。 |
| 11 | 站得住 | 缺失样本会报错停跑，不插补、不事后排除；处理规则已定。 |

**P0/P1/P2 清单**

- **P0-1 执行链与产物落盘断裂。** 当前工作区缺少 `verify_smoke.py`；`modal/app.py:58` 不执行 verify/check；`modal/app.py:29` 还忽略整个 `runs/`，容器内不会有 `runs/r001-pilot-smoke/check.sh`。此外 `configs/lora_pilot.yaml:23` 输出到 `runs/pilot`，既非标准路径，也不在 `/data` Volume 上，`volume.commit()` 不能证明 adapter/report 被保存。
- **P0-2 “恰好 10 步”不是硬约束。** 附件版判断是 `len(losses) == args.smoke_steps`，而 `--smoke-steps`、Modal `steps`、verify `--steps` 都可改；实际旧版更只检查 `len(losses)>1`。因此 SMOKE_PASS 并不内在地要求 10 步。
- **P0-3 `verify_smoke.py` 没有真正核验 7 条。** 图像 token/crop 来自 collator 自报常量；labels 只查 `0<nonmasked<total`，反掩码也能过；adapter 只查目录非空且路径可传参；vision 计数在 LoRA 注入前完成，且 LoRA target 未排除 vision 分支。
- **P0-4 停止规则仍可无限重跑。** “同一失败模式”无全局计数和固定分类表；改 collator/lr/mask/batch 后重跑与冻结后“只许改 data plumbing”直接冲突。
- **P0-5 主自变量仍是伪操纵。** 这是单臂可行性检查，不是有对照的处理实验；`variables.manipulated` 应留空或重新定义设计，而不是写“执行 vs 不执行”。
- **P0-6 宣判不可执行且标准自相矛盾。** failure/uncertain 靠人工读日志映射；standard 的“loss 下降即过”与 prereg 的“7 条全过+check.sh 绿”给出不同 pass 条件。P1-A 未闭合且直接影响结论，故升 P0。
- **P1-1 探索性/确认性 runbook 未分离。** 必须改写 README 与 standard，明确当前 run 不得产生 h001 verdict、冻结前不得启动 v1.b，并列出冻结后全新重跑的唯一入口。
- **P2-1 无可信时间戳。** 本地无 git 历史；需在注册重跑前落到受保护远端或 GPG 签名 tag。
- **P2-2 产物未绑定同一次 run。** report、log、adapter 没有共同 run_id 或互相哈希；verify 可被喂入不同 run 的 report/log。
- **P3-1 “判据内容未变”不实。** “10 步内”改成“恰好 10 步”是实质判据变化，不只是执行口径。

**三个开放问题**

1. **最容易被一句话问倒：**“你打印的 SMOKE_PASS 到底代表 7 条全过，还是只代表 loss 下降？谁在 Modal 里执行 verify/check，产物又存在哪里？”
2. **结论不成立最可能的原因：**不是模型 forward 契约本身，而是 collator 掩码/token 数、LoRA 目标误入 vision、输出路径与 Volume 落盘等仪器缺陷；随后又被人工三档映射重新解释。
3. **清单未覆盖的 P0：**有，就是“附件修复版≠实际执行版本”以及 Modal 忽略 `runs/`、产物不落 Volume 的执行链问题。

VERDICT: FAIL
COUNTS: P0=6 P1=1 P2=2 P3=1
SUMMARY: 修复版仍有 6 个 P0：执行链未落地、10 步与 7 条约束未被真正强制核验、停止与宣判可事后重解释，且主自变量仍不对应。
