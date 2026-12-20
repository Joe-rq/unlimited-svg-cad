我会按只读方式复核：先确认当前分支与改动范围，再逐条验证 Round 1 的 10 个 P0/P1、检查修复引入的新问题，最后运行指定测试并核对冻结文件与再生成产物。不会修改仓库文件。
冻结文件 diff 为空，关键再生成文件均在磁盘且哈希与收据/摘要一致。现在串行运行指定测试，避免并行测试叠加内存。
评审期间工作区出现了未提交的 `h009_probe_report.py` 改动；我会把它作为“工作区增量”单独核对，避免把已修项误报为未修。
## 范围与验证

- 评审对象：指定快照 `59e9289..54ca9ae`（HEAD `54ca9ae`）。评审期间工作区出现其他进程的未提交改动；以下行号与结论均针对 `54ca9ae`，未把后续增量当作已审代码。
- 指定冻结路径 `git diff origin/main...HEAD -- ...`：**空 diff，未改动**。
- 指定测试在 `54ca9ae` 上：子集 **11/11**、取数 **9/9**、探针管线 **27/27** 通过。
- `check_prereg.py` 仅因 `foreknowledge.human=⬜ 待定` 拒绝，符合预期。
- 训练 ZIP 含 `eval_render.py`，干净临时目录导入 `deploy_bestofn` 成功；ZIP/manifest SHA 与收据一致。
- 7 个再生产物均在磁盘；关键 SHA 匹配：items `0722b672…`、train `6605ce53…`、config `3287576f…`、train ZIP `66306203…`、bundle manifest `d632531a…`。
- base-retest 实测 ZIP：**120/120 SVG SHA 与 #32 manifest 一致**。

## P0

无。

## P1

### P1-1 冻结链与 bundle 收据仍未完全认证
- 位置：`scripts/h009_probe_freeze.py:212-281`、`scripts/h009_probe_report.py:400-474`
- 问题：freeze 对 train receipt 只检查 train/config/bundle-manifest 三个字段，不验证 schema、items、脚本 SHA、ZIP 或内部 manifest；report 不校验 `manifest.receipt.sha256`、必需 manifest 段落，也不把 `--train-receipt` 绑定到 manifest 中的 train receipt。
- 复现：构造 `receipt.sha256=0×64`、空 `probe_scripts/eval_artifacts`、缺 `model_snapshot` 的 manifest，`frozen_chain_checks()` 返回 `[]`。旧/替代 train receipt 也可未被发现地接入。
- 建议：强制精确 manifest keys/脚本集合；逐项比对 receipt、train/smoke receipt、ZIP、内部 manifest 与当前脚本 SHA。

### P1-2 训练证据仍信任布尔字段，不验证原始 loss/length
- 位置：`scripts/h009_probe_report.py:540-563`
- 问题：只检查 `finite/non_finite/n_logged_steps` 和 `n_overlength`，不检查实际 losses、length 最大值或 summary 的 adapter SHA。
- 复现：loss 无 `losses` 字段但声称 125 步有限；length 写 `max=99999, n_overlength=0`；更新 binding 的两个报告 SHA 后，`training_checks()` 返回 `[]`。
- 建议：要求 losses 恰为步骤 `1..125` 且逐项有限；校验 length 的 min/max/median 且 `max<=max_seq_len`；校验 `summary.adapter_sha256 == binding.adapter_sha256`。

### P1-3 缺 fingerprint 时仍可绕过跨 run 绑定
- 位置：`scripts/h009_probe_report.py:264-303`、`:589-657`、`:660-671`
- 问题：`sidecar_valid_outputs()` 仅在 env 有 fingerprint 时检查；`score_env_binding()` 允许双方都是 `None`。推理代码 SHA 也只覆盖 `deploy_bestofn.py`/`infer_service.py`，未覆盖 probe 入口与 bundle manifest。
- 复现：env 和 scores 均不写 `config_fingerprint`，sidecar 标成 `RUN-A`；valid set 与 score↔env 检查均通过。
- 建议：env、scores、每个 sidecar 强制非空 64-hex fingerprint；记录并核对 `entry_sha256`、`bundle_manifest_sha256` 及全部推理模块 SHA。

### P1-4 Voron 的 sidecar/env/20 件分母仍未闭合
- 位置：`scripts/h009_probe_report.py:708-767`、`:1001-1046`
- 问题：Voron sidecar 只检查 status/SVG SHA，不检查 `item_id/input_sha256/config_fingerprint/attempts`；分母取 PNG glob 的个数；缺 digest 时 `None == None` 可让 snapshot 检查为真。
- 复现：错误 input/fingerprint、`attempts=99` 的 sidecar 仍计 `sidecar_valid=true`；源目录少一张 PNG 时分母变成 19，不再是 all-20。
- 建议：从 `ood-manifest.json` 固定 20 个 part_id 与输入哈希；验证 sidecar 身份/fingerprint/attempts；要求非空 digest 并绑定 binding/manifest；分母固定 20。

## P2

- **P2-1 全量隔离证据未进入冻结链**：`scripts/h009_make_train_subset.py:342-359,498-502`、`scripts/h009_probe_freeze.py:267-270,339-348`。全量扫描确实执行了，但 freeze 只保存 scope 字符串，不绑定 `candidates_summary.json`、`n_train_part_ids_all` 或 test manifest SHA；冻结后派生证据可漂移。建议把上述字段写入 subset summary/freeze 并由 report 复核。
- **P2-2 重试计数可被损坏 sidecar/崩溃重置**：`scripts/h009_probe_infer.py:52-80,280-299`。不可读 sidecar 回到 `attempts=0`，且计数在推理结束后才写；反复崩溃可产生超过两次实际尝试而最终 sidecar 仍显示 1。建议推理前持久化 attempt，损坏旧 sidecar 直接 fail-closed。
- **P2-3 缺一个 pdftotext 文件会丢掉整个 Voron 臂**：`scripts/h009_probe_report.py:727-734`。单件 `txt` 缺失即抛错，被外层捕获后所有 Voron 指标都变成 error。建议按件降级、该列记 0/None，继续输出其余指标。
- **P2-4 “非空评审”仅按字节数判断**：`scripts/h009_probe_freeze.py:203-210`。纯空白文件可通过；相同内容的两路径也算两份。建议 strip 后非空、按内容哈希去重，并强制格式检查器存在。
- **P2-5 dim 交叉核对只覆盖 5 个字段**：`scripts/h009_probe_report.py:83,244-261`。未比较 `consistency_na/consistency_status/hit_by_kind` 等 `dm.ROW_SUMMARY_KEYS`；判决虽使用重算状态，但报告中的 dim 摘要仍可能漂移。建议全字段核对。

## P3

- `scripts/test_h009_probe_pipeline.py:27-28,409`：同一模块重复导入；`if status != "error" or True` 恒真，削弱测试可读性。建议清理。

## Round 1 闭环状态

| # | 状态 | 证据 |
|---|---|---|
| 1 | **CLOSED** | 训练包及实际 ZIP 含 `eval_render.py`，干净导入成功。 |
| 2 | **NOT CLOSED** | 2 步/无 adapter 已堵；但 P1-1/P1-2 的冻结链与训练原始证据仍有缺口。 |
| 3 | **NOT CLOSED** | 正常指纹不符会拦；双方缺 fingerprint 时仍可绕过，见 P1-3。 |
| 4 | **CLOSED** | 原始 loss 在反向前检查；失败不写 adapter/binding；resume/plateau 已移除；seed 提前。 |
| 5 | **CLOSED** | 改为 micro 整数阈值，边界测试通过。 |
| 6 | **CLOSED** | `build_report` 异常统一落盘 `uncertain`；Voron/L2 已隔离。 |
| 7 | **NOT CLOSED** | retry/empty/stale SVG/adapter 路径已修；env 身份与重试计数仍有 P1-3/P2-2。 |
| 8 | **CLOSED** | 全量隔离改为计算、候选摘要校验、pass-2 身份/统计/SHA 比对、排序键文档均正确；冻结证据缺口另列 P2-1。 |
| 9 | **NOT CLOSED** | commit/三档冒烟/零字节评审已修；bundle receipt 浅校验与 candidates 证据缺失见 P1-1/P2-1/P2-4。 |
| 10 | **NOT CLOSED** | pdftotext 与零填均值已补；sidecar/env/20 件分母未闭合，且 `54ca9ae` 的 `MODELSCOPE-PROBE.md:85-104` 仍为待回填段。 |

**未验证**：真实 LoRA 训练、LoRA/Voron 推理、正式 freeze manifest/receipt 均尚未运行；`foreknowledge.human` 仍待 Sato 填写。我未修改任何仓库文件。
