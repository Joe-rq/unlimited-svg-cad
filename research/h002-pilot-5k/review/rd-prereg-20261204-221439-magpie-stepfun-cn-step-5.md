<!-- 评审留痕 · 谱系 B · 端点 opencode · 模型 magpie/stepfun-cn/step-5 · 20261204-221439 -->
> **本份评审由 `magpie/stepfun-cn/step-5`（opencode）产出。**
> ⛔ 双谱系的分量全在「两边是不是不同家」——⭐ 以这一行为准，别看文件名。

我会按这份攻击清单做对抗性审查，并核对关键脚本是否与预注册正文一致；不会修改任何文件。先读项目上下文与判定链实现。
已发现两个会直接阻断注册链的硬问题：训练数据路径回退没真正接到 Dataset，以及训练与评测分别生成不同 `attempt_id`，但 tally 要求两者相等。我再核对格式闸、证据哈希和校准闸的实际通过条件。
⛔ **不可放行。** 本轮只读审查；证据 SHA-256 均与证据包一致，`check_prereg.py check` 格式闸通过。但实现层有 **4 个 P0**，其中两个会让合法注册运行必然失败。

## 攻击清单逐条结论

| # | 结论 | 理由 |
|---|---|---|
| 1 | ⛔ **站不住 · P0** | 主件数阈值已数值化，但校准闸的“有效响应”“有效件=10”没有一致实现，结果出来后仍可重新解释。 |
| 2 | **站得住** | 通过完整性、校准和守卫后，件数三档互斥且穷尽；问题在校准与身份链，不在数学分档。 |
| 3 | **站得住** | `uncertain` 有真实可达路径；但身份链 bug 会让合法 LoRA 运行也落入 `uncertain`，这是执行故障，不是三档设计问题。 |
| 4 | ⛔ **站不住 · P0** | 名义操纵变量对应假设，但实际训练 config 未被绑定到冻结配置，不同超参 adapter 可能进入宣判。 |
| 5 | **站得住** | `human=7`、`ai=7`，`cutoff` 留空合规；披露的基线接触范围与时间线相容。 |
| 5b | **站得住** | 两栏均非 8；已完成的是基线段探索，微调段尚无结果。 |
| 6 | ⛔ **站不住 · P1** | 文本写了单次注册与校准失败终局，但实现只打印 `registration_terminal`，没有持久终局锁；校准检查顺序也与权威表不一致。 |
| 7 | **站得住** | 两臂覆盖冻结 50 ID，无 F1 预筛；E 的守卫与配对计数规则已事前定义。 |
| 8 | **站得住** | 50 件明确用于固定集试点验收，不声称统计功效或总体推断。 |
| 9 | ⛔ **站不住 · P1** | 分析脚本冻结时点写了，但两臂 `mapping_sha256` 不互核，实际 `cases_index.json` 哈希校验仍是可选。 |
| 10 | ⛔ **站不住 · P0** | 探索分析虽排在 verdict 后，但不同 config 的训练产物仍可能通过 tally，探索性/确认性边界未封闭。 |
| 11 | **站得住** | `missing_data` 已定义生成失败、产物丢失、中断与评分重算；执行层的路径 bug 另列 P0/P2。 |

## P0：必须修

### P0-1　合法注册运行的 `attempt_id` 必然不相等

- 训练在 `modal/app.py:204` 生成一个 UUID，写入 `binding.json`。
- 评测在 `modal/app.py:262` 另生成一个 UUID，写入 `eval_report.json`。
- 但 `scripts/h002_tally.py:81` 要求：

```python
bind.get("attempt_id") == report.get("attempt_id")
```

因此真实 Modal 流程下，训练 ID 与评测 ID 不可能相等；合法 LoRA 报告会被完整性闸拒绝并判 `uncertain`。自测用同一个 `"att-1"` 同时填两边（`scripts/test_h002_tally.py:53-58`），没有模拟真实流程，所以掩盖了该 bug。

### P0-2　Modal 训练读不到冻结训练集

- `scripts/train_lora.py:306-314` 确实把 `data_path` 回退到 `/data/cadvg/...`。
- 但 `scripts/train_lora.py:419-420` 构造 Dataset 时仍使用原始相对路径：

```python
SvgDataset(cfg["data"], root=Path(cfg["data"]).parent)
```

- Modal 镜像明确排除 `data/`（`modal/app.py:30-34`），冻结数据只在 Volume `/data/cadvg/`。因此训练会在读取 JSONL 时失败，根本到不了第一步。

### P0-3　校准闸不能证明仪器能识别 A/C

- `scripts/h002_calibrate.py:42-55` 只计算两谱系是否一致。
- 两谱系若把 10 件全标为 `none`，一致率仍是 10/10，校准通过；其中明明包含 3 个历史 A/C 零件的两臂图像。
- “正类覆盖由构造保证”只保证正例被放进校准集，不保证评分器检出正例；该闸没有灵敏度、正类召回或分层通过条件。
- 同时，`n = len(cases)` 不随缺失/无效响应减少，因此“8 件一致 + 2 件缺失”仍会通过，和 `prereg.md:70,95` 的“有效件=10”不一致。

这道闸目前可以放行一个共同漏掉全部 A/C 的评分仪器，属于 P0。

### P0-4　受评 treatment 的配置身份没有闭环

- `modal/app.py:169,185,215` 接受任意 `config` 路径；冻结校验只检查 manifest 中文件本身没变，不检查传入的 config 是否就是 `configs/lora_h002_finetune.yaml`。
- `scripts/h002_tally.py:80-88` 只检查 checkpoint、adapter 哈希、训练数据哈希和 attempt ID；完全不检查 binding 中的 `config_sha256`、`seed`、`base_model_revision`、`step`。
- 因而另一个使用同一 1,000 张数据、同样 500 步、但 LoRA r/lr/seed 不同的探索性 adapter，仍可能通过 tally。

这直接破坏“冻结的 LoRA r=16、seed 42、唯一受评 checkpoint-500”的操纵定义。

## P1／P2／P3

### P1

1. **盲标链未完全绑定**：`h002_tally.py:146-153` 不比较两臂 `mapping_sha256`；实际 `cases_index.json` 只在可选参数下核验。两臂标签可能来自不同 mapping 而仍通过。
2. **“有效响应”缺少可执行 schema**：`h002_merge_classifiers.py:18-24` 对重复 case ID 静默覆盖；`h002_stitch_labels.py:64-66` 允许 `none` 与 A/C 并存；非法标签、空 tags、重复行没有统一拒绝/重试规则。
3. **校准终局锁定不可机械执行**：权威表把校准放第 0 行，但 `h002_tally.py:126-189` 先做完整性和报告检查，最后才读校准；`calibration.json` 只信任 `passed` 布尔值。失败可被完整性错误掩盖，也可通过替换 JSON 重跑。

### P2

1. **单次尝试标记先于冻结校验写入**：`modal/app.py:192-209,256-265` 会先消耗唯一 attempt，再执行 `h002_verify_freeze.py`；预检失败也会烧掉注册机会。`evaluate(resume=True)` 在 marker 不存在时还会创建新 attempt。
2. **校准 provenance 未哈希绑定**：`calibration_parts.json` 不在 manifest；`calibration.json` 不含 mapping、评分输出、选件文件的源哈希；评分模型仍是可变别名和端点默认参数。
3. **畸形输入不保证落 authoritative uncertain**：`h002_tally.py` 对 labels 只捕 `AssertionError`，对 calibration JSON 完全没有异常处理；JSON 解码错、缺键等会崩溃，而不是输出状态表中的 `uncertain`。
4. **当前状态文档过期**：`state/board.md:9-10` 与 `log/status.md:10,24` 仍写着 A+C ≤3、F1 ≥0.8739、500–1000 张、human 待填，与当前 prereg 冲突，可能导致误运行。

### P3

1. frontmatter 的 `inference_criteria` / `verdict_rules` 和 `hypothesis.md` 未同步校准闸与 base 对照守卫，虽然正文声明自身为唯一权威。
2. `sample_size_rationale` 仍使用“显著减少”措辞；`h002_tally.py` docstring 写 6 个输入，实际要求 7 个（另可选第 8 个）。

## 三个开放问题

1. **最可能被同行一句话问倒的点**：  
   “训练和评测分别生成不同 `attempt_id`，tally 却要求相等；你如何证明最终 adapter 来自唯一冻结训练，而不是另一个 config？”
2. **结论最可能不成立的原因**：  
   1,000 张通用随机 SFT 缺少 A/C 靶向监督，500 步不足以改变目标错误；其次是视觉评分器的共同漏标，而当前校准闸恰恰检测不到这种共同漏标。
3. **清单外的 P0**：  
   有，而且不止一项：Modal 训练数据路径必败、attempt ID 链必败、校准闸可放行共同漏标、treatment 配置身份未绑定。

VERDICT: FAIL
COUNTS: P0=4 P1=3 P2=4 P3=2
SUMMARY: 注册链有两个必败实现 bug，校准闸与治疗身份链也未闭合，当前不可冻结。
