# 两类来源 · 项目下一段是否转向：做含文字与尺寸标注的工程图矢量真值数据集与生成质检管线，后训练降为验证探针

> 2026-12-19。按**谁积累的**分尽：自己积累的、别人积累的。
> **两类进来都问同一句：它今天还算数吗？**
>
> ⚠️ 「都没有所以自己跑」不在这里——**那不是来源，是做法**，见 `gap.md` 的「它们没做的」。
>
> ⚠️ 下面的市场与站点**会变**，用前核一眼；名字对不上就搜同类。**方法不变，名单会老。**
> **这条今天就应验了**：12-04 发布的 DraftForge v1 在 12-14 更新到 v2，而本仓 12-18 的对话还认定这个位置是空的。

---

## 一、自有积累 —— 可照搬，先确认权利与时效

自家旧项目、老代码、团队规约、你自己的东西。

### 怎么查

实跑 `bash ~/.claude/skills/aias-meta-research/scripts/scan-own.sh "尺寸标注"`（2026-12-19）：扫 `/Users/qrq/AI/code` 下 26 个项目的文件、本仓提交历史、Claude Code / Codex 对话记录。结果：「尺寸标注」只在本仓命中（`brief.md` 的不做清单、`registry/decisions.md`、`showcase/README.md`、历次评审留痕）；本仓提交历史无命中；邻居项目里没有相关积累（`01-learning/easy-dataset` 是 `ConardLi/easy-dataset` 的克隆，AGPL-3.0，面向文本微调数据，已排除）。随后主会话逐件读了 `scripts/` 下可复用件的文件头与关键行，并在 `docs/experiments/exp002-dimensioned-svg-smoke/` 里拿它们实跑。

### 登记

| 是什么 | 在哪 | 还算数吗 | 判据 |
|---|---|---|---|
| 渲染指标：可渲染率、线条 F1 | `scripts/eval_render.py:14-21`（定义）、`:159-168`（`svg_to_mask`：cairosvg 直接出 512×512）、`:171-192`（`line_f1`）、`:195`（`score_one`） | **算** | h004 / h005 / h006 冻结链在用；exp002 实测能直接读带尺寸的 SVG（10/10 可渲染）。**坑**：非方形 SVG 被等比缩放后居中留边，拿它比栅格真值时栅格侧必须用同样的留边——exp002 先得出「0.39」，改正后 0.974 |
| 矢量健康指标：节点冗余、重复墨迹、SVG→DXF 完整性 | `scripts/eval_vector_metrics.py:1-40`（文件头）、`:460-473`（viewBox 归一化：512 / max(w, h)）、`:527`（`_parse_svg_safe`）、`:854-862`（`<text>` 只计入 DXF 完整性） | **算** | 68 单测（`scripts/test_vector_metrics.py`）；被 h005 冻结清单绑定，**不得改**，只能在外面包 |
| 结构检查：重复线段、轮廓闭合、端点连接、圆弧 | `scripts/eval_structure.py:1-30`、`:753`（`evaluate_svg`） | **算，但只对「单视图轮廓」成立** | 35 单测；exp002 里它抓到了生成器的真缺陷（重合边 433 条），同时也把标注家具报成问题（合成 10 件 234 条里 164 条；真实整页每张 20–1,306 条）→ 需要分层模式 |
| SVG → DXF 导出 + 独立回读 | `scripts/svg_to_dxf.py:1-30`、`:627`（`export_svg_to_dxf`，`reference_px / reference_mm` 标定）；`scripts/verify_dxf_export.py:1-24`、`:165` | **算** | 20 单测；exp002 实测：带尺寸的 A3 图 10/10 通过回读，73/73 个尺寸能在 DXF 里按毫米量出来 |
| 真实图入库（commit pin + sha256 + 三态校验） | `scripts/h006_ood_prepare.py:1-30`（`pdftocairo -svg` / `-png`、`pdftotext`） | **入库部分算，GT 路线要换** | 它产出的 GT 里 `<text>` 数为 0（`_tmp/20261209-issue18/ood/svg/trident-buildplate-250.svg`：708 个 `<use>` 字形轮廓）；exp002 的 PyMuPDF 路线保留真文字 |
| 文字召回 | `scripts/h006_ood_score.py:15-18`、`:48`、`:100-102` | **口径偏松** | 定义就是「大写归一、子串匹配」（`research/h006-vector-eval/ood-eval-plan.md:38`）；不判位置、不判归属 |
| 训练样本构造与长度预检 | `scripts/prepare_data.py:1-30`；`scripts/h005_train.py:214-218`；`configs/*.yaml`（全部 `max_seq_len: 3072`） | **算** | exp002 据此算出 SVG 目标预算 **2,011** tokens，并实测了四类 SVG 的长度 |
| 训练 / 推理入口 | `scripts/train_lora.py:67`（`NUM_IMAGE_TOKENS = 1057`）、`:132-147`（collator）；`scripts/infer_service.py`；`modal/h007_infer.py`；`modal/h006_ood_vllm.py` | **算** | h002 / h004 / h005 / h006 / h007 实跑过；h005 之后登记为「不重复同类 RFT」 |
| 本地真实图纸 | `_tmp/20261209-issue18/ood/`（20 张 Voron PDF + 抽取物）；公开清单 `research/h006-vector-eval/ood-manifest.json` | **算**（GPL-3.0） | 20/20 validated（2026-12-09） |
| 自己跑的实验 | `docs/experiments/exp002-dimensioned-svg-smoke/`（纯 pip 栈出图、PyMuPDF 抽真实图、token 实测） | **算**（今天） | 假设、完成标准、kill criteria 跑前写死；四份 `results_*.json` 入库 |
| 前两次系统分析 | `docs/research/001_github-refs/`、`docs/research/002_figure-writing-guides/` | **算**（格式与「外部只读借鉴」的先例） | 002 尚未提交、待拍板 |
| 001 克隆的五个参考仓 | `resources/` 现在只有 `figure-guide/`、`writing-guide/` | **不算了**（可重建） | 2026-12-19 `ls resources/` 实测；MolSeek-OCR / Drawing2CAD / star-vector / Unlimited-SVG 都不在盘上 |

⚠️ **不自动可信**：本仓的评测工具是为 CAD-VGDrawing 那种「单视图、纯几何、≤100 条命令」的图写的；放到带尺寸的整页上，同一个工具会从「尺子」变成「噪音源」。**能用，但要先重新定标。**
⚠️ **文档与现实不符的一处**：`research/h006-vector-eval/ood-manifest.json` 把 20 张 PDF 统称 print-to-PDF；路 B 子代理读 PDF 的 Producer 字段后报告：只有 Voron-2 / Trident 是打印生成，Voron-0 的 11 张是 SolidWorks 原生导出（子代理一手，主会话未复核）。

---

## 二、他人积累 —— 只读借鉴，先查协议

### 怎么查

五路只读子代理（A 数据集生态位 · B 真实图纸来源 · C 自动尺寸标注 · D 许可 · E 消费者与评测）+ 主会话抽查源头。
**没有克隆任何仓库**（`clone.sh` 未调用）：把哪些外部仓取进 `resources/` 留给 Sato 拍板，见 `decision.md`。

**抽查记录**（源头对不对 · 方法成不成立）：

| 抽查对象 | 谁先报的 | 主会话怎么复核 | 结果 |
|---|---|---|---|
| DraftForge 的真实一行 | 路 B | 匿名下载 `data/disc/test-00000-of-00001.parquet`（1,208,084 字节），读 10 行的 `svg` / `meta` / `image`，渲染比对 | **属实，且比报告的更近**：每行都带 SVG 与结构化标注 |
| Voron-2 底板 DXF 的实体 | 路 B | `curl` 下载（552,126 字节），数 PAIR 0 行 | 属实：LINE 142 / MTEXT 32 / DIMENSION 12 / CIRCLE 10 / HATCH 4 / LEADER 3 |
| Onshape 条款四句 | 路 B | `curl` 抓条款页（233,567 字节），逐句 `find` | 四句全部命中 |
| HF `morgan/CADExpert_fixed` | 主会话（上一轮） | 读 HF 卡片 | 栅格、Apache-2.0、尺寸只画在图上 |
| DraftForge 预印本是否存在 | 路 E | `curl` 抓 arXiv 摘要页，读标题与日期 | 属实：arXiv 2612.23643，2026-12-15。**主会话此前说的「无论文」作废**（依据是卡片上一句过时的 in preparation） |
| Unlimited SVG Bench 的 Technical drawings | 路 E | `curl` 抓 Bench 与主仓 README，grep 类目行与评分说明 | 属实：14 张；评分是 LLM 裁判 + LPIPS + PSNR |
| CivilCADBench 的确定性评分器 | 路 E | `curl` 抓 arXiv 摘要页 | 属实：摘要原文「a deterministic scorer … on geometry, layers, text, and dimensions」 |
| FreeCAD 无头导出接口的归属 | 路 C | `curl` 抓两个源文件，grep 函数名 | 属实：`exportPageAsSvg` 只在 Gui 模块 |
| DrawScore 的限制句 | 路 E | 未复核（只核了摘要页存在） | 二手 |

路 A 自报的局限：没有实读 DraftForge 的 SVG 正文（本机没有 parquet 读取库）——这一条已由主会话补上（见第一行）。
路 C 自报的局限：没有实机运行任何工具，接口结论全部来自读源码；GitHub 仓库搜索没查完。
路 D 自报的局限：见上文「没取到的」。
路 E 自报的局限：DraftForge 的评测指标没读到（HTML 版不可用、PDF 未读）；2026 年新出的图 → SVG 模型只读了标题。

### 登记

五路都已回报。「读多深」一栏写明是谁读的、读到哪一步。

**a. 数据**

| 是什么 | 在哪 | 协议 | 角色 | 读多深 | 还活着吗 |
|---|---|---|---|---|---|
| **DraftForge** v2.0：`dattasid/draftforge-cad-engineering-drawings` | HF（未 clone；样本在 `_tmp/20261219-exp002/draftforge-data/`） | **CC BY 4.0** | **零件**（直接复用它的数据）+ **要比的**（质量标杆） | 逐条核查：卡片全文 428 行 + disc 测试 10 行实读 + 七个族测试分片 715 张统计（主会话）；路 A / E 各自独立核到同一结论 | v1 2026-12-04、v2 2026-12-14；**预印本 arXiv 2612.23643（2026-12-15）**——卡片上那句 preprint in preparation 是旧的；无配套模型；点赞 1–2 |
| cadsy 样本：`cadsy/cad-technical-drawings`（`liamlee1444/…` 是同一文件树的镜像） | HF | Apache-2.0 | 备选（有 STEP 三维真值、形位公差框与基准定义，是 DraftForge 没有的） | 路 A：文件树 330 个文件（png 131 / json 130 / step 65）；标注键只有 type / view / text / box | 65 零件 × ASME / ISO = 130 张 |
| CADExpert | HF `morgan/CADExpert_fixed`；ModelScope 镜像 `zhuofanChen/CADExpert` | Apache-2.0 | 要比的 | 卡片（主会话）；一个 `metadata.json`（路 A：program_labels「not drawing annotations」） | 14,935 题 / 44,805 张栅格图；HF 原址 401 |
| MechVQA | HF `XiaofengAlg/MechVQA` | Apache-2.0 | 对照（真实图上的问答） | 路 A / E：卡片 + 论文 | 3,371 张真实图 / 13,515 问答；全栅格 |
| engineering-drawings-as1100 | HF `jcrzd/engineering-drawings-as1100` | CC BY 4.0 | 登记 | 路 A：卡片 | 210 张，合成 + 故障注入 |
| Ortho2CAD | arXiv 2607.08891；HF `AdityaJoglekar/…` 的四个 zip | **数据无许可标签** | 登记 | 路 C：论文方法节 | pythonOCC 出图，只标包围盒三个尺寸；另 100 张 FreeCAD 手工标注，论文明说「全特征标注留给未来」 |
| Drawing-Recode | arXiv 2607.27558 | 论文 CC BY-NC-ND；数据未发布 | 登记（需求证据） | 路 C / E：论文方法节 | SVG → 224×224 栅格 |
| LED-BENCH | arXiv 2610.19571 | 论文 CC BY 4.0；数据未核 | 登记 | 路 A：摘要级 | 107 张整页 / 377 问，真实图、栅格 |
| EDVA-Bench | ScienceDB；GitHub `Wanghui298/edva-bench` | 数据 CC BY 4.0；代码 Apache-2.0 | 登记 | 路 A：README + DOI 页 | 25 个合成 DXF（圆 / 弧）；另有 13 张客户图纸不提供 |
| cad-drawing-audit | GitHub `oliver104207-cmyk/cad-drawing-audit` | 仓库 MIT；图纸未单列 | 登记 | 路 A：README | 24 张真实生产图纸 DXF |
| arXiv 2212.00290 的语料 | 论文 | 未声明 | 登记 | 路 A：论文 | 430 张真实 DXF（定制零件电商），未找到公开入口 |
| VoronDesign 四个仓库的图纸（Voron-0 / Voron-2 / Trident / Switchwire） | GitHub；本地已有 20 张 | **GPL-3.0** | 零件（真实图测试集） | 路 B 逐目录清点；主会话复核 DXF 与本地 20 张 | PDF 20 张、DXF 61 个（路 B 清点，未全量复核）；其中带尺寸实体的 DXF 只核实了 1 个 |
| Onshape 免费版公共文档 | onshape.com | 条款授 distribute / sublicense；禁 scraper；API 另有协议 | **候选，未取材** | 只读条款 | 数量未知 |

路 A 已排除、不登记细节的：blueprint2cad（gated）、Blueprint-to-CAD 30K（付费）、`useKled/technical-drawings`（gated · 商业）、`jcrzd/engineering-drawings`（无许可无标注）、各 DXF 目录仓（仅 README）。
路 A 没查成的：Zenodo（403）、TDR（403）、OpenDataLab（接口 404）；Mendeley Data 与 ScienceDB 的站内检索没做。

**b. 榜单与论文**

| 是什么 | 在哪 | 协议 | 角色 | 读多深 | 还活着吗 |
|---|---|---|---|---|---|
| **Unlimited SVG Bench**（官方榜） | GitHub `ernie-research/Unlimited-SVG-Bench`；HF 同名数据集 | 未核 | **要比的**（可对标） | README 全文（主会话） | 2026-12-16；500 张（425 真 + 75 生成）、15 类；**Technical drawings 只有 14 张**；评分 = 视觉检查 50（五个 LLM 裁判）+ LPIPS 25 + PSNR 25；Unlimited SVG 总分 68.59（八家第三），Technical drawings 79.01 |
| Unlimited SVG 技术报告 | arXiv 2612.24780 | 论文 | 要学的（背景） | 摘要（主会话）；正文关键词（路 E：CAD / engineering drawing / tolerance 0 命中） | 2026-12-15；训练用「渲染验证 + 正负反馈 + 强化学习」 |
| DraftForge 预印本 | arXiv 2612.23643 | 论文 | 要学的（它的 benchmark 设置） | 摘要（主会话）；正文未读 | 2026-12-15 |
| CivilCADBench | arXiv 2611.28853 | 论文 | **要学的**（benchmark 设计先例） | 摘要（主会话） | 2026-11-21；土木；232 页 / 28 套；**确定性评分器比到 geometry / layers / text / dimensions** |
| DrawScore | arXiv 2611.24681；代码 `UESTC-Simon/DrawScore` | 论文；代码许可未核 | 需求证据 | 摘要（主会话）；限制句在正文（路 E 引，主会话未复核） | 2026-11-18 |
| Drawing2CAD / CAD-VGDrawing | arXiv 2508.18733；GitHub `lllssc/Drawing2CAD` | 代码 MIT；**数据未声明** | 对照 | 路 D / E | 矢量 SVG 但无尺寸；模型输入是 SVG 不是栅格 |

**c. 工具与管线**

| 是什么 | 在哪 | 协议 | 角色 | 读多深 | 还活着吗 |
|---|---|---|---|---|---|
| FreeCAD TechDraw | GitHub `FreeCAD/FreeCAD`（main） | 未核 | 要学的（只读架构） | 路 C 读 `AppTechDrawPy.cpp` / `AppTechDrawGuiPy.cpp`；主会话 grep 复核接口归属 | 不加载图形界面的 `TechDraw` 模块有 `viewPartAsSvg`（只有边）、`writeDXFPage`（整页含尺寸）、`makeExtentDim`（只给总长 / 总宽）；`exportPageAsSvg` 只在 `TechDrawGui`；issue #5710 已关、#22909 仍开 |
| ezdxf | PyPI | MIT | 零件 | exp002 探针；路 C | `DimensionRenderer`、`SVGBackend` |
| CadQuery / OCP | PyPI | Apache-2.0 / LGPL-2.1（带例外） | 零件 | exp002 实跑 | 2.8.0 |

**d. 许可原文**（路 D 一手，主会话未复核；只登记原文，不下法律结论；只在「自建」路线下才要紧）

| 来源 | 能否再分发 | 原文要点 |
|---|---|---|
| ABC | 有条件——无统一许可 | 「The copyright of the CAD models is owned by their creators.」许可指回 Onshape 条款 |
| Fusion 360 Gallery | **不允许** | 「only for non-commercial research purposes」；禁整体再分发；可随时终止 |
| DeepCAD、Drawing2CAD / CAD-VGDrawing | 无直接条款 | 仓库 MIT 只盖代码；数据未声明 |
| Zero-To-CAD-100k（`ADSKAILab/Zero-To-CAD-100k`） | 明确允许 | Apache-2.0 |
| CAD-Recode 数据集 | 有条件 | CC BY-NC 4.0 |
| 字体：DejaVu、OFL 等宽体 | 明确允许 | 随附声明；不得单卖 |
| 字体：AutoCAD SHX | 未找到 | — |
| 标准：ASME Y14.5、ISO 128 | 文本不允许复制；「按标准画的图 / 图框 / 模板」无直接条款 | ISO 另有 ML / AI 条款 |
| 标准：GB/T | 官方免费公开（仅阅读下载） | 「非采标 31,224 项可在线阅读和下载」 |
| Voron 图纸的派生数据 | 无直接条款 | GPL FAQ：「the copyright status of the output inherits that of the input」；并排聚合允许 |
| Unlimited-SVG | 明确允许 | MIT |

路 D 没取到的：ISO 现时页面（403，经存档读）、GPL FAQ「非软件作品」条目正文、Autodesk SHX 官方许可；没查的：ISO 3098 字体、CC3D 许可。

⚠️ **DraftForge 的事实清单**（主会话一手，2026-12-19）：
- 规模：24,457 行 = 22,171 干净图（`all`）+ 2,186 脏图 + 100 `extra`；18,476 个零件、20 个族；约 10% 零件进测试集，按 `part_id` 切分，测试集自 v2 起冻结并带 canary 串。
- 每行字段：`image`（PNG）、**`svg`（同一张图的矢量版）**、`script` / `script_variant`（CadQuery）、`meta`（JSON）。
- `meta`：`variables`、`check`（体积、包围盒）、`drawing`（投影角、图幅、比例、图框与标题栏框、标题栏字段）、`views`（名称、像素框、px/mm、剖切面）、**`annotations`（每个尺寸的文字、数值、文字框、箭头端点、方向、所属视图、`params` 指向它喂给的脚本变量）**。
- SVG 结构：`<style>` 里按语义类名分层（`.visible / .hidden / .center / .dim / .ext / .leader / .arrow / .text / .thread / .hatch …`），每个尺寸一个 `<g id="d_…" data-kind="…" data-text="…">`，每个视图一个 `<g id="view-…">`。disc 测试 10 行：SVG 13,991–24,044 字符、`<text>` 24–54 个、`<path>` 30–43 个、标注 10–14 条。
- 保真度：SVG 渲染对自带 PNG 的 line F1 中位 **0.974**（最低 0.937，n=10，等比留边口径）。
- 长度：整页 SVG **中位 7,887 tokens**（底模 tokenizer 实测，预算 2,011），10/10 超预算；单视图 `<g>` 中位 3,373，10/20 超。
- 卡片自述的局限：全合成；**「不保证能重新生成」**（生成管线未发布）；布局自动，「偶尔拥挤或不符合制图习惯」；脏图的文字框在换字体后是近似值。
- 路 A 补的一格：它的「尺寸 ↔ 几何」给的是「喂给哪些脚本变量」+ 箭头端点的像素坐标，**不是**「指向 SVG 里哪条边、哪个点」的显式 id。
- 21%–41% 的行在 SVG 里内嵌 base64 等轴测插图（`<image id="iso_inset">`），作目标前须剥离（exp002 实测，单项可达 25 万 tokens）。

⚠️ **读懂 → 自己写，绝不复制粘贴。** DraftForge 是 CC BY 4.0（可署名再用），Voron 是 GPL-3.0（只参考不链接，派生数据须单独成集）；无 license 的数据集不得用。
⚠️ **协议不只回答「能不能用」，还决定「能读到哪一步」。**

---

## 两类都不算数时

本轮两类都算数：他人积累里有一份可直接取用的数据（DraftForge），自有积累里有一整套要重新定标的评测工具。实验（exp002）回答的是「自己造得出来吗」——答案是造得出来，但**不需要造了**。

## 最后

**读，是复用别人的；跑，是长出你自己的。** 这一份只管前半——材料从哪来；
后半在 `gap.md` 与 `decision.md`。
