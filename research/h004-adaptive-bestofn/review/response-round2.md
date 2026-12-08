# h004 第 2 轮双谱系评审响应

> 日期：2026-12-08
> 评审 A：`rd-prereg-round2-20261208-121319-gpt-6.2-sol.md`（codex / GPT 系，5 P0 / 5 P1 / 1 P2）
> 评审 B：`rd-prereg-round2-20261208-121319-step-5.md`（opencode / StepFun 系，6 P0 / 6 P1 / 2 P2）
> 处置原则：P0/P1 冻结前修；P2 尽量修；P3 登记。第 3 轮双谱系评审在修改完成后进行。

## 总览

| 主题 | 来源 | 处置 |
|---|---|---|
| 标定序列与正式 n=4+n=4 不一致 | A P0-4；B P0-1 | **已修**：pilot base 改为每图 n=4(seed42,槽位0..3) + n=4(seed47,槽位4..7) + 贪心 base；重跑 pilot；calibrate 只接受 24×8 完整槽位 |
| Gate 信任 summary / 静默覆盖 | A P0-1；B P0-2 | **已修**：`h004_gate.py` 拒绝重复 part、非有限值、缺槽；从逐行 rows 重算均值、severe、两臂成本；summary 交叉核对，不一致 → uncertain |
| tau 未绑定源报告/复算 | A P0-3；B P0-3 | **已修**：manifest 保存源报告路径+哈希；Gate 从 frozen pilot rows 用冻结规则复算 tau，与 calibration 文件和 manifest 比对 |
| 冻结顺序破坏 prereg 哈希 / 无 receipt | A P1-1；B P0-4 | **已修**：改为 Sato 先填 human → 格式闸 → prereg 单独 commit → 标定 → manifest（含 commit/smoke）→ receipt → Gate；Gate 强制校验 receipt、commit 祖先、manifest 哈希 |
| manifest 数据哈希未进入 Gate | B P0-5 | **已修**：Gate 重算两份 JSONL、parts 列表与全部输入图哈希 |
| 无 tau 被记 uncertain | A P0-2；B P0-6 | **已修**：manifest 允许封存 failure_no_tau；Gate 在完整性后先判 failure |
| vLLM 返回/重试/超时 | A P1-3；B P1-1 | **已修**：按 choice.index 映射并校验 0..n-1 全集；`max_retries=0`；固定一次重试并记录 first_error；请求级 120s |
| resume 混旧策略行 | A P1-2；B P1-2 | **已修**：attempt 目录隔离；Gate 逐行校验 tau、revision、输入哈希，缺失/重复 → uncertain |
| lazy base 重复计时 | A P1-4；B P1-3 | **已修**：候选与 base 分开累计；base 仅在 base 模式或实际 fallback 计一次；eval-base 不计入处理臂 |
| $3 预算不可执行 | A P1-5；B P1-4 | **已修（阶段级）**：prereg 写明预算分配；各臂 max_minutes + summary complete；Gate 检查 complete。跨臂实时账本未实现，登记 |
| smoke 未进冻结链 / 判据弱 | B P1-5 | **已修**：on/off 结果哈希绑定 manifest；Gate 校验 judgement.pass；逐请求要求 n4_a=4、n4_b=4、n8=8、cross=4 |
| calibrate 结构校验不足 | B P1-6 | **已修**：恰好 24 个唯一 part、每 part 8 个唯一槽位、有限且范围内、重复 part 拒绝 |
| vLLM revision 记录为参数 | B P2-1 | **已修**：server 命令使用同一 revision 变量；rows env 记录 revision |
| verdict 未绑定证据哈希 | B P2-2 | **已修**：Gate 输出 evidence 记录 manifest、receipt、rows、summary、calibration、report 的 sha256 |
| smoke 放行证据与判据不对应 | A P2-1 | **已修**：重跑 on/off；逐请求 valid 数；无 judgement 的旧结果不再进入 manifest |

## 关键修改

1. **标定与正式策略同序**：`modal/h004_vllm_cost.py` 的 base 模式改为 n=4(seed42) → n=4(seed47) → 贪心 base；early 模式先选图（n=4 → 按需 n=4），再补评估 base。候选槽位按请求边界 0..3 / 4..7。
2. **逐行重算**：`scripts/h004_gate.py` 不再信任 summary；均值、severe、两臂均值与 ratio 全部从 rows 重算；summary 只做交叉核对。
3. **标定复算**：Gate 从 pilot vLLM base rows 重建报告，用冻结规则复算 tau，与 manifest/calibration 比对；无 tau 判 failure。
4. **证据链**：manifest 绑定 prereg commit、脚本、JSONL、parts、输入图、revision、tau、calibration、smoke on/off 哈希；Gate 输出全部输入哈希。
5. **请求身份**：vLLM 按 `choice.index` 校验每批返回 0..n-1 全集；关闭 SDK 自动重试；固定一次重试并记录异常；请求级 120s；attempt 目录隔离。
6. **计时**：vLLM fallback base 只计一次；eval-base 不计入处理臂；HF 用 `seconds_raw`；两臂均不含预处理/selector/容器启动。

## 未修 / 登记项

| 项 | 理由 | 处置 |
|---|---|---|
| 跨臂累计预算账本 | 各臂独立运行；已按阶段分配 + complete 状态 + max_minutes；实际总花费预计约 $1.2，远低于 $3 | 登记；若超限，Gate 因缺件/未完成判 uncertain |
| vLLM cached_tokens 不可得 | 该版本服务端不报告；on/off 差异小 | limitations；降本归因主要来自批采样 |
| processor patch 像素/token 级等价 | 需固定 fixture 与 tokenizer 对齐，超出本轮 Gate 必要性 | limitations |
| HF 90s 软截止 | 解码步检查，非硬中断 | limitations；超时按策略成本与完整性处理 |
| 混合温度消融 | 非 Gate 必要 | issue 任务 3 follow-up |

## 第 3 轮评审范围

- 修订后的 `prereg.md`；
- `h004_early_stop.py`、`h004_gate.py`、`h004_freeze_manifest.py`；
- `modal/h004_vllm_cost.py`、`modal/h004_vllm_smoke.py`、`modal/h004_cost.py`；
- 重跑后的 pilot vLLM base 报告/rows 与 smoke on/off 结果；
- 第 2 轮评审意见与本响应。

第 3 轮仍按 P0/P1/P2 收敛；P3 登记。若第 3 轮仍有 P0/P1，按项目轮次预算继续修，最多到第 5 轮，之后升级给 Sato 裁决。
