# h004 implementation notes（冻结后偏差与已知限制）

> 日期：2026-12-08 ｜ 用途：记录实现与预注册字面之间的偏差、pr-ready 审计发现。判据未改，verdict 不变。

## Deviations

### D1 · 测量臂早于 manifest / receipt

时间线（本地文件时间）：prereg 判据 commit `03e3108` → pilot 正式标定（final2）→ confirm 质量臂 19:12 → vLLM 成本臂 19:19 → HF 基线 20:22 → manifest 20:22:49 → receipt 21:23。

偏差：prereg 文本写的顺序是「prereg commit → 正式标定 → manifest → receipt → Gate 测量臂」；实际 confirm 与成本臂在 manifest 生成和 receipt 签署之前运行。更具体地：confirm 19:12、vLLM 成本 19:19、HF 基线 20:22，均早于 manifest 20:22:49 与 receipt 21:23:25；confirm 还早于正式标定 final2 的产物 37 秒，因此 confirm 实际使用的 tau=0.90 只能来自冻结前的 v2 标定（数值与正式 final2 标定相同）。

不影响判决的理由：判据与 tau 规则在 prereg commit `03e3108` 已冻结；confirm 结果出来前没有改判据；confirm 用的 v2 tau 与 commit 后正式 pilot final2 的标定值相同（0.90）；manifest 生成时绑定了与运行 rows 相同的脚本 code hash、revision、数据与 smoke。Gate 复算的读数与运行行一致。但「测量臂在 receipt 之后」这一条顺序要求没有成立，登记为 deviation，不声称满足。

### D2 · HF 成本臂允许失败候选

HF 基线件 `00021526` 的候选 s5 超时（selector/F1 为 null），Gate 的成本臂仍接受该行并把其耗时计入基线；质量臂仍要求候选可渲染、selector/F1 有限。

prereg 的 `missing_data` 字面要求候选槽位/selector/F1 完整性。偏差理由：成本基线度量的是当前部署的真实行为，失败候选同样消耗 GPU 时间；若把失败候选从分母剔除，会低估当前部署成本。本次该件仍保留 8 个槽位，失败候选的耗时计入。

### D3 · 两臂失败策略不对称

vLLM 成本臂的 trace 仍无条件要求候选 selector/F1 有限；HF 成本臂允许不可渲染候选。本次 vLLM 成本臂 0 失败，未触发。后续若重做，应统一为「成本臂允许失败、质量臂严格」并写死。

### D4 · 重试口径

prereg 允许一次基础设施重试；Gate 见到 `first_error` 即判 uncertain，比 prereg 更严。本次证据无重试，未触发。

### D5 · Gate 复现依赖本地数据

manifest 绑定的 JSONL 与输入图在 `.gitignore` 的 `_tmp/` 下，未入库。干净 checkout 中 `check_manifest_files` 会在缺失 JSONL 时抛异常而不是输出 `uncertain`；旧 `verdict.json` 仍在原路径，可能被误读为本次重跑结果。已在本目录 README 说明。完整复现需要本地 `_tmp/20261206-bestofn/` 与 `_tmp/20261206-confirm36/`。

pr-ready 还实测到畸形证据（缺 `sample`、receipt 非 dict、缺 manifest 键、坏 smoke JSON）同样可能让 Gate 崩溃而不是写 `uncertain`；本次运行数据自洽，未触发。

### D6 · pr-ready 审计的 P2（登记不修）

- code hash 列表在 Gate、cost bench、vLLM runner 三处手写；当前一致，靠人工同步。
- 阈值（0.960 / 0.60 / 0.10）在 Gate 常量与 manifest 的 `quality_gate`/`cost_gate` 双写，Gate 只读常量。
- `MAX_MISSING_PARTS` 常量未参与校验（`validate_parts` 对任何缺件都判问题），却写入 frozen calibration；与 prereg「任何完整性缺失 → uncertain」冲突。
- summary/attempt 命名在 HF 与 vLLM wrapper 间漂移（`base_summary.json` vs `pilot_base_summary.json`）。
- helper（`_wait_ready` / `_prepare_image` / `_load_done`）与早停选择逻辑多处复制。
- 脚本 docstring 仍有 `--tau 0.93` 过期示例；冻结值是 0.90，仅示例、不影响执行。
- `--spend-usd` 未写入 verdict；预算不可从 verdict 复算。
- smoke 的 `valid` 为自报字段；Gate 未从原始 choices 重算 selector 有效性与 n/seed（实际数据自洽）。
- 旧 verdict 覆盖风险：重跑前应先删除或改路径。

以上均不改变已冻结运行的数值判决；若未来重做，应在新的 prereg 中统一修正。
