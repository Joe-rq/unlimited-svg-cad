# exp002 · 纯 pip 栈能否无头出「几何 + 尺寸 + 真文字」的分层 SVG

> 2026-12-19 起跑。对应 `docs/research/003_dimensioned-drawing-dataset/` 命门 2（造得出来）。
> **每个实验只回答一个问题**：假设 → 做法 → 结论 → **改变了哪一个取舍**。
> 过程产物（SVG / PNG / DXF / JSON 明细）在 `_tmp/20261219-exp002/`（不入库）；入库的只有本文件、脚本与汇总 JSON。

## 假设（跑之前写死）

**H**：不装 FreeCAD，只用 pip 可装包，能在本机 CPU 上为 ≥ 10 个参数化零件生成
「视图 + 尺寸线 + 箭头 + `<text>` 真文字」的分层 SVG 与结构化标注 JSON，
且产物能被本仓现有 `eval_structure` / `svg_to_dxf` / `verify_dxf_export` 读取。

附带一问（真实图那一半）：**H-real**：用 PyMuPDF 抽本地已有的 20 张 Voron PDF，
能得到「几何层 + 真 `<text>` 文字层」的分层 SVG，文字带位置与字号。

## 做法

- 栈：`uv run --no-project --with cadquery --with ezdxf --with pymupdf`（临时环境，不动项目 `.venv`）
- 合成：`synth_drawing.py`——参数化建 10 个零件 → `cadquery.occ_impl.shapes.hlr` 投影出可见/隐藏边 →
  规则式尺寸（视图外轮廓总长/总高 + 孔径引线，不做避让）→ 分组 SVG（frame / outline / hidden / centerline / dimension / text）
  + `annotations.json`（每个尺寸：数值、文字、两端点、文字框、所属视图）
- 真实：`extract_pdf_layers.py`——`page.get_drawings()` → 几何层，`page.get_text("dict")` → 文字层，
  输出同构的分层 SVG + 标注 JSON
- 验证：XML 解析、`<text>` 计数、`scripts/eval_structure.py`、`scripts/svg_to_dxf.py` + `scripts/verify_dxf_export.py`、
  `scripts/eval_render.py` 的 `score_one`（真实图：PyMuPDF 抽取结果对 `pdftocairo` GT 的 line F1）

## 完成标准（跑之前写死）

| # | 标准 | 判法 |
|---|---|---|
| S1 | ≥ 10 件、每件 ≥ 1 视图、≥ 3 个尺寸；全部 SVG 可被 XML 解析；`<text>` 数 = 尺寸数 + 标题栏文字数 | 脚本断言 |
| S2 | `eval_structure.evaluate_svg` 对 10 件全部返回报告（不抛异常），并记下它在标注家具上的误报数 | 逐件调用 |
| S3 | `svg_to_dxf` + `verify_dxf_export` 对 ≥ 1 件通过（TEXT 数一致、几何回读在容差内） | 逐件调用 |
| S4 | 单件生成耗时、SVG 字符数、元素数有实测数 | 计时 |
| S5 | 20 张真实 PDF：`<text>` > 0 的件数、尺寸样式文字占比、对 `pdftocairo` GT 的 line F1 | 逐件统计 |

## Kill criteria（跑之前写死）

- **K1**：cadquery 在本机（arm64 / Python 3.12）装不上，或 HLR 投影跑不通 → 纯 pip 栈判不可行；FreeCAD 路线须 Sato 批准安装。
- **K2**：出得了图但尺寸标注不可读（文字压线、箭头反向）→ v1 把自动布局缩到「外轮廓总长 + 孔径引线」两档，不做避让。
- **K3**：合成图 SVG 字符数远超 CAD-VGDrawing 量级 → 训练序列长度成为数据集设计的硬约束，v1 必须设「每视图尺寸数上限」。

## 结论（2026-12-19）

**H 成立**：不装 FreeCAD，纯 pip 栈（cadquery 2.8.0 + OCP，`uv run --no-project --with cadquery` 临时环境）
在本机 CPU 上为 10 个参数化零件各出了 3 视图、共 73 个尺寸的分层 SVG + 标注 JSON；单件 0.03–0.20 s（中位 0.07 s）。
**H-real 成立**：20/20 张本地 Voron PDF 抽出「几何层 + 真 `<text>` 文字层」，共 458 个文字片段。

| 完成标准 | 读数 | 判 |
|---|---|---|
| S1 | 10/10 可解析；`<text>` 数 = 尺寸数 + 8（标题栏 5 + 注释 3） | ✅ |
| S2 | `eval_structure.evaluate_svg` 10/10 可评估、无异常 | ✅ |
| S3 | `svg_to_dxf`（512 px ↔ 420 mm 标定）+ `verify_dxf_export` **10/10 通过**；73 个尺寸全部能在 DXF 里按毫米量出来；TEXT 实体数 = `<text>` 数 | ✅ |
| S4 | 耗时见上；SVG 字符数 min 3,919 / 中位 5,077 / max 7,176 | ✅ |
| S5 | 对现有 `pdftocairo` GT 的 line F1：纯几何中位 **0.9999**（最低 0.850）、带文字中位 **0.953**（最低 0.758）；尺寸样式片段占比中位 57%（min 34% / max 100%） | ✅ |

**Kill criteria**：K1 未触发。**K2 触发**——规则只做到「总体尺寸 + 内圆引线」两档，不做避让（同心圆引线重叠，靠一条换角度规则修掉）。
**K3 触发**——同单位对比（SVG 字符数，中位）：CAD-VGDrawing 真值 **819**（本机 49 件）→ 合成带尺寸图纸 **5,077**（≈6×）→ 真实图纸 **10,196**、最大 93,809（≈12×–100×）。
用底模自己的 tokenizer 实测（`token_lengths.py` → `results_tokens.json`；现行训练配置下 SVG 目标预算 **2,011** tokens）：

| 来源 | n | tokens 中位 | 最大 | 超预算 |
|---|---|---|---|---|
| CAD-VGDrawing 真值（h002 heldout） | 49 | 282 | 1,082 | 0/49 |
| exp002 合成整页 | 10 | 1,783 | 2,655 | 1/10 |
| exp002 真实整页（PyMuPDF） | 20 | 4,244 | 32,228 | 15/20 |
| DraftForge disc 测试 · 整页 | 10 | **7,887** | 9,822 | 10/10 |
| DraftForge disc 测试 · 单视图 | 20 | **3,373** | 6,702 | 10/20 |

压缩序列化（去 id / data 属性 / 换行，坐标两位小数）只省 4–5%（整页 7,577、单视图 3,205）——长度是内在的。

跨族（`draftforge_families.py` → `results_draftforge_families.json`，七个族的公开测试分片共 715 张、1,715 个视图；
已去掉 21%–41% 的行内嵌在 SVG 里的 base64 等轴测插图——它单项就能到 25 万 tokens）：

| 族 | 张数 | 整页 p50 / p90 / max | 单视图 p50 / p90 / max | 单视图在预算内 | 所有视图都在预算内的图 |
|---|---|---|---|---|---|
| key | 86 | 3,718 / 5,897 / 8,364 | 1,320 / 2,641 / 4,206 | 148/172 = **86%** | 68 |
| square_nut | 96 | 4,658 / 6,066 / 8,421 | 1,679 / 2,268 / 2,926 | 182/245 = **74%** | 48 |
| link | 73 | 5,242 / 5,942 / 6,497 | 2,154 / 3,017 / 3,082 | 65/146 = 45% | 0 |
| disc | 10 | 7,887 / 9,822 / 9,822 | 3,373 / 5,675 / 6,702 | 10/20 = 50% | 0 |
| plate（最接近本项目的域） | 360 | 8,527 / 14,414 / 21,633 | 2,899 / 5,654 / 11,991 | 250/1,010 = **25%** | 21 |
| pin | 63 | 5,139 / 6,273 / 7,681 | 3,545 / 4,655 / 5,443 | 5/68 = 7% | 0 |
| eyebolt | 27 | 5,994 / 8,964 / 9,126 | 2,594 / 4,179 / 4,407 | 0/54 = 0% | 0 |
| **合计** | 715 | — | — | **660/1,715 = 38.5%** | — |

整页在预算内的只有 **3/715**。各族 SVG 渲染对自带 PNG 的 line F1（每族前 5 行）在 0.91–1.00。
标注类型共九种：linear / diameter / radius / angle / fillet / chamfer / projection / note / label。

**过程中抓到并修掉的缺陷**（①② 目检，③④ 规则验证）：
1. 整圆三点定圆退化——所有孔画成「Ø0」。整圆起点终点重合，改为按圆心 + 半径存。
2. 包围盒按采样点算——法兰顶视图高度成了 67.55 而不是 90。改为按圆心 ± r 求包围盒。
3. HLR 的隐藏边与可见边完全重合（板背面边、通孔底面圆）没合并——`eval_structure` 报 433 条重复线段；补「重合边合并、可见压过隐藏」后降到 70。
4. 校验器自身两处比例尺 bug（2:1 的零件图上量出来是 2 倍）——先错的是校验器，不是数据。

**顺带核实的事实**
- cadquery 文档站（latest）有 `hlr()`，发布版 2.8.0 没有；它的 SVG 导出器把所有边离散成折线。要保留真圆弧，直接调 OCP 的 `HLRBRep_Algo`。
- ezdxf 尺寸探针：线性尺寸 → `LINE`×3 + `INSERT`（箭头）×2 + `MTEXT`×1 + `POINT`×3；直径 → `INSERT`×1 + `LINE`×1 + `MTEXT`×1（文字 `%%c5`）+ `POINT`×2。标准家具可以白拿，但要自己转 SVG、解 `%%c`。
- 现有 `pdftocairo -svg` 路线的 GT 里 `<text>` 数为 0（`trident-buildplate-250.svg`：708 个 `<use>` 字形轮廓）；`scripts/h006_ood_score.py:17-18` 的文字召回是宽松子串口径。
- 真实图文字层里直径符号基本不在：458 个片段里 1 个带 Ø，18 个是 `n`/`q` 单字母——符号来自 AutoCAD 的 AIGDT 字体，单独成片段（`'v','n','6.5 ','x',' 3.0'` 即沉头孔标注）。字母到符号的映射表未核实。

### 改变了哪一个取舍

1. **技术栈**：从「FreeCAD TechDraw」改为「纯 pip 栈」——零安装、CPU、可进 CI；FreeCAD 不再是前提（K1 的那道审批可以撤）。事后路 C 读 FreeCAD 源码补了一刀：不加载图形界面时 `exportPageAsSvg` 根本调不到（它在 `TechDrawGui`），带尺寸的整页只能导出 DXF——即便装了 FreeCAD，尺寸图元还是得自己画。
2. **v1 范围**：自动布局不是 v1 的拦路虎——两档规则够出可行性下限；真正的缺口是特征级尺寸（台阶长、孔位、半径、角度、公差）与避让，要单独立项，不要混进 v1。
3. **样本单位与序列长度**：带尺寸的图比 CAD-VGDrawing 长一个量级。现行配置下整页几乎全部超预算（DraftForge 3/715、真实图 15/20），单视图也只有 38.5% 装得下，且**强烈依赖零件族**（键 86%、方螺母 74%、板类 25%、吊环螺栓 0%）。v1 若要训练，三件事必居其一：以「单视图 + 该视图的尺寸」为样本单位并按族筛短的、把 `max_seq_len` 从 3072 提到 8k–16k（底模上限 32,768；显存与耗时未测）、或接受只覆盖简单族。压缩写法救不了。
4. **真实图测试集**：PyMuPDF 路线优于现有 `pdftocairo` 路线（保留真文字）。要补两件事：符号字体映射表；裁剪与线宽处理（Voron-0 的 4 张 F1 只有 0.85–0.87，原因未诊断完）。
5. **评测工具**：`eval_structure` 能当 GT 卫生检查器用（抓到了真缺陷），但需要**分层模式**——合成图上标注家具贡献 234 条告警里的 164 条；在真实整页上每张报 20–1,306 条，不能直接用。
6. **本实验的生成器不再作为数据来源**（跑完之后才发现）：Hugging Face 上 `dattasid/draftforge-cad-engineering-drawings` v2.0（2026-12-14，CC BY 4.0）已经给出 22,171 张带尺寸的完整图纸，每行带 SVG（语义类名分层、每个尺寸一个 `<g id>`）、PNG、CadQuery 脚本和结构化标注；主会话抽了 disc 测试集 10 行一手核实（SVG 渲染对自带 PNG 的 line F1 中位 0.974）。它的生成管线没有发布。exp002 的生成器只剩两个用处：证明纯 pip 栈可行、给校验器当靶子。详见 `docs/research/003_dimensioned-drawing-dataset/`。

### 边界

10 个简单板类 / 回转类零件、单一图幅（A3）、第一角投影、半天、单人。不代表复杂零件（曲面、螺纹、焊接符号）、GD&T、尺寸在多视图间的分配，也不代表生成图「好看」——那一步只有人能判。

### 复跑

```bash
uv run --no-project --python 3.12 --with cadquery --with ezdxf python \
    docs/experiments/exp002-dimensioned-svg-smoke/synth_drawing.py \
    --out _tmp/20261219-exp002/synth --summary _tmp/20261219-exp002/results_synth.json
uv run --no-project python docs/experiments/exp002-dimensioned-svg-smoke/extract_pdf_layers.py \
    --pdf-dir _tmp/20261209-issue18/ood/pdf --out _tmp/20261219-exp002/real \
    --summary _tmp/20261219-exp002/results_real.json
DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib uv run --no-project python \
    docs/experiments/exp002-dimensioned-svg-smoke/validate_outputs.py \
    --synth _tmp/20261219-exp002/synth --real _tmp/20261219-exp002/real \
    --ood _tmp/20261209-issue18/ood --out _tmp/20261219-exp002/results_validate.json
uv run --no-project --with "tokenizers<1" --with pyarrow python -I \
    docs/experiments/exp002-dimensioned-svg-smoke/token_lengths.py \
    _tmp/20261219-exp002/usvg-tokenizer/tokenizer.json \
    _tmp/20261219-exp002/draftforge-data/disc-test.parquet \
    "_tmp/20261204-ac-overlays/data/*.svg" "_tmp/20261219-exp002/synth/*.svg" \
    "_tmp/20261219-exp002/real/*.svg" docs/experiments/exp002-dimensioned-svg-smoke/results_tokens.json
```

入库的只有本文件、五个脚本、五份汇总 JSON（`results_*.json`）；SVG / PNG / DXF / parquet 在 `_tmp/`。
磁盘：cadquery 及其依赖落进 uv 缓存（下载约 260 MB），项目 `.venv` 未动。

**两次「尺子先错」**（都发生在核实 DraftForge 时，记下来免得下次再犯）：
- 拿 cairosvg 的 SVG 掩码去比被我非等比拉伸过的 PNG，得出「line F1 只有 0.39」；改成同样的等比留边后是 0.974。
- 在 1600 px 的整页渲染图上看不见剖面线，就断定「剖面线放错了位置」；放大到 2600 px 裁切后剖面线在。**低分辨率目检不能当证据。**
