# #35 双谱系评审 · 第 2 轮响应记录

> 2026-12-20。评审对象：`54ca9ae` 上的第 1 轮修复 diff + 更新后的 prereg 草稿。
> 两谱系：codex `gpt-6.2-sol`（`issue35-round2-gpt-6.2-sol.md`）· opencode `stepfun-step-plan/step-5`（`issue35-round2-stepfun-step5.md`）。
> 预算：开工前定 ≤2 轮；本轮为第 2 轮（预算用满）。全部 P0/P1 已在本轮修复，随后请 Sato 裁决是否送第 3 轮窄复审或按登记限制放行（全局硬上限 3 轮）。

## 汇总

| 谱系 | P0 | P1 | P2 | P3 |
|---|---:|---:|---:|---:|
| gpt-6.2-sol | 1 | 6 | 1 | 0 |
| step-5 | 0 | 4 | 5 | 1 |

第 2 轮抓到第 1 轮修复本身引入的真 P0：报告 `rows_iid()` 用 item_id 去查按臂名分组的 dict，正常三臂输入会在有效输出计数处崩溃、只能落 `uncertain`。两谱系其余重叠点：冻结链仍缺精确节键/输入绑定、训练证据信任布尔字段不验原始 loss/length、缺 fingerprint 时可绕过、Voron 分母与 sidecar 身份未闭合、冻结顺序文字冲突、实包 zip 未验。

## P0（全部修复）

| # | 意见 | 处置 |
|---|---|---|
| P0-a | `rows_iid()` 按 item_id 查外层臂 dict → 正常路径崩溃（GPT P0-1） | 修复：`all_rows(rows, rows_l2, arm)` + `valid_score_ids(rows, ids)` 纯函数；有效集比较与计数都用 arm 的合并行；新增 `BuildReportEndToEndTests`：120 件合成三臂输入经 `build_report()` 得到 `supported`（修复前后该测试都会暴露崩溃） |

## P1（全部修复）

| # | 意见（去重） | 处置 |
|---|---|---|
| P1-a | 冻结链漏验：报告未要求 manifest 必需键/脚本集合、未绑定 manifest.receipt.sha256 / train receipt / 冒烟收据；freeze 对 train receipt 只查 3 字段、不验实体 zip/内部清单（GPT P1-1、StepFun P1-1） | 修复：`frozen_chain_checks` 强制 15 个必需键与 8+5 个必需脚本名、核对 receipt/train-bundle receipt/冒烟收据 SHA 与 manifest、eval_subset items SHA；`h009_probe_freeze.py` 增加 `verify_bundle_zip`（实体 zip SHA、内部 manifest 逐文件 SHA、无多余文件），train 包逐脚本对 HEAD 校验 + config/train.jsonl 对本地校验，冒烟包 8 个脚本对 HEAD 校验（probe_common 差异仍登记），train receipt 校验 schema |
| P1-b | 训练证据信任布尔字段：不验 losses 列表、length max、summary adapter SHA（GPT P1-1、StepFun P1-2） | 修复：losses 必须恰为 125 条、步骤 1..125、逐项有限；length 的 min≤median≤max≤max_seq_len 且 0 超长；summary.adapter_sha256 == binding.adapter_sha256；binding versions/gpu 非空；新增回归测试（声称 125 步只有 1 条 loss 被拒） |
| P1-c | 缺 fingerprint 时 `None == None` 可绕过跨 run 绑定；入口/全部推理模块未绑定（StepFun P1-3） | 修复：env 与 scores 的 `config_fingerprint` 均须为 64 位十六进制且相等；`sidecar_valid_outputs` 在 env 缺指纹时直接失败；三臂 `deploy_bestofn/infer_service` SHA 都校验（base 也校验）；probe 两臂校验 `entry_sha256` == 冻结的 `h009_probe_infer.py` SHA、`bundle_manifest_sha256` 为 64 位十六进制 |
| P1-d | Voron 臂 sidecar 身份/环境/20 件分母未闭合（GPT P1-6、StepFun P1-4） | 修复：分母固定为 `ood-manifest.json` 的 20 个 part_id，PNG 集合必须相等；两臂 gen dir 不得相同；两臂环境须有非空快照摘要且等于主臂、adapter 身份正确、指纹合法，否则整臂输出 `error`；sidecar 校验 item_id、输入 PNG SHA、config_fingerprint、attempts 1–2、status、SVG SHA；缺 pdftotext 文本按件降级（该列记 None→0）不丢整臂 |
| P1-e | 冻结顺序文字冲突；评审去重按原始路径；评审空文件可按空白过 | 修复：prereg 冻结顺序改为 prereg commit → Sato 签 receipt 另 commit → freeze manifest 另 commit（与脚本一致）；评审去重按解析后路径 + 内容 SHA，空白文件拒绝；receipt 的 `review_artifacts` 必须与提供的两份不同内容评审一致；`check_prereg.py` 不存在时 fail-closed |
| P1-f | 推理重试上限与入口版本：已用满两次的 ok 件 SVG 损坏仍会跑第 3 次；验证入口版本；旧 base-retest ZIP 与旧入口（GPT P1-3） | 修复：运行推理前先读旧 sidecar 的 attempts，`>=2` 直接拒绝（SystemExit）；env 写入 `entry_sha256` / `bundle_manifest_sha256` 并由报告校验；用最终版 `h009_probe_infer.py` 重建 `base-retest-v2` bundle 并在魔搭实例上重跑 120 件（旧 base-retest 运行登记为被取代，输出与 #32 逐字节一致本已核对） |
| P1-g | 复测一致率把无 sidecar 的 SVG 也计为匹配（GPT P1-4） | 修复：`base_retest_match(..., valid_retest=...)` 只统计 sidecar 合法输出，缺失/无效/哈希不符均计不匹配、分母固定 120；测试覆盖 |
| P1-h | 三态兜底漏口：L2 `SystemExit` 未捕获、最终 `json.dumps(allow_nan=False)` 在兜底块外（GPT P1-5） | 修复：L2 与 Voron 块捕获 `(Exception, SystemExit)`；序列化失败时改写最小 `uncertain` 报告再写盘 |

## P2 / P3（处置登记）

| # | 意见 | 处置 |
|---|---|---|
| P2-a | 候选摘要只绑定 test 计数，未绑定 test manifest SHA（GPT P2-1） | 已修：候选摘要写入 `data.test_manifest_sha256`，select 校验；重跑 candidates + select（数据不变，摘要哈希更新） |
| P2-b | 全量隔离证据未进冻结链（StepFun P2-1） | 已修：subset summary 的 `isolation` 写入 `scope / n_train_part_ids_all / test_manifest_sha256 / candidates_summary_sha256`；freeze 与 report 核对；freeze manifest 记录 isolation |
| P2-c | 重试计数可被损坏 sidecar 重置、计数在推理结束后才写（StepFun P2-2） | **部分修复 / 登记**：入口脚本已在 base-retest-v2 bundle 上冻结运行，轮内不再改其字节；报告端已强制 sidecar attempts ∈ 1..2 并拒绝越界；「损坏 sidecar 重置计数」登记为限制（实际运行无损坏 sidecar；正式 LoRA/Voron 运行使用同一入口） |
| P2-d | 缺一个 pdftotext 文件丢整臂（StepFun P2-3） | 已修：缺失时该件该列记 None（均值按 0），其余指标照出 |
| P2-e | 评审去重/空白/检查器（StepFun P2-4） | 已修（见 P1-e） |
| P2-f | dim 交叉核对只比 5 个字段（StepFun P2-5） | 已修：比对 `dm.ROW_SUMMARY_KEYS` 全部 11 个字段（含 hit_by_kind / consistency_by_kind / consistency_status / consistency_na / label 计数） |
| P3-a | 测试重复导入、恒真分支（StepFun P3-1） | 已修 |

## 未修 / 登记

- P2-c 的「推理前持久化 attempt」未实现（入口脚本已冻结在本轮 base-retest-v2 运行中；报告端 attempts 预算仍有效）。
- 评审对象 `54ca9ae` 之后的工作区增量（本响应所列修复）尚未再送双谱系复审：评审预算 ≤2 轮已用满；按全局「最多 3 轮」硬上限，是否送第 3 轮窄复审（只验本轮修复 diff）或带登记限制放行由 Sato 裁决。

## 测试

探针管线测试 29 项（新增 end-to-end `build_report` 回归、有效集辅助、复测有效集口径、loss 列表校验、严格指纹、sidecar attempts 等）、子集 11 项、取数 9 项全过。
