# issue #34 · 双谱系评审第 1 轮响应（2026-12-20）

评审对象：分支 `h009-tool-calibration` 的 `0d99119`（`origin/main...HEAD` 全量 diff）。
两条谱系：codex / `gpt-6.2-sol`（`issue34-round1-gpt-6.2-sol.md`）与
opencode / `stepfun-step-plan/step-5`（`issue34-round1-stepfun-step5.md`）。

**轮次**：第 1 轮（预算 ≤2 轮）。两谱系共报 P0×3 / P1×3 / P2×8（含重叠）。全部 P0/P1/P2 已修；
修复提交 `9586c9d`（GPT 谱系）与 `6abdfd0`（StepFun 谱系 + 文档/计数）。本轮未触发退出条件之外的状态；
剩余 1 轮预算，送第 2 轮复审（只审本轮 diff 与已标记问题）。

## P0（全部已修，来源：codex）

| # | 发现 | 修复 | 验证 |
|---|---|---|---|
| P0-1 | `_process` 用「有选中子节点」决定容器/图元取舍：带 `<title>` 子节点的 `path.dim` 在几何模式仍被评；带外命名空间元数据子节点的 `path.visible` 反被丢掉；计数与评结果不一致 | 重写 `_process`：把 `CONTAINER_TAGS`（`svg/g/a/switch`）与绘制图元分开——绘制图元（`path/line/use/text/image/...`）按**自身有效层**计数一次并取舍，不受元数据/外命名空间子节点影响；容器只用以承接子节点；被丢弃子节点的 `tail` 合并回前一个保留兄弟或父 `.text` | `test_drawing_element_keeps_own_layer_with_metadata_children`（两个方向）、`test_mixed_text_content_survives_container_filter`、`test_mixed_text_with_excluded_tspan_keeps_tails` |
| P0-2 | 默认命名空间序列化把 SVG 命名空间属性折叠成无命名空间（`s:display` → `display`），改变语义；同名时输出重复属性/不可解析 | 弃用 `ET.register_namespace`：`_serialize` 改本地前缀映射（扫描用到的 URI → 分配默认/`svg`/`xlink`/`ns0…` → 把 tag/attr 改写为纯 QName 并声明 xmlns → `ET.tostring` 只做转义）；存在 SVG 命名空间属性时 SVG 元素用 `svg:` 前缀，属性不折叠 | `test_prefixed_svg_namespace_attributes_keep_their_namespace`（全图/几何 segments 相等、往返解析、同名 `display` + `s:display` 并存）；`test_serialization_leaves_et_namespace_map_untouched`、`test_foreign_registration_does_not_change_filtered_sha`、`test_concurrent_external_namespace_registration_is_isolated` |
| P0-3 | `svg_png_line_f1` 对 `width=1200 height=600 viewBox="0 0 600 600"` 给出 F1=0.0：eval_render 按 viewBox 映射到方形，PNG 按视口留边，两侧不同构（且满足旧文档前置条件） | `eval_mask._check_svg_viewport`：根 width/height 为绝对同单位且视口不为方形时，要求视口宽高比 = viewBox 宽高比（误差 1%），否则抛 `ValueError`；square viewport（如 512×512 viewBox 600×600）仍允许并实测 F1=1.0；README §5/docstring 增该前置条件 | `test_viewport_viewbox_aspect_mismatch_is_rejected`、`test_square_viewport_matches_native_png` |

## P1（全部已修）

| # | 发现（来源） | 修复 | 验证 |
|---|---|---|---|
| P1-1（codex） | 选中的 `<use>` 引用未分层/被排除层目标时目标被丢，静默少线 | `_filter_document` 两遍：先过滤，再收集过滤后树中 `href="#id"` / `url(#id)` 引用；缺失目标从源树拷贝进追加的非渲染 `<defs>`（不直接当渲染几何评；递归补全引用）；不改变层计数 | `test_selected_use_keeps_its_unlayered_target_in_defs`（几何层 2 段且 `<defs>` 含 edge） |
| P1-2（codex） | 全局 `ET._namespace_map` 快照/恢复法挡不住同进程外部线程注册（会丢注册/影响 SHA） | 见 P0-2：彻底改为本地前缀映射序列化，不读写全局表、无锁；输出不依赖外部注册 | `test_concurrent_external_namespace_registration_is_isolated`（20 次并发注册下输出逐字节稳定，全局表恢复） |
| P1-3（codex） | README 把 `234−70=164` 归因给「标注家具」，与分层读数（标注 15、图框 30、构造 11、跨层交互 108）矛盾 | 改为「全图 vs 几何层切换模式净减 164 条」并说明组成，不再归因给标注家具单层 | README §3.1 核对（StepFun P2-5 同项一并修复） |

## P2（全部已修）

| # | 发现（来源） | 修复 | 验证 |
|---|---|---|---|
| P2-1（codex） | 400 层限制与文档不一致：full 405 层可评但 `element_layers=null` | 统一契约：full 也在评测前跑 `_process` 深度检查，>400 层返回 `xml_too_deep` 报告（layer 带 `parse_error`）；`defs` 等 KEEP 子树也用迭代 `_check_subtree_depth` 检查（1000 层 `<defs>` → `xml_too_deep`/`ValueError`）；`select_layer` 捕获 `RecursionError` 转 `ValueError` | 扩展 `test_deep_nesting_is_not_evaluable_not_recursion_error` + `test_deep_defs_and_full_depth_contract` |
| P2-2（codex） | `svg_png_line_f1` 畸形 SVG 抛 `ParseError` 而非文档所说 `ValueError` | `_render_svg_mask` 包装 SVG 解析/渲染异常为 `ValueError`（CLI 同样 `eval_mask: ...`） | `test_malformed_svg_api_raises_value_error` |
| P2-1（StepFun） | 混合文本仍损坏：`<text>A<tspan text>B</tspan>C<tspan visible>D</tspan>E</text>` annotation 过滤丢 "E"；选中 `<text>` 子节点全被排除时曾被丢 | 见 P0-1：绘制图元按自身层保留；被丢弃子节点 `tail` 合并到前一个保留子节点 tail 或父 `.text` | `test_mixed_text_with_excluded_tspan_keeps_tails`（itertext == "ABCE"） |
| P2-2（StepFun） | 深度保护在 full 与 KEEP 子树不一致 | 同 P2-1（codex），已统一并加 1000 层 `<defs>` 测试 | 同上 |
| P2-3（StepFun） | 命名空间锁无法隔离外部 ET 调用 | 同 P0-2/P1-2（本地序列化，无全局锁） | 并发测试 |
| P2-4（StepFun） | `svg_png_line_f1` 错误契约 | 同 P2-2（codex） | API 单测 |
| P2-5（StepFun） | 164 归因错误 | 同 P1-3（codex） | README §3.1 |
| P2-6（StepFun） | `tol=1e9` 仍可真空满分；只校验了 NaN/Inf/负 | `MAX_TOL_FRAC=0.05`：`tol ∈ [0, 0.05×size]`（默认 512 时 ≤25.6px），超限 `ValueError`；README §1.2 同步 | `test_invalid_size_raises`（tol=100 拒绝） |

## 修复后验证

- 单测：既有 **68 + 35 + 20**；新增 `test_eval_structure_layers.py` **35** 项、`test_eval_mask.py` **21** 项，全过。
- exp002 回归：`Exp002RegressionTest` 10/10 逐件 `n_issues`/`by_type` 与 `results_validate.json` 全等（全图 234 / 几何层 70 / 标注层 15）。
- 冻结文件 SHA 零变化（同上轮清单）。
- 本轮新增/修改：`scripts/eval_structure_layers.py`、`scripts/eval_mask.py`、`scripts/test_eval_structure_layers.py`、`scripts/test_eval_mask.py`、`docs/experiments/exp005-layer-eval/README.md`、`docs/experiments/README.md`、`research/h009-dimensioned-svg/implementation-notes.md`。
