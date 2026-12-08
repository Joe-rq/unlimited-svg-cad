# h004 第 3 轮双谱系评审响应

> 日期：2026-12-08
> 评审 A：`rd-prereg-round3-20261208-123300-gpt-6.2-sol.md`（6 P0 / 5 P1 / 2 P2）
> 评审 B：`rd-prereg-round3-20261208-123300-step-5.md`（6 P0 / 5 P1 / 4 P2）
> 处置原则：P0/P1 冻结前修；P2 尽量修；P3 登记。第 4 轮双谱系评审在修改完成后进行。

## 总览

| 主题 | 来源 | 处置 |
|---|---|---|
| manifest 图片字段被当目录 → Gate 崩溃 | A P0-1 | **已修**：manifest 增加 `images_dir`；Gate 用 `images_dir` 拼输入图路径 |
| 质量行 4/8 槽契约冲突、信任 summary | A P0-2；B P0-1/P0-4 | **已修**：Gate 从原生 `requests[].choices` 重算赢家、selected F1、severe、gpu_seconds；按 `stopped_at_4` 接受 0..3 或 0..7；质量判决用重算值 |
| tau 复算未绑定 pilot 证据 | A P0-3；B P0-3 | **已修**：manifest 绑定 pilot rows/summary 哈希；Gate 校验 pilot 的 `4@42 → 4@47 → 1@42` 请求结构、输入哈希、revision、code 哈希；报告与 rows 逐件比对；calibration verdict/tau/n_parts 三方一致 |
| receipt/commit 未证明冻结 | A P0-4/P1-1；B P1-1 | **已修**：manifest 生成器强制非空 `--prereg-commit` 并校验 `git show commit:prereg` 哈希；Gate 校验 receipt 的 manifest 哈希、commit 祖先与 prereg blob；正式标定改为 prereg commit 后重跑（v2 登记为预冻结探索） |
| 成本行可伪造/无轨迹 | A P0-5；B P1-3 | **已修**：Gate 校验 HF 的 base+8 候选耗时与 vLLM 请求轨迹；从原始秒数重算 `gpu_seconds`；tau 必须有限且等于冻结值；两臂 summary 必须有 `complete` |
| 无 tau/质量失败被下游缺件覆盖 | A P0-6；B P0-6 | **已修**：Gate 按冻结与标定 → 质量 → 成本分阶段；无 tau 或质量完整失败直接 failure，不要求下游产物；其余完整性缺失 uncertain |
| 生产入口仍是 HF | A P0-5；B P0-5 | **已修（收缩假设）**：本轮只验证 vLLM early harness 策略，不声称生产部署命令已验证；生产封装 follow-up |
| 请求索引/重试歧义 | A P1-2；B P1-5 | **已修**：vLLM 按 `choice.index` 校验 0..n-1；关闭 SDK 自动重试；`first_error` 记录且 Gate 拒绝有重试的行 |
| 计时边界 | A P1-3；B P1-4 | **已修（口径）**：统一为生成接口墙钟；改用 `time.monotonic()`；prereg 明确包含/不包含项；pilot 采样与 base 分列 |
| 预算上限 | A P1-4；B P1-3 | **已修（阶段级）**：各臂 `complete` + expected parts；Gate 可选 `--spend-usd` 与 cap 比较；跨臂实时账本未实现，登记 |
| smoke 准入 | A P1-5；B P2-2 | **已修**：真实 `choice.index`；cross 缺失即 fail；Gate 从 smoke JSON 重算逐请求 valid、revision、prefix 开关 |
| 归因越过证据 | A P2-2；B P2-4 | **已修**：删除“降本主要来自批采样”，改为待同后端对照 |
| 计时标签 | A P2-1 | **已修**：pilot `8.98s` 标为采样请求均值；评估 base 另计 |

## 关键修改

1. **`scripts/h004_gate.py` 重构**：所有证据安全加载；manifest 校验含 `images_dir`、JSONL/parts/输入图；receipt 校验 manifest 哈希与 `git show` blob；smoke 从 JSON 重算；标定从 pilot rows 复算 tau；质量/成本从原生请求轨迹重算 selected、severe、gpu_seconds；分阶段判决。
2. **`scripts/h004_freeze_manifest.py`**：强制非空 commit 并校验 commit 内 prereg 哈希；绑定 pilot rows/summary；拒绝 `uncertain` 标定。
3. **`modal/h004_vllm_cost.py`**：base 模式计入 greedy base 时间；`code_sha256` 写入 rows；`time.monotonic()`；请求索引校验；`first_error` 记录；attempt 目录隔离。
4. **`scripts/h004_cost_bench.py` / `modal/h004_cost.py`**：`expected-parts`、`complete`、`code_sha256`、`time.monotonic()`；attempt 目录隔离。
5. **`modal/h004_vllm_smoke.py`**：真实索引校验；cross 请求强制；逐请求 judgement。
6. **prereg/hypothesis**：收缩为“vLLM early harness 策略验证，不声称生产命令”；冻结顺序改为 commit 后正式标定；判决按阶段；归因待测。

## 未修 / 登记项

| 项 | 理由 | 处置 |
|---|---|---|
| 跨臂实时累计预算账本 | 各臂独立；已用阶段 complete + spend 可选校验；实际预计约 $1.2，远低于 $3 | 登记；超限时 Gate 判 uncertain |
| prefix caching 缓存命中 | vLLM 不报告 cached_tokens；on/off 差异小 | limitations；降本来源待同后端对照 |
| processor patch 像素/token 级等价 | 需固定 fixture 与 tokenizer 对齐 | limitations |
| 请求取消语义 | 超时重试歧义用 `first_error` 拒绝；未实现 request id/取消确认 | 登记；有重试的行判 uncertain |
| 混合温度消融 | 非 Gate 必要 | issue 任务 3 follow-up |

## 第 4 轮评审范围

- 修订后的 `prereg.md`、`hypothesis.md`；
- `h004_gate.py`、`h004_freeze_manifest.py`、`h004_early_stop.py`、`h004_cost_bench.py`；
- `modal/h004_cost.py`、`modal/h004_vllm_cost.py`、`modal/h004_vllm_smoke.py`、`deploy_bestofn.py`；
- 第 3 轮意见与本响应；
- v2 pilot 标定与 smoke final（作为预冻结探索与仪器证据；正式 manifest 将在 prereg commit 后生成）。

第 4 轮仍按 P0/P1/P2 收敛；P3 登记。若仍有 P0/P1，继续修到第 5 轮；之后升级给 Sato。
