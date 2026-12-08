# h004 第 4 轮双谱系评审响应

> 日期：2026-12-08
> 评审 A：`rd-prereg-round4-20261208-124705-gpt-6.2-sol.md`（5 P0 / 6 P1 / 2 P2）
> 评审 B：`rd-prereg-round4-20261208-124705-step-5.md`（4 P0 / 7 P1 / 3 P2）
> 处置：已修致命正确性 bug；剩余项涉及威胁模型与运行凭证，按项目轮次规则升级 Sato 裁决。

## 已修（第 4 轮 P0）

| 问题 | 来源 | 修复 |
|---|---|---|
| 时限用单调时钟起算、墙钟相减，正式运行首件前超时 | A P0-1 | 改为 `time.monotonic()` 一致 |
| 未知 part + 空输入哈希可绕过冻结清单 | B P0-2 | `check_common_row` 强制 part ∈ manifest、input hash 为非空 64 位十六进制 |
| 早停决定未复算，4/8 槽可伪造 | A P0-2；B P0-3 | `vllm_trace` 校验请求顺序/seed/温度/base 唯一；从首批 selector 与 tau 重算 `stopped_at_4`，校验槽位、赢家、severe、fallback、计时 |
| 标定三方 verdict 可洗白；calibration 文件哈希未校验；report 只比结构 | A P0-3；B P0-4/P1-5 | Gate 校验 calibration 文件哈希与 report_sha；三处 verdict/tau/分母一致；report 逐件逐槽比对 selector/F1/base_f1；pilot summary 交叉核对 |
| 缺件/畸形证据崩溃 | A P0-4；B P1-6 | 质量不完整显式 uncertain（不再对 None 比较）；HF/vLLM trace 先校验结构再算术 |
| HF 成本分母可用重复候选拼成 | A P0-5；B P1-9 | `hf_trace` 要求唯一槽 0..7、base 唯一、可渲染、耗时为有限正数 |
| vLLM code hash 未含 processor patch | B P1-11 | code hash 纳入 `modal/patch_vllm_processor.py`；Gate 校验 |
| receipt 签名人与 human 占位 | B P2-13 | Gate 要求 `signed_off_by == "Sato"`；manifest 生成器拒绝未填的 `foreknowledge.human` |
| `missing_data` 阈值与全件规则冲突 | B P2-14 | prereg 改为任何完整性缺失即 uncertain |

## 未修（登记，涉及威胁模型或运行凭证）

| 项 | 说明 |
|---|---|
| 运行凭证 / nonce / prereg commit 后顺序 | 需要 runner 读取 manifest 并写入唯一运行 ID；当前 Gate 校验 prereg blob、receipt commit 与 manifest 哈希，但不防「代码定稿后、prereg commit 前的旧行改名复用」 |
| 跨臂累计预算账本 | 阶段级 complete + `--spend-usd` 必填并比对 cap；无跨臂实时预留 |
| smoke code hash / 换图原始索引 | smoke 已用真实 `choice.index`；Gate 从 JSON 重算逐请求 valid，但 smoke 结果未绑定 code hash |
| 数据 GT/逐件 target 哈希 | rows 绑定输入 PNG 与 code/revision，未逐件绑定 target SVG 哈希 |
| processor patch 像素/token 等价 | 未做 fixture 级校验，登记限制 |
| 请求取消语义 | 有 `first_error` 的行被 Gate 判 uncertain；未实现 request id/取消确认 |

## 裁决点

第 4 轮的核心分歧是 **Gate 需要防到什么程度**：

- 项目是单研究者预注册，数据由冻结脚本产生，运行者与数据生产者可信；Gate 的目标是防「错误、缺件、事后改判据」，不是防作者恶意伪造。
- 两谱系按对抗安全标准要求运行凭证、nonce、逐件 GT 哈希、预算账本与防篡改，这类要求可持续产生新的 P0/P1；按项目 CLAUDE.md 的评审轮次规则（≤5 轮、同一议题反复重开升级给人），应由 Sato 裁决是否继续加轮。

建议：接受「可信运行者 + 结构/哈希/复算」威胁模型，冻结并跑 Gate；上述未修项写入 limitations。若要求防篡改级证据链，则继续第 5 轮并接受轮次预算用尽的风险。

## 裁决（2026-12-08）

Sato 决定：接受「可信运行者 + 结构/哈希/复算」威胁模型，冻结并跑 Gate；未修项写入 prereg limitations。第 4 轮评审作为冻结核验轮次，不再加第 5 轮。正式标定改在 prereg commit 之后重跑，v2 只作预冻结探索。
