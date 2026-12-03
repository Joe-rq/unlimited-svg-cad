# rd-prereg 对抗性评审 · h001-pilot-smoke · step-5 谱系 v3

- 评审者：codex 0.172 / step-5（StepFun），Lenovo PC 上运行，2026-12-01
- 输入：brief `/tmp/brief-h001-v3.txt`（攻击清单 + prereg.md、hypothesis.md、standard.md、negatives.md、check.sh、verify_smoke.py、train_lora.py、modal/app.py、exp001 README、.gitignore，全部取自 Muse 宿主机上的仓库版本）
- 注意：PC 上的工作区是旧的（train_lora.py 旧版、无 verify_smoke.py、不是 git 仓库），评审模型未读 PC 文件；**brief 为准**。
- 运行：约 334 秒，55,763 tokens。以下正文为模型输出原文，未改动。

---

仅基于所给文本做静态评审；未读取其他文件，也未假定任何实测结果。

**逐条攻击清单**

1. **⛔ 站不住（P0-1）**：loss 边界虽已数值化，但 failure 把“batch/forward 接线错误”还是“基础设施原因”交给“以日志定性为准”。没有可执行分类规则，同一中断可在事后争成 `failure` 或 `uncertain`。
2. **⛔ 站不住（P0-1）**：三档明确冲突。`verdict_rules.uncertain` 说“loss 过、但 verify 非 loss 约束失败，属代码缺陷”记 `uncertain`；`stopping_rule` 和 exp001 README 又说“代码缺陷不重试，该次即判 failure”。此外，`standard.md` v1.a 说“7 条全过即过”，prereg 却额外要求 `check.sh` 绿；`modal/app.py` 最终只输出二元 exit，没有第三档。
3. **站得住**：`uncertain` 条件并非几乎不可达，基础设施早断、loss 过但非 loss 验证失败都可触发。问题在于它与其他文件冲突、且未机器化，不属于本条“被架空”。
4. **站得住**：假设测的是 Trainer 式 forward 接线，`variables.manipulated` 也是执行该训练，二者对应。单臂冒烟不需要对照臂；但“vs 不执行”在实际设计中不存在，属 P3。
5. **站得住**：`ai=7`，不要求 `cutoff`；没有任何栏填 8。`human=6` 未出现“声明没看过数据、时间线却显示看过”的直接冲突；limitations 已要求探索性结果出来后如实升级。
5b. **站得住**：`foreknowledge` 无 8，所给文本没有声称分析已经完成。
6. **⛔ 站不住（P0-2）**：文本 stopping rule 固定 10 步，但执行链没有锁定。`modal/app.py::forward_smoke` 暴露 `steps/samples/config`，`train_lora.py` 接受任意正数，`verify_smoke.py --steps` 也可改；链上不强制 10 步、8 样本、r=16、固定 config、模型 revision 或代码哈希。非预注册装置同样可能打印 PASS。
7. **站得住**：29 个是数据准备期渲染失败且已补足，训练阶段无额外排除；未见事后剔除阈值。
8. **站得住**：n=8 的理由是契约检查定额，不是效应量估计，也不是只写“算力允许”。
9. **站得住**：`blinding` 明确说分析脚本写于注册跑之前，且无人工评分。
10. **⛔ 站不住（P1-3）**：`hypothesis.md` 把“若通过，换 8 个新样本或降 lr 复核”写成判别依据，但 prereg 的 `exploratory` 没登记它，也没有确认性样本集与判据；通过后做可被拿来支持或推翻结论。
11. **站得住**：`missing_data` 明确任一样本缺失即报错停跑；按 catch-all 归入 `uncertain`，没有留到开跑后临时决定。

**清单外补充**

- **P0-3：`VERIFY_PASS 7/7` 不等于 standard 的 7 条全过。** `train_lora.py` 只审计首批；`verify_smoke.py` 第 4、5 条只查首样本，且完全不核验 `images_seq_mask`；第 6 条接受仅有 `adapter_config.json` 的目录；第 7 条只查最终 GPU 字符串。装置没有真正核验它声称核验的全部硬约束。
- **P1-1：`check.sh` 有确定性假失败路径。** 模式 `ConnectionError|ReadTimeout|429` 扫描整个日志；loss 行、config JSON 或 code hash 文本只要含 `429` 就会触发。并非假定实测会出现，而是判据本身允许与假设无关的文本决定失败。
- **P1-2：Modal Volume 数据路径没有接通证据。** README 写生成 `data/cadvg/pilot.jsonl` 后传到 Volume，Modal 挂载点是 `/data`；`train_lora.py` 却原样使用 `cfg["data"]`。若 config 采用 README 的相对路径，注册跑会在训练前因缺数据失败。未提供 config，作者须举证绝对路径。
- **P2-1：尝试记录会被覆盖。** `forward_smoke` 固定写 `/data/runs/r001-pilot-smoke/`，`smoke.log` 用 `"w"` 覆盖，report/adapter 也复用；没有 attempt ID、归档或 verify/check 输出持久化，违反“所有尝试日志都保留”。
- **P2-2：追溯清单不完整。** `code_sha256` 只含 train/verify/app/check 四个文件且截断为 16 hex，遗漏 `standard.md`、`negatives.md`、config、基模型 revision/源码等；verifier 不校验任何哈希。`.gitignore` 只是允许跟踪，不能证明“现已纳入版本控制”。
- **P2-3：标准包未达到自己的放行门。** `standard.md` 第二节“标准原件”和亲改格子为空；`negatives.md` 承认 20/7≈2.9，未满足“至少三倍”，却把跑完冒烟后补亲改 1 算作当前达标；同时又声称亲改只针对下一版，却用该格子补当前负例比例。

**P3**

- **P3-1**：单臂设计却写“执行 vs 不执行”，虚构了对照条件。
- **P3-2**：`negatives.md` 的“大致单调下降”和 `standard.md` 的“你看着它，还想改吗”是模糊人工判断；若仅作提醒，应明确排除出 verdict。
- **P3-3**：`verify_smoke.py` 声称损坏 report 绝不 traceback，但报告含非法 UTF-8 时 `UnicodeDecodeError` 未被捕获。
- **P3-4**：`hypothesis.md`/README 写“10 步内”，prereg/standard 写“恰好 10 步”；虽 prereg 优先，并排材料仍可混读。

**三个开放问题**

1. 最可能被一句话问倒的是：**“你凭什么证明这次 PASS 就是冻结的 10 步、8 样本、r=16、固定模型与固定代码那次？”**
2. 若最终结论不成立，最可能先死在执行链而非科学假设：Modal 数据路径、固定输出目录覆盖、或 `check.sh` 宽泛匹配。
3. 有清单外 P0：**P0-3，正验证器只审计首样本/首批，且 adapter 可仅凭 config 通过，因此 `VERIFY_PASS 7/7` 不能支撑 standard 的“7 条硬约束全过”。**

VERDICT: FAIL
COUNTS: P0=3 P1=3 P2=3 P3=4
SUMMARY: 判据链自相矛盾、注册身份未锁定且正验证器未真正核验全部硬约束，另有 3 项 P1 与 3 项 P2，故不可放行。
