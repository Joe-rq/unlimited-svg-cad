I'll review this systematically. First, let me verify the actual repository state — what's in the branch diff, whether the frozen files are untouched, and the exact contents of the reference files the criteria depend on.
Frozen files are NOT in the diff — good, that's a key P0 check passing. Now let me verify the reference files the criteria depend on (confirm36 statement, GREEDY params, h006 text_metrics semantics, eval_render).
The confirm36 reference path is `svc.greedy_reference()`, not `HFBackend.generate()` directly. Let me read the exact definitions to check the "同一条语句" claim.
Let me read `_generate_with_retry` and `_score_batch` to nail down the exact confirm36 path vs h009's direct call.
The confirm JSON top-level shows `mean_f1_selected: 0.972918`, not 0.9357. The 0.9357 must be the `base_f1` (greedy reference arm) aggregate. Let me verify.
Let me verify no absolute-path/secret leaks across all committed artifacts, and check the manifest + bundle receipt.
All cross-checks pass. Let me pin down exact line numbers for the few documentation-nuance findings.
验证完成。以下是第 1 轮双谱系评审结论。先给一句总的核实结果，再分级列发现。

## 已核实（正面确认）

- **冻结文件未动**：`git diff --name-only origin/main..HEAD` 里没有 `eval_render.py` / `eval_vector_metrics.py` / `h006_ood_score.py` / `deploy_bestofn.py` / `infer_service.py` / `h007_modelscope_bench.py`。✓
- **无泄漏**：committed 产物扫描无 `/Users/`、密钥、canary 数据；`real_scores.json` 已相对化（`has /Users/: False`）。manifest 里 "canary" 只出现在 `canary_policy` 文案，`columns` 无 canary 列。✓
- **决策规则互斥穷尽**：`far (B<0.90 或 A<0.85)` / `near (B≥0.97 且 A≥0.916)` / `uncertain (其余)`，`test_grid_is_exclusive_and_exhaustive` 枚举验证。✓
- **守卫算术正确**：`min_scored(100)=90、min_scored(60)=54`；`min_dim(100)=60、min_dim(60)=36`，整数向上取整。✓
- **子集数字全对**：L1 和 1583 / L2 和 2610（=4193 合格）、视图 5160、图纸 2218、被拒 967、放大分箱 32/44/24、9/10/1、1/1/1，逐项与 README 一致。✓
- **confirm36 参照复核**：`rows[].base_f1` 聚合 = 均值 0.935652 / 中位 0.955504 / 最低 0.708713，与 README 0.9357/0.9555/0.7087 一致。✓
- **真实图臂复现 h006**：`line_f1_cairo_mean_all_zero == h006_report_mean_all_zero == 0.884839`。✓
- **同一冻结 infer_service**：`bundle.json` 的 `infer_service.py` sha256 `8be458d2…` == h007 JSON 的 `service_code_sha256`。✓

## 分级发现

**P0：无。P1：无。**

**P2（建议修，不阻断冻结/开跑）**

- `[P2]` README:125（及 MODELSCOPE-INFER.md:4）— "与 confirm36 贪心参照臂是同一条语句/调用" 表述过强 — 证据：confirm36 走 `greedy_reference()`(infer_service.py:389) → `_generate_with_retry()`(infer_service.py:145-152)，`MAX_RETRIES=1` → `retry_count_limit(1)+1` = 2 次尝试；h009 是 `backend.generate(prepared, spec)` 直调(h009_modelscope_infer.py:144)、0 次重试。生成语句（`HFBackend.generate(prepared, dict(GREEDY))`，T=0/seed42/12288）确为同一条，但瞬态 `BackendError/BackendTimeout` 时 confirm36 会重试成功、h009 记 `error/timeout`。参照系只作跨域背景、不进决策规则，故不影响判决 — 建议把 "同一条语句" 改为 "同一条生成语句（confirm36 有 1 次重试、h009 无）"。

- `[P2]` h009_score.py `decide()` — 决策规则无可渲染率守卫 — 证据：`scored = n - missing_outputs` 只数 "有非空 .svg"（`svg_present`），不数 "可渲染"；若全量出现大批不可渲染（更可能是放大/管道问题而非模型能力），A/B 均按 0 计 → 判 "差得远" 而非 "不确定"。K2 只在冒烟 3 件拦。建议：`decide()` 增 `renderable_rate < 阈值 → uncertain`（或 S6 强制在 renderable_rate 低时降级披露）。属边界判决不稳，已被 K2 + 诊断报告部分兜底。

- `[P2]` README:126 — "单件时限 900 s" 未注明实际 0.98×=882 s 判超时 — 证据：MODELSCOPE-INFER.md:104 已写 882 s（`HFBackend` 在 0.98× 抛 `BackendTimeout`，deploy_bestofn.py:217 / infer_service.py:609-610），README 仍只写 900 s；pr-ready 声称"文档改准确（README/手册）"但 README 未改。建议 README 补一句 "（实际 0.98×=882 s 判超时）"。

**P3（风格/健壮性/文档）**

- `[P3]` README:109/112 — 灵敏度表 "数字全改错 line F1 **0.996**" 与 ruler_selftest.json `typos.line_f1=0.995471`（≈0.995）差 0.001，取整口径不统一。建议与 JSON 对齐写 0.995。
- `[P3]` README:128 — "同一台魔搭 A10" 是未验证强断言：h007 env 确是 A10，但 h009 将跑魔搭 "免费 24GB GPU"（手册未指定型号）。贪心 T=0 跨 GPU 基本确定，建议改 "同一 HF 串行贪心路径（A10 实测参照）"。
- `[P3]` README:128 — 0.9357 是 `base_f1` 列聚合，而 `bench_confirm_modelscope.json` 顶层 `mean_f1_selected=0.972918`（自适应策略臂）。读者直接翻 JSON 会看到 0.9729。建议注明 "0.9357 = rows[].base_f1 聚合"。
- `[P3]` README 决策规则 / h009_score.py `min_dim` — `min_dim` 守卫数的是 "目标带数字尺寸的视图数"（82/100 固定，结构属性），不是 "B 读数输出覆盖"；对本冻结子集恒通过（82≥60、50≥36），输出失败实际由 `scored`(90%) 间接兜底。逻辑正确、与 D12 一致，但读者易误解为 "B 有足够读数" 的守卫。建议 README 一句话澄清。
- `[P3]` README 冻结子集表 — 95/82/19/18、"唯一数字尺寸 token 合计 145/57" 不在 committed `subset.json`（其 items 只含 id/层/族/token/裁图/哈希），也无法从入库产物复算（需 target SVG）。硬锚是 `items_sha256`/`candidates_sha256`，这些补充数只能靠重跑 35 分钟派生验证。建议注明 "派生时统计、靠哈希锚定"。
- `[P3]` h009_modelscope_infer.py `load_done()` — 只核 `input_sha256` 与 status=="ok" 时的 `svg_sha256`，不核 sidecar 必需字段；合法 JSON 但缺 `status`/`generation_seconds` 的 sidecar 会通过并在 `build_summary`/`rewrite_rows` 处 KeyError。评分侧 `load_diag` 已做形状校验，推理侧未做。仅手工篡改/半写可触发（半写一般 JSON 解码失败），低概率。建议补字段校验。
- `[P3]` h009_make_subset.py `select()` / README 抽样规则 — "一张图纸只取一个视图，同一 part_id 全局只用一次"：实现只按 `part_id` 去重（更强），若一个 part 有多张图（d0/d1）会整 part 只取一个视图。"一张图纸" 与 "一个 part" 粒度不同，但 README 已并列声明、实现与更强的 part_id 规则一致。建议澄清去重键是 part_id。

## 总评

**可冻结、可开跑 GPU。** 无 P0/P1：判据文档与代码、JSON 逐项一致（子集数字、参照 0.9357、h006 复现、三档互斥穷尽、守卫算术、882s 超时均已核对）；冻结文件未动；无泄漏。三条 P2 均为文档精度或可选加固，不改变判决、不破坏可复现性，可在跑前随手修正或在 `implementation-notes.md` Deviations 登记后放行。
