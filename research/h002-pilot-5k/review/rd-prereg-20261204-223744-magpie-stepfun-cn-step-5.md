<!-- 评审留痕 · 谱系 B · 端点 opencode · 模型 magpie/stepfun-cn/step-5 · 20261204-223744 -->
> **本份评审由 `magpie/stepfun-cn/step-5`（opencode）产出。**
> ⛔ 双谱系的分量全在「两边是不是不同家」——⭐ 以这一行为准，别看文件名。

我先做只读对抗评审，不改文件、不跑训练：

1. 核对 `prereg.md`、判定表与 `tally/calibrate/stitch/export_run_manifest` 等实现是否一致 → verify：逐项追踪输入、分支和冻结绑定。
2. 按攻击清单 1–11 找可事后解释的漏洞 → verify：每条给出具体反例或证据。
3. 检查清单未覆盖的 P0 风险 → verify：只依据计划与现有证据，不假想微调结果。
初读已发现身份链存在实质漏洞：探索性评测可能被 `resume=True` 重新标成注册产物。我再分两路只读复核，避免漏掉“文档看似闭合、代码实际可绕开”的问题。
**⛔ 不可放行。** 已只读核对证据包与当前实现：manifest 中 22 个 `files` 哈希均与工作树一致；未修改文件、未运行训练，也未假想微调结果。

## 攻击清单逐条结论

| # | 结论 | 理由 |
|---|---|---|
| 1 | ⛔ 站不住 | 主件数阈值已数值化，但校准 C 真值与冻结规则不相容；A 类测量仍有内部矛盾。见 P0-1、P1-2。 |
| 2 | ⛔ 站不住 | **正文判定表单独看互斥且穷尽**；但 frontmatter/hypothesis 漏掉校准闸与 base 守卫，同一输入可得到不同判决。见 P1-1。 |
| 3 | 站得住 | `uncertain` 有校准失败、完整性失败、`N_blind<4`、中间档等真实入口，未被架空。 |
| 4 | 站得住 | 操纵量是是否加载冻结的 checkpoint-500 LoRA，与微调段假设对应。 |
| 5 | 站得住 | human/ai 均为 7，披露了基线接触范围；ai=7 无须 cutoff。 |
| 5b | 站得住 | 已完成的是基线段探索；未见微调段结果，两栏均未填 8。 |
| 6 | ⛔ 站不住 | 空输出可被 `resume` 重生成；探索性评测可洗成注册评测；训练也可在同一 attempt 下重复 resume。见 P0-4。 |
| 7 | 站得住 | 全 50 分类、无 F1 预筛；E 的守卫与配对计数均事前写明。 |
| 8 | 站得住 | n=50 明确定位为固定批次试点验收，不是统计功效设计，结论范围相匹配。 |
| 9 | ⛔ 站不住 | 分析脚本名义上冻结，但冻结校验不绑定 C/manifest；盲评隔离仍是程序性声明。见 P0-5、P1-6。 |
| 10 | ⛔ 站不住 | 探索性评测身份可被提升；`mismatch=true` 等探索性报告也未被 tally 拒绝。见 P0-4、P1-4。 |
| 11 | ⛔ 站不住 | 缺失数据有文字规则，但畸形输入会崩溃而非输出 `uncertain`；24h 起点与“无法恢复”未定义。见 P1-3、P2-5。 |

## P0：全部阻断项

### P0-1　合成 C 校准件按冻结规则不应判 C

`scripts/h002_make_calibration_set.py:23-27,45-47` 构造的 GT 是 `120×80` 矩形，C 正例只把右上角向内移 10px。

- 按 `prompts/h002_rules.md:10` 取 GT 最长的平行对边，即上下边；gen 的上下边仍然平行。
- 两端间距均为 80px，宽比为 1.0。
- 即便改按左右长度测宽，也只有 `120/110≈1.09 < 1.2`。

因此三个 C 正例严格按规则都不会判 C，灵敏度最高 `3/6`，低于 `4/6`。校准要么必然失败，要么必须奖励评分者违反规则。

### P0-2　校准闸只信任自报 `passed`，且终局锁未落盘

- `prereg.md:96` 写“唯一输入=锁定的合并标签”，`:99,102` 又要求两份独立原始响应和 `truth.json`。
- `scripts/h002_tally.py:135-144` 只检查 `calib.get("passed")`；`{"passed": true}` 即可放行。
- `scripts/h002_calibrate.py:42-63` 不强制 truth 必须为 6 正 4 负，也无法证明 A/B 是两份独立谱系响应。
- `registration_terminal` 只出现在输出 JSON，没有持久状态；失败后替换 calibration、重新导出 run manifest，即可再次争取放行。

### P0-3　主标签文件未绑定，可直接编辑或交换臂别

- `scripts/h002_export_run_manifest.py:48-54` 没有 `base_labels_sha256` / `lora_labels_sha256`。
- `scripts/h002_tally.py:33-39,162-171` 只检查标签文件内嵌的哈希字符串，不重新哈希标签文件，也不检查 `arm` 字段。

最小反例：真实 `N=4,L=4` 应为 failure；把 base/lora 两个 locked 标签文件参数互换，tally 不检查臂别，随后得到 `N=4,L=0` 并判 success。直接修改 `labels` 内 tags、保留元数据也同样不被发现。

### P0-4　单次评测与注册产物身份可被绕过

- `scripts/eval_render.py:432-453`：首次 `empty` 后没有 SVG，`resume=True` 会再次生成，违反“empty 记 E”的终态规则。
- `modal/app.py:253-276`：先 `allow_rerun=True` 生成探索性产物，再 `resume=True`，后者会追加 `--registered` 并复用旧 SVG。
- `scripts/eval_render.py:500-506`：`--score-only --from-report` 直接继承原 `attempt_id/registered/device`，但不验证 gen-dir 中的 SVG 仍是原产物。
- `scripts/h002_export_run_manifest.py:43-47` 把所有 `eval-*.json` 无条件标为 registered。
- 训练也只检查 resume marker 存在，可从 checkpoint-100 在同一 attempt 下重训到 500。

这使“单次注册运行”和“不得跑到过线为止”均可被绕过。

### P0-5　冻结校验不绑定冻结内容

`scripts/h002_verify_freeze.py:25-46` 只用当前可写 manifest 校验当前文件，只要求 C 是 HEAD 祖先；不校验 manifest 自身哈希、receipt、工作区是否干净，也不校验 C 中的 prereg 内容是否仍等于运行时版本。

最小反例：冻结后修改 `eval_render.py`，同步更新 manifest 中对应 sha256，保留原 `freeze_commit=C`，校验仍输出 `FREEZE_VERIFY_OK`。Modal 无 `.git` 时更只剩“非空 freeze_commit + 文件哈希等于 manifest”。

## P1：全部必须修正项

1. **P1-1　判据摘要冲突，且 base 失效语义错误**  
   `prereg.md:22,26-29` 与 `hypothesis.md:41,46` 漏掉校准闸和 base 守卫；base 对照退化时正文判 `failure`，但同一句又说 `N_blind 不可信`。对照失效应更接近 `uncertain`，否则会把仪器失效写成假设失败。

2. **P1-2　A 类测量与评分响应 schema 仍不确定**  
   `prompts/h002_rules.md:9` 对“部分重合拆段后占位”与“GT 边一对一不得复用”存在冲突；局部重合时距离取所有取样点最小值，可能恒为 0 而判 B。  
   另一方面，duplicate case 会静默保留最后一行，`tags: []` 被改成 `none`，`["none","A"]` 被 stitch 接受并计为 A。见 `h002_merge_classifiers.py:18-24,38-46`、`h002_stitch_labels.py:64-68`。

3. **P1-3　E、NaN 与畸形输入可破坏守卫或绕过判决**  
   `h002_tally.py:47-54,99-115` 不强制不可渲染行 F1 为 0；E 行可携带 `line_f1=1.0`。NaN 又会使 `< threshold` 比较失效。非法 JSON、缺 manifest、缺 `rows` 等路径还会直接抛异常，没有 `uncertain` JSON。

4. **P1-4　冻结评测条件未完整进入判定**  
   tally 不强制 bf16、不拒绝 `mismatch=true`、不校验 `base_model`；训练/评测只哈希 JSONL，没有哈希 PNG 输入。见 `h002_tally.py:62-72,201-211`、`freeze-manifest.json:11-16`。

5. **P1-5　attempt 门禁有竞态与空身份路径**  
   marker 的 `exists()` 后写入不是原子操作；`attempt_id=null` 可被导出为 registered；冻结校验失败也会先消耗唯一 attempt。见 `modal/app.py:195-212,253-267`、`train_lora.py:289,500`。

6. **P1-6　校准与盲法设计不足以证明可靠性**  
   3 个 A、3 个 C、4 个 none 各自完全重复，实际只有 3 种刺激；case ID 按类别顺序编号；`truth.json` 与校准 PNG 同目录。主实验又没有最低两谱系一致率或最大 Sato 终裁比例门槛。当前校准无法排除真实边界上的共同漏标。

## P2 / P3

- **P2-1　文档与 CLI 漂移**：tally 文档写 6 输入，实际为 7+run manifest；calibrate docstring 仍是旧的一致率公式和旧 CLI；hypothesis 也仍写 6 输入。
- **P2-2　证据链只绑定哈希字符串**：`cases_index.json` 可为 `{}`；原始响应、truth、e_parts、merge meta、终裁记录未完整进入 run manifest；映射密文哈希也无强制核验。
- **P2-3　测试未覆盖关键判据**：校准测试直接手写 `{"passed": true}`，未调用 calibrate；未覆盖 C 几何、标签换臂、空输出 resume、NaN、bf16/mismatch；两个测试还依赖未跟踪的 `_tmp/`。
- **P2-4　执行顺序有循环依赖**：解盲第 5 步先导出含 calibration 哈希的 run manifest，再生成 calibration；冻结检查单又把运行时密封列在推送/启动之前。
- **P2-5　冻结包与终局条件尚不可复核**：训练/heldout JSONL 本地缺失，`check_prereg.py` 不存在，`baseline_eval.recomputed` 未填；24h 从何时起算、基础设施中断何时算“无法恢复”未定义。`freeze_commit` 占位符本身按“尚未冻结”不计分。
- **P3-1**：`state/board.md:9,19-20` 仍是旧阈值 ≤3/50、F1≥0.8739；config 注释写 `save_steps=500`，实际为 100。
- **P3-2**：历史标签/旧规则仍保留固定 N=13 阈值；“解盲”在映射解密与公开臂别之间混用；`sample_size_rationale` 仍保留“显著减少”措辞。

## 三个开放问题

1. **同行最可能一句话问倒的点**：  
   “这三个 C 校准件按你们自己冻结的 C 规则明明应判 B，为什么被当成 C 真值？”

2. **结论最终不成立时最可能的原因**：  
   首先怀疑测量仪器失效或共同漏标，而不是 LoRA 无效；当前校准恰好无法排除这一点。其次才是通用随机 SFT 没有靶向改善 A/C。

3. **清单外是否还有 P0**：  
   有，且不止一项：主标签可换臂、探索性评测可洗成注册产物、冻结校验可被同步修改 manifest 绕过。它们都能直接改变宣判而不触发哈希错误。

VERDICT: FAIL
COUNTS: P0=5 P1=6 P2=5 P3=2
SUMMARY: 校准真值与闸门、主标签绑定、单次评测身份和冻结校验均可改变宣判，当前不可放行。
补充审计已回收，定级细化如下：

- **训练 resume**：普通误用降为 **P1**，并入 P1-5；恶意替换 checkpoint 或利用非确定性反复择优仍归 **P0-4**。
- **binding 元数据**：诚实生成器的字段错误归 **P2**；恶意修改 binding 并重生成 report/run manifest，将探索性 adapter 洗成注册身份，保留在 **P0-4**。
- 其他结论不变，最终计数不变。

VERDICT: FAIL
COUNTS: P0=5 P1=6 P2=5 P3=2
SUMMARY: 校准真值与闸门、主标签绑定、单次评测身份和冻结校验均可改变宣判，当前不可放行。
