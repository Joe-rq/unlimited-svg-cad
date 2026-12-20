# pr-ready 三视角审查响应（2026-12-20，TAG=34）

审查对象：分支 `h009-tool-calibration`（`9baa2a2` 工作树 + 审计前四提交 `93eb12e` / `d66bfc1` / `e80ca7f` / `9baa2a2`）。
三视角证据：`.claude/notes/pr-ready/{sibling,concurrency,boundary}-34.md`（不入库），`simplify.md`（四角度清理，已落 `d66bfc1`）。

## 处置汇总

| 视角 | P0 | P1 | P2 | P3 | 处置 |
|---|---:|---:|---:|---:|---|
| sibling | 0 | 0 | 5 | 10 | P2 全部已修（文档同义词表、§8 计数、旧灰 pad/disc 数字对账、CLI `--eval-size`/`--out`）；P3 修 9 / 保留 1（`.venv/bin/python` 与既有 eval 测试一致，README 注明依赖） |
| concurrency | 0 | 0 | 3 | 5 | P2 全部已修（命名空间表隔离 + 锁、`MAX_LAYER_DEPTH`+`RecursionError` 兜底、像素/尺寸上限）；P3 修 4 / 登记 1（批处理内存同 `eval_structure`） |
| boundary | 0 | 2 | 4 | 6 | P1/P2 全部已修（defs 外定义容器保留、掩码前置条件文档+单测、`ink_threshold=0`/`tol` 校验、外命名空间忽略、层优先级与 `data-kind` 作用域、名义框措辞）；P3 修 5 / 流程 1 |

失败基线（审计期间自身发现并修）：`e80ca7f` 混合文本丢失（`<text>A<tspan>B</tspan>C</text>`）、`9baa2a2` 边界加固。修复后全量：既有 68+35+20 + 新增 **29+18** 全过；exp002 回归 234/70/15 逐件一致；冻结文件 SHA 零变化。

## P1（全部已修）

| 来源 | 发现 | 修复 | 验证 |
|---|---|---|---|
| boundary P1-1 | 层模式丢掉 `<defs>` 外的 `<symbol>/<marker>/<clipPath>` 等定义，`<use>` 悬空、geometry 与 full 结论不同 | `KEEP_TAGS` 扩为 `style/defs/title/desc/metadata + symbol/clipPath/mask/pattern/filter/marker/linearGradient/radialGradient`（对齐 `eval_vector_metrics.DEF_CONTAINER_TAGS`）；子树原样保留、不计层 | `test_symbols_and_markers_outside_defs_are_preserved`（full 与 geometry summary 相等）；`test_use_targets_in_defs_stay_resolvable` |
| boundary P1-2 | 「同图 SVG/PNG F1 ≥ 0.95」盲区不完整：无 viewBox/无绝对宽高、低分辨率 PNG、viewBox 越界均跌破 0.95，文档仍像无条件成立 | `svg_png_line_f1` docstring 与 README §5 增「盲区 / 前置条件」五条（viewBox 或绝对 px 宽高、PNG 短边建议 ≥300px 及 0.9689/0.8735/0.4687 实测、内容须在 viewBox 内、preserveAspectRatio 限 xMidYMid meet、掩码小图名义框/滤波溢散）；加无 viewBox 反例单测 | `test_no_viewbox_no_absolute_size_is_a_known_limit`（F1 < 0.95 锁定已知边界） |

## P2（全部已修）

| 来源 | 发现 | 修复 | 验证 |
|---|---|---|---|
| sibling P2-1 / boundary P2-4 | README §2 表与 `LAYER_ALIASES` 不同步（代码多 29 个同义词）；优先级 / 多 token 冲突 / `data-kind` 作用域未文档化；`data-kind` 对任意元素与空值生效 | README §2 加完整同义词清单 + 优先级（非空 `data-kind` 的 `<g>` > class 顺序 > id）+ 与 #33 家具口径/`h009_score` id 正则不可互换说明；代码把 `data-kind` 限制到非空 `<g>`；docstring 同步 | `test_layer_priority_and_data_kind_scope`（id/class 冲突、class token 顺序、`<path data-kind>` 不参与、空 `data-kind`、`<g data-kind>`） |
| sibling P2-2 / boundary P3-1 | README §8 复跑注释仍写 `# 22` / `# 16` | 改为 `# 29` / `# 18`（含依赖说明） | 实测 29 / 18 |
| sibling P2-3 | 旧灰 pad 掩码路径（`deploy_bestofn.input_mask` 等冻结脚本）未登记，README 未说「统一」仅指新口径 | README §5 增「旧灰 pad 路径未迁移（冻结豁免）」；implementation-notes #32 注与 #34 事实同步 | 文档核对 |
| sibling P2-4 | 旧 `draftforge_families.png_mask`（PIL、PNG thr=230）与 exp005 disc 10 行数字（0.974/0.937 vs 0.9607/0.9844）未对账 | README §5 增「数字对账」段说明阈值/重采样差异与旧文件只读豁免 | 文档核对 |
| sibling P2-5 | CLI `--size` 与 `eval_render` 的 `--eval-size` 不一致；`--out` 时还打印整段 JSON | `--eval-size` 为主参数，保留 `--size` 别名；`--out` 时打印一行摘要 + 路径，无 `--out` 打印完整 JSON（`allow_nan=False`） | CLI 实测 |
| concurrency P2-1 | `ET.register_namespace` 持久改进程全局表、外部注册改变过滤 sha | `_serialize` 加模块锁：快照 → 仅留 `xml` + 默认 SVG + `xlink` → 序列化 → `finally` 恢复；外来前缀规整 `ns0…` | `test_serialization_leaves_et_namespace_map_untouched`、`test_foreign_registration_does_not_change_filtered_sha` |
| concurrency P2-2 | 1000 层嵌套触发未捕获 `RecursionError`，CLI 整批中止 | `MAX_LAYER_DEPTH=400` + `_TooDeep`/`RecursionError` 捕获 → `not_evaluable: xml_too_deep` 报告；`select_layer` 抛 `ValueError` | `test_deep_nesting_is_not_evaluable_not_recursion_error` |
| concurrency P2-3 | `png_to_mask` 无像素/尺寸上限（小 PNG 解压成百 MB、`--size` 无上界） | `MAX_PIXELS=25_000_000`、`MAX_SIZE=4096`、`ink_threshold∈[1,255]`、`tol` 有限 ≥0；嵌入/解码前校验（含 PIL Image）；坏图/非图像/转码失败 `ValueError` | `test_invalid_size_raises`、`test_pixel_cap_and_bad_image_bytes` |
| boundary P2-1 | `ink_threshold=0` 真空 F1=1.0；`--tol nan` 输出 NaN 非法 JSON；超大 tol 恒 1.0 | 阈值下界改 1；`_validate_render_args` 校验 tol `math.isfinite && >=0`；`json.dumps(allow_nan=False)` | 同上单测 + CLI |
| boundary P2-2 | `letterbox_placement` 声称与 cairosvg 同构，小图/极端宽高比偏差大（双线性溢散、亚像素消失） | docstring/README 改称「名义整数框（大图近似）」，盲区列实测小图行为与短边 <80px 不用本口径 | 文档核对，既有 ±2 容差测试保持 |
| boundary P2-3 | 外命名空间元素（inkscape/sodipodi）被计数/保留，与评测器命名空间语义不一致 | `_process` 遇 `_svg_tag(el) is None` 按评测器语义整体忽略（不计层、不进过滤输出） | `test_foreign_namespace_elements_are_ignored` |

## P3（已修 / 登记）

- sibling P3-1：README §1.1 写明 `usvg-structure-v1` 加字段扩展（单图多 `layer`、批量多 `mode`）。
- sibling P3-2：wrapper 措辞改为「保留原容器标签与全部属性（通常是 `<g>`）」。
- sibling P3-3 / boundary P3-2：cairosvg 行号改 `surface.py:183-272`、`helpers.py:100-154`（README + implementation-notes）。
- sibling P3-4/P3-5：README §2 增「与 #33 家具口径不可互换」「不靠 `d_…/r_…` id 正则」。
- sibling P3-6：保持 `.venv/bin/python` 复跑命令（与 `test_eval_structure.py` / `test_svg_to_dxf.py` 一致），README 注明依赖。
- sibling P3-7：exp004 README 行改称「冻结时版本 SHA-256」（非 git blob）。
- sibling P3-10：§3.2 exp002 口径写明合成图 `outline+hidden` / 真实图 `geometry`。
- boundary P3-3：容器只在有保留子节点时输出（空壳裁掉）；README 登记「被排除层内的 KEEP 定义容器会连同原容器输出」。
- boundary P3-4：`Image.DecompressionBombError` 纳入捕获；CLI 统一 `eval_mask: ...` 退出 1；README 写明。
- boundary P3-5：full 畸形输入 `layer.parse_error` 与 `report["parse_error"]` 同步；README 定义 `selected_layers` 取值。
- boundary P3-6 / sibling P3-8：`.claude/notes/pr-ready/diff-34.patch` 已重生成；`review/issue34-*` 由后续双谱系评审落盘。
- sibling P3-9：`state/board.md` / `log/status.md` / `state/changelog.md` 于交付提交更新（#34/exp005）。
- concurrency P3-1：`<style>/<defs>/...` 子树不计入 `element_layers` 已写进 README/docstring。
- concurrency P3-2：两 CLI `--out` 改原子写（tmp + `os.replace`）。
- concurrency P3-3：输入转码失败统一 `ValueError`；非常规 PIL mode 转 RGB。
- concurrency P3-4：测试 `with Image.open`；annotation 计数按 name dict 断言。
- concurrency P3-5：批量 CLI 内存同 `eval_structure.py`，README §9 登记。

## 修复后验证

- 单测：`test_eval_structure_layers.py` **29** 项、`test_eval_mask.py` **18** 项；既有 `test_vector_metrics.py` 68、`test_eval_structure.py` 35、`test_svg_to_dxf.py` 20 全过。
- exp002 回归：10/10 逐件全图/几何层 `n_issues` + `by_type` 与 `results_validate.json` 全等；合计 234 / 70 / 标注层 15。
- 冻结文件 SHA 与开工前一致（`eval_structure.py` `d6fe16…`、`eval_render.py` `739460…`、`eval_vector_metrics.py` `076c9e…`、`h009_dim_metrics.py` `12ccdc…`、fixtures `aa789e…`、`hypothesis.md` `2ddbaa…`、`results_validate.json` `b30721…`）。
- 掩码同图 F1（默认 512/2.0/200）不变：exp002 fixtures 10/10 ≥ 0.9898；DraftForge 冻结子集 123/123 ≥ 0.9595。
