# issue #34 · 双谱系评审第 2 轮响应（2026-12-20，轮次预算用尽）

评审对象：`0d99119..dc201d9`（第 1 轮修复后的 diff）。两条谱系：codex / `gpt-6.2-sol`
（`issue34-round2-gpt-6.2-sol.md`）与 opencode / `stepfun-step-plan/step-5`
（`issue34-round2-stepfun-step5.md`）。StepFun 的复审以 `dc201d9` 为基准（期间主会话推进到 `d024fec`），
两谱系发现均在 `d024fec` 与本提交中处理。

**退出条件**：开工前定 ≤2 轮预算，本轮为第 2 轮（用满）。两谱系本轮共报 P0×0 / P1×4 / P2×8 / P3×1（含重叠），
全部已修；按预算未送第 3 轮，登记为评审限制。修复后无已知 P0/P1/P2 遗留。

## P1（全部已修）

| # | 发现（来源） | 修复 | 验证 |
|---|---|---|---|
| P1-1 | `_check_svg_viewport` 只比较同单位字符串：`1200px`/`600`、`12.5in`/`600px`、`1.2e3`/`600` 绕过，宽高比不同构仍静默给 F1=0.0（codex + StepFun） | 按 CSS 绝对单位换算像素（px/in/cm/mm/pt/pc/q，96dpi）后比较视口与 viewBox 宽高比；尺寸解析支持指数记法（`1.2e3`）与正负号；百分比/未知单位仍不静态判断；不同构抛 `ValueError` | `test_viewport_viewbox_aspect_mismatch_mixed_units`（`1200px/600`、`12.5in/600px`、`1.2e3/600`） |
| P1-2 | 引用补全以「过滤树里还有这个 id」判完整：部分保留目标（如 `shape` 只剩 visible 行）与只剩 `<title>` 元数据的目标（`edge`）仍漏线（codex + StepFun） | 重写 `_attach_referenced_targets`：保留引用按**原始文档**解析；不在完整保留的 KEEP_TAGS 定义子树内的目标，复制原始子树进追加 `<defs>`，副本内 id 重映射为唯一 `__usvgref_N` 并重写副本内引用；过滤树中引用改指向副本；已映射的祖先/后代共享同一副本 | `test_selected_use_partially_kept_target_uses_original_subtree`（3 段）、`test_reference_target_with_only_metadata_kept_expands_full_original`（1 段）、`test_selected_use_keeps_its_unlayered_target_in_defs` |

## P2（全部已修）

| # | 发现（来源） | 修复 | 验证 |
|---|---|---|---|
| P2-1 | `png_to_mask` 内部调用带默认 `tol=2.0` 的校验，`size=16` 等小尺寸被无关的 tol 上限误拒（codex + StepFun） | `_validate_render_args(size, ink_threshold, tol=None)`：`tol` 仅在 F1 入口（`_masks`/`svg_png_line_f1`）校验；`png_to_mask` 不校验 tol | `test_small_size_mask_does_not_validate_default_tol`（`size=16`、`tol=0`） |
| P2-2 | 深度契约仍因模式/节点而异：`<text>` 内嵌 405 层 `<tspan>` 在 full/geometry 可评；`select_layer(..., "full")` 直接返回超深原文（codex + StepFun） | 在 `_filter_document` / full 分支 / `select_layer("full")` 的模式分流**之前**对整棵源树做迭代 `_check_subtree_depth(root, 0)`（含外命名空间与图元子树）；`select_layer` 三分支超深均抛 `ValueError`，`evaluate_svg` 三模式均返回 `xml_too_deep` | `test_deep_tspan_is_depth_checked_in_every_mode`、`test_deep_defs_and_full_depth_contract`、`test_deep_nesting_is_not_evaluable_not_recursion_error` |
| P2-3 | 引用闭包用 set 迭代 + 未登记复制子树内 ids → 祖先/后代同时被引用时出现重复 `id="edge"`，`PYTHONHASHSEED=1/2` 输出哈希不同（codex + StepFun） | 引用按过滤树文档顺序入队、seen 去重；复制时一次性把子树全部 ids 登记进 mapping/used_ids；同一 old id 只分配一个 `__usvgref_N`；输出顺序确定 | `test_reference_copies_have_unique_ids_and_deterministic_hash`（id 唯一 + 子进程 `PYTHONHASHSEED=1/2` 同哈希） |
| P2-4 | 默认 SVG 命名空间捕获无命名空间后代：`<defs><data xmlns=""/></defs>` 往返后 `data` 变成 SVG 命名空间（codex + StepFun） | `_serialize` 扫描发现树中存在无命名空间元素（或 SVG 命名空间属性）时，SVG 元素改用显式 `svg:` 前缀，无命名空间元素保持无命名空间 | `test_plain_namespace_element_keeps_no_namespace`（往返 QName 断言） |
| P3-1 | README §3.2 引用补全说明仍与 §1.1 / 代码冲突（codex + StepFun） | 同步 §3.2 为「引用目标按原始文档复制进 `<defs>` 并重映射 id」及祖先 transform/style 边界说明 | 文档核对 |

## 第 1 轮已核实项（StepFun 复核）

- 第 1 轮图元/元数据取舍、混合文本 tail、带前缀 SVG 命名空间属性、并发命名空间注册隔离、超大 tol 拒绝、畸形 SVG `ValueError`、164 条净差归因均已核实修复。
- 冻结文件 diff 为空，SHA 与 README §7 一致。

## 修复后验证

- 单测：既有 **68 + 35 + 20**；新增 `test_eval_structure_layers.py` **40** 项、`test_eval_mask.py` **23** 项，全过。
- exp002 回归：10/10 逐件 `n_issues`/`by_type` 与 `results_validate.json` 全等（全图 234 / 几何层 70 / 标注层 15）。
- 干净 `git archive HEAD` 下 68+35+20+40+23 全过。
- 冻结文件 SHA 零变化；同图 SVG/PNG 对 F1 读数不变。
