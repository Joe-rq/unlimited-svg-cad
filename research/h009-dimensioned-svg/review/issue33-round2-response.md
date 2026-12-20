# issue #33 · 双谱系评审第 2 轮响应（2026-12-20，预算用尽）

评审对象：`h009-dim-metrics` 分支 `3cb6cb4`（第 1 轮修复）+ 本轮 diff。
两条谱系：codex / `gpt-6.2-sol`（`issue33-round2-gpt-6.2-sol.md`）与
opencode / `stepfun-step-plan/step-5`（`issue33-round2-stepfun-step5.md`）。

**退出条件**：按 Sato 开工前拍板的 ≤2 轮预算，本轮为第 2 轮；两谱系本轮共报 P0×3 / P1×5 / P2×4（去重后）。
所有 P0/P1 与 P2 已在本文件对应修复提交中处理，**未再送第 3 轮双谱系复审**（预算硬上限；
登记在 `freeze-receipt.json` 的 `registered_limitations`）。

## 两谱系合并 P0（全部已修）

| # | 发现（来源） | 修复 | 验证 |
|---|---|---|---|
| P0-1 | 空白图仍可得分：`fill-opacity=0` / `stroke-opacity=0` 根；`line stroke="none"` 靠默认 fill 计已绘；零面积开放路径仅靠 fill 计已绘（codex + Step5） | 重写简化绘制模型 `_next_paint`/`_paint_states`：继承 `fill-opacity`/`stroke-opacity`（≤0 不算有效）；`<style>` 的 `.class` 规则参与计算（inline > CSS class > 属性）；按图元判已绘：`line` 必须 stroke，`polyline/polygon/path` 需 stroke 或有效 fill 且面积非零，圆/文本 fill 或 stroke；`<use>` 把 use 元素计算样式带入 shadow tree（visibility/fill/stroke/opacity） | `test_fill_stroke_opacity_and_per_tag_paint`、`test_use_instance_visibility_hides_referenced_circle`、`test_paint_visibility_blank_and_hidden_circle` |
| P0-2 | 家具-only linear：删外层 `class="dims"` 仍靠 `g[data-kind]` 尺寸线通过；家具过滤漏 `arrowheads`；错轮廓情况下射线落同一条水平边仍报 20 mm（codex + Step5） | `_is_furniture_el` 排除任意 `g[data-kind]`、`class=dims`、家具 class（dim/ext/arrow/arrowheads/leader/dimension/extension/label/callout/indicator 及其 id/class token）和图元级家具 class；主评分 part_geom 也排除 frame/title/border；linear 射线 `parallel_only`：只接受共线边界、线段端点（多边形顶点）、圆/弧切点、中心线交点，拒绝横穿无关轮廓边内部；fallback 只取与射线平行的最近边界/切点；所有 kind（linear/aligned/diameter/radius/fillet/angle/chamfer）均改从 `part_geom` 取被测几何，完整几何只用于定位锚点 | `test_furniture_without_outer_dims_group_cannot_pass_linear`、`test_wrong_outline_edge_trap_does_not_pass`、`test_linear_measures_part_geometry_not_furniture`；K1 真值 389/389、K2 5/5、K4 73/73 |
| P0-3 | 并列报告仍可接入另一套评分：改 exp003 某行 `line_f1` 不触发拒绝（codex） | 脚本硬编码 `EXP003_SCORES_SHA256` / `EXP003_SOURCE_ZIP_SHA256`；`verify_baseline_scores` 校验原始字节 SHA-256 + schema/subset；`verify_baseline_output_manifest` 要求 manifest 记录同一 `baseline_scores_sha256` 与 `source_zip_sha256`；空 `{}` 基线文件也被拒绝（Step5 P2） | `test_baseline_credentials_are_bound`；正式运行 120/120 verified |

## 两谱系合并 P1（全部已修）

| # | 发现（来源） | 修复 | 验证 |
|---|---|---|---|
| P1-1 | 限定词首字母被当前缀（`Ø8 CSK` 多出前缀 `C`；`C'BORE` 拆出 `PFX:C`；`CBORE` 被忽略导致匹配失败）；高精度小数被 float 合并（codex + Step5） | `canon_fields` 改用精确 `Decimal` 数值；独立无数字前缀仅 `Ø/R/SØ/SR` 保留为 `PFX` token；`C/M` 等只有后接数字才作前缀，否则按整词限定词忽略（含撇号词）；微符号 `µ/μ→u` 归一并入提交 | `test_units_prefixes_and_count_tokens_are_compared`、`test_signed_prefix_and_exact_decimals`、CSK/C'BORE/Decimal 断言 |
| P1-2 | 位置回落把另一字段数字当声明值（`M6 Ø20` 被评 `Ø20 M6` + 半径 6 假通过）（codex） | `build_specs` 记录声明值 token 的前缀角色 `value_prefix`；`assign_values` 按角色取数：先原下标角色一致，否则同角色唯一 token（Ø/R/SØ/SR 同角色）；缺失/多候选歧义记 `no_value` | `test_role_lookup_does_not_read_other_prefix_number`；`test_missing_declared_slot_is_no_value` |
| P1-3 | 非等比变换下 Bézier/折线采样点仍被拟合为圆候选（codex + Step5） | `parse_svg_geometry` 为每个 subpath 记录累计变换相似性 `subpath_uniform`；`polyline_circle_cands` 跳过非相似 subpath；弧/曲线候选同样只在相似变换下产出 | `test_nonuniform_curve_and_polyline_not_circle_candidates` |
| P1-4 | 角/倒角/圆候选仍用完整几何，删零件后可由尺寸家具通过（Step5） | 同 P0-2：所有一致性测量统一从 `part_geom` 取几何 | K1 真值全过；基线角度/倒角读数按零件几何重算 |
| P1-5 | K4 直径项可用家具圆通过；JSON 尖端只对声明圆不对实测圆（codex） | `score_exp002_drawing` 圆候选取 `part_geom`；`measure_circle_feature_info` 返回最终选中实测圆 `(cx,cy,r_mm)`，用其校验 JSON `p1` 尖端；不一致判不通过 | `test_diameter_rejects_furniture_circle_and_tip_mismatch`；exp002 73/73 |
| P1-6 | 干净 checkout 无 K4 SVG；bundle 未被入口读取（codex + Step5） | `mode_exp002` 新增 `--synth-bundle`（默认 `fixtures/exp002_synth_svgs.json`）与默认 fixture 目录；目录无 `.svg` 时从 bundle 取并校验条目 SHA-256；JSON/SVG 哈希改按原始字节；README 命令直接用默认 fixtures | `test_exp002_bundle_loader_reads_svg_json`；提交后 `git archive` 干净目录实跑 73/73 |
| P1-7 | 微符号归一是未提交工作树改动（Step5） | 已纳入提交并保留回归断言 | `canon_fields("20 μm") == canon_fields("20 um")` |

## P2（全部顺手修复/登记）

| 发现 | 处置 |
|---|---|
| label 与 dimension 非真正全局一对一（Step5） | 修复：label 映射先过滤掉 dimension 已占用的被评文本再算命中；新增 `test_label_and_dimension_are_global_one_to_one` |
| `--baseline-scores {}` 绕过 schema 校验（Step5） | 修复：空/篡改基线文件哈希不匹配直接 `SystemExit`；`test_baseline_credentials_are_bound` |
| 报告 SVG 哈希不是原始字节哈希（CRLF 归一化）（Step5） | 修复：`mode_exp002` 用 `read_bytes()` 存原始字节并解码评分；行哈希为原始字节 SHA-256 |
| 数值相等 float 精度（Step5） | 修复：Decimal token（同 P1-1） |
| K3-b 整视图平移写在祖先 `<g>`，估计器文字中心未随动（codex） | 登记：文字位置估计器不解析祖先 transform（原有冻结限制，README 限制已记）；K3-b 仍满足 F1≤0.75 且命中/一致性=1，但该构造不检验文字位置容差（已有 `test_move_text_beyond_tolerance` 覆盖文字平移）。不违背冻结定义，不纳入主指标改动。 |

## 修复后读数（工作树，待冻结正式复跑）

- 单测 **83 项**全过；K1 真值 393/393 命中、label 59/59、可评一致性 389/389（N/A 4）；
  K2 5 类扰动全过（scale_change 386 条 detections，angle 6/6 保持）；K3 两例达标（1.0/0/0 与 0.342468/1.0/1.0）；
  K4 exp002 10 件 73/73（默认 fixtures+bundle 读取）。
- 基线读数随更严格的零件几何/绘制语义修正：
  - L1：命中 291/293=0.993174；一致性 189/290=0.651724（pass 189 / fail_geom 70 / no_geom 29 / no_text 2 / na 3）。
  - L2：命中 96/97=0.989691；一致性 56/96=0.583333（pass 56 / fail_geom 27 / no_geom 12 / no_text 1 / na 1）。
  - exp003 line F1 / 宽松数字召回 / 整串精确 不变（0.863329 / 0.97561 / 0.978947；0.907642 / 0.997356 / 0.996101）。
- 相对第 1 轮的进一步下降来自：所有 kind 改从 part_geom 取几何（diameter/radius/chamfer/angle 不再由尺寸家具通过）、
  linear 拒绝横穿无关轮廓边/同一边两交点冒充特征（如 plate-600258 的 d9 延伸线未连到孔中心线）、
  角度改用零件边/中心线实测后出现 28.98°–31.94° 的几何偏差。

