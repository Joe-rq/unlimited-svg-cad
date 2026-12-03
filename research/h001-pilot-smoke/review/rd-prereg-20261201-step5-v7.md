# h001 预注册 · 双谱系对抗评审（step-5 谱系，v7）

- 评审者：codex 0.172.0 / step-5（StepFun），在 Lenovo PC 上运行
- 时间：2026-12-01，耗时约 352 秒，69,734 tokens
- 材料：brief 文件 `/tmp/brief-h001-v7.txt`（攻击清单 + prereg.md、hypothesis.md、standard.md、negatives.md、check.sh、verify_smoke.py、train_lora.py、modal/app.py、configs/lora_pilot_modal.yaml、exp001 README、.gitignore 的逐字全文）
- 注意：PC 上的仓库副本是旧的（无 verify_smoke.py、非 git 仓库），评审只读 brief，不读 PC 本地文件；亦未读此前任何一轮评审文件（v1–v6），结论独立。
- 下文为模型输出逐字稿。

---

| # | 攻击点 | 结论 | 级 | 证据 / 理由 |
|---|---|---|---|---|
| 1 | 判据含模糊词 | ⛔ 站不住 | P0 | `research/h001-pilot-smoke/prereg.md:28` 用“零星基础设施 token”“代码缺陷……等”划分失败；`research/h001-pilot-smoke/prereg.md:32` 承认三档尚无可执行判定函数。边界可被事后解释。 |
| 2 | 三档不互斥或不穷尽 | ⛔ 站不住 | P0 | `research/h001-pilot-smoke/prereg.md:27` 的 success 只要求 train/verify/check 全过；`research/h001-pilot-smoke/prereg.md:29` 又把“三者全过但哈希不一致”列为 uncertain。全绿且哈希不一致会同时命中两档；映射表 `research/h001-pilot-smoke/prereg.md:65`、`research/h001-pilot-smoke/prereg.md:66` 也重复了这一冲突。 |
| 3 | `uncertain` 档被架空 | 站得住 | — | `research/h001-pilot-smoke/prereg.md:29` 覆盖基础设施中断、verify 2/6/7、数据未就绪、哈希不一致等，不是几乎不可能满足的空档。 |
| 4 | 主自变量与假设不对应 | 站得住 | — | 假设要求 Trainer 式 batch 与 10 步下降 loss：`research/h001-pilot-smoke/hypothesis.md:9`；操纵项为 Trainer 式 LoRA 训练：`research/h001-pilot-smoke/prereg.md:15`；判据也对应 loss 与 batch 契约：`research/h001-pilot-smoke/prereg.md:22`。 |
| 5 | `foreknowledge` 自报过高 | 站得住 | — | human、ai 均为 7，`cutoff` 为空不违反“低于 7 才必填”：`research/h001-pilot-smoke/prereg.md:5`、`research/h001-pilot-smoke/prereg.md:6`、`research/h001-pilot-smoke/prereg.md:7`。时间线也如实登记了探索性冒烟：`research/h001-pilot-smoke/prereg.md:8`。 |
| 5b | 结果已经出来了 | 站得住 | — | 没有栏位填 8：`research/h001-pilot-smoke/prereg.md:5`、`research/h001-pilot-smoke/prereg.md:6`。探索性跑被明确排除在注册宣判外：`research/h001-pilot-smoke/prereg.md:9`。 |
| 6 | `stopping_rule` 留了活口 | ⛔ 站不住 | P0 | 预注册说 verify 2/6/7 失败记 uncertain 且不重试：`research/h001-pilot-smoke/prereg.md:19`；但重试门只拦 core `{1,3,4,5}`：`modal/app.py:94`、`modal/app.py:96`。且代码异常正则不含 `RuntimeError` 形状错误：`modal/app.py:107`，而预注册明确把形状不匹配列为代码缺陷：`research/h001-pilot-smoke/prereg.md:28`。 |
| 7 | 排除规则是事后定的 | 站得住 | — | 29 个渲染失败模型在数据准备期剔除并补足，训练阶段无额外排除：`research/h001-pilot-smoke/prereg.md:23`。不是看着注册跑读数定阈值。 |
| 8 | n 没有依据 | 站得住 | — | 8 样本 / 10 步来自 standard v1.a，且明确这是契约检查而非效应量估计：`research/h001-pilot-smoke/prereg.md:18`。 |
| 9 | 缺分析阶段的盲 | ⛔ 站不住 | P1 | `research/h001-pilot-smoke/prereg.md:20` 只说脚本“开跑之前”写完，没有绑定到冻结 commit 或注册重跑；且 README 明说探索性跑用旧代码、verify 未跑：`docs/experiments/exp001-forward-smoke/README.md:43`、`docs/experiments/exp001-forward-smoke/README.md:45`，审计与 verify 链是后续补的：`docs/experiments/exp001-forward-smoke/README.md:68`。 |
| 10 | 探索性与确认性混在一起 | ⛔ 站不住 | P1 | 探索性换样本复核虽“不改 verdict”，却要求“对结论限定、不得只报 PASS”：`research/h001-pilot-smoke/prereg.md:25`；这正被用于检验对立解释 3：`research/h001-pilot-smoke/hypothesis.md:32`、`research/h001-pilot-smoke/hypothesis.md:34`。探索性数据仍会影响确认性结论的表述。 |
| 11 | 缺失数据处理未定 | 站得住 | — | 缺样本即停跑，少于 8 行记 uncertain：`research/h001-pilot-smoke/prereg.md:24`；代码也在训练前检查：`scripts/train_lora.py:396`、`scripts/train_lora.py:400`。 |

**P0**
- `P0-1 三档重叠`：全绿且哈希不一致同时满足 success 与 uncertain，直接违反互斥性。证据：`research/h001-pilot-smoke/prereg.md:27`、`research/h001-pilot-smoke/prereg.md:29`、`research/h001-pilot-smoke/prereg.md:65`、`research/h001-pilot-smoke/prereg.md:66`。
- `P0-2 停止规则没有被入口强制执行`：verify 2/6/7 失败后仍可开 attempt 2/3；`RuntimeError` 形状错误等代码缺陷也可能越过重试门。证据：`research/h001-pilot-smoke/prereg.md:19`、`modal/app.py:94`、`modal/app.py:96`、`modal/app.py:107`。
- `P0-3 失败分类不可执行`：“零星”“等”“代码缺陷”没有操作定义；`FileNotFoundError` 又被一概归入基础设施，无法区分数据未就绪与代码打包缺陷。证据：`research/h001-pilot-smoke/prereg.md:28`、`research/h001-pilot-smoke/prereg.md:69`、`runs/r001-pilot-smoke/negatives.md:51`、`runs/r001-pilot-smoke/check.sh:45`。
- `P0-4 预注册冻结身份不可信`：冻结只有本地 git，无可信时间戳；判据和 verify 链是在探索性 PASS 后修订的。外部无法证明判据没有在注册跑之后继续改写。证据：`research/h001-pilot-smoke/prereg.md:31`、`research/h001-pilot-smoke/prereg.md:49`、`research/h001-pilot-smoke/prereg.md:79`。

**P1**
- `P1-1 分析盲法没有真正落地`：宣判实际由研究者按自然语言表人工定档并人工核哈希：`research/h001-pilot-smoke/prereg.md:53`、`research/h001-pilot-smoke/prereg.md:35`；这与“无人工评分”的 `research/h001-pilot-smoke/prereg.md:20` 不完全一致，也没有冻结前完成分析脚本的可审计声明。
- `P1-2 探索性复核参与结论限定`：即使 verdict 不变，探索性换样本结果仍会改变研究记录中的结论表述，构成探索性/确认性混用。证据：`research/h001-pilot-smoke/prereg.md:25`、`research/h001-pilot-smoke/hypothesis.md:34`。
- `P1-3 patch 后模型文件没有冻结期望哈希`：patch 只检查锚点是否存在，若 HF cache 已有额外改动会原样保留；报告虽记 `patched_model_sha256`，但没有冻结值可比对。证据：`scripts/train_lora.py:331`、`scripts/train_lora.py:336`、`scripts/train_lora.py:477`、`research/h001-pilot-smoke/prereg.md:35`。
- `P1-4 adapter 核验只查文件存在`：零字节或损坏的 `adapter_model.safetensors` 仍可通过 verify 6。证据：`runs/r001-pilot-smoke/standard.md:43`、`scripts/verify_smoke.py:145`、`scripts/verify_smoke.py:148`。
- `P1-5 图像字节没有冻结`：数据身份只哈希 `pilot.jsonl`，报告只记图片路径；同样 JSONL 下替换图片内容不会触发数据哈希不一致，但会改变 loss 轨迹。证据：`research/h001-pilot-smoke/prereg.md:12`、`scripts/train_lora.py:104`、`scripts/train_lora.py:471`、`scripts/train_lora.py:472`。

**P2**
- `P2-1 哈希被截断到 64 bit`：`_file_sha` 只返回前 16 个十六进制字符，代码、config、数据、patch 模型文件都受影响。证据：`scripts/train_lora.py:116`、`modal/app.py:133`、`research/h001-pilot-smoke/prereg.md:12`。
- `P2-2 身份核对是事后人工且覆盖不全`：verify 明确不校验 model revision；`code_sha256` 不含 prereg、hypothesis、requirements，而 Modal 挂载的是实时工作树。证据：`scripts/verify_smoke.py:65`、`scripts/train_lora.py:479`、`modal/app.py:128`、`research/h001-pilot-smoke/prereg.md:35`。
- `P2-3 check.sh 的失败 taxonomy 不完整`：磁盘满模式存在于护栏，却未进入 contract/infra 两类；check.sh 自身退 2 也没有宣判行。证据：`runs/r001-pilot-smoke/negatives.md:58`、`research/h001-pilot-smoke/prereg.md:68`、`research/h001-pilot-smoke/prereg.md:69`、`runs/r001-pilot-smoke/check.sh:72`、`runs/r001-pilot-smoke/check.sh:74`。

**P3**
- `P3-1 标准文件与机器约束存在表述漂移`：prereg 要求 standard 与自身逐条一致，但 standard 的 adapter 约束未明确 `peft_type=LORA`，verify 却把它作为硬条件；verify 1/2 还增加了 8 样本、r=16、日志/报告对账等操作化条件。证据：`research/h001-pilot-smoke/prereg.md:44`、`runs/r001-pilot-smoke/standard.md:43`、`scripts/verify_smoke.py:68`、`scripts/verify_smoke.py:91`、`scripts/verify_smoke.py:148`。

**开放问题**
1. 最可能被同行一句话问倒的是：“你这是在探索性 PASS 之后改判据、补 verify，再重跑同一配置；而冻结只有本地 git，凭什么证明它不是对着已知结果调出来的？”证据：`research/h001-pilot-smoke/prereg.md:49`、`docs/experiments/exp001-forward-smoke/README.md:43`、`research/h001-pilot-smoke/prereg.md:31`。
2. 若结论最终不成立，最可能来源是装置/代码工程链——patch cache、collator、LoRA/adapter、哈希与日志一致性——而非 forward 契约本身；当前重试门又会把其中一些本应终止的失败放行重试。证据：`modal/app.py:94`、`modal/app.py:107`、`docs/experiments/exp001-forward-smoke/README.md:52`。
3. 有清单外的 P0：`P0-4` 冻结不可信。本地 git 可重写，且判据/分析链在探索性 PASS 后修订；在缺少受保护远端或签名时间戳的情况下，“预注册”身份无法外部证明。

VERDICT: FAIL
COUNTS: P0=4 P1=5 P2=3 P3=1
SUMMARY: 三档重叠、停止规则未执行、失败分类含糊且冻结不可信，另有分析盲、探索性边界及仪器数据核验缺口，不可放行。
