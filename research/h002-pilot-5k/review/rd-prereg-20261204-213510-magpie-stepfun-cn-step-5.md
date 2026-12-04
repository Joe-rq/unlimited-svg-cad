<!-- 评审留痕 · 谱系 B · 端点 opencode · 模型 magpie/stepfun-cn/step-5 · 20261204-213510 -->
> **本份评审由 `magpie/stepfun-cn/step-5`（opencode）产出。**
> ⛔ 双谱系的分量全在「两边是不是不同家」——⭐ 以这一行为准，别看文件名。

我会按攻击清单逐条对抗审查，并核对判定表与冻结脚本是否一致；只读，不改文件。
先说结论：**证据包哈希与本地文件一致，三档判据数学闭合，`foreknowledge` 也合规；但冻结执行链路存在一个确定性 P0——已知基线的 E 件会让 `blind → stitch → tally` 直接崩溃。因此不可放行。**

## 攻击清单逐条结论

| # | 结论 | 级 | 理由 |
|---|---|---|---|
| 1 | **站得住** | — | 主判据均为数值边界：`N_blind<4`、`L≤⌈N/2⌉−1`、`L≥N`、可渲染率 `0.980`、F1 原始浮点值。D 类“显著粗”等只作探索，不进入主判据。 |
| 2 | **站得住** | — | 权威判定表按序首个命中即定；整数域下 success/failure/uncertain 互斥且穷尽。 |
| 3 | **站得住** | — | `uncertain` 有真实可达区间：完整性失败、`N_blind<4`、件数落在中间区。以 `N=13` 为例，`L=7–12` 明确 uncertain。 |
| 4 | **站得住** | — | 假设操纵的是“是否加载冻结 LoRA”，`variables.manipulated` 一致。但 adapter 与 checkpoint-500 的身份绑定未闭合，见额外 P1。 |
| 5 | **站得住** | — | `ai=7` 无需 cutoff；`human=7` 与 Sato 已看基线叠图的时间线一致；未声明见过微调结果。 |
| 5b | **站得住** | — | 没有任何一栏填 8；微调段结果尚未产生。 |
| 6 | **⛔ 站不住** | **P1** | 规则文本闭合，但 `modal/app.py:192-214`、`229-239` 的 attempt marker 在 subprocess 完成后才 `volume.commit()`。硬抢占可能丢失标记，事实上留下“重新跑一次”的活口。 |
| 7 | **站得住** | — | 复测明确不使用 F1 预筛选；A/C 量化边界在微调前冻结。历史基线规则曾追加细则，但已如实降级为探索，不进入宣判。 |
| 8 | **站得住** | — | 50 件被明确界定为试点验收，理由含四类形状覆盖与工程阈值，不是只写“算力允许”；也未声称统计功效。 |
| 9 | **⛔ 站不住** | **P1** | `h002_stitch_labels.py:34-58` 在同一次运行中打开 mapping 并直接写 `locked:true`，没有验证“打开映射前匿名标签已锁定”；未解决的 borderline 也不会被拒绝。分析阶段盲法只是操作约定，冻结脚本不证明。 |
| 10 | **站得住** | — | 探索项不进入 verdict。E 的逐件成因是探索，但渲染失败进入守卫与配对计数，这一点已明确分开。 |
| 11 | **⛔ 站不住** | **P0** | 缺失/E 路径未端到端实现，且已知基线 E 件会确定性触发崩溃，详见 P0-1。 |

## 全部 P0/P1/P2

### P0-1：E/完整性路径在冻结实现中必然断裂

- `scripts/h002_make_blind_overlays.py:57-64` 把无 SVG 件排除出匿名 case。
- `scripts/h002_stitch_labels.py:47-50` 不允许 E 标签，只输出有 mapping 的 case。
- `scripts/h002_tally.py:89-93` 却要求两臂各 50 个 ID，且 E 标签集合必须等于不可渲染集合；不满足就 `assert` 崩溃，不会输出预注册的 `uncertain`。
- 已知基线 `00306516` 就是 E。因此同轮 base 标签必然缺一件，tally 必然在完整性检查处失败，根本走不到配对保守计数或三档宣判。

这不是“缺数据时怎么办”的文字缺失，而是**装置在已知输入上无法执行**。

### P1-2：checkpoint-500 与受评 adapter 没有身份链

- `scripts/train_lora.py:453-457` 最终保存的是 `runs/h002-finetune/adapter/`，不是 `checkpoint-500/`。
- `scripts/h002_tally.py:97-105` 只检查 adapter 非 `base`、`adapter_sha256` 非空，不核对 checkpoint-500、训练 attempt、config hash 或预期 adapter hash。
- manifest 也没有“训练结束后、评测前封存 adapter hash”的步骤。

因此“唯一受评 checkpoint-500”目前靠路径约定，没有被冻结判据脚本验证。

### P1-3：`N_blind` 的 base 标签未绑定到冻结 base 产物

- `h002_make_blind_overlays.py` 的 `--base-gen` 没有哈希校验。
- mapping/stitch 只记录 case 与 mapping 哈希，不记录 base SVG、overlay 或生成报告哈希。
- tally 绑定的是历史 `BASE_EVAL`，但不能证明同轮 base 标签来自那份冻结输出。

换一份 base 产物就可能改变 `N_blind`，进而改变成功阈值。

### P1-4：LoRA 评分参数未进入 tally 校验

`eval_render.py` 报告记录了 `eval_size`、`tol`、`ink_threshold`、`max_new_tokens`、`mismatch`，但 `h002_tally.py` 一项都不检查。不同评分设置生成的 report 仍可能通过守卫与宣判。

### P1-5：分析盲锁没有可验证的“锁前”状态

`h002_stitch_labels.py` 自己打开 mapping，又自己写 `locked:true`；没有独立的匿名标签锁文件、时间戳或签名。复核者无法证明标签是在看到臂别之前锁定的。

### P2-1：评分模型只有别名，没有不可变版本

manifest 冻结的是 `gpt-6.2-sol`、`step-5` 等别名；温度、top-p、seed 使用端点默认值。原始响应留存有助于追溯，但不能保证复跑时仍是同一模型版本。

### P2-2：代码冻结没有运行时校验

`modal/app.py:30` 挂载的是实时 worktree；没有在 train/evaluate 前按 manifest 校验代码哈希。`freeze_commit` 也仍是占位符。冻结尚未完成，这可以成为放行条件，但目前不是自动保证。

### P2-3：自测没有覆盖真实 E 管线

`test_h002_tally.py` 手工构造了带 E 的 locked 标签，因此测试通过；它没有跑 `make_blind_overlays → stitch_labels → tally`，恰好漏掉了 P0-1。

### P3-1：守卫作用臂表述不一致

判定表写“可渲染率 <0.980 或 F1 < …”，没有明确写“LoRA 臂”；tally 实际只检查 LoRA 臂。代码可解释，但权威判定表应写死。

### P3-2：历史 ID 与 actual 规模不一致

`prereg_id` 仍是 `pilot-5k`，实际训练集为 1,000 张。已有注释，属体例问题。

## 三个开放问题

1. **最可能被同行一句话问倒的点：**  
   “已知 `00306516` 是 E，为什么你这条冻结的 blind→stitch→tally 链路会少一个 ID 直接 assert 崩，而不是按预注册记 E 或 uncertain？”

2. **结论若不成立，最可能的原因：**  
   1,000 张通用 SFT 不足以把 A/C 标记件数从约 13/50 压到不足一半，更可能落在 `L=7–12` 的 uncertain 区；或者 A/C 下降同时先触发 F1/可渲染守卫。

3. **攻击清单未覆盖的 P0：**  
   有。清单只问 `missing_data` 有没有写，没有问冻结脚本能否真走通；E 路径端到端断裂是独立的 P0。

VERDICT: FAIL
COUNTS: P0=1 P1=5 P2=3 P3=2
SUMMARY: 冻结脚本的 E/完整性路径在已知基线 E 件上必然崩溃，且受评 adapter、base 标签来源与评分参数未闭合绑定，当前不可放行。
