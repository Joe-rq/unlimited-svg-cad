# #35 双谱系评审 · 第 3 轮（窄复审）响应记录

> 2026-12-20。评审对象：`54ca9ae..dc6e036`（第 2 轮修复 diff）+ 更新后的 prereg 草稿。
> 两谱系：codex `gpt-6.2-sol`（`issue35-round3-gpt-6.2-sol.md`）· opencode `stepfun-step-plan/step-5`（`issue35-round3-stepfun-step5.md`）。
> 预算：原定 ≤2 轮已用满；第 2 轮非零新问题，经 Sato 2026-12-20 批准做第 3 轮窄复审（全局硬上限 3 轮）。本轮之后不再送外部复审（轮次硬上限用尽），由 Sato 裁决放行与登记限制。

## 汇总

| 谱系 | 新 P0 | 新 P1 | 新 P2 | 新 P3 | 第 2 轮 P0 |
|---|---:|---:|---:|---:|---:|
| gpt-6.2-sol | 0 | 0 | 3 | 1 | 已关闭 |
| step-5 | 0 | 2 | 1 | 1 | 已关闭 |

两谱系一致：第 2 轮 P0 已关闭；无新 P0。仍未闭合的是 P1 级校验器缺口（空/缺失字段仍可绕过）与两个 P2（推理入口 attempts 持久化/单件预算耗尽中止整臂——入口脚本已冻结在运行中的 `base-retest-v2` 包上，不动字节）。

## 第 3 轮新发现处置

| # | 发现 | 处置 |
|---|---|---|
| S-P1-1 | 空 `model_snapshot` 绕过快照绑定（`manifest_model_digest=None` 时跳过比较） | 已修：`frozen_chain_checks` 要求 `model_snapshot.model_files_sha256` 为非空（≥10 项）64-hex 字典且 `env_file_sha256` 合法；`env_checks` 在摘要缺失时直接失败、不再跳过 |
| S-P1-2 | 推理代码 SHA 双方缺失仍通过（`deploy_bestofn/infer_service` 不在必需集合，`None == None`） | 已修：两脚本已在共享必需集合 `REQUIRED_EVAL_SCRIPTS`（取自 `h009_probe_freeze.FROZEN_EVAL_SCRIPTS`）内；三臂要求 manifest 与 env 的值均为 64-hex 且相等；probe 入口 SHA 同样要求 64-hex |
| G-P1-1 / S-P1-1 | 报告接受空 `eval_artifacts`；报告必需脚本集合少于冻结器；未重验冒烟读数 SHA；冻结器收据缺 `scripts_sha256` 表即跳过对账；train 收据 `items_sha256` 未对账 | 已修：报告必需 `eval_artifacts` 四项（exp003_scores / exp004_scores / exp004_baseline_outputs / exp003_subset）；报告与冻结器共用同一脚本清单（`PROBE_SCRIPTS` / `FROZEN_EVAL_SCRIPTS` 来自同一模块）；报告核对 length_smoke 文件 SHA；冻结器要求冒烟 9 脚本表与训练 7 脚本表为精确集合，并核对 train 收据 `items_sha256 / n_items / max_seq_len` |
| G-P1-2 | 签收只绑评审路径：签收后改评审内容仍按新内容算 SHA | 已修：冻结器对每份评审核对 `git show <prereg_commit>:<path>` 的内容 SHA 等于当前工作树文件（签收的 prereg commit 树里的评审版本必须与冻结时一致） |
| G-P1-3 | 推理 `bundle_manifest_sha256` 只验格式；手册仍指旧 base-retest 包 | 已修：新增 `docs/experiments/exp006-training-probe/probe-bundles.json`（逐臂记录 `bundle_manifest_sha256 / zip_sha256 / packed_items_sha256 / scripts_sha256 / adapter_sha256`；base_retest 取自实际 v2 zip 的内层 manifest.json，lora/voron 由打包脚本写入）；报告新增 `--probe-bundles`（必需）逐臂核对 env 的 bundle_manifest_sha256、adapter 摘要与全部脚本 SHA 对冻结清单，并核对 L1/L2 两包 `packed_items_sha256` 相同；手册改指 v2 并补全第 3 节三条打包命令（含 `--out-dir/--receipt`）与运行目录 |
| G-P1-6 / S-P1-4 | Voron sidecar 缺 `attempts` 仍默认 1 | 已修：Voron sidecar 必须显式携带整数 `attempts ∈ 1..2`；`sidecar_valid_outputs` 对 probe 两臂（base_retest / lora）同样要求显式 attempts，仅 #32 base 旧格式允许缺省按 1 |
| G-P2-1 / S-P2-2 | 单件耗尽预算中止整臂；attempts 计数在尝试结束后才落盘 | **登记不改**（P2）：`h009_probe_infer.py` 字节已冻结在运行中的 `base-retest-v2` 包上（env `entry_sha256` 与其绑定），轮内不再改；报告端已强制 attempts 预算；正式 LoRA/Voron 运行不计划重试（base-retest-v2 120/120 首次尝试 ok）；两条行为已写入 prereg limitations |
| G-P2-2 | 手册第 3 节打包命令缺参数 | 已修（见上） |
| G-P2-3 | prereg 仍写评审上限两轮 | 已修：prereg 写明原预算 ≤2 轮、Sato 批准的第 3 轮窄复审与全局硬上限 3 轮 |
| S-P2-1 | 手册仍指旧 base-retest | 已修（见上） |
| G-P3-1 / S-P3-1 | select 重复 test-manifest SHA 检查 | 已修：删除重复一处 |

## 测试

探针管线 29 项（含 120 件合成三臂 `build_report` 端到端回归、legacy/probe sidecar attempts 严格性、probe-bundles 逐臂绑定）、子集 11 项、取数 9 项全过。

## 未修 / 登记（随 receipt 归档）

- 推理入口 attempts 持久化与单件预算耗尽中止整臂（P2，原因如上：入口字节冻结在已运行的 base-retest-v2 上）。
- 3 轮窄复审后仍未再送第 4 轮（硬上限 3 轮）；以上 P2 登记，由 Sato 在 receipt 裁决。
