# exp003 · 在 DraftForge 单视图与真实图纸上量底模离得多远

> 2026-12-19 起跑。对应 issue #32（h009 基线）。假设卡：`research/h009-dimensioned-svg/hypothesis.md`；
> 偏离登记：`research/h009-dimensioned-svg/implementation-notes.md`。
> **从「假设」到「冒烟白名单」是跑前写死的判据，由单独一个 commit 冻结（轻量冻结，Sato 2026-12-19 拍板，
> 不走 prereg + receipt）。冻结之后只许在「结论」与「复跑记录」两节追加。**
> **状态：已冻结（2026-12-19）。冻结 commit 即写入本行的 commit；各判据文件的 SHA-256、冻结 commit 哈希、
> 评审产物与登记限制见 `freeze-receipt.json`（下一提交）。**
> 过程产物（裁图、目标 SVG、模型输出）在 `data/draftforge-subset/` 与 `_tmp/`，不入库；入库的是本文件、
> `draftforge-test-manifest.json`、`subset.json`、`ruler_selftest.json`、`real_scores.json`、`bundle.json`、`scores.json`。

## 假设（跑之前写死）

**H（可测）**：在 DraftForge v2.0 测试分片的单视图上，base 模型贪心输出的 line F1 与尺寸数字召回可以复现地测出来，
且读数按下面的决策规则唯一落入「差得远 / 差得近 / 不确定」之一。

**跑前预测**（先验，不进决策规则，跑完逐条对照；见假设卡）：L1 line F1 0.75–0.90、可渲染率 ≥ 0.90、
尺寸数字召回 0.85–0.98。按规则最可能落「不确定」，其次「差得远」。

## 数据（跑之前写死）

- 数据集 `dattasid/draftforge-cad-engineering-drawings`，tag **v2.0** → commit `c9bd71eaf44075f8a589f38297d5b4312cd9dafa`，**CC BY 4.0**。
- 只取 20 个零件族的 `test-00000-of-00001.parquet`：2,218 张图纸、252,361,044 字节；逐文件 SHA-256 与 git-lfs 指针一致，
  `split` 列全为 test。清单：`research/h009-dimensioned-svg/draftforge-test-manifest.json`。
- 不取：`data/dirty/*`、任何 `train-*`、`data/extra.parquet`。测试行带 canary，不进训练数据，不进公开产物；
  入库文件只含 id、哈希与计数，不含 SVG、PNG、标注文字、canary。

## 一个样本是什么（跑之前写死）

一张图纸的一个视图：

- **裁图框** = 该视图组 `<g id="view-NAME">` 全部绘制内容的光栅包围盒 + 12 px，钳在纸内。
- **目标 SVG** = 整页 `<style>` + 该视图组（几何、尺寸线、箭头、剖切符号、视图标题），viewBox 与裁图框同框。
- **输入图** = 数据集自带 PNG 按同一框原样裁切（透明铺白）。推理时按部署口径等比放大贴合 2048、灰 (127,127,127) pad。

**为什么不用 `meta.views[].box`**（issue 验收条 2 的字面写法）：那个框只是几何包围盒，90.1% 的尺寸标注落在框外；
而 cairosvg 渲染根 `<svg>` 时不按 viewBox 裁切，带留白的视口会把框外的标注画进留白区，裁出的 PNG 里却没有——
真值对自己的 line F1 只有 0.89–0.99。改用内容包围盒后中位 1.000。

**内嵌插图**：21%–41% 的行在纸面层内嵌 base64 等轴测插图（`<image id="iso_inset">`），不属于任何视图组；
目标里天然没有，整页 token 数在剥离前后各记一次。

## 准入规则（跑之前写死）

一个视图入样须同时满足：

1. **邻视图墨占比 ≤ 3%**：裁图框内、不属于本视图组掩码的整页墨（去插图后整页光栅化与本视图组掩码的逐像素差；
   两视图重叠的像素归本视图）÷ 框内全部墨。
2. **真值对真值 line F1 ≥ 0.95**：裁出 PNG 的掩码对目标 SVG 的渲染（512 px / 2 px / ink 200，
   PNG 经 cairosvg 同一条路径缩放居中，两侧同构）。

5,160 个视图里合格 **4,193**（81.3%）；被拒 967：邻视图墨 594、两者皆不达标 273、仅真值保真度 100。
逐族数字见 `subset.json` 的 `candidates.by_family`。

## 抽样规则（跑之前写死）

种子 `20261219`。层内先按 `sha256(种子|图纸 id|视图名)` 排序，再按族等额取：配额按每层候选视图数用 `allocate()` 分——
总数等额，余数给候选池更大的族（并列按族名字典序）；某族因 `part_id` 已用而跳过的名额不补额；三层按 smoke → L1 → L2
顺序取，`part_id` 全局只用一次（同一 part 的全部图纸与视图只入样一个；一张图纸最多一个视图）。当前冻结 draw 三层均抽满
3 / 100 / 20；若抽不足计划件数，派生脚本退出、不产出子集。层与规模：

| 层 | 规模 | 定义 | 用途 |
|---|---|---|---|
| 冒烟 | 3 | 预算内池 | 只校准耗时与可渲染性，**不入评** |
| L1 | 100 | 目标 ≤ 2,011 tokens（现行训练配置的 SVG 目标预算） | 主读数、决策规则 |
| L2 | 20 | 目标 > 2,011 tokens | 只作描述与耗时 / 截断读数，**不进决策规则** |

预算 2,011 的算法与 `train_lora.SvgCollator` 一致：3072 − 1 − 1057 − ` SVG:` 的 2 个文本 token（真实 tokenizer，ids `[125430, 28]`）− 1。

**预算内的选择偏差，有数**：合格视图里预算内 1,583 个、预算外 2,610 个；预算内平均 2.87 条标注 / 视图
（12.8% 没有任何标注），预算外 6.03 条。**吊环螺栓、主连杆、翼形螺母三族预算内合格视图为 0**，L1 覆盖不到它们。

### 冻结下来的子集（`subset.json`）

| | 冒烟 | L1 | L2 |
|---|---|---|---|
| 件数 | 3 | 100 | 20 |
| 覆盖族数 | 3 | 17 | 20 |
| 族分布 | plate / shaft / square_nut 各 1 | clevis 1、locknut 2、pin 5，其余 14 族各 6–7 | 每族 1 |
| 目标 token 中位 / 最大 | 896 / 1,351 | 1,488.5 / 2,009 | 3,094.5 / 8,042 |
| 输入放大倍数 中位 / 最大 | 5.1× / 11.4× | 3.9× / 13.7× | 3.1× / 7.8× |
| 放大倍数分箱 ≤3× / 3–6× / >6× | 1 / 1 / 1 | 32 / 44 / 24 | 9 / 10 / 1 |
| 带尺寸文字的视图（`dim_token_recall` 有定义） | 3 | 95 | 19 |
| 带数字尺寸 token 的视图（`dim_numeric_recall` 有定义） | 2 | 82 | 18 |
| 每视图唯一数字尺寸 token 合计（中位） | 2（1） | 145（1） | 57（2） |
| 真值对真值 F1 最小 | 0.9999 | 0.9595 | 0.9637 |

（「带尺寸文字 / 带数字尺寸 token / 唯一数字 token 合计」几行是派生时按目标 SVG 统计的补充数，不在 `subset.json` 的
items 明细里；硬锚是下面两个 SHA-256，重跑派生可得同样数字。）

`items.jsonl` SHA-256 `f620834a5e6b42c26f9f8e5d5037a3145f8ca70219db16774de75f919b9fce14`；
`candidates.jsonl` SHA-256 `cd234ff39fb85d90af4e3e6fcb6009b1043472f597426584e6a1aeecba4b22d7`。

## 评分口径（跑之前写死）

**主读数（进决策规则，只看 L1）**

- **A · line F1**：`eval_render.score_one(生成, 目标, 512, 2.0, 200)`，原样调用；不可渲染或无输出记 0；报全样本均值，附可渲染均值、中位、p10 / p90。
- **B · 尺寸数字召回**：`h006_ood_score.text_metrics`（大写子串匹配，宽松、不看位置），参考集合是**目标 SVG 里尺寸组的文字**
  （`<g id="d_…">`、`dN`、`dN_…`、参考尺寸 `r_…`；标题与剖切符号不算）。只在该视图带数字尺寸 token 的件上有定义
  （L1 里是 82 件；h006 的 numeric token 要求整串匹配 `^\d+(\.\d+)?$`，`Ø18` 这类带前缀的整串不算——95 个带尺寸文字的视图里
  82 个有数字读数），不可渲染的件记 0。
- 可渲染率。

**诊断读数（不进决策规则）**：精确整串命中（尺寸文字 / 全部文字）、对全部文字的召回（h006 原口径）、几何层 F1
（双方剔除 `<text>`）、对输入 PNG 的 F1、输出 token 数、是否撞 12,288 token 上限、单图耗时；按族、放大倍数、投影法、视图类型分组。

### 尺子灵敏度（跑前，已知答案；`ruler_selftest.json`）

真值扮演模型，对 L1 前 20 + L2 前 5 共 25 件施加已知扰动：

| 对真值做的事 | line F1 | 尺寸数字召回（n=19） | 尺寸整串精确（n=22） |
|---|---|---|---|
| 什么都不动 | 1.000 | 1.000 | 1.000 |
| **漏画全部尺寸**（只画几何） | **0.861** | 0.000 | 0.000 |
| 删掉文字、留下尺寸线 | 0.947 | 0.000 | 0.000 |
| **数字全改错**（每个数字 +1） | **0.995** | 0.052 | 0.005 |
| 整体平移画幅的 3% | 0.570 | 1.000 | 1.000 |

读法：**line F1 管不了尺寸**——在这 25 件对照里，一个完全不画尺寸的模型 F1 仍有 0.861（它还画着几何与尺寸线），
数字全错仍有 0.995。所以决策规则里 F1 那一维（< 0.85）不能解释为纯几何退化，只说明线稿整体比「漏画全部尺寸的真值」
还差约 0.011 以上；尺寸对不对只能靠 B。

### 尺子的其他自检（跑前，已过）

- 错配对照：把第 i 件的目标配第 i+1 件的输入，F1 中位 0.115（L1，最高 0.318）、0.122（L2），真值对真值中位 0.9999 / 1.000。
- 负例一：只把目标视口平移 15%，20/20 跌破准入线（最高 0.467）。
- 负例二：把裁图框放大到整页，20/20 被准入规则拒绝。
- 两遍派生：对入选项重新派生，F1 / 裁图框 / 邻视图墨 / token 数与第一遍完全相同，否则脚本退出。

## 推理口径（跑之前写死）

- 模型 `baidu/Unlimited-SVG`，必须从**魔搭本地快照**加载（`load_with_fallback` 必须返回 `local-snapshot`，不接受回退到默认分支）；
  快照逐文件 SHA-256 写进 `env.json`。贪心 T=0、seed 42、`max_tokens` 12,288；每件只跑一次，不采样、不选优、不后处理。
- 调用 `infer_service.HFBackend.generate(prepared, GREEDY)`（`GREEDY` 即 h007 参照臂同参数：T=0、seed 42、start_index 99、n=1）。
  与 confirm36 参照臂共享这条生成请求，但**不共享失败处理**：h007 的 `greedy_reference()` 带一次固定重试与 selector
  可用性过滤、时限 120 s；h009 直调 `generate`、无重试、时限 900 s。
- 时限：冻结的 `HFBackend` 在 `run_one` 自计耗时 ≥ 0.98×900 s（882 s）时抛 `BackendTimeout`，该件记 `timeout`、不留 SVG。
  诊断另记 `prepare_seconds` 与 `generation_seconds`（仅生成阶段）；`hit_token_limit` 表示生成 token 数达到 12,288 上限
  （与 `run_one.hit_limit` 同判据，不单独证明被截断）。
- 续跑只复用同一静态配置指纹（bundle manifest 哈希、revision、model-dir、limits、时限、GREEDY 参数、运行时 python / torch /
  transformers / modelscope / GPU 名）下的 sidecar，且 `env.json` 的指纹或模型快照逐文件摘要不一致即拒绝运行（须换 `--out`）；
  已有 `env.json` 保留首次记录不覆盖；有旧结果却缺 `env.json` 也拒绝；`status=ok` 的记录必须带匹配的 `svg_sha256` 才可信。
- 模型加载前先解析本地快照（`--model-dir` 或标准魔搭缓存路径，须有 `config.json`），没有就停下（K3），不会去下载。

**参照系**：h007 在魔搭 A10 上、HF 串行贪心 base 臂（`greedy_reference()`：带一次重试与 selector 可用性过滤、120 s 时限、
ModelScope master 快照、无模型文件哈希）于 confirm36（同域）上的 line F1 均值 **0.9357**（中位 0.9555、最低 0.7087）
= `runs/h007/bench_confirm_modelscope.json` 的 `rows[].base_f1` 聚合（不是顶层 `mean_f1_selected` 0.972918——那是自适应策略臂）。
h009 的 GPU 是魔搭「免费 24GB GPU」（型号未定）；同一贪心请求 T=0，作量级参照。另一个同域读数 h002 heldout50 为 0.8565，两者相差 0.08。

## 真实图一臂（已出数，$0；`real_scores.json`）

20 张 Voron 图纸（GPL-3.0，单独成集）。复用 h006 的 base 输出（vLLM 贪心，Modal L4，2026-12-11），不重新推理：

| 真值 | line F1 | 几何层 F1（双方剔除文字） | 文字召回（宽松子串） | 数字召回（宽松） | 整串精确 |
|---|---|---|---|---|---|
| `pdftocairo` 轮廓（h006 原口径） | **0.8848**（逐件复现 h006） | 不可比，不报 | 0.9226 | 0.9863 | — |
| PyMuPDF 抽取的带文字 SVG | **0.8798** | 0.8520 | 0.9332 | 0.9949 | **0.8323** |

`pdftocairo` 真值的文字是字形轮廓，剔 `<text>` 剔不掉，两侧不同构，所以不报它的几何层。
整串精确一栏的参考是 458 个 PyMuPDF 文字片段；该抽取器会把一条标注拆成多个片段（如沉头孔的 `'v','n','6.5 '`），精确口径可能低估。

## 完成标准（跑之前写死）

| # | 标准 | 判法 |
|---|---|---|
| S1 | 取数清单：20 族 test 分片，逐族 SHA-256、版本、许可、行数入库 | `draftforge-test-manifest.json`；重跑取数脚本全部 `kept` |
| S2 | 派生脚本可复跑 | 两次全量运行的 `items.jsonl`、`candidates.jsonl` 逐字节一致 |
| S3 | 抽样规则先写死再跑 | 本文件 + `subset.json` 的 `rules`；被排除的族与比例在 `candidates.by_family` |
| S4 | 真实图一臂 | 对 `pdftocairo` 真值逐件复现 h006；带文字真值的新读数并列 |
| S5 | base 读数齐全 | 有生成结果的件数 ≥ 计划件数的 90%：全量 L1 ≥ 90 / L2 ≥ 18；缩规模 L1 ≥ 54 / L2 ≥ 11；A、B、可渲染率、token、截断、耗时逐件落盘 |
| S6 | 结论写明改变了哪一个取舍 | 按「决策规则」一节宣判，并在 issue #32 评论 |

S1、S4 已满足；S2、S3 在冻结 commit 时满足；S5、S6 等推理。

## Kill criteria（跑之前写死）

- **K1 尺子自检不过**（L1、L2 每层真值对真值中位 < 0.98——smoke 不入评、不设此门槛；或任一负例护栏通过）→ 不跑 GPU，
  先修尺子。由派生 `self_check` 在写出任何产物之前自动检查并强制（不过则脚本退出、不写文件）。——已通过。
- **K2 冒烟 3 件里有 ≥ 2 件不可渲染**（按正式评分同一条渲染路径 `h009_score.py --layers smoke` 判 `renderable=false`）
  → 停，先诊断输入口径，不直接跑全量。
- **K3 环境**：免费池无资源、依赖装不上、模型快照加载失败 → 停并报告，不改脚本硬扛。
- **K4 耗时**：按下面「冒烟白名单」算出的 T_full > 9 h → 用缩规模计划（L1 60 / L2 12）；若对应 T_red > 9 h → 停并报告。

派单优先级：K3（环境 / 本地快照 / 额度）→ K2（冒烟可渲染）→ K4（耗时）；前一项停即停，不看后一项。

## 冻结后允许的调整（冒烟白名单，跑之前写死）

冒烟 3 件不入评。它们的输出**只许**用于下面两件事：

1. **定规模（唯一规则，K4）**：用冒烟件的 `generated_tokens` 与 `generation_seconds` 算吞吐 r = Σ generated_tokens ÷ Σ generation_seconds
   （tokens/s）。任一件缺 `generated_tokens` 或 `generation_seconds` 非正数 → 无法折算 → 不缩不跑，停下报告。
   估算全量耗时 T_full = (1,488 × 100 + 3,094.5 × 20) ÷ r，缩规模耗时 T_red = (1,488 × 60 + 3,094.5 × 12) ÷ r
   （各层目标 token 中位 × 件数）：
   - T_full ≤ 9 h → 全量计划（L1 100 / L2 20）；
   - T_full > 9 h 且 T_red ≤ 9 h → 缩规模计划（推理 `--limit-l1 60 --limit-l2 12`；评分 `--l1-plan 60 --l2-plan 12`；
     计分池按冻结顺序取前 N 件，未跑的件不计 0、不算缺失；守卫与 S5 按计划规模算）；
   - T_red > 9 h → 停并报告（K4）。
2. **触发 K2** 停下。

冒烟件的任何**质量读数**（F1、召回、目检印象）不得用于调整口径、阈值或子集。白名单之外的任何改动都等于重新冻结：
另起一个 commit，并在 `implementation-notes.md` 的 Deviations 里写明改了什么、为什么。

## 决策规则（阈值 Sato 2026-12-19；参考集合、两条守卫与缩规模计分池在冻结前细化，见 Deviations D7 / D11 / D12 / D13 / D14）

主读数取自 L1：**A** = line F1 全样本均值，**B** = 尺寸数字召回（`dim_numeric_recall`）。

先过守卫，任一不满足即 **不确定**：L1 有生成结果的件数 < 计划规模的 90%（计划 100 → 90 件，缩到 60 → 54 件）。
「有生成结果」= 通过 sidecar 校验的 `status = ok` 输出（见下）；空输出、timeout、error 与无 sidecar 的输出都算缺失、计入 `missing_outputs`。
其余守卫：
L1 带数字尺寸 token 的件数 < 计划规模的 60%（计划 100 → 60 件，缩到 60 → 36 件）；A 或 B 无定义。两项门槛都按计划规模算、
向上取整。`min_dim` 守的是目标里带数字尺寸 token 的视图数（结构属性、由冻结子集决定：L1 82/100，前 60 件 50），
不是模型读数的覆盖率。判决用的 A、B 就是报告里的 6 位小数均值（逐件 line_f1 保留 6 位，召回沿用 h006 的 4 位），
阈值比较直接对这些报告值做、不再提高精度。评分前校验 `items.jsonl` 的 SHA-256 等于冻结值、逐件裁图与目标哈希；
评分必须读 `--gen-dir` 父目录的 `env.json`（推理 run 写的 `limits` / `config_fingerprint`），计划取自它的 `limits`
（`--l1-plan` / `--l2-plan` 若给必须与之一致），计划只允许全量 `(100, 20)` 或缩规模 `(60, 12)`；
评分只接纳「sidecar 合法且输入哈希相符、`status = ok`、`.svg` 哈希等于 sidecar 的 `svg_sha256`」的输出，其余一律按缺失计
（原因记进报告的 `missing_reasons`）；不可渲染的输出对 A 与 B 都记 0（无参考的件仍为 None）。

| 档 | 条件 | 对应的取舍 |
|---|---|---|
| **差得远** | B < 0.90 **或** A < 0.85 | 基线本身就是贡献；「带尺寸单视图 → 矢量」基准立项；#35 训练探针优先于 #33 |
| **差得近** | B ≥ 0.97 **且** A ≥ 0.916 | 几何层面没有可做的；重点挪到 #33 尺寸级指标，以及 L2 / 整页这类更难的层 |
| **不确定** | 其余 | 等 #33 的尺寸级读数补齐再定方向 |

三档互斥且穷尽（在读数空间上枚举验证，`scripts/test_h009_score.py`）。A 的两个门槛有意留宽：两个同域参照相差 0.08，
且「完全不画尺寸」的 F1 是 0.861。

## 限制（跑前已知）

- B 是宽松子串匹配且不看位置："15" 算命中 "5"，数字落到别的尺寸线上也算对。逐条核对要等 #33。
- line F1 把文字墨算进去，字形渲染差异是它的噪声；它对「有没有尺寸、数字对不对」几乎不敏感（见灵敏度表）。
- L1 有选择偏差：预算内 = 短输出、标注少，不易截断、不易跑飞。结论只对「可训练子集」声称；L2 只描述、不判决。
- 小视图被放大 5–14× 后线宽、字高与模型的训练分布不同；放大倍数逐件记录并分箱报告，但不做校正。
- 三族（吊环螺栓、主连杆、翼形螺母）预算内无合格视图，L1 覆盖不到。
- 冻结的是「HF 串行贪心」这一条推理路径；真实图一臂是 vLLM 贪心，两臂后端不同，不跨臂比较。
- 真实图只有 20 张、单一来源（钣金 / 铝板切割件），PyMuPDF 真值有已知缺陷（直径符号多不在文字层、AIGDT 字体映射未核实）。
- **非盲**：AI 在跑前看过 DraftForge 测试分片的全部统计与冒烟件的输出；冒烟件不入评。
- 冻结强度是「单独 commit + 推送」，没有人工签名的 receipt。

## 结论（2026-12-20）

**按冻结决策规则：不确定**（不满足「差得远」，也不满足「差得近」）。

| 主读数（L1，n=100；全量计划 100/20；`scores.json`） | 读数 | 冻结阈值 | 落档 |
|---|---|---|---|
| A · line F1 全样本均值 | **0.863329**（可渲染均值 0.87205；中位 0.9106；p10 0.6915；p90 0.9851；最低 0.0；<0.5 共 2 件） | 差得远 < 0.85；差得近 ≥ 0.916 | 两带之间 |
| B · 尺寸数字召回（n=82） | **0.97561** | 差得远 < 0.90；差得近 ≥ 0.97 | 过差得近线 |
| 可渲染率 | **0.99**（1/100 不可渲染：`locknut-1400281-d0__front`，输出 XML 标签不匹配、`status=ok`、656 tokens → 按规则记 0） | — | — |

- 守卫：L1 有生成结果 100/100 ≥ 90；带数字尺寸 token 82 ≥ 60 → 通过。`missing_reasons` 为空（120 件的 sidecar 全部合法、输入哈希相符、`status=ok`、svg 哈希相符）。
- 判决：B 0.97561 ≥ 0.97，但 A 0.863329 < 0.916 → **不确定**；按冻结规则「等 #33 的尺寸级读数补齐再定方向」。
- **改变了哪一个取舍**：按冻结规则，两个方向分支（远 → 基线即贡献、探针优先；近 → 重点挪 #33）都没有触发——本基线不替人改变「基准是否立项」；它的产出是这套可复算的读数与诊断，留给 #33 合读。观测（不进判决）：B 高而 A 居中带，几何保真度是比「文字在不在」更弱的一维。
- 完成标准：S1–S4 已在冻结前满足；S5（120/120 有生成结果；读数逐件落盘）、S6（按决策规则宣判并评论 issue #32）本步满足。

### 分层与诊断（描述性，不进决策规则）

| 层 / 切片 | n | 可渲染率 | line F1 均值（全样本记 0） | 尺寸数字召回 | 整串精确（尺寸文字） |
|---|---|---|---|---|---|
| L1（预算内） | 100 | 0.99 | **0.8633** | 0.9756（n=82） | 0.9789 |
| L2（预算外） | 20 | 1.00 | **0.9076** | 0.9974（n=18） | 0.9961 |

- L1 按放大倍数：≤3× 0.8226（n=32）· 3–6× 0.8612（n=44）· >6× 0.9215（n=24）——不呈单调关系。
- L1 按投影法：第一角 0.8633（n=53）· 第三角 0.8633（n=47）。
- L1 按族（line F1）：clevis 0.989（1）· key 0.968（7）· flangehousing 0.948（6）· square_nut 0.947（7）· pin 0.942（5）· plate 0.926（7）· linearblock 0.911（7）· pillowblock 0.865（7）· knob 0.849（7）· shaft 0.850（7）· lever 0.856（6）· disc 0.844（6）· graphlink 0.827（6）· conrod 0.808（6）· hexnut 0.760（6）· link 0.744（7）· locknut 0.476（2，含那件不可渲染）。
- 其它诊断（L1 / L2）：几何层 F1（双方剔除文字）0.8597 / 0.9043；对输入 PNG 的 F1 0.8660 / 0.9093；对全部文字召回 0.9756 / 0.9974；精确整串（全部文字）0.9737 / 0.9961；输出 token 中位 620 / 778（最大 1,082 / 1,666，无一件撞 12,288 上限）；生成耗时中位 16.8 s / 20.7 s（p95 25.9 / 32.5 s）。
- 跑前预测对照（不进判决）：L1 line F1 0.75–0.90 → 0.8633 ✓；可渲染率 ≥0.90 → 0.99 ✓；尺寸数字召回 0.85–0.98 → 0.9756 ✓（近上限）；**精确整串文字召回 0.55–0.85 → 实际 0.9789，远高于预测**（宽松子串与整串精确几乎相同：模型把尺寸文字原样写出；但位置/归属对错仍待 #33）；L2 可渲染率低于 L1 → 实际 1.00 > 0.99 ✗（方向相反）；判决最可能不确定 → 不确定 ✓。
- 与参照的量级：L1 line F1 0.8633 低于 h007 confirm36 贪心臂（A10、HF 串行、`greedy_reference`）0.9357 约 0.072、高于 h002 heldout50 0.8565 约 0.007；两参照与本次的后端/图分布不同，只作量级对照，不跨臂下结论。
- 边界（照冻结限制）：B 是宽松子串、不看位置；L1 只覆盖 17 族（吊环螺栓、主连杆、翼形螺母缺）；非盲；单次采样（贪心 T=0、seed 42）；魔搭免费 24GB GPU A10。

## 复跑

依赖：Python 3.12 + `uv run --no-project --with pyarrow --with "tokenizers<1"`（派生）；`--with numpy --with scipy`（评分）；
`--with pillow --with cairosvg`（cairosvg 另需系统 cairo / pango 与字体；macOS 上设 `DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib`）。
tokenizer 是模型仓库公开的 `tokenizer.json`（SHA-256 见 `subset.json` 的 `tokenizer.sha256`，取自 `baidu/Unlimited-SVG`，不入库）。

```bash
# 取数（幂等）与派生子集（约 35 分钟；两次运行逐字节一致）
uv run --no-project --with pyarrow python -I scripts/h009_fetch_draftforge.py \
    --out data/draftforge --manifest research/h009-dimensioned-svg/draftforge-test-manifest.json
DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib uv run --no-project --with pyarrow --with "tokenizers<1" \
    python -I scripts/h009_make_subset.py --data data/draftforge \
    --manifest research/h009-dimensioned-svg/draftforge-test-manifest.json \
    --tokenizer _tmp/20261219-exp002/usvg-tokenizer/tokenizer.json \
    --out data/draftforge-subset --summary docs/experiments/exp003-dimensioned-baseline/subset.json

# 尺子自检、真实图一臂
DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib uv run --no-project --with numpy --with scipy \
    python -I scripts/h009_score.py --subset data/draftforge-subset --selftest \
    --out docs/experiments/exp003-dimensioned-baseline/ruler_selftest.json
DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib uv run --no-project --with numpy --with scipy \
    python -I scripts/h009_score.py --real \
    --gen-dir _tmp/20261209-issue18/ood-eval/gen --ood-dir _tmp/20261209-issue18/ood \
    --pymupdf-dir _tmp/20261219-exp002/real \
    --out docs/experiments/exp003-dimensioned-baseline/real_scores.json

# 评分（推理结果取回后）
DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib uv run --no-project --with numpy --with scipy \
    python -I scripts/h009_score.py --subset data/draftforge-subset --gen-dir <结果>/gen \
    --out docs/experiments/exp003-dimensioned-baseline/scores.json [--l1-plan 60 --l2-plan 12]

# 回归测试（106 项，$0）
uv run --no-project python scripts/test_h009_fetch.py
DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib uv run --no-project --with "tokenizers<1" python scripts/test_h009_make_subset.py
DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib uv run --no-project --with numpy --with scipy python scripts/test_h009_score.py
uv run --no-project python scripts/test_h009_modelscope_infer.py
```

tokenizer 文件是模型仓库里公开的 `tokenizer.json`（SHA-256 记在 `subset.json`），在 `_tmp/` 下，不入库；丢了可重新下载。
GPU 那一步的操作见 `research/h009-dimensioned-svg/MODELSCOPE-INFER.md`。

### 复跑记录（2026-12-20，魔搭免费 24GB GPU）

- 实例：魔搭 Notebook 免费 GPU 24GB（`NVIDIA A10`，`torch 2.13.0+cu130` / `transformers 4.46.3` / `modelscope 1.40.1` / Python 3.12.13）；
  模型从本地快照加载：`/mnt/workspace/.cache/modelscope/models/baidu--Unlimited-SVG/snapshots/master`（`model_source=local-snapshot`，18 个文件 SHA-256 记在 `env.json`）。
- 上传包：`_tmp/20261219-issue32/usvg-h009-infer-bundle.zip`（1,689,909 B，SHA-256 `e11cb5d0a1b0145b86da0675abf728a2eb4bd153ee21d725e904878bc1294a55`，与 `bundle.json` 一致）；解压到干净 `bundle/`，`python -B` 运行。
- 冒烟 3 件：3/3 `ok`（545 / 396 / 395 tokens；生成 17.9 / 11.2 / 11.1 s），本地 `h009_score.py --layers smoke` 判 `renderable=1.0`（K2 通过）；吞吐 r = 1,336 / 40.2 ≈ 33.2 tokens/s → T_full = 1.76 h ≤ 9 h → **全量计划（L1 100 / L2 20）**。
- 全量（nohup 脱离终端）：120/120 `ok`、`empty/timeout/error` 0、`hit_token_limit` 0；wall 2,108.3 s（≈35.1 min）；模型加载 69.7 s、模型摘要 6.4 s；L1 生成 p50 16.8 s（p95 25.9 s）、L2 p50 20.7 s（p95 32.5 s）。
- 取回：`usvg-h009-results.zip`（204,794 B，SHA-256 `00935cd97d92fb13ff651c4808ba326b731cde19d8eee0b20cad9a5a83a10214`，`_tmp/20261219-issue32/modelscope/`，不入库）→ 本地评分：
  `h009_score.py --subset data/draftforge-subset --gen-dir <unzip>/out/gen --layers L1,L2 --out docs/experiments/exp003-dimensioned-baseline/scores.json`
  → `scores.json`（SHA-256 `69320c1a53d64dcc548ea47309a99fcc950f8468d57a3d769d7fbd3694f7709e`）：verdict `uncertain`（A 0.863329，B 0.97561）。本次未用 `--l1-plan` / `--l2-plan`（全量计划，与 `env.json` 的 `limits {"L1": 0, "L2": 0}` 一致）。
- 实例用完即关（单次剩余时长在跑完时约 3h0m；总免费额度 27h51m 起算）。
