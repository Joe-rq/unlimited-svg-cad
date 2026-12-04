<!-- 评审留痕 · 谱系 B · 端点 opencode · 模型 magpie/stepfun-cn/step-5 · 20261204-222154 -->
> **本份评审由 `magpie/stepfun-cn/step-5`（opencode）产出。**
> ⛔ 双谱系的分量全在「两边是不是不同家」——⭐ 以这一行为准，别看文件名。

我会只读核对证据包与它引用的判定脚本，重点查三档是否闭合、校准闸是否真能约束仪器、冻结材料是否互相矛盾；不会修改任何文件。
已确认证据包中的脚本与 manifest 哈希一致。现在发现三处会直接改变放行逻辑的硬伤：校准闸口径不一致、空输出可被续跑重试、注册运行身份可被自填绕过；我会把它们与普通可复现性问题分开定级。
只读核对完成；证据包与当前脚本哈希一致。未把“尚未冻结”“没有微调结果”本身列为问题。

## 阻断项

### P0-1：校准闸判据互相冲突，且实际实现可绕过
- `prereg.md:72`：有效件 `<10` 不通过。
- `prereg.md:97`：有效件 `=10`。
- `prereg.md:99`：有效件 `≥8`。
- `scripts/h002_calibrate.py:73` 实现的是 `valid >= 8`，且不强制 `n=10`、`positive_total=6`。
- 文档称校准唯一输入是“锁定的合并标签”，但脚本实际读取两份原始谱系输出与 mapping，不是终裁后的锁定标签。
- `scripts/h002_tally.py:195-200` 只检查 `calibration.get("passed")`，不校验校准输入、映射或标签哈希；理论上 `{"passed": true}` 即可放行校准闸。

这使“仪器可靠”可在事后被解释或伪造，属于 P0。

### P0-2：单次生成尝试与单次注册运行均可被绕过
- `scripts/eval_render.py:429` 只在 SVG 文件存在时跳过生成。若第一次生成空输出、只写下 `gen_status=empty`，`--resume` 会因 SVG 不存在而重新生成。于是可以反复续跑直到拿到非空输出，直接偏向可渲染率与 A/C 件数。
- `scripts/h002_tally.py:78-98` 只信任报告自填的 `registered=true` 与 `attempt_id`，不核验 Volume 上的 `/data/runs/attempts/...` 或训练 `.registered_attempt.json`。直接运行脚本、自填新 ID、加 `--registered`，tally 仍会接受。

这是攻击清单第 6 条的核心失效：存在“跑到过线为止”的路径，P0。

### P0-3：锁标链是自报字段，主指标可被事后替换
- `scripts/h002_tally.py:33-39` 只检查 `locked:true` 与哈希字符串非空，不接收原始 cases/mapping 重算 `locked_cases_sha256`、`mapping_sha256`。
- `scripts/h002_stitch_labels.py:64-68` 接受 `["none","A"]` 这类非法组合；`ac_union()` 会把它计为 A。
- 因此可在保持 cases_index 不变的情况下修改标签并同步改哈希字段，tally 仍通过；非法标签也能抬高或压低主指标。

主结果完整性不能被当前脚本证明，P0。

## 其他必须记录的问题

### P1-1：base 对照退化被写成 failure，但文档自己说 N_blind 已不可信
`prereg.md:75` 对 base 守卫失败给出 `failure（对照退化，N_blind 不可信）`。对照失效意味着比较无效，应为 uncertain；若 failure 仅指“验收失败”，必须更名并禁止解释为处理无效。当前写法会把仪器失败混成假设失败。

### P2 项
1. **score-only 恢复路径实际不可用**：`eval_render.py:495-509` 在 score-only 下写入 `device_name/model_dtype=None`，而 `h002_tally.py:177-180` 会因此拒绝报告。
2. **测试依赖未跟踪临时文件**：两个测试均读取 `_tmp/20261204-ac-overlays/data/heldout.jsonl`；干净 checkout 无法复现。
3. **冻结校验未绑定 receipt commit R**：`h002_verify_freeze.py` 只检查 C 是 HEAD 祖先及文件哈希，不检查 R 或 manifest 本身哈希；后续改 manifest 仍可能通过。
4. **评分模型不是不可变快照**：模型别名与端点默认参数无法冻结，只能留存原始响应，无法精确复现评分过程。
5. **文档仍有多套口径**：frontmatter 的 `inference_criteria/verdict_rules` 未同步校准闸与 base 守卫；`hypothesis.md` 仍写 tally 为 6 输入，与实际 7 输入 + index 不一致。

### P3
`sample_size_rationale` 仍保留“显著减少”等措辞；虽不进入判据，但不符合本文件自己的对抗标准。

## 攻击清单逐条结论

| # | 结论 | 理由 |
|---|---|---|
| 1 | ⛔ 站不住 | 校准有效件条件有 `<10`、`=10`、`≥8` 三套口径，P0-1。 |
| 2 | 站得住 | 权威判定表按序命中，三档本身互斥且穷尽；但摘要口径未同步，见 P2。 |
| 3 | 站得住 | uncertain 有校准失败、完整性失败、N<4、中间档等真实入口。 |
| 4 | 站得住 | manipulated 是加载 checkpoint-500 LoRA，与假设对应。 |
| 5 | 站得住 | human=7、ai=7，未填 cutoff 不构成违规；已声明看过基线。 |
| 5b | 站得住 | 无微调后读数，foreknowledge 未填 8。 |
| 6 | ⛔ 站不住 | 空输出可被 resume 重试；注册身份又可自填绕过，P0-2。 |
| 7 | 站得住 | 排除规则已事前写明；历史标签仅用于探索与校准选件。 |
| 8 | 站得住 | n=50 明确是试点验收而非功效设计，理由虽弱但已填实。 |
| 9 | ⛔ 站不住 | 校准未用锁定合并标签，锁标链又不核验源文件，P0-1/P0-3。 |
| 10 | 站得住 | B/D/F 等探索项未进入主判据；E 进入守卫是明示的确认性规则。 |
| 11 | ⛔ 站不住 | 缺失数据有文字规则，但 score-only 恢复产物无法被 tally 接受，P2。 |

## 三个开放问题

1. **最可能被一句话问倒的点**：  
   “凭什么证明这是唯一一次注册运行，而不是直接重跑脚本后自填 `registered/attempt_id`？”
2. **结论若不成立，最可能的原因**：  
   A/C 视觉分类的仪器噪声、校准失败或 base 对照退化；当前设计会把“仪器无效”和“LoRA 无效”混在 `uncertain/failure` 中。
3. **清单未覆盖的 P0**：  
   有。锁标链与注册身份都只是自报字段，tally 不核验原始 cases、mapping 或 Volume attempt marker；这比第 6 条更根本。

VERDICT: FAIL
COUNTS: P0=3 P1=1 P2=5 P3=1
SUMMARY: 校准闸口径冲突且可绕过，单次运行与锁标链均可被事后替换，当前预注册不可放行。
