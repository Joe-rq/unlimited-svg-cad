# issue #33 · 双谱系评审第 1 轮响应（2026-12-20）

评审基线：`h009-dim-metrics` 分支 `d26334b`（相对 `origin/main` 新增 4 文件）。
两条谱系：
- codex / `gpt-6.2-sol`（GPT 系）→ `issue33-round1-gpt-6.2-sol.md`
- opencode / `stepfun-step-plan/step-5`（Step 5 · StepFun Step Plan China）→ `issue33-round1-stepfun-step5.md`

## 汇总

| 谱系 | P0 | P1 | P2 | 总评 |
|---|---|---|---|---|
| gpt-6.2-sol | 3 | 7 | 3 | 暂缓冻结；修完 P0/P1 后第 2 轮复核 |
| stepfun-step-plan/step-5 | 3 | 11 | 3 | 当前 HEAD 不能冻结；修 3 个 P0 与 P1 后重跑 K1–K4 |

两谱系 P0/P1 全部已处理；修复后单测 73 项通过，K1 真值 393/393 命中、389/389 一致性，
K2 五类扰动全过，K3 两例达标，K4 73/73，基线读数额度见下。

## codex 发现处置

| 级别 | 发现 | 处置 | 验证 |
|---|---|---|---|
| P0-1 | 并列报告只按 item_id 拼接，旧/新指标可能来自两份 SVG | 新增 `baseline-outputs.json`（120 个 #32 输出 SVG SHA-256 + source zip SHA）；拼接前校验 exp003 schema/subset hash 并逐件校验输出 SVG 哈希；`--baseline-scores ""` 可关闭拼接；报告记 `baseline_binding` | `test_baseline_output_manifest_is_verified`；正式跑 `n_outputs_verified=120` |
| P0-2 | 画布映射与 cairosvg 承诺不一致（preserveAspectRatio=none；逗号 viewBox） | 逗号 viewBox 接受；`preserveAspectRatio` 仅接受默认 `xMidYMid meet`，其它按 `SvgParseError`；无 viewBox 取根 width/height（px/无单位），缺省 300×150 | `test_viewbox_commas_accepted...`、`test_no_viewbox_uses_root_viewport...` |
| P0-3 | README 摘录测试标注原文字面 | 删除字面示例；N/A 只列 `(item_id, spec_id, kind, reason)`；测试用合成文本 | README grep；`consistency_na_ids` |
| P1-1 | 一致性借用同一文本；label 覆盖尺寸归属 | `assign_values()` 全局一对一两轮（同字段优先、位置容差回落、排除他标注 hit 归属与已用文本；尺寸归属优先 label） | `test_one_moved_text_cannot_be_borrowed...` |
| P1-2 | 缺槽回退末数；参考数字扫描含公差数字 | 槽位缺失记 `no_value`；`has_num` 用 canon 四字段数字；参考 value_line 同字段解析 | `test_missing_declared_slot_is_no_value` |
| P1-3 | canon 吞前缀/差值；label 任意字母命中 | 前缀支持有符号数；取消数值 round；`label_key` 规范化全文字并分层匹配 | `test_signed_prefix_and_exact_decimals`、`test_label_text_change_misses` |
| P1-4 | 不可见图元计分；根非 svg | 几何+文本共用绘制可见性（display/visibility/opacity/style；Step5 后扩展 fill/stroke：见下）；根必须 `<svg>` | `test_hidden_geometry...`、`test_paint_visibility_blank_and_hidden_circle` |
| P1-5 | 弧弦/无效 marker 被当 linear 跨距 | linear/aligned 改为测量**零件几何**特征跨距（见 Step5 P0-2），旧家具-only `measure_linear` 已删除；`A` 弧弦不进 segments；marker 回退限制保留 | `test_linear_measures_part_geometry_not_furniture` 等 |
| P1-6 | `<use>` 超深静默截断；`<symbol>` 丢几何 | 链深 ≥8 抛 `SvgParseError`；`<use>` 可实例化 `<symbol>` | `test_symbol_via_use...`、`test_use_at_deep_xml...` |
| P1-7 | K2 静默跳过失败扰动；scale 无逐标注证据 | 施加失败即 `SystemExit`；det 为空失败；scale_change 记录全部 386 条可评标注 before/after/measured + `by_kind`，并断言非 angle 全掉、angle 6/6 保持 | selftest 5/5 |
| P2 | exp002 K4 覆盖、K3 措辞、复跑命令 | K4 覆盖范围写清并收窄；K3-b 改为整张视图平移 2%；复跑命令/依赖/fixtures 入库 | 见下文 Step5 处置与 README |

## Step 5 发现处置

### P0（全部已修）

| # | 发现 | 修复 | 验证 |
|---|---|---|---|
| P0-1 | 不可见文字/几何仍参与计分，空白图可拿满分；隐藏正确圆+可见错误圆假通过 | 新增简化绘制可见性状态 `_paint_states`：`display:none`/`opacity<=0` 屏蔽子树，`visibility/fill/stroke` 继承可覆盖；元素仅当 fill 或 stroke ≠ none/transparent 才算已绘（默认 fill=black、stroke=none）；几何与文本共用；参考侧文本同样过可见性；不解析 `<style>` CSS 记入限制 | `test_paint_visibility_blank_and_hidden_circle`、`test_hidden_geometry...`；空白图 0 命中 0 一致性 |
| P0-2 | linear/aligned 只量尺寸家具不是零件几何 | 改为**零件几何特征跨距**：被评延伸线脚/箭头端点作锚点 → 垂直方向 ≤6 mm 射线（或最近零件几何点）→ 排除家具组后的被评零件几何交点 → 沿标注方向投影差 × 比例；无轮廓/移走/画错宽度即 `no_geom`/`fail_geom`；真值 217/217 linear + 2/2 aligned 通过；K3-b 改为整视图平移（几何+家具+文字一起）2%；exp002 K4 也改量零件几何 | K1 真值全过；`test_linear_measures_part_geometry_not_furniture`、`test_geometry_linear_fails_when_outline_missing`；exp002 73/73 |
| P0-3 | 并列报告未绑定被评 SVG 身份 | 同 codex P0-1：`baseline-outputs.json` + 逐件 SHA-256 校验 + `baseline_binding` | 120/120 verified |

### P1（全部已修或登记）

| # | 发现 | 处置 | 验证 |
|---|---|---|---|
| P1-1 | linear 候选混箭头/弧弦/中间顶点 | 旧 furniture-only `measure_linear` 已删除；linear/aligned 走零件几何测量，不依赖箭头候选/弧弦 | 同上；无旧 helper 测试残留 |
| P1-2 | 四字段丢单位、丢无数字前缀、数字归一化、2×R2 分词 | canon 新增单位小词表（mm/cm/m/µm/um/in/inch/deg/°；未知限定词忽略）；独立前缀保留且可接有符号数；取消 round；计数前缀 `2×`/`2X` 记 `COUNT:nX` token；`2×R2 == 2X R2 != R2`；`R FULL != FULL`；`20 mm != 20 cm` | `test_units_prefixes_and_count_tokens_are_compared` 等 8 例 |
| P1-3 | 数值定位非一对一/裸下标 | codex 修复后复查：全局一对一、缺槽 `no_value`、不借末数；count prefix 不再占数值槽 | `test_one_moved_text...`、`test_missing_declared_slot...` |
| P1-4 | label 用四字段比对 | `label_key` 分层匹配（全文字规范化；尺寸归属优先） | `test_label_text_change_misses` 等 |
| P1-5 | 参考侧不继承祖先 font-size/text-anchor | `reference_annotations` 增加祖先属性继承（`_inherited_text_attr`），与被评 `parse_texts` 同口径；两侧都支持祖先继承 | `test_reference_inherits_ancestor_text_style` |
| P1-6 | N/A 把数字与 meta 不符误判无数字文本 | 仅当参考文字**完全没有数字 token** 才 N/A；有数字但不匹配 meta 声明值 → `ValueError` 大声报参考错误 | `test_reference_value_mismatch_is_a_loud_error_not_na` |
| P1-7 | preserveAspectRatio/逗号 viewBox/无 viewBox 默认 1024 | 接受逗号 viewBox；非默认 PAR 拒绝；无 viewBox 用根 width/height（px/无单位），缺省 SVG 300×150 | `test_no_viewbox_uses_root_viewport_or_svg_default` 等 |
| P1-8 | `<use>` symbol/超深链 | 已由 codex 处置覆盖；use 链深/环抛 `SvgParseError`；symbol 实例化 | 同 codex P1-6 |
| P1-9 | 非等比 transform 把椭圆当圆 | 仅相似变换（旋转/反射/等比缩放）构成圆候选；非相似下 circle/ellipse/arc/curve 不进圆候选（保守 `no_geom`） | `test_nonuniform_transform_does_not_treat_ellipse_as_circle` |
| P1-10 | K2 静默跳过失败扰动；scale 无逐标注证据 | 扰动失败退出；scale_change `detections` 记全部 386 条可评标注 before/after/measured；by_kind 按 kind；断言非 angle 全掉、angle 保持 | selftest 5/5；`detections` 386 条 |
| P1-11 | 复跑链缺依赖、K4 输入在 ignored `_tmp`、无生成命令/输入哈希 | exp002 fixtures 入库 `fixtures/exp002_synth/`（20 文件，152 KB）；README 复跑记录列完整依赖（numpy/scipy/pyarrow/pillow/cairosvg）、三条命令、测试命令、生成器命令、fixtures 哈希；`exp002_check.json` 每件 JSON/SVG SHA-256 | 新增目录已入库；exp002 用入库 fixtures 73/73 |

### P2（处置/登记）

| # | 发现 | 处置 |
|---|---|---|
| P2-1 | exp002 diameter 的 p1 计算未用；删引线/箭头/文字仍可通过 K4 | 已用 `p1` 校验 JSON 引线尖端落在声明圆边界上；README 明确 K4 不检查 SVG 标注文字/引线是否画出（由 DraftForge 命中指标覆盖） |
| P2-2 | `<use>` 实例化文本未展开 | 登记到 README 限制（`<use>` 几何已展开，文本不展开） |
| P2-3 | `VALUE_MATCH_REL` 含未文档化 `1e-6` 绝对下限 | 提为 `VALUE_MATCH_ABS=1e-6` 并写入 `FROZEN_RULES`（`value_match_rule` 文本 + 常量），README 明确公式 |

## 修复后读数（工作树）

- K1 真值：123 件、393/393 命中、label 59/59、可评一致性 389/389（N/A 4：3 no-digit radius + 1 broken linear）。
- K2：change_digit 命中 1→0.710256 / 一致性 1→0.707254；move_text 1→0.710256 / 1.0；
  swap_prefix 1→0.830769 / 1.0；delete_dimension 1→0.710256 / 0.707254；
  scale_change 1.0 / 0.015544（6 个 angle 保持）。
- K3：F1 高/尺寸错 `conrod-2800076-d1__top` line F1=1.0，命中 0，一致性 0；F1 低/尺寸全对
  `shaft-800114-d1__section_A` line F1=0.342468，命中 1.0，一致性 1.0（整视图平移 2%）。
- K4：exp002 10 件 / 73 条全过（linear 60 / diameter 13）。
- 基线 L1：命中 291/293（0.993174），一致性 200/290（0.689655；pass 200 / fail_geom 63 / no_geom 25 /
  no_text 2 / na 3）；label 54/55；exp003 line F1 0.863329、dim_numeric_recall 0.97561、exact 0.978947。
- 基线 L2：命中 96/97（0.989691），一致性 64/96（0.666667；pass 64 / fail_geom 23 / no_geom 8 /
  no_text 1 / na 1）；label 4/4；exp003 line F1 0.907642、dim_numeric_recall 0.997356、exact 0.996101。
- 单测 73 项通过；#32 四套测试（fetch 13 / make_subset 26 / score 35 / vector_metrics 68）通过。
- 基线一致性较第 1 轮前下降（L1 234→200，L2 74→64）：原因是 linear 改为量零件几何后，部分 #32 生成图
  的零件轮廓为空或与标注尺寸不符（例如 outline 组为空），不再靠尺寸家具假通过。
