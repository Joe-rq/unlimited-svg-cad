<!-- 评审留痕 · 谱系 B · 端点 opencode · 模型 magpie/stepfun-cn/step-5 · 20261205-230707 -->
> **本份评审由 `magpie/stepfun-cn/step-5`（opencode）产出。**
> ⛔ 双谱系的分量全在「两边是不是不同家」——⭐ 以这一行为准，别看文件名。

⛔ **不可放行。** 不是“建议补充”，而是主干预、测量仪器和裁决门都存在可复现的硬缺陷。

## 逐条攻击

| # | 结论 | 理由 |
|---|---|---|
| 1 | 站得住 | 三档门槛本身已数值化：`L≤8`、`9–16`、`L≥17`，没有“显著改善”类模糊词。但“完整性通过”的定义与实现不可信，见 P0-4。 |
| 2 | 站得住 | 在 `N=17`、`L` 为整数、完整性可靠的前提下，三档互斥且穷尽。 |
| 3 | 站得住 | `uncertain` 的 `9–16` 整段可达，没有被架空。 |
| 4 | ⛔ 站不住 · **P0** | 注册写的 `logp_chosen−logp_rejected` 与代码实现的均值 CE margin 不是同一个目标；C 腐蚀的实现与描述不一致，且大多数 C 负例被仪器判成 A。见 P0-1、P0-2。 |
| 5 | 站得住 | `human=7`、`ai=7`，无第 8 档；20 步冒烟及既有 h002/h003-A 知情已披露，未发现隐瞒时间线。 |
| 5b | 站得住 | 证据中没有 checkpoint-500 正式 held-out 评测，不能据此判回溯性注册。 |
| 6 | 站得住 | 书面正式规则固定 500 步、单次运行；冒烟固定比较 step1/step20，阈值明确。但执行门禁没有落地，见 P1-3。 |
| 7 | ⛔ 站不住 · **P1** | E 件排除可把 `L=9` 变成 `L=8`，直接改变 uncertain→success；base SVG 目录也未绑定。见 P1-1、P0-4。 |
| 8 | 站得住 | `n=50` 是冻结 held-out 的试点验收口径，且明确不做统计确认，理由与结论范围一致。 |
| 9 | ⛔ 站不住 · **P1** | 没说分析脚本何时锁死，注册运行入口也未强制冻结校验。见 P1-2。 |
| 10 | ⛔ 站不住 · **P1** | `hypothesis.md` 把 `9–16` 称为“与 base 无差异”，但该区间包含明显改善，且没有等价性边界。见 P1-4。 |
| 11 | ⛔ 站不住 | 缺 SVG 被静默记 E；重复 ID、状态冲突、畸形 SVG、缺行均未唯一裁决。并入 P0-4、P1-1。 |

## P0 明细

### P0-1　注册损失与实现不是同一个目标

- `prereg.md:9` 注册的是  
  `-logsigmoid(0.1*(logp_chosen − logp_rejected)) + 0.1*CE(chosen)`。
- `scripts/train_pair_lora.py:4-6,133-143` 实际使用模型返回的**均值 CE**：  
  `margin = lr_ − lc`，再计算 pairwise loss。
- `hypothesis.md:9` 又写成 `CE_rej−CE_cho`。同一证据包里出现两个目标。
- A 腐蚀会改变序列长度，均值 CE 不等于序列总 log-likelihood；`logp ≈ -loss` 不是可冻结的等式。

### P0-2　C 负例与 C 仪器严重不对齐

`prereg.md:9` 写“按 y 方向线性收窄”，但 `scripts/h003_make_pairs.py:58-78` 实际执行：

```text
x' = 1.25x / (1 + 0.0022y)
y' = 1.25y / (1 + 0.0022y)
```

这是有理/透视式缩放，不是线性收窄，并且整体缩放 y。

对 `_tmp/h003_pairs_1000.jsonl` 做只读复算：

- 500 个 C 对中，仅 **15/500** 触发 `C_ang>10°`；
- **472/500** 被 A 通道正标；
- **27/500** 两者都不标。

也就是说，注册称的 A:C=50:50，在测量仪器空间几乎成了 A 对。这个装置没有在测它声称要测的 C 修复。

### P0-3　矢量仪器可被 SVG 表示方式直接规避

`scripts/h003_vector_ac.py:104-120,163-185` 只解析特定写法的 `<path>`，忽略 `<line>`、`transform`、arc；C 匹配还忽略长度 `<15` 的生成段。

只读反例：同一渲染几何，把一条楔形边拆成 16 段、每段长约 10.31：

```text
未拆段：A_frac=0.5076, C_ang=14.04°
拆短段：A_frac=0.5076, C_ang=0.00°
```

几何没变，C 判定消失。换成 `<line>` 也会得到 `(0,0)`。

验证数据同样不支持强构造效度：49 件中矢量阳性 17、视觉阳性 13，TP=11、FP=6、FN=2；3 个视觉 C 件全部被标成 vector=A。83.7% 只是 A/C **并集**一致率，不是 C 类型有效。

### P0-4　裁决完整性/身份门可绕过

`scripts/h003_tally.py:51-65` 只检查 50 行、revision、L4/bf16 和部分 binding 字段；没有检查：

- heldout 文件哈希；
- LoRA eval 的 `data_sha256`；
- `eval_size/tol/ink_threshold/max_new_tokens/mismatch`；
- 50 个 part_id 唯一性及两臂/heldout ID 集合一致；
- 守卫汇总值是否由行重算、是否有限；
- base SVG 目录是否就是报告绑定产物。

用内存构造 50 行相同 `part_id` 的报告，`check_report` 直接通过。缺 SVG 还会被 `vector_flags` 静默记为 E；`NaN` 守卫也会因比较为 false 落入件数分支，可能判 success。

## 其他阻断项

### P1

- **P1-1　E 排除可制造 success**：渲染守卫允许 1 个 E。若一个基线 A/C 件变成 E，它从 L 消失，`L=9→8` 就能把 uncertain 变成 success；没有 h002 的配对保守计数。
- **P1-2　分析冻结/盲法未落地**：`blinding` 没说 `h003_tally.py`、`h003_vector_ac.py` 何时锁死；`modal/h003_app.py` 没有注册 train/eval 入口调用 `h003_verify_freeze.py`，tally 也不验证 manifest/tag。
- **P1-3　注册 500 步运行没有可执行入口且大概率超时**：`modal/h003_app.py` 只有探索性 `pair_smoke`，无单次尝试门、attempt_id、冻结门、checkpoint/resume。h002 同规模 SFT 已用 4h21m，pairwise 两条前向/反向约两倍，超过当前 4h timeout。
- **P1-4　对立解释 1 的判别预测错误**：`hypothesis.md:21` 把 `9–16` 或 `≥17` 都称为“与 base 无差异”。`9–16` 是 uncertain，其中包含从 17 降到 9 的明显改善；没有等价性 margin，不能这样解释。

### P2

- **P2-1　seed 42 只写进 binding，没有执行**：`train_pair_lora.py` 未调用 `torch.manual_seed` 等，DataLoader shuffle 也未播种。
- **P2-2　manifest 数据哈希矛盾且冻结校验不完整**：`freeze-manifest.json:7` 写 `e686…`，实际 pairs 文件与 `pairs_sha256` 是 `e9ba…`；`h003_verify_freeze.py` 只校验 `files`，不校验 data/base_eval。
- **P2-3　配置与训练实现不一致**：config 写 `optim: adamw_torch_fused`，代码用普通 `torch.optim.AdamW`；`save_steps: 100` 未实现，只在最后保存。

### P3

- **P3-1**：`design-proposal.md` 写 base A+C=13/50，prereg 写矢量基线 17/50，未明确标注视觉/矢量口径；风险段“6–7 件边界”也与阈值 8 不符；“同轮 base”实际复用 h002 历史 base。
- **P3-2**：manifest 的 `hypothesis_id=h003-structural` 与 `prereg_id=20261205-h003-b-negative` 不一致；`instrument.needs` 写扩展 `train_lora.py`，实际是新文件。

## 三个开放问题

1. **最可能一句话被问倒的地方**：  
   “同一条楔形边只改 SVG 分段，渲染完全不变，C_ang 从 14.04° 变成 0；你的 A+C 下降到底是几何修复，还是写法变化？”
2. **结论最可能不成立的原因**：  
   C 负例大多没进入 C 通道，且实际优化的是均值 CE 而非注册的序列 logp；模型可能学到表示、缩放或 rejected-CE 膨胀，而不是 A/C 几何修复。
3. **清单外的 P0**：  
   P0-1（损失目标漂移）与 P0-4（裁决门可绕过）。这两条都能让正式结论与注册对象脱钩。

VERDICT: FAIL
COUNTS: P0=4 P1=4 P2=3 P3=2
SUMMARY: 注册损失与实现不一致、C负例未对齐C仪器、矢量仪器可被表示规避且裁决完整性门可绕过，故不可放行。
