# h001 预注册 · 双谱系对抗评审（step-5 谱系，v4）

- 评审者：codex 0.172.0 / step-5（StepFun），在 Lenovo PC 上运行
- 时间：2026-12-01，耗时约 222 秒，48,060 tokens
- 材料：brief 文件 `/tmp/brief-h001-v4.txt`（攻击清单 + prereg.md、hypothesis.md、standard.md、negatives.md、check.sh、verify_smoke.py、train_lora.py、modal/app.py、configs/lora_pilot_modal.yaml、exp001 README、.gitignore 的逐字全文）
- 注意：PC 上的仓库副本是旧的（无 verify_smoke.py、非 git 仓库），评审只读 brief，不读 PC 本地文件；亦未读此前任何一轮评审文件（v1–v3），结论独立。
- 下文为模型输出逐字稿。

**逐项攻击**

| # | 结论 | 理由 |
|---|---|---|
| 1 | 站得住 | 核心判据是数值/退出码：恰好 10 步、有限、末步 `<` 首步、verify/check 通过，无“显著改善”类模糊词。 |
| 2 | 站得住 | 单看 `verdict_rules`，success/failure/uncertain 互斥且由“其余一切情况”穷尽；但它与 `stopping_rule` 冲突，见 P0-4。 |
| 3 | 站得住 | uncertain 明确覆盖基础设施中断、verify 非 loss 约束失败，且并非空壳。 |
| 4 | 站得住 | 假设与测量对象基本对应；但 `manipulated` 写成“执行 vs 不执行”而实际是单臂，属 P3。 |
| 5 | ⛔ 站不住 | `human: 6`，但 README 已给出完整探索性 loss；且 prereg 自己规定结果已出须改为 7。见 P0-1。 |
| 5b | 站得住 | 没有任何栏填 8；探索性结果被明确排除在注册宣判外。但第 5 条仍失败。 |
| 6 | 站得住 | 文本上固定 10 步、最多 3 次且仅基础设施重试，无“跑到显著”活口；代码未强制 3 次上限，见 P2-2。 |
| 7 | 站得住 | 29 个失败在数据准备期剔除并补足，训练阶段无额外排除。 |
| 8 | 站得住 | 8 样本被定义为契约检查定额，非效应量估计，不是空泛“算力允许”。 |
| 9 | 站得住 | 对注册跑而言，分析脚本明确写于开跑前；但应把“开跑”明确为“注册跑”，避免与探索性跑混淆。 |
| 10 | ⛔ 站不住 | 探索性 loss 已被 README 当作 forward 有效证据；换样本/降 lr 复核又被 `hypothesis.md` 用于判别对立解释 3，与 prereg 的“不进结论/不改 verdict”冲突。见 P1-1。 |
| 11 | 站得住 | 缺失即报错停跑，无临时缺失处理规则。 |

**Findings**

**P0**
- **P0-1 前见数据低报**：`research/h001-pilot-smoke/prereg.md:5` 填 `human: 6`，但 `docs/experiments/exp001-forward-smoke/README.md:27` 已公布完整探索性 loss；`research/h001-pilot-smoke/prereg.md:36` 又明确规定此时须改为 7。属于攻击清单第 5 条的直接命中。
- **P0-2 被测对象被运行时改写**：假设宣称验证上游 `UnlimitedSVGForCausalLM.forward()`（`research/h001-pilot-smoke/hypothesis.md:9`），但注册脚本会向缓存模型源码插入 `inputs_embeds.clone()`（`scripts/train_lora.py:294`、`scripts/train_lora.py:309`）。即使声称数值不变，也已改变 forward 代码路径；同时违反 prereg “不许改模型逻辑”的冻结边界（`research/h001-pilot-smoke/prereg.md:35`）。
- **P0-3 正验证器只审计首样本**：标准要求“每张图”token 数正确、labels 全批次只在 target 段非 `-100`（`runs/r001-pilot-smoke/standard.md:36`、`runs/r001-pilot-smoke/standard.md:37`），但审计只取首 batch/首 item（`scripts/train_lora.py:195`、`scripts/train_lora.py:201`），verify 也仅检查这些首样本标量（`scripts/verify_smoke.py:96`、`scripts/verify_smoke.py:111`）。配置又是 batch size 1（`configs/lora_pilot_modal.yaml:16`），因此其余微批次可能违规仍判 success。
- **P0-4 代码缺陷的三档归类可事后解释**：`stopping_rule` 说任何导致跑不完的代码缺陷都判 failure（`research/h001-pilot-smoke/prereg.md:19`），但 `verdict_rules.failure` 只列 TypeError/形状/labels/键错误，其余一律落入 uncertain（`research/h001-pilot-smoke/prereg.md:28`、`research/h001-pilot-smoke/prereg.md:29`）。例如 prompt 占位符 `ValueError`（`scripts/train_lora.py:128`）或 patch 锚点 `AssertionError`（`scripts/train_lora.py:310`）该属哪档不唯一。

**P1**
- **P1-1 探索性与确认性混用**：prereg 称探索性 loss 不进结论、后续换样本/降 lr 不改 verdict（`research/h001-pilot-smoke/prereg.md:25`），但 README 称探索性 loss 是 forward 可接 Trainer 的“有效证据”（`docs/experiments/exp001-forward-smoke/README.md:37`），`hypothesis.md` 又把该复核用于判别对立解释 3（`research/h001-pilot-smoke/hypothesis.md:28`）。

**P2**
- **P2-1 模型版本未真正冻结**：配置只写 `baidu/Unlimited-SVG`（`configs/lora_pilot_modal.yaml:2`），运行时下载当前 revision（`scripts/train_lora.py:293`）；报告虽记录 `model_revision`（`scripts/train_lora.py:458`），prereg 未给出应对照的固定值，且运行时 patch 后的模型文件没有哈希。
- **P2-2 三次尝试上限未由唯一入口强制执行**：prereg 规定最多 3 次（`research/h001-pilot-smoke/prereg.md:19`），但 `forward_smoke()` 只自动递增 `attempt-NN`，没有 3 次熔断（`modal/app.py:71`、`modal/app.py:74`）。
- **P2-3 冻结清单与报告不一致**：prereg 称 `code_sha256` 含 7 个文件且包括 config（`research/h001-pilot-smoke/prereg.md:35`），实际 `code_sha256` 只有 6 个文件，config 另放 `config_sha256`（`scripts/train_lora.py:457`、`scripts/train_lora.py:460`）。

**P3**
- **P3-1 步数口径不一致**：prereg 是“恰好 10 步”（`research/h001-pilot-smoke/prereg.md:3`），hypothesis/README 仍写“10 步内”（`research/h001-pilot-smoke/hypothesis.md:11`、`docs/experiments/exp001-forward-smoke/README.md:9`）。
- **P3-2 操纵变量文辞与实际设计不符**：设计是单臂（`research/h001-pilot-smoke/prereg.md:9`），`manipulated` 却写“执行 vs 不执行”（`research/h001-pilot-smoke/prereg.md:15`），并不存在对照臂。

**开放问题**
1. 最可能被一句话问倒的是：“你测的是上游 forward，还是 `train_lora.py` 运行时 patch 过的 forward？为什么后者通过能宣称前者通过？”
2. 若结论不成立，最可能是仪器/判据问题：runtime patch 改变被测路径，或首样本审计漏掉后续 batch 的 labels/image-mask 缺陷，而非 8 样本的统计功效问题。
3. 攻击清单未直接覆盖的 P0 有：被测 forward 被改写、验证器只审首样本、通用代码缺陷在三档间归类冲突。

VERDICT: FAIL
COUNTS: P0=4 P1=1 P2=3 P3=2
SUMMARY: 预注册存在前见数据低报、被测 forward 被运行时改写、验证器只审首样本及判据归类冲突，不可放行。
