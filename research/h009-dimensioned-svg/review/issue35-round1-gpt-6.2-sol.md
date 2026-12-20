**结论：当前候选不能冻结，训练不能开跑。** 现有训练 ZIP 会在导入阶段失败。报告器也能在没有 LoRA 的情况下通过完整性检查并给出「证伪」，还能把低于 +0.03 的均值差判为达标。

## P0

| 位置 | 问题与复现 | 建议修复 |
|---|---|---|
| `scripts/h009_make_train_bundle.py:32`、`scripts/deploy_bestofn.py:45` | **训练入口缺依赖。** 已检查实际训练 ZIP，里面没有 `eval_render.py`，而训练入口导入的 `deploy_bestofn.py` 在模块顶层依赖它。在干净解包环境会报 `ModuleNotFoundError`。冒烟 ZIP 包含该文件，所以冒烟成功没有覆盖这个问题。 | 把冻结版 `eval_render.py` 加入训练包及收据，从干净解包目录验证入口导入，再重建正式 ZIP。 |
| `scripts/h009_probe_report.py:263`、`:395`、`scripts/h009_probe_freeze.py:107`、`research/h009-dimensioned-svg/prereg.md:72` | **训练身份和签收链未进入强制判决。** 已用真实 #32 文件把三臂全部指向 base，用现有 `config.json` 充当无 adapter 摘要的 binding，省略训练收据。完整 CLI 实际返回 `integrity=true, verdict=refuted`。`None == None` 通过 adapter 检查。即使提供收据，也只比较训练 JSONL 摘要。冻结器接受任意 `--prereg-commit` 字符串，现有签收命令也未绑定 freeze manifest。两步预检 adapter 同样可通过现有训练身份检查。 | 强制校验签收人确认的 manifest 摘要、prereg 提交内容和训练包摘要。训练启动前核对冻结数据、配置及快照。报告端校验正式 attempt、训练结局、实际步数和非空 adapter 摘要，把 binding 与已冻结配置、快照及实际推理环境关联起来。 |
| `scripts/h009_probe_report.py:119`、`:160`、`:172`、`:399` | **两项主指标可以来自不同输出。** F1 和守卫直接信任传入的 scores，未核对 scores 的环境指纹与当前输出目录。P2 直接读裸 SVG。因此，LoRA 目录里有残留 SVG、但 sidecar 已失效时，冻结 F1 评分会记缺件，P2 仍可从旧 SVG 获得 pass。尺寸交叉核对也允许空行表，已复现 `{n_items: 0, all_fields_match: true}`。 | 为每臂建立唯一的、按冻结 item ID 索引的已验证输出集合。用冻结评分器在该集合上评分，或校验评分与环境、sidecar、SVG 的绑定。尺寸重算也使用同一集合，完整核对 ID、层、重复行与 `dm.ROW_SUMMARY_KEYS`。明确不可渲染件在 P2 的记分方式。 |
| `scripts/h009_train_probe.py:167`、`:194`、`:221` | **非有限 loss 守卫失效。** Trainer 默认过滤 NaN/Inf 日志，`on_log` 可以收到有限替代值。即使回调检测到非有限值，也已晚于该优化步，随后仍会保存 adapter 并写 `finished`。报告端不读训练结局。 | 在反向传播和优化器更新前检查每个 microbatch 的原始 loss。持久化失败证据，禁止该产物进入正式评测。预注册须明确非有限 loss 与「评测完整性不足」同时发生时的判决优先级。 |
| `scripts/h009_probe_report.py:141–151` | **F1 提前舍入改变判决。** 已复现 100 个配对，其中 49 个差 `0.029999`、51 个差 `0.030000`。均值是 `0.02999951`，代码舍入成 `0.030000` 后返回通过。 | 对冻结评分器的六位小数行值用十进制或整数百万分位计算差和阈值。通过与否在展示舍入前计算。P2 的 Δ 和 CI 下限也使用未舍入值。 |
| `scripts/h009_probe_report.py:89`、`:184`、`:375–449`、`:499–514` | **多种完整性失败没有三态产物。** items 哈希错误、缺报告、行覆盖不全或尺寸复算不符会在 `decide()` 前退出。L2 和 Voron 诊断也可能在判决已算出后阻断写入，例如 Voron PNG 目录为空或缺 GT。 | 将确定的完整性失败写成结构化 `uncertain` 并保留原因。让描述性分析单独记录失败。回归测试应读取实际 CLI 生成的报告，覆盖三态和诊断失败。 |

## P1

| 位置 | 问题与复现 | 建议修复 |
|---|---|---|
| `scripts/h009_probe_report.py:243–260` | **复测多了一条全件在场守卫。** 用真实 #32 输出模拟缺一件，得到 `119/120 = 0.991667`、`ok=false`。同一件存在但哈希不符则可通过，尽管两者匹配率相同，且有效件数仍满足门槛。 | 按冻结规则把缺失和无效输出计为不匹配，分母固定 120。若 Sato 要求全件在场，须在冻结前明确登记。 |
| `scripts/h009_train_probe.py:132`、`:167–218` | **seed 和续跑无法复现一次正式训练。** LoRA 在 Trainer 设置 seed 之前初始化。`--resume` 接受其他目录的 checkpoint，滑窗和最佳 loss 状态也会重置。例如走到即将触发 50 步停机时续跑，会重新开始计时。 | 在 LoRA 初始化前设 seed。将 checkpoint、配置、数据、快照和滑窗状态绑定到同一 attempt，或在本探针禁用正式续跑。报告中明确区分预检、计划完成和登记的提前停止。 |
| `scripts/h009_probe_infer.py:99–122`、`:156`、`:239`、`scripts/h009_modelscope_infer.py:219` | **运行参数和补跑边界未落实。** `--max-seconds 60` 仍可通过报告的环境检查，绝对路径 adapter 可绕过 bundle 文件表。`empty` 不会在 `--retry-failed` 时重试，`timeout/error` 却可反复重试。失败覆盖成功记录时还可能留下旧 SVG。 | 将正式推理参数写入可核对的运行收据，只加载 manifest 中的 adapter。持久化每件尝试次数，按预注册定义处理 `empty`，并确保旧 SVG 不再可评分。先用当前复测收据验证兼容性。 |
| `scripts/h009_make_train_subset.py:119`、`:324–368`、`research/h009-dimensioned-svg/prereg.md:9` | **派生证据弱于预注册声明。** `select` 不检查候选摘要的 seed、tokenizer 或源 manifest。把旧候选配新 seed，或用少一家族的 test manifest，仍可能生成带“交集 0”的摘要。pass-2 只比四个字段，`part_id` 和标注统计继续从候选复制。候选图纸排序实际用 `seed\|drawing\|drawing_id`，正文少了 `drawing`。 | 校验完整的固定 split manifest 并绑定候选摘要。pass-2 从源行重取身份、重算筛选字段并比对图像与目标哈希。把实际排序键写进预注册。当前落盘数据的隔离核对结果见下。 |
| `scripts/h009_probe_freeze.py:80`、`:113–148`、`scripts/h009_length_smoke.py:145` | **已选 4096 的读数正确，但选型证据可漂移。** 删除 8192 记录，冻结器仍选 4096。它未要求三档齐全、区分 `error` 与 OOM、核对实际运行的 smoke bundle 或绑定其快照。显存峰值在 warmup 后重置，当前字段只覆盖计时阶段。 | 要求三档齐全并验证 bundle、运行记录与快照的绑定。明确缺档或 `error` 的处置，分别记录首次优化步和稳态峰值。保留当前冒烟包的实际脚本摘要，它的 `h009_probe_common.py` 与当前 HEAD 不同。 |
| `scripts/h009_probe_report.py:298–328`、`:505`、`research/h009-dimensioned-svg/MODELSCOPE-PROBE.md:102` | **Voron 交付口径未闭合。** 冻结 h006 文字召回使用 `ood/txt` 的 pdftotext 参考，新报告只给 PyMuPDF 文本口径。缺件会从 geometry-only 和 exact 指标均值中消失。报告未校验两臂使用同一套 20 件输入、有效 sidecar 和已绑定 adapter。 | 固定 20 件输入与两套 GT，显式输出覆盖率和分母，补齐 h006 可比列。在手册补全两臂评分、产物取回和 `conclusion.md` 落盘流程。 |

## P2

- `scripts/h009_probe_report.py:201–239`：cluster bootstrap 实际从有可评标注的 **94 个 L1 件**重抽，预注册只写「按件」。点估计与 #33 的 290 条一致，精确符号检验的单侧尾概率也正确。冻结前应写明零可评件是否进入重抽、`na` 集合须由 GT 固定且两臂一致，并记录重抽件数与分位数算法。
- `research/h009-dimensioned-svg/prereg.md:51`：`0.97561` 是数字召回，普通 token recall 是 `0.978245`。建议把「文字召回」写成具体指标名。

## P3

- `scripts/h009_make_train_subset.py:39` 的执行示例仍用 `8192`。照抄会派生不同预算的数据，示例应使用已选的 `4096`。
- `scripts/h009_probe_report.py:32` 的命令示例指向 `<train-out>/receipt.json`，训练入口不生成该文件。应给出正式训练包收据的实际位置。

**已核验**：审阅了 `d340346`、`34ecb86`、`59e9289`，指定冻结路径的 `git diff origin/main...HEAD` 为空。全量读取本地 37 个 train、20 个 test parquet，确认分别有 16,625 和 1,851 个唯一 `part_id`，交集为 0，train 有 19,953 行且全部为 clean train。训练子集 1,000 个 part 和 drawing 均唯一，图像及目标摘要与条目一致。候选数、预算、冒烟读数及两个 ZIP 摘要均与工件相符。#33 基线 120 行重算通过当前交叉核对。

子集测试 11 项通过。管线测试 16 项中 9 项通过、7 项受临时目录写入限制。取数测试 9 项中 4 项通过、5 项受同一限制。预注册检查只报指定忽略的 `foreknowledge.human` 占位项。复测远端结果尚未核验。未修改仓库文件。


