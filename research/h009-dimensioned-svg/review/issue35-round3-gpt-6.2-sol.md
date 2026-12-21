**第 3 轮窄复审结论：`dc6e036` 暂不放行冻结。** 第 2 轮的 P0 已关闭，仍有 P1 未闭环。本轮未发现新增 P0/P1。审查范围为 `54ca9ae..dc6e036` 和更新后的 prereg，未修改仓库。

### 第 2 轮逐项验收

| 项目 | 状态 | 证据 |
|---|---|---|
| GPT P0-1 | **CLOSED** | `all_rows()` 按臂合并 L1/L2，再按 `item_id` 比较和计数。原 `rows_iid()` 崩溃路径已消除，新增 120 件三臂回归用例。本轮沙箱阻止该用例创建临时夹具。`h009_probe_report.py:196,990,1038` |
| GPT P1-1 / StepFun P1-1 | **NOT CLOSED** | 三份收据的 SHA 绑定、训练收据 schema 和实体 ZIP 校验已加，本地冒烟与训练 ZIP 均通过。但报告接受空 `eval_artifacts`，报告要求的脚本集合少于冻结器写出的集合，也未重验冒烟读数文件的 SHA。冻结器只遍历收据已有的 `scripts_sha256`，缺表即跳过脚本对账，训练收据的 `items_sha256` 也未对账。应共享必需键和脚本集合，并逐项钉住读数、收据和包内文件。`h009_probe_report.py:420–437,483–512`，`h009_probe_freeze.py:352–397` |
| GPT P1-2 | **NOT CLOSED** | prereg 与冻结器的提交顺序已一致，评审按解析路径和内容 SHA 去重，两个实体 ZIP 已验。签收仍只绑定路径。签收后原路径上的评审内容若变化，冻结器会给新内容计算 SHA，签收核对仍通过。应在签收时写入并核对每份评审的内容 SHA。`prereg.md:75`，`h009_probe_freeze.py:250–282` |
| GPT P1-3 | **NOT CLOSED** | 已记录 `attempts >= 2` 的件会在推理前被拒绝，入口 SHA 会与冻结值比较。实查 v2 ZIP、收据及入口与 `dc6e036` 一致。报告对 `bundle_manifest_sha256` 只验格式，任意合法格式摘要均可通过。手册仍指向旧包，且本地仅有旧运行结果，无法独立确认 v2 的 `42/120` 或最终结果。应按臂核对正式 bundle 收据和内部清单，更新手册并以 v2 结果送评。`h009_probe_infer.py:246–247,271–282`，`h009_probe_report.py:738–747`，`MODELSCOPE-PROBE.md:31,159` |
| GPT P1-4 | **CLOSED** | 正常报告路径把 `valid_ids["base_retest"]` 传给一致率计算，无效 sidecar 对应的 SVG 不计匹配，正式分母为 120。`h009_probe_report.py:394–417,1046` |
| GPT P1-5 | **CLOSED** | L2 描述块局部捕获 `SystemExit`。严格 JSON 序列化失败时写出最小 `uncertain` 报告。`h009_probe_report.py:1109–1118,1295–1308` |
| GPT P1-6 / StepFun P1-4 | **NOT CLOSED** | 20 件清单、PNG 集合、目录区分、快照与 adapter 检查均已加。Voron sidecar 缺 `attempts` 仍被默认成 `1`，其余字段正确即可计为有效。probe sidecar 应显式携带整数 `attempts ∈ [1,2]`。`h009_probe_report.py:850–859,1139–1178` |
| GPT P2-1 | **CLOSED** | 候选摘要写入 test manifest SHA，`select` 会核对。`h009_make_train_subset.py:294,353` |
| StepFun P1-2 | **CLOSED** | 逐项验证有限 loss、连续步骤 `1..125`、长度上下界及 summary adapter SHA。`h009_probe_report.py:625–669` |
| StepFun P1-3 | **NOT CLOSED** | 缺指纹的原始绕过已堵，#32 base 的两个依赖 SHA 与磁盘一致，三臂均走代码 SHA 检查。推理 bundle 清单仍只验摘要格式，见 GPT P1-3。`h009_probe_report.py:281–286,730–747,780–794` |
| StepFun P2-1 | **CLOSED** | subset、freeze、report 已串起全量隔离字段和摘要哈希。实查 `n_train_part_ids_all = 16625`，候选摘要 SHA 与磁盘一致。`h009_make_train_subset.py:509`，`h009_probe_freeze.py:332–343,465`，`h009_probe_report.py:526–539` |
| StepFun P2-2 | **NOT CLOSED，拒绝按当前登记放行** | 推理结束后才持久化次数。进程在第二次生成中退出，恢复后仍能再执行一次，最终 sidecar 仍可显示 `2`。报告端无法识别这次超额，prereg 仍承诺实际最多两次。`h009_probe_infer.py:271–304` |
| StepFun P2-3 | **CLOSED** | 缺单件 `pdftotext` 时相关列记 `None`，聚合按 0，其余指标继续计算。`h009_probe_report.py:865–889` |
| StepFun P2-4 | **CLOSED** | 空白、同一解析路径、相同内容均被拒绝。缺 checker 时冻结失败。`h009_probe_freeze.py:170–180,250–264` |
| StepFun P2-5 | **CLOSED** | 已实查 `DIM_ROW_KEYS == dm.ROW_SUMMARY_KEYS`，11 个字段均参与逐行比较。`h009_probe_report.py:83,271` |
| StepFun P3-1 | **CLOSED** | 重复导入和恒真分支已删除。`test_h009_probe_pipeline.py:27,425` |

### 本轮新增发现

**P0 / P1**　无。

**P2**

- **单件耗尽预算会截断整臂。** 已尝试两次的件若 SVG 损坏，恢复时触发 `SystemExit`，其后的其他待重试件也无法运行。应保留该件的失败状态和原次数，继续处理其他件。 [h009_probe_infer.py](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_probe_infer.py:280)
- **会话 3 打包命令缺必需参数。** 按手册执行会因缺 `--out-dir` 和 `--receipt` 退出，两条 Voron 示例也只列了参数片段。应给出三条完整命令，并让产物和解压目录与下方运行命令对应。 [MODELSCOPE-PROBE.md](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h009-dimensioned-svg/MODELSCOPE-PROBE.md:127)
- **更新后的 prereg 仍把评审上限写成两轮。** 按文本签收会留下与实际获批第三轮不一致的记录。应写明原预算、Sato 批准的窄复审和三轮硬上限。 [prereg.md](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h009-dimensioned-svg/prereg.md:75)

**P3**

- `select` 连续两次读同一份 test manifest 并执行相同 SHA 检查，保留一次即可。 [h009_make_train_subset.py](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_make_train_subset.py:353)

子集测试 **11/11** 通过。管线 **16/29**、取数 **4/9** 通过，其余用例因只读沙箱无法创建临时夹具而中止，提权重试未获批准。prereg 检查的三条提示均源于预期保留的 `foreknowledge.human` 待填项。未验证正式签收、GPU 训练或 v2 复测结果。
