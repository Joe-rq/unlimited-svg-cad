<!-- 评审留痕 · 谱系 step-5 · 端点 codex-on-lenovo-pc · 模型 step-5 · 2026-12-01 -->
> **本份评审由 `step-5`（codex-on-lenovo-pc）产出。**
> ⛔ 双谱系的分量全在「两边是不是不同家」——⭐ 以这一行为准，别看文件名。

结论：**不可放行**。以下只核对计划、脚本和静态行为，未读取任何冒烟结果。

## 攻击清单

| # | 结论 | 理由 |
|---|---|---|
| 1 | **⛔ 站不住** | 预注册自身的 loss 判据是数值化的，但实际检查流程会打印“loss 是不是**大致**单调下降”作为人工核对项（`runs/r001-pilot-smoke/negatives.md:65`）。该词无数值边界，且未在预注册中登记，可被事后两头解释。**P0** |
| 2 | **站得住** | 形式上 success/failure 互斥，uncertain 有“其余一切情况”兜底，因此穷尽。但兜底范围存在严重语义错误，见 P0-B。 |
| 3 | **站得住** | uncertain 并非不可达：OOM、超时、抢占、非 loss 约束失败都可能进入。问题不是被架空，而是把模型导致的早期失败也收了进去，见 P0-B。 |
| 4 | **⛔ 站不住** | hypothesis 检验的是 `forward()` 是否接受 Trainer batch；`variables.manipulated` 却是“LoRA 训练步数（固定 10 步）”。固定值不是被操纵变量，也没有对应假设中的自变量。**P0** |
| 5 | **站得住** | `human=6`、`ai=7`，`cutoff` 为空合法；没有低报或谎报迹象。 |
| 5b | **站得住** | 没有任何栏填 8，证据包也明确宣称尚无结果。但“尚未跑过”与“forward_smoke 正在并行执行”矛盾，时间线另判 P0-E。 |
| 6 | **⛔ 站不住** | 每次 run 固定 10 步，但没有限制**尝试次数**。配套说明明确允许 FAIL 后改 lr、掩码或 batch 再重跑同一实验（`docs/experiments/exp001-forward-smoke/README.md:43`），OOM 后还可换 A100。这允许一直跑到通过。**P0** |
| 7 | **站得住** | 29 个渲染失败模型在训练前按客观渲染错误剔除并补足，有日志；不是看到 loss 后按阈值剔点。 |
| 8 | **站得住** | 8 样本来自冻结的 v1.a 定额，且明确这是契约检查而非效应量估计，不做功效计算合理。 |
| 9 | **⛔ 站不住** | `blinding` 以“机器检查”为由宣布不适用，但完整 verdict 仍是自然语言，需要看结果后人工映射；`check.sh` 又不实现完整判据。分析判定函数没有在跑前冻结。**P1** |
| 10 | **站得住** | 探索性指标只用于文档更新，明确不进入结论。 |
| 11 | **站得住** | 缺失样本直接报错停跑，没有留给跑后决定的缺失处理空间。 |

## 全部阻断项

- **P0-A：通过判据没有对应仪器。** 预注册称 `check.sh` 验证“7 条硬约束”，实际它只扫描 15 条负例正则并打印 5 条人工清单（`runs/r001-pilot-smoke/check.sh:44`）。只读验证中，`check.sh README.md` 也返回 0。它不检查 10 步、loss 序列、batch 键、图像 token、labels、adapter、L4、LoRA 或 vision 冻结。`train_lora.py` 的通过条件也只检查有限与末步下降，甚至不要求恰好 10 步（`scripts/train_lora.py:300`）。
- **P0-B：核心失败可被记成 uncertain。** 若 `forward()` 第一步就因 batch 契约不匹配抛 `TypeError`，run 未满 10 步；failure 要求满 10 步，于是落入 uncertain。尤其“check 非 loss 约束失败属代码缺陷，未证伪假设”是错误的：collator/forward 接线缺陷正是本假设要否证的对象。
- **P0-C：停止规则只管单次 run，不管整个实验。** 没有最大尝试次数、没有必须报告全部尝试、没有失败后改代码的重注册边界；配套协议又明确允许改完重跑同一实验。
- **P0-D：主自变量与假设不对应。** “固定 10 步”不是操纵变量；若是单臂能力验证，`manipulated` 应为空，或明确比较 optimizer step 1 与 step 10。
- **P0-E：时间优先性与冻结性不成立。** 正文同时说“冒烟尚未跑过”和“forward_smoke 正在并行执行”；标准又写明等看过日志后由人修改（`runs/r001-pilot-smoke/standard.md:61`），并允许“标准随产出一起演化”（`runs/r001-pilot-smoke/standard.md:120`）。这不是跑前不可变的预注册。
- **P1-A：缺分析阶段盲。**  verdict 规则尚未 executable，完整判定依赖看结果后的人工逐条映射；不能用“机器检查”豁免分析脚本冻结时点。
- **P2-A：冻结与追溯证据不足。** 没有可信时间戳、受保护远端或签名；当前工作树 `git rev-parse` 也失败，预注册所称本地 git 留痕在此工作树不存在。
- **P2-B：审计产物不足以复核 7 条约束。** `smoke_report.json` 只记录 loss、步数、GPU、耗时、成本和截断数（`scripts/train_lora.py:294`），不记录 batch 键、token 数、crop、labels 掩码、vision 可训参数、adapter 存在性或代码/config 哈希；run 目录也没有配置副本。

P3 另有 2 项：`models` 字段把 shifted-CE loss 当成模型；标准中的示例 verdict 含具体数值却未标注为虚构示例（`runs/r001-pilot-smoke/standard.md:13`）。

## 三个开放问题

1. **最可能被一句话问倒：** “`check.sh` 连 `README.md` 都返回 0，凭什么说它验证了 7 条硬约束？”
2. **结论不成立最可能的原因：** collator 与 `forward()` 的图像三件套、shape 或 labels 掩码契约错位；而当前三档规则会把这类早期模型侧异常误记为 uncertain。
3. **清单未覆盖的 P0：** 有。其一，判据时间线允许看日志后改标准；其二，loss 下降对“forward 接线正确”并不具特异性——错误 labels 掩码也可能降 loss，正确接线也可能因优化问题不降 loss。

VERDICT: FAIL
COUNTS: P0=5 P1=1 P2=2 P3=2
SUMMARY: 这份预注册的通过判据没有被实际仪器实现，且允许早期模型失败、反复重试和看结果后改标准而被重新解释。
