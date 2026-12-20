建议修复 P0 和 P1 后再合并。已核对 `0d99119` 相对 `8aa4327` 的差异，所有指定冻结文件均未变化。exp002 十件逐件回归通过，全图 234 条、几何层 70 条。默认参数下，exp002 同图 F1 最低 0.9898，DraftForge 123 对最低 0.9595。

### P0

- [scripts/eval_structure_layers.py:167](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/eval_structure_layers.py:167) 描述子节点会反转图元的取舍。仅含 `<path class="dim" d="M10 10H110"><title>dimension</title></path>` 的 SVG 在几何模式下仍评出 1 条线段，分层计数却全为 0。反过来，`class="visible"` 的路径如果只有一个外命名空间元数据子节点，就会被整个丢掉。应按图元自身的有效层决定取舍和计数，再处理附属节点。补测这两个方向。
- [scripts/eval_structure_layers.py:217](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/eval_structure_layers.py:217) 把 SVG 注册为默认命名空间会改变带前缀属性的含义。声明 `xmlns:s="http://www.w3.org/2000/svg"` 后，选中的 `<path s:display="none" .../>` 会被序列化为 `<path display="none" .../>`，实测全图有 1 条线段，几何层变成 0。同时存在 `display="inline"` 时，过滤输出还会因重复属性而无法解析。应保留属性的展开名，补测往返解析和评估结果。
- [scripts/eval_mask.py:164](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/eval_mask.py:164) PNG 按原生视口比例留边，冻结的 SVG 路径可按不同的 `viewBox` 比例映射。用 `width="1200" height="600" viewBox="0 0 600 600"`，在内部画一个 `x=y=40`、宽高为 `520` 的黑框，再用 CairoSVG 原生渲染 PNG。实测默认 F1 为 **0.0**，且满足 [README 所列前置条件](/Users/qrq/AI/code/02-work/unlimited-svg-cad/docs/experiments/exp005-layer-eval/README.md:133)。应让两侧使用同一个原生视口变换，或显式拒绝不同比例并收紧文档。补测该样例。

### P1

- [scripts/eval_structure_layers.py:174](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/eval_structure_layers.py:174) 选中的 `<use>` 会因筛除普通引用目标而静默丢线。用一个未标层的 `id="edge"` 路径、一个 `class="visible" href="#edge"` 实例及另一条可见路径复现，几何层应有 2 条线段，实测只有 1 条，报告仍可评。应把所选实例依赖的目标保留在非绘制资源区，或显式报告无法解析的引用。补测与其他可评图元共存的场景。
- [scripts/eval_structure_layers.py:205](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/eval_structure_layers.py:205) 模块锁只约束本模块。若其他线程在快照与恢复之间调用 `ET.register_namespace`，其注册会被 `finally` 覆盖，还可能改变本次输出和 SHA。现有串行测试覆盖不到。应使用局部命名空间映射，并补测并发注册。
- [docs/experiments/exp005-layer-eval/README.md:69](/Users/qrq/AI/code/02-work/unlimited-svg-cad/docs/experiments/exp005-layer-eval/README.md:69) 把 `234 − 70 = 164` 归因给标注家具，与同文的分层结果矛盾。标注单独评只有 15 条，图框单独已有 30 条，全图还含跨层交互。应将 164 写成切换模式后的净差。若要归因，需逐条核对告警涉及的图元和层。

### P2

- [scripts/eval_structure_layers.py:314](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/eval_structure_layers.py:314) 400 层限制与文档不一致。实测 405 层的 SVG 在全图模式下仍可评，`element_layers` 为 `null`，几何模式则返回 `xml_too_deep`。应明确全图的 400 层限制只影响计数，并补测这个边界。
- [scripts/eval_mask.py:166](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/eval_mask.py:166) 畸形 SVG 的 API 异常与文档不一致。`svg_png_line_f1("<svg>", valid_png)` 抛出 `ParseError`，调用方按文档捕获 `ValueError` 会漏掉。应统一异常类型或修正文档，并补测 API 行为。

### P3

无。

测试复核中，既有 68 和 35 项、分层新增 29 项全部通过。掩码新增 18 项中 17 项通过，剩余 1 项和 DXF 的 19 项都卡在只读环境无法创建临时目录，提权请求未能执行，因此整套测试全绿尚未独立确认。仓库文件未修改。
