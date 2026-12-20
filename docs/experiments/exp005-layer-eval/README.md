# exp005 · 结构检查按图层评估 + 非方形图掩码口径（#34 工具定标）

> 2026-12-20。对应 issue #34（h009 工具定标）；来源 `docs/research/003_dimensioned-drawing-dataset/`（2026-12-19 拍板）。
> 假设卡：`research/h009-dimensioned-svg/hypothesis.md`；偏离与过程事实：`research/h009-dimensioned-svg/implementation-notes.md`（#34 段）。
> 这一步是**工具定标**，不是假设检验：判据是 issue #34 的验收条与 exp002 `results_validate.json` 回归，无 prereg。
> 产物：`scripts/eval_structure_layers.py` · `scripts/eval_mask.py` ·
> `scripts/test_eval_structure_layers.py`（39 项）· `scripts/test_eval_mask.py`（23 项）。
> 不改 `eval_structure.py`（外包一层）、`eval_render.py`、`eval_vector_metrics.py` 及 #32/#33 冻结文件（SHA 见 §7）。

## 验收对照（issue #34）

| 验收条 | 落点 | 验证 |
|---|---|---|
| 选层入口：`eval_structure.py` 外面包一层，可只评几何层 / 标注层 / 全图；同时认 `<g id>`（exp002 写法）与 `<style>` 类名（DraftForge 写法）；冻结文件不改，SHA 不变 | `scripts/eval_structure_layers.py`：`select_layer(svg, mode)`、`evaluate_svg(svg, mode, name)`、CLI `--mode full\|geometry\|annotation` | 39 项单测（两种分层写法、三模式、继承/覆盖、优先级、未识别/外命名空间层、不可评估、viewBox/transform、`<defs>/<use>/<symbol>` 与引用目标、带前缀命名空间属性、混合文本 tail、深嵌套/深 defs/深 tspan、部分保留引用目标/引用闭包唯一 id/哈希确定性、`xmlns=""` 往返、并发命名空间隔离）；§7 SHA 表 |
| 回归：exp002 十张合成图，全图 234 条，几何层 ≤70 条，与 `results_validate.json` 逐件一致 | `test_eval_structure_layers.py::Exp002RegressionTest`（读入库 fixtures + `results_validate.json`） | §4：10/10 逐件 `n_issues` 与 `by_type` 全等；全图 234、几何层 70 |
| 掩码口径：与 cairosvg 留边规则同构的「PNG → 掩码」函数；同一张图 SVG / PNG 对 line F1 ≥ 0.95 | `scripts/eval_mask.py`：`png_to_mask`、`letterbox_placement`、`svg_png_line_f1`、CLI `--svg --png` | 23 项单测 + §5 同图对 F1 表（exp002 fixtures 10/10 ≥ 0.9898） |
| 现有 68 + 35 + 20 项测试全过；新增用例进测试 | 不动 `test_vector_metrics.py` / `test_eval_structure.py` / `test_svg_to_dxf.py`；新增两个测试文件 | 68 + 35 + 20 + 39 + 23 全过（§8 复跑命令） |
| 文档写明三种模式各自的适用范围与已知盲区 | 本文件 §3 | — |

「不做」核对：未改 `eval_structure.py` 的任何阈值或判定（只是把过滤后的 SVG 交给它）；不自动修复输出。

## 1. 做法

### 1.1 选层入口 `scripts/eval_structure_layers.py`

- `select_layer(svg_text, mode)` 把 SVG 过滤到某一层后返回新的 SVG 文本；`evaluate_svg(svg_text, mode="full", name=None)` 调用**未修改的** `eval_structure.evaluate_svg` 并返回同 schema 报告（`usvg-structure-v1` 的加字段扩展：单图多顶栏 `layer`，批量多 `mode`；消费方按需忽略未知 key），另加顶栏 `layer` 元数据。
- 保留的引用（`href="#id"` / `url(#id)`）按**原始文档**补全：不在完整保留的 KEEP_TAGS 定义子树内的目标，其原始子树复制进追加的非渲染 `<defs>`，副本内 id 重映射为唯一 `__usvgref_N`，引用与副本内引用一并重写（部分保留的目标按原图完整展开；祖先与后代同时被引用不产生重复 id；顺序确定、哈希与 `PYTHONHASHSEED` 无关）。
- `mode="full"`：**原文直接传入** `eval_structure.evaluate_svg`，不重建、不序列化；报告除新增 `layer` 外与直接调用逐字段相等，`input.sha256` 仍是原图哈希。full 下畸形/深嵌套时 `layer.parse_error` 与 `report["parse_error"]` 同步给出（与非 full 的形状一致）。
- `mode="geometry"` / `"annotation"`：按 §2 白名单把元素归层，只保留目标层的元素；根 `<svg>` 属性（`viewBox` 等）与 `<style>` / `<defs>` / `<title>` / `<desc>` / `<metadata>` 及定义容器（`<symbol>` / `<marker>` / `<clipPath>` / `<mask>` / `<pattern>` / `<filter>` / 渐变）原样保留，坐标空间/变换与全图一致；外命名空间元素（`inkscape:*` / `sodipodi:*` 等）与评测器一致地忽略（不计层、不进过滤输出）。
- `report["layer"]` 字段：`mode`、`selected_layers`（geometry/annotation 为 `[mode]`；full 为 `[geometry, annotation, sheet, construction, unclassified]`）、`filtered`、`source_sha256`、`filtered_sha256`、`unclassified_elements`、`element_layers`（源 SVG 的**绘制元素**按有效层计数——不在容器 `<g>/<svg>/<a>/<switch>` 内的图元（path/line/use/text/image 等）每个计一次，包含未选中层；`unclassified` 是白名单未识别的数量；不计 `<style>/<defs>/<title>/<desc>/<metadata>` 及 SVG 定义容器 `<symbol>/<clipPath>/<mask>/<pattern>/<filter>/<marker>/<linearGradient>/<radialGradient>` 子树与外命名空间子树内的元素）。非全图模式下 `report["input"]["sha256"]` 是被评的过滤后文本哈希。
- 嵌套深度上限 `MAX_LAYER_DEPTH=400`：按层剪枝**之前**先迭代遍历源树做统一深度检查（含 `<defs>` 保留子树、`<text>` 内嵌 `<tspan>`）——任意模式（含 full）更深 → `evaluate_svg` 返回 `evaluable=false, not_evaluable_reason="xml_too_deep"` 的报告，`select_layer`（含 full）抛 `ValueError`；序列化/评测的 `RecursionError` 同样兜底成该报告（不中止整批 CLI）。
- 序列化用**本地**前缀映射（不读写 `ElementTree` 的进程全局命名空间表）：输出前缀固定为默认 SVG + `xlink` + 内置 `xml`；当存在 SVG 命名空间属性或混入无命名空间元素（如 `<data xmlns=""/>`）时 SVG 元素改用 `svg:` 前缀，避免默认命名空间折叠属性或把无命名空间元素吞进 SVG 命名空间；外来命名空间按首次出现 `ns0…`；同进程其它 `ET.register_namespace` 调用不影响输出文本/sha。
- 过滤输出由 `ElementTree` 重新序列化：XML 声明/注释丢弃、外来命名空间前缀规整为 `ns0…`、元素间空白可能变化（`full` 模式不做序列化，原文直传）；不要拿过滤输出做原文级 diff。
- CLI 镜像 `eval_structure.py`：`--svg` / `--svg-dir` / `--data` / `--limit` / `--out`，新增 `--mode`。

### 1.2 掩码口径 `scripts/eval_mask.py`

- `png_to_mask(png, size=512, ink_threshold=200)`：把 PNG 以原生像素尺寸 `W × H` 嵌进 `<svg viewBox="0 0 W H">` 的 `<image>`，再交给冻结的 `eval_render.svg_to_mask`（cairosvg）。于是 **PNG 侧与 SVG 侧走同一条 cairosvg 渲染路径**：非方形图按 `preserveAspectRatio="xMidYMid meet"` 等比缩放并居中留边、白底、灰度 `< ink_threshold` 记墨。透明像素在 cairosvg 白底上合成。
- `letterbox_placement(W, H, size)`：名义整数框的纯算术描述（tests / 文档用，大图近似，不是 cairosvg 的连续浮点实现）：`scale = min(size/W, size/H)`，缩放后 `round(W·scale) × round(H·scale)`，偏移 `((size - nw)//2, (size - nh)//2)`；小图/极端宽高比的偏差见 §5 盲区。
- `svg_png_line_f1(svg, png, size=512, tol=2.0, ink_threshold=200)`：SVG 侧 `eval_render.svg_to_mask`、PNG 侧 `png_to_mask`、`eval_render.line_f1`。
- 输入上限与错误：`size` ∈ [1, 4096]、`ink_threshold` ∈ [1, 255]、`tol` ∈ [0, 0.05×size]（默认 512 时 ≤ 25.6 px，防超大 tol 真空满分）、图像 ≤ 25,000,000 像素；超限、坏图/非图像字节/解压炸弹、畸形 SVG 解析失败、转码失败抛 `ValueError`（CLI 打印 `eval_mask: ...` 并退出码 1）。`--out` 原子写（同目录临时文件 + `os.replace`）；不带 `--out` 打印完整 JSON（`allow_nan=False`），带 `--out` 打印一行摘要 + 路径（镜像 `eval_structure.py`）。CLI 尺寸参数为 `--eval-size`（别名 `--size`，与 `eval_render.py` 对齐）。
- 只读复用冻结文件；`h009_make_subset.crop_mask`（PNG 嵌 SVG 的旧路径）与 `eval_render.py` 未改动。新调用方用 `eval_mask.png_to_mask`，不要再自己拉伸 PNG。

## 2. 层映射（自选默认，显式声明）

元素的**有效层** = 自身命中的白名单标签，否则继承最近祖先；自身标签覆盖祖先。`class` / `id` token 经 `lower()` 与 `_→-` 归一后精确匹配（不是子串匹配）；非空 `data-kind` 的 `<g>` 视为 annotation。中性容器（`svg`、`g.view`、`g#drawing` 等）不标记。

| 有效层 | exp002 `<g id>` 写法 | DraftForge `<style>` 类名写法 | 进哪些模式 |
|---|---|---|---|
| geometry | `outline`, `hidden`, `geometry` | `visible`, `hidden`, `thread`, `thread-hidden` | geometry + full |
| annotation | `dimension`, `arrowheads`, `text` | `dims` 子树及其 `dim` / `ext` / `leader` / `arrow` / `text`，非空 `data-kind` 的 `<g>` 组，`notes`，`cutting-plane`，`cutting-plane-end`，`proj-symbol` | annotation + full |
| sheet | `frame` | `sheet`, `sheet-thick`, `sheet-thin`, `sheet-symbol`, `sheet-text`, `paper`, `caption`, `title`, `title-block`, `border` | 仅 full |
| construction | `centerline` | `center`, `centerline`, `hatch`, `break`, `break-fill` | 仅 full |
| unclassified | 其余未命中的叶元素 | 同左 | 仅 full |

- 完整白名单以代码 `LAYER_ALIASES` 为准（`class` / `id` token 查同一张表），上表是最小集，另含以下泛化同义词：geometry 再加 `outlines, geom, part, part-geometry`；annotation 再加 `dimensions, texts, annotation, annotations, arrowhead, arrows, leaders, extension, extensions, extension-line, extension-lines, label, labels, callout, callouts, indicator, indicators, note`；sheet 再加 `titleblock, iso-inset, iso-caption`；construction 再加 `centerlines, center-line, center-lines, construction`。
- **优先级**：非空 `data-kind` 的 `<g>` → annotation > `class` 中按出现顺序第一个命中 token > `id` token（精确归一匹配）；`<g data-kind="x">` 整棵子树继承 annotation，空字符串/空白不算；非 `<g>` 元素上的 `data-kind` 不参与归层。
- **与 #33 冻结家具口径不可互换**：`h009_dim_metrics.FURNITURE_CLASSES/FURNITURE_RE` 是更窄的家具词表 + 边界正则（不含 `text/notes/cutting-plane/proj-symbol/arrowheads` 等），`skip_nonpart` 只精确排除 5 个组名；本层白名单是整 token 精确匹配且更宽。`h009_score` 的 `d_…/r_…` id 正则是第三套约定，本层模式只依赖 `dims` / `data-kind` 容器与 class 白名单，不靠 id 正则。
- `geometry` 只含**轮廓类**层：`centerline` 不在其中（实测 exp002 加 `centerline` 是 85 条 > 70，见 §3 说明）；DraftForge 的 `center` / `hatch` / `break` 同理归 `construction`。`cutting-plane*` 是剖切标注线，归 `annotation`。
- 非全图模式**未识别元素不混入**（不静默按全图处理），只在 `layer.element_layers.unclassified` 计数；选中后无可见几何时沿用 `eval_structure` 的 `not_evaluable` 语义（`no_visible_geometry`）。
- 若一个被排除层元素内部有显式属于选中层的子孙（嵌套跨层），保留原容器标签与全部属性（通常是 `<g>`，含 `transform` 等）承接该子孙。
- 空容器（如 DraftForge 的无标注 `<g class="dims"></g>`）不计数、过滤后裁掉；过滤后无保留子节点的容器不再输出（避免空壳）。
- 被排除层容器里若含 `<style>/<defs>/<symbol>` 等定义容器，为保留定义会连同该容器（原标签/原属性）一起输出——这是已知边界，不改变评估结果（评测器跳过定义容器）。

## 3. 三种模式的适用范围与已知盲区

### 3.1 `full`（全图）

- **适用范围**：本来就是纯几何、单视图的 SVG（h006 OOD / CAD-VGDrawing 风格）；复现旧读数（如 exp002 全图 234 条、h008 回放）；不需要层过滤的任何既有用法。与 `eval_structure.evaluate_svg` 等价。
- **已知盲区**：图里只要有尺寸线、延伸线、箭头、引线或图框，`eval_structure` 就会把合法标注家具报成结构问题——exp002 十张合成图全图 234 条 vs 几何层 70 条，**切换模式净减 164 条**（这 164 不是单一「标注家具」归因：标注层单独 15 条、图框 30 条、构造层等，且全图含跨层交互）；20 张真实整页每张 20–1,306 条（exp002 `results_validate.json` 的 `real_rows`；h008 回放同量级）。全图还把**跨层交互**算进去（例如延伸线端点与轮廓/图框的 endpoint gap、跨层重复线段），所以全图条数既不可与分层条数相加，也不可跨标注密度不同的图比较。

### 3.2 `geometry`（只评几何层）

- **适用范围**：零件/轮廓几何的卫生检查（重复线段、轮廓闭合、端点连接、圆弧失真），GT 自检与生成结果的纯几何诊断。与 exp002 `results_validate.json` 的 `structure_geometry_only` 同一口径（exp002 写法 = `outline`+`hidden`；DraftForge 写法 = `visible`+`hidden`+`thread`+`thread-hidden`）。
- **已知盲区**：
  - 只认 §2 白名单 token。**没有这些分层的 SVG（如未经分层的模型输出）几何层选不出任何东西** → `not_evaluable: no_visible_geometry`；不会退回全图。`layer.element_layers.unclassified` 是这一类漏选的显式计数，但白名单外的新命名的确有漏选风险。
  - **构造层与图框对几何层不可见**：`centerline` / `center` / `hatch` / `break` / `break-fill` 与图框/标题栏、所有标注都不评；这些层里的几何缺陷会被漏报。这是有意的口径（轮廓 = 画出的可见/隐藏/螺纹边），不要把几何层条数当整张图的质量总分。
  - exp002 的 `centerline` 不进几何层是为了与冻结的 `results_validate.json` 逐件一致；把 `centerline` 计入会是 85 条（>70），不符合 #34 回归条。
  - DraftForge 的 `hatch` 归构造层：若把剖面线并进几何层，会把剖面线噪点带进来（实测整页 `disc-0`：不含 hatch 26 条 → 含 hatch 54 条）。
  - 几何层在 DraftForge 目标上仍会报不少 `duplicate_segments`（冻结子集 123 件共 450 条）：那是 `eval_structure` 对该数据画法的既有严格判定，不是分层引入，阈值与判定未改。
  - 不解析 `<style>` 的 CSS 规则本身（只看元素的 `class`/`id` token 白名单）；`display:none` / 零涂装等可见性判断仍由 `eval_structure` 按属性做，与全图相同。
  - 引用目标按原始文档复制进追加的 `<defs>` 并重映射 id（`__usvgref_N`）；若目标的定位依赖被丢弃的祖先 `transform`/`style`，副本只带目标自身子树（罕见边界）；内嵌 `data:`/外链图像不在补全范围。`<defs>`/`<style>` 等子树不计入 `element_layers`，其中几何也不参与层过滤（原样保留，由 `eval_structure` 的 `DEF_CONTAINER_TAGS` 跳过）。
  - 嵌套 > `MAX_LAYER_DEPTH=400` 层的 SVG 返回 `not_evaluable: xml_too_deep`（`select_layer` 抛 `ValueError`）；正常图纸（含 DraftForge/exp002）层数个位数。

### 3.3 `annotation`（只评标注层）

- **适用范围**：标注线稿自身的结构诊断——尺寸线、延伸线、箭头、引线、剖切线、页级 note/projection 线稿；用来定位「几何层 vs 标注层各贡献多少告警」，或检查标注家具本身的形态。
- **已知盲区**：
  - `eval_structure` 的四个指标都是几何图元检查，**不读 `<text>`**。所以标注层模式过滤后虽保留文字元素，实际只评标注**线稿**；文字内容、数值、数值与几何的一致性不在这里（那是 #33 的 `h009_dim_metrics.py`）。
  - 标注家具不是闭合轮廓，`endpoint_off_segment` / `duplicate_segments` / `contour_gap` 等报在标注层上是「家具自身形态」，**不是图纸/输出的缺陷清单**，不可当质量分。
  - 无标注的图会 `not_evaluable: no_visible_geometry`（例：DraftForge 冻结子集 6/123 的 `dims` 组为空；本地全页样本里也有）。这是预期，不是报错。
  - 图框（`sheet`）、构造线（`construction`）与几何层不进标注层；`dims` 空组会被裁掉。
  - 与几何层相同的白名单/未识别漏选边界。

## 4. exp002 回归（验收条 2）

数据：`docs/experiments/exp004-dimension-metrics/fixtures/exp002_synth_svgs.json`（10 张 SVG 打包，逐张 SHA-256 与 `results_validate.json` 的输入同源）对照 `docs/experiments/exp002-dimensioned-svg-smoke/results_validate.json`（`synth_rows`）。

| part | full | validate full | geometry | validate geom | annotation | geometry `by_type` |
|---|---:|---:|---:|---:|---:|---|
| boss_plate | 20 | 20 | 3 | 3 | 2 | duplicate_segments 3 |
| cbore_plate | 27 | 27 | 7 | 7 | 2 | contour_gap 4, duplicate_segments 3 |
| flange | 29 | 29 | 14 | 14 | 2 | contour_gap 8, duplicate_segments 2, endpoint_gap 4 |
| hex_spacer | 19 | 19 | 6 | 6 | 1 | duplicate_segments 2, endpoint_gap 4 |
| lbracket | 29 | 29 | 11 | 11 | 1 | contour_gap 4, duplicate_segments 6, endpoint_off_segment 1 |
| plate4 | 30 | 30 | 10 | 10 | 1 | contour_gap 8, duplicate_segments 2 |
| shaft | 18 | 18 | 4 | 4 | 3 | duplicate_segments 4 |
| slot_block | 22 | 22 | 6 | 6 | 1 | contour_gap 4, duplicate_segments 2 |
| uchannel | 23 | 23 | 7 | 7 | 0 | duplicate_segments 1, endpoint_off_segment 6 |
| washer | 17 | 17 | 2 | 2 | 2 | duplicate_segments 2 |
| **合计** | **234** | 234 | **70** | 70 | **15** | |

- 10/10 逐件 `n_issues` 与 `by_type` 与 `results_validate.json` 的 `structure_full` / `structure_geometry_only` 全等（`Exp002RegressionTest` 逐条断言）；全图 234，几何层 70（≤70）。标注层 15 不是验收门槛，仅登记（该模式不混入几何/图框）。
- 层计数不可加：234 ≠ 70 + 15 + 30（frame，10 件各 3）+ construction 等，因为全图还含跨层交互。

## 5. 掩码口径与同图对 F1（验收条 3）

**规则**：非方形 SVG 经 cairosvg 在 `size × size` 画布上按 `xMidYMid meet` 等比缩放、居中留边（`cairosvg/surface.py:183-272`、`helpers.py:100-154`）。`png_to_mask` 把 PNG 嵌进 `viewBox="0 0 W H"` 的 SVG 再调用 `eval_render.svg_to_mask`，与 SVG 侧共用同一 cairosvg 路径（缩放 + 留边 + 栅格化全同）；**不能**把 PNG 非等比拉伸到方形。`letterbox_placement` 给出名义整数框的纯算术描述（大图近似，不是 cairosvg 的连续浮点实现）：`scale = min(size/W, size/H)`、`nw×nh = round(W·scale)×round(H·scale)`、偏移 `((size-nw)//2, (size-nh)//2)`；小图或极端宽高比会因 cairosvg 的双线性滤波而溢散/亚像素消失（见盲区）。

同一张图的 SVG / PNG 对，在 `size=512 / tol=2.0 / ink_threshold=200` 下的 `line_f1`：

| 对 | n | 最小 | 中位 | ≥ 0.95 |
|---|---:|---:|---:|---:|
| exp002 fixtures 10 张：原 SVG vs 现场 cairosvg 渲成 1000×707 的非方形 PNG | 10 | **0.9898** | 0.9944 | **10/10** |
| exp002 `_tmp/20261219-exp002/synth/*.png`（1600×1131，本地 5/10 存留） | 5 | 0.9922 | 0.9989 | 5/5 |
| DraftForge 冻结子集 123 个 target SVG / crop PNG 对（`data/draftforge-subset/`，本地数据不入库） | 123 | 0.9595 | 1.0000 | **123/123** |
| DraftForge disc 测试 10 行整页（SVG vs 自带 PNG，`_tmp` 本地） | 10 | 0.9607 | 0.9844 | 10/10 |
| exp002 real 1 对（PyMuPDF 抽的 SVG vs PDF 渲的 PNG，`_tmp` 本地） | 1 | 0.9078 | — | 0/1（源渲染差异，见盲区） |

- **与 exp002 `draftforge_families.png_mask` 的数字对账**：exp002/`sources.md` 记的 DraftForge disc 10 行「中位 0.974 / 最低 0.937」来自冻结的旧原型（PIL LANCZOS，PNG 侧 `thr=230`、SVG 侧 `thr=200`，两侧不同阈值）；§5 的「最小 0.9607 / 中位 0.9844」来自 `eval_mask`（PNG 与 SVG 都走 cairosvg、`ink_threshold=200` 同构）。两者留边算术一致，差异来自重采样与阈值；旧文件只读豁免，不要复用。
- **旧灰 pad 掩码路径未迁移（冻结豁免）**：`deploy_bestofn.input_mask`（`ImageOps.pad` 填灰 127 后 `< 200`，灰带会被记成墨）、`h007_app`、`infer_service`、`h004_cost_bench`、`h006_perturbation` 里的旧 `input_mask`/灰 pad 路径都在冻结/历史脚本里，本次不改；「统一掩码口径」指提供新的共用 `eval_mask.png_to_mask` + `svg_png_line_f1`，新调用方一律用它，别再走灰 pad。
- **反例（为什么必须留边）**：把 exp002 `boss_plate` 的 1000×707 PNG 非等比拉伸到 512×512，line F1 只有 **0.3245**；按留边口径是 **0.9976**。这复现了 exp002 的「0.39 → 0.974」教训（那次是拉伸方向反了 / 阈值 230）。
- **为什么用 cairosvg 嵌图而不是纯 PIL 缩图**：两种都满足留边位置，但细线高分辨率 PNG 缩到 512 px 时 PIL（LANCZOS）会因抗锯齿均值把细线淡出 `< 200` 阈值（DraftForge 子集两对掉到 0.9187 / 0.9406），而 cairosvg 同路径给出 0.9637 / 0.9866、子集 123/123 ≥ 0.95，且与 SVG 侧真正同构。`letterbox_placement` 仍给出规则算术供核对。
- **盲区 / 前置条件（`≥ 0.95` 只在下列条件同时成立时成立）**：
  - 只适用于**同一画面、原生宽高比**的 PNG：若栅格本身已被非等比拉伸/裁掉/旋转，留边函数无法挽回。
  - SVG 必须有 `viewBox`，或根元素带**绝对** `width`/`height`；缺省或百分比宽高（cairosvg 在 512 方形 surface 上按视口解析）会使 SVG 侧与 PNG 侧坐标系不一致（实测无 viewBox 无宽高的 300×150 PNG 对 F1 = 0.0602）。有 px 宽高但无 viewBox 且同比例正常。
  - 根 `width`/`height` 的宽高比必须等于 `viewBox` 宽高比，或视口本身为方形（如 `width=1200 height=600 viewBox="0 0 600 600"` 不是同构：原生 PNG 在视口内留边后再被留边，实测 F1 = 0.0）；`svg_png_line_f1` 按 CSS 绝对单位（px/in/cm/mm/pt/pc/q，96dpi）换算像素后检测，不同组合直接抛 `ValueError`，不静默打分（百分比/未知单位不静态判断）。
  - PNG 分辨率要够：短边建议 ≥ 300 px。实测 exp002 `boss_plate.svg` 渲染为 PNG：400×283 → 0.9689，200×141 → 0.8735，100×71 → 0.4687，50×35 / 20×14 → 0（细线在 512 px 下淡出/消失）。
  - 内容必须落在 `viewBox` 内：cairosvg 方形输出不裁到 viewBox，越界内容会进留边带，而原生宽高比 PNG 被 viewport 裁掉（`viewBox="-50 -50 200 100"` 越界内容实测 F1 0.6703）。
  - 小图 / 极端宽高比下 `letterbox_placement` 名义框与 cairosvg 实际墨迹可差数十像素（双线性边缘溢散、`1×10000` 亚像素消失）；短边 < ~80 px 的图不要用本口径下结论。
  - SVG 的 `preserveAspectRatio` 不是 `xMidYMid meet`（如 `none` / `slice`）时 cairosvg 会拉伸/裁切，PNG 侧的统一留边不再同构（`h009_dim_metrics` 对这类 SVG 已报不支持）。
  - `eval_structure` 侧的 `eval_render.svg_to_mask` 阈值、cairosvg 版本固定为 `512 / 200`；本函数默认同值，改 `size` / `ink_threshold` 时两侧必须同时改。
  - PyMuPDF 抽取的 SVG 与 PDF 渲出的 PNG 可能有源层面的文字/线宽差异（0.9078 那对），不是留边规则问题；不要拿它当掩码失配的证据。
  - 运行时依赖 cairosvg / cairo 动态库（与 `eval_render.py` 相同；macOS 跑测试要 `DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib`）。
  - 上限：单图 ≤ 25 MP、`size` ≤ 4096（防解压炸弹/超大 cairo surface）；超限直接 `ValueError`，不尝试先缩图。嵌入用 base64 data URI，峰值内存约原生 PNG 解码后的像素缓冲 + 1.33× 文本副本。

## 6. DraftForge 上的描述性读数（本地数据，不入库；非验收门槛）

用最终 `eval_structure_layers` 在同一批本地数据上跑的层分离读数，只作「层选择确实把标注/图框噪声分开」的证据，不是解的质量判决：

- 冻结单视图子集 `data/draftforge-subset/targets/*.svg`（123 件）：全图 **1514** 条 / 几何层 **987** 条 / 标注层 **63** 条；123/123 几何层可评、117/123 标注层可评（6 件 `dims` 为空 → `no_visible_geometry`）；未识别叶元素 0。
  - 全图 by_type：duplicate_segments 700、endpoint_gap 255、open_contour_not_closed 252、endpoint_off_segment 167、contour_gap 134、arc_distorted 6。
  - 几何层：duplicate_segments 450、open_contour_not_closed 235、endpoint_gap 145、contour_gap 117、endpoint_off_segment 34、arc_distorted 6；标注层以 endpoint_off_segment 25 / duplicate_segments 28 为主。
- 整页抽查 8 张（来自 `_tmp/20261219-exp002/draftforge-data/*-test.parquet` 前几行）：`plate-1` 全图 104 → 几何层 0 / 标注层 100；`disc-0` 213 → 26 / 4；`key-0` 193 → 8 / 4；`pin-2` 249 → 53 / 4；`square_nut-2` 222 → 38 / 176；其余 3 张（disc-1/disc-2/key-12）也同向。说明全图告警多数可由标注/图框/构造层解释，但分层后仍有 DraftForge 自身的几何层告警（见 §3.2）。

## 7. 冻结文件 SHA 核对（验收条 1「冻结文件不改，SHA 不变」）

| 文件 | SHA-256 | 对照来源 | 结果 |
|---|---|---|---|
| `scripts/eval_structure.py` | `d6fe1611e94b25ade6b032181bc3fcc338344606fdadd1681c614fd66ebfed28` | 开工前记录（未改） | 一致 |
| `scripts/eval_render.py` | `739460035d5981c0336241183c2cf4416a5ef1ffd6da3a9d99a1e63aca984b08` | `research/h005-distill/freeze-manifest-1000.json` | 一致 |
| `scripts/eval_vector_metrics.py` | `076c9eb516ab9c6a6371cb8680aff313f46db9b3e7f2fc5bdc2ab671f0d603fb` | 同上 | 一致 |
| `scripts/h009_dim_metrics.py` | `12ccdc642f9b37e7801e7a66de0333d41fdb160ca431e3fc4842b1723a2eaac1` | `exp004/freeze-receipt.json` | 一致 |
| `exp004/fixtures/exp002_synth_svgs.json` | `aa789ecdadae0daebc6e334aa891118fa2d078d70f4dcc5bbf5a4435809d3e08` | 同上 | 一致 |
| `research/h009-dimensioned-svg/hypothesis.md` | `2ddbaa3915b92433fe6a33e0e34897da1cf1c1417e4bd79080c68afc64fac635` | 同上 | 一致 |
| `exp004/README.md` | 现版 `38e801e0b3cbaeddf4f6171c880be3283ea5e15cd2914ee2ec3be3d69ac6e070`（结果追加于 `5cbb6c5`）；冻结时 `043de0d` 版本 SHA-256 `4ce9b712…` | exp004 冻结 receipt / git | 本次未改（`git diff` 空） |
| `docs/experiments/exp002-dimensioned-svg-smoke/results_validate.json` | `b307219a15a172f44db4e9c71b7a27ef26a611d0a4d15118f0767d7a563cb964` | 开工前记录（只读） | 一致 |

#32/#33 冻结文件（`exp003-dimensioned-baseline/*`、`exp004-dimension-metrics/*`、`h009_score.py`、`h009_make_subset.py`、`h006_ood_score.py`）本次零改动。

## 8. 复跑

```bash
# 既有 68 + 35 + 20 项
.venv/bin/python scripts/test_vector_metrics.py          # 68
.venv/bin/python scripts/test_eval_structure.py          # 35
.venv/bin/python scripts/test_svg_to_dxf.py              # 20
# 新增 39 + 23 项（.venv 需 numpy / Pillow / cairosvg / scipy，与 eval_render 相同）
.venv/bin/python scripts/test_eval_structure_layers.py   # 39
DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib .venv/bin/python scripts/test_eval_mask.py  # 23
# CLI
.venv/bin/python scripts/eval_structure_layers.py --svg x.svg --mode geometry
.venv/bin/python scripts/eval_structure_layers.py --svg-dir dir --mode annotation --out report.json
DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib .venv/bin/python scripts/eval_mask.py --svg x.svg --png x.png --eval-size 512
```

## 9. 边界

- 层白名单（§2 + 同义词清单，以代码 `LAYER_ALIASES` 为准）以 exp002 与 DraftForge v2.0 测试分片实际出现的 id/class 为底，外加少量泛化同义词；别的数据集或新生成器的命名不在内。
- 本次没有改任何 `eval_structure` 阈值/判定，没有自动修复，也没有运行 GPU/模型推理。
- §5 的 DraftForge / exp002 shipped / real 对与 §6 的 DraftForge 读数来自本地 `data/` 与 `_tmp/`（不入库，命令可复跑）；入库的只有 fixtures 回归（§4）与单测里现场用 cairosvg 渲染的 exp002 fixture 对。
- 批量 CLI 与 `eval_structure.py` 一样把全部输入与报告常驻内存再 `json.dumps`（千级整页建议分片/逐件调用）；单件上限见 §1.2。
- 双谱系评审（codex `gpt-6.2-sol` + opencode `stepfun-step-plan/step-5`）≤2 轮；评审留痕见 `research/h009-dimensioned-svg/review/issue34-*`。
