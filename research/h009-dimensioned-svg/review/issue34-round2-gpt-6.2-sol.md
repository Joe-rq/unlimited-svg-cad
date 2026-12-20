复审 `0d99119..dc201d9`。**建议修复 P1 后再合入**。同图 SVG/PNG 仍可静默得到 `F1=0.0`，选中的 `<use>` 仍可能少评线段。

### P0

无。

### P1

- [eval_mask.py:202](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/eval_mask.py:202) **第一轮 P0-3 只修了同单位尺寸。** 保留新增回归用例的方形 `viewBox` 和矩形，把尺寸改成 `width="1200px" height="600"`，用 CairoSVG 原生渲染 PNG，实测 `F1=0.0`。`width="12.5in" height="600px"` 同样复现。建议按 CairoSVG 的规则把绝对尺寸统一换算成像素后比较比例，并补混合单位用例。
- [eval_structure_layers.py:376](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/eval_structure_layers.py:376) **第一轮 P1-1 漏掉了部分保留的引用目标。** 让 `<g id="shape">` 包含一条 `class="visible"` 的线和一条未分层的线，再用 `<use class="visible" href="#shape" y="100"/>` 引用它。几何模式实测只评 2 段，按选中实例保留引用内容的语义应有 3 段。目标 ID 仍在树中，但子树已经被裁剪。建议把独立绘制的过滤树和 `<use>` 所需的原始定义分别保存，重写引用，并测试部分保留的目标。

### P2

- [eval_mask.py:156](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/eval_mask.py:156) **新增容差上限使合法的小尺寸无法转掩码。** `png_to_mask(Image.new("L", (20, 20)), size=16)` 会因内部默认 `tol=2` 超过 `0.8` 而报错。即使 `svg_png_line_f1` 显式传入 `tol=0`，也会在 PNG 侧被误拒。建议仅在 F1 入口校验容差，并补 `size=16` 测试。
- [eval_structure_layers.py:383](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/eval_structure_layers.py:383) **引用补全会复制重复 ID，输出哈希也随进程变化。** 两个选中的 `<use>` 分别引用被过滤的 `#shape` 和它里面的 `#edge`，输出会出现两个 `id="edge"`。同一输入用 `PYTHONHASHSEED=1` 和 `2` 得到不同的 SHA。建议按源文档顺序建立引用闭包，为每个目标保留唯一 ID，并测试祖先与后代同时被引用的情况。
- [eval_structure_layers.py:187](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/eval_structure_layers.py:187) **第一轮深度契约仍因模式而异。** 在 `text.text` 内嵌 405 层 `<tspan>`，旁边放一条可见线，实测 `full` 和 `geometry` 可评，`annotation` 返回 `xml_too_deep`。`select_layer(svg, "full")` 也会直接返回超深原文。建议在按层剪枝前统一检查源树深度，并让两个 API 的行为与文档一致。
- [eval_structure_layers.py:273](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/eval_structure_layers.py:273) **本地序列化仍会改变元素的命名空间。** `<defs><data xmlns=""/></defs>` 往返后，`data` 从无命名空间变成 SVG 命名空间。建议混用两种命名空间时为 SVG 元素使用显式前缀，或在对应子树补 `xmlns=""`，并断言往返后的完整 QName。

### P3

- [exp005 README:82](/Users/qrq/AI/code/02-work/unlimited-svg-cad/docs/experiments/exp005-layer-eval/README.md:82) **提交版说明与 §1.1 的引用补全行为冲突。** §3.2 仍说目标在排除层时可能不展开，新增单测已证明简单目标会补全。建议同步这两处，写明部分保留目标的边界。工作区已有该行的未提交修改，本次以 `HEAD` 为准。

**验证结果。** 第一轮的图元与元数据取舍、混合文本尾部、SVG 命名空间属性隔离、畸形 SVG 的 `ValueError`、超大 `tol` 拒绝及 164 条净差归因均已核实。冻结文件零差异。exp002 十件逐件回归通过，全图 234、几何 70、标注 15，同图掩码 10/10 达标。DraftForge 复跑 123/123 达标，最低 `0.95954`。既有结构相关测试 `68+35` 项和新增分层测试 `35` 项全过。掩码测试 `20/21`、DXF 测试 `1/20` 通过，其余用例因只读沙箱无法创建临时目录而报错，提权请求未获准。未修改仓库文件。
