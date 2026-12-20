# pr-ready 三视角审查响应（2026-12-20，TAG=33）

审查对象：分支 `h009-dim-metrics`（`dc6bff4` 工作树 + 并发中的修复）。三视角证据：
`.claude/notes/pr-ready/{sibling,concurrency,boundary}-33.md`（不入库），`simplify.md`（四角度清理，已落 `dc6bff4`）。

## 处置汇总

| 视角 | P1 | P2 | 处置 |
|---|---|---|---|
| sibling | 2 | 12 | P1 全部已修（`_display_path` 相对化；K2 扰动门禁退出）；P2 修 9、豁免/后续 3 |
| concurrency | 2 | 7 | P1 全部已修（K2 退出；K1 锁 123/393/389/4 计数）；P2 全部处理（含预算/哈希/原子写/scipy 必需/隐藏文本） |
| boundary | 2 | 22 | P1 全部已修（use 深度分离；路径非有限数）；P2 修 17、登记限制 5 |

失败基线：审查期间工作树并发改动所致（sibling P1 已修未提交、boundary P1 #1 的 `<use>` 深度共用）；修复后
单测 **56 项全过**，selftest / scores / exp002 数值与 `dc6bff4` 逐字段一致（40 → 56 测试，新增 16 项回归）。

## P1（全部已修）

| 来源 | 发现 | 修复 | 验证 |
|---|---|---|---|
| sibling P1-1 | `baseline_scores` 默认绝对路径入 scores.json | `_display_path()`（仓内相对、仓外基名）用于 `gen_dir` 与 `baseline_scores` | 实测报告无 `/Users/`、`qrq` |
| sibling P1-2 / concurrency P1-1 | K2 扰动 `passed=False` 不退出、照写 JSON | `_gate_perturbations()`：五类键齐全且全 `passed` 否则 `SystemExit`；盲区例同理 | `test_perturbation_gate_is_loud` |
| concurrency P1-2 | K1 只查自洽、不锁分母；未知 `data-kind` 静默丢弃 | `FROZEN_TRUTH={n_items:123,n_dims:393,...,consistency_applicable:389,consistency_na:4}` 逐项断言；未知 kind `SystemExit` | selftest 真值断言；`ConstantsTests` |
| boundary P1-1 | `<use>` 与 XML 嵌套共用 depth，≥8 层静默丢几何 | `walk(..., depth, use_depth)` 分离；`use_depth < MAX_USE_DEPTH`；XML `depth ≤ MAX_DEPTH` | `test_use_at_deep_xml_nesting_still_resolves`、`test_use_fan_hits_budget` |
| boundary P1-2 | 路径 `1e999` → inf → `math domain error` 崩批 | `tokenize_path` 数值走 `_flt`（非有限/非法抛 `SvgParseError`） | `test_non_finite_path_arc_is_svg_parse_error`、`test_non_finite_path_in_output_is_parse_error` |

## P2 处理（已修）

- **畸形输入 / 资源防护**：`SvgParseError` 边界；`parse_tr` 校验参数个数/未知变换；`canvas_root`/`svg_viewbox`
  校验正尺寸与有限数；`_flt` 校验非有限属性；walk 深度/节点/段/点/文本预算（200 / 10,000 / 5,000 / 50,000 / 1,000）；
  `<use>` 链深 ≤8 + 节点预算；`parse_texts` 跳过 `defs/marker/pattern/clipPath/mask/symbol` 与
  `display:none / visibility:hidden / opacity:0`（含 style 属性）；`score_item_dimensions` 只捕
  `ET.ParseError / SvgParseError / RecursionError / OverflowError`，不再吞内部 ValueError；`mode_score` 只把
  缺输出（`FileNotFoundError`）当缺失，其它 IO/解码错误大声退出。
- **完整性**：`read_target` 逐件校验 `target_sha256`；`load_metas` 校验分片 `bytes`/`sha256` 并 `iter_batches`
  分批读取；`mode_exp002` 锁 10 件 / 73 条 / linear 60 / diameter 13 组成，跳过非 `exp002-synth-v1` JSON，
  缺 SVG 明确报错；exp002 `mm` 改用 `max(vw, vh)`（portrait 不再错），scale 校验正有限。
- **输出安全/幂等**：`_write_json_atomic`（先序列化，再 tmp + fsync + `os.replace`；失败不清空旧文件）；
  `simplify`/pr-ready 修掉 `annotated_value` 变量覆盖与 `idx` 越界（回落取最后一个数）。
- **确定性**：`match_texts` 缺 scipy 直接 `SystemExit`（去掉静默贪心降级，匹配恒为最小距离二分图）；
  hits 按维度 / label 分层各自一对一匹配，防 label 抢维度文字。
- **定义/实现一致**：`FROZEN_RULES` 由常量插值；文本估计常量 `TEXT_CHAR_W=0.58` / `TEXT_CENTER_Y=0.35`；
  `VALUE_MATCH_REL=1e-4`（实测 390 条仅 3 条无数字文本例外）；参考标注只取 `<g id="view-…">` 内，
  两侧文字估计统一缺省 16；负号数值与紧邻配合公差（`6H7`）可解析；`S` 命令端点取 `a[2],a[3]`；
  `_format_like` 四舍五入改 half-up；`perturb_geometry_only` 默认 `frac=GEOMETRY_SHIFT_FRAC`。
  README 增补「实现参数（启发式，非判据）」、解析预算、`no_value`、angle 20 mm 探针 / transform / tspan
  限制、`consistency_na_ids` 登记（文档不再抄测试行标注文字）。
- **测试**：40 → 56 项：畸形 transform/viewBox/深度/`use` 扇形/非有限路径、嵌套 use、defs/隐藏文本、
  target 哈希、扰动门禁、原子写、多行标注全行、不可渲染清零、钝角、portrait exp002、S/T、常量。

## 登记不修 / 限制（随冻结文档）

- 变换覆盖：嵌套 `<svg>` 的 x/y/viewBox、`<symbol>` viewBox、`<use>` 引用被变换 defs 祖先的丢失、非均匀缩放
  半径近似、`skewX/skewY` 与百分比坐标拒绝——冻结数据不涉及，README 限制登记。
- `<text>` 祖先 `<g transform>` 与 `<tspan>` 多行不展开；参考/被评旋转文字仅认自身 transform（冻结目标 18 处
  旋转与基线输出 18 处均自带 rotate）。
- angle 邻近探针只取顶点与两射线 20 mm 处（≤4 mm），短段/远段可能 `no_geom`；已在 README 实现参数写明。
- `polyline_circle_cands` 去重 / `measure_linear` 成对匹配的 O(k²) 在预算内保留（实测最大 1,076 段）；
  `canon_fields` 长文本切片 O(n²) 保留（标注文本极短）。
- `_display_path` 与 `h009_score.py` / `h009_make_subset.py` 同名实现保留（后者仓外返回绝对路径，语义不同）；
  exp002 旧 README 的九种 kind 列表为历史记录，不改（P2-12 豁免）。
- 后续在冻结/结果提交处理：README 复跑命令、`docs/experiments/README.md`、board/status/changelog、
  `implementation-notes.md` Deviations、冻结单独 commit + 收据（sibling P2-7/P2-8/P2-10）。
