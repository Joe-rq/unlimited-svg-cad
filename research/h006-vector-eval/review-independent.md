# h006 第二谱系独立复核

> 2026-12-10 ｜ 对象：HEAD `3c12036`（用户所给最终 DIFF 对应的本地提交）
> 范围：核心统计复算、R5 限制登记验伪、指标/扰动/OOD/冻结链独立审查。
> 方法：全量 CPU 重跑 + 标准库独立复算 + 最小反例 + 252 候选仪器化扫描。
> 边界：未改被审脚本和正式 JSON；反例及重跑产物均写 `_tmp/20261209-issue18/`。

## 0. 判决

**不能原样接受“核心结论不受已登记限制影响”。**

- **新增/升级 P0 × 2**：① R5-P1-1（整图累计 1px 阈值）在当前 252 候选上实际触发 12 次；按代码已经声明的“簇级阈值”修正后，dup 头部期望由 **69.35% 降为 67.13%**，完全并列组由 **91.48% 降为 88.70%**，因此 `review-limitations.md:11-12` 对这两个数字的豁免不成立。② 不可见几何进入 dup 分母，能用一条 `stroke="none"` 长线把真实重复更多的候选伪装成 argmin 最优，直接反转选择方向。
- **仍然成立**：F1/selector 对重复画线的盲区、argmax 平局顺序敏感性、当前实现报告的算术复算、h004 冻结链、20 件源 PDF 的 SHA/单页/提取统计及许可元数据。
- **正向 dup 信号没有整体归零**：上述簇级阈值修正后仍约为 **67.13% vs 49.44%** 与 **88.70% vs 59.72%**；但选择已在一个实际件上翻转为仅选 `split_dup`，不能再宣称当前数字“不受影响”。
- **交付证据链不完整**：`runs/h006/` 两份原始报告被 `.gitignore` 排除，最终提交中的读者无法独立复核核心数字。
- **真实 OOD 新反例**：20 件 pdftocairo SVG 全部含空白字形 `<use>`；当前 DXF 遍历把它们全部计为 `unmapped`，造成覆盖率假性下降。

建议 Sato 重新裁决的是 **Phase 1 的 dup 数字与放行措辞**；无需重开训练、GPU 或 h004 冻结实验。

## 1. 独立复算：哪些数字可信

### 1.1 全量重跑逐字节一致

| 验证 | 独立结果 |
|---|---|
| `scripts/test_vector_metrics.py` | **63/63 通过** |
| 36 件 GT 自检重跑 | 与 `runs/h006/metrics_gt36.json` **逐字节一致**；两份 SHA-256 均为 `5baa82356bed06800559495e09f1fe37720fa58a89837be042abc5a37cce4d70` |
| 252 行扰动实验重跑 | 与 `runs/h006/perturbation_report.json` **逐字节一致**；两份 SHA-256 均为 `ffde95fe9a74def56b53ab32034506351eb13d0578091965ab9c3160b72f4738` |
| 报告中的五个代码 SHA | 全部匹配当前文件 |
| h004 freeze-manifest 的 10 个脚本 SHA | **10/10 匹配** |
| `eval_render.py` / `deploy_bestofn.py` | 与 h004 冻结值逐字节一致，DIFF 未触碰 |

这证明“当前 JSON 确由当前代码和输入产生”，不证明指标定义正确。

### 1.2 不调用统计脚本的独立复算

使用标准库重新实现头部组、最优值类、解析期望、秩相关，结果如下：

| 项目 | 独立未舍入值 | 文档展示 | 判定 |
|---|---:|---:|---|
| gap=0.02 随机健康率 | 0.4944444444 | 49.4% | 一致 |
| gap=0.02 dup 健康率 | 0.6935185185 | 69.4% | 一致 |
| gap=0.02 健康率差 | +0.1990740741 | +19.9pp | 一致 |
| exact-top 随机健康率 | 0.5972222222 | 59.7% | 一致 |
| exact-top dup 健康率 | 0.9148148148 | 91.5% | 一致 |
| exact-top 健康率差 | +0.3175925926 | +31.8pp | 一致 |
| gap 随机 / dup 期望 GT F1 | 0.9991494518 / 0.9989168378 | 0.999149 / 0.998917 | 一致 |
| F1 差 | −0.0002326140，即 −0.0232614pp | 约 −0.02pp | 一致 |
| Spearman dup | **0.2753588854** | **文档写 +0.290** | 文档错误 |
| Spearman node | 0.0094218760 | +0.009 | 一致 |

逐候选检查：

- 实际改变的 **20 个 `add_lines`**：selector 与 GT F1 全部恰为 1.0。
- 实际改变的 **36 个 `split_dup`**：selector 与 GT F1 全部恰为 1.0。
- 因此 **F1/selector 盲区成立**。布尔墨迹集合不记录绘制次数，2px 容差又覆盖 0.4/0.5px 偏移，这不是隐藏分母错误。
- first/last argmax 分别为 **36/36 与 0/36**；first 全选 `clean`，last 全选 `split_dup`。它实证的是固定顺序下的平局敏感性，且本实验候选顺序本来就由 `KINDS` 构造，不能当作自然采样中的性能提升。
- exact-top 中随机、dup、node、dxf 的期望 GT F1 **全部为 1.0**；只写“dup=1.0”没有比较信息。

### 1.3 dup 信号的适用边界

`split_dup` 被专门放在 dup 指标的 0.5px 容差内，且所有实际改变的 `split_dup` 都按定义不健康。两种 gap 下，`split_dup` 在 dup 最优值类中的解析被选概率都为 **0**。

所以 69.4%/91.5% 证明的是：**对本合成池专门注入的亚容差重复线有构造内检测信号**。它们不是对真实候选“一般结构质量”的独立验证。文档已有合成池限制和不接生产选择器的约束，这一边界应保留，不能外推。

## 2. P0：R5-P1-1 必须升级，核心 dup 数字不受影响的声明被复算推翻

位置：

- `scripts/eval_vector_metrics.py:58`：常量注释明确写 **minimum per-cluster duplicate length**。
- `scripts/eval_vector_metrics.py:724-749`：实现却先累加所有簇，最后只做一次 `if dup < OVERLAP_EPS`。
- `research/h006-vector-eval/review-limitations.md:11-12`：把 69.4%/91.5% 列为不受限制影响。
- `research/h006-vector-eval/perturbation-conclusion.md:38-49`：对外报告这两个核心数字。

### 2.1 最小反例（已执行）

两个互不相关线族各只有 0.6px 重合：

```text
族 1：M0 0L10 0  M9.4 0L20 0
族 2：M0 20L10 20  M9.4 20L20 20
```

分别计算均为 `dup=0`；合并后当前实现为 `dup=1.2`。这正是已登记问题，不是新语义。

### 2.2 当前 252 候选上的真实影响

独立仪器化扫描重新生成全部 252 个候选，逐簇计算后得到：

| 扫描项 | 当前池结果 |
|---|---:|
| 贪心团 vs 穷举团不同 | **0 / 252**（最大活跃团仅 3） |
| 团内角度修正改变读数 | **0 / 252** |
| 整图阈值 vs 簇级阈值不同 | **12 / 252** |
| 存在跨簇合法重合配对的候选 | **2 / 252**，共 3 对；均为 `split_dup` |
| 最大跨簇配对重叠 | **13.429131px** |

只落实代码已经声明的 **簇级 1px 阈值**，不混入对 #1–#3 的任何猜测性改写，重算选择统计：

| gap | 当前报告 dup 健康率 | 簇级阈值修正后 | 随机 |
|---|---:|---:|---:|
| 0.02 | 0.6935185185 | **0.6712962963** | 0.4944444444 |
| 0（exact-top） | 0.9148148148 | **0.8870370370** | 0.5972222222 |

修正后的期望 GT F1 分别仍为 0.9989168378 与 1.0。

### 2.3 翻转具体到一件，不是舍入误差

`00038614_FrontTopRight`：

| 候选 | 当前 dup ratio | 簇级阈值后的 dup ratio |
|---|---:|---:|
| clean | 0.3327225970 | 0.3327225970 |
| flatten_only | 0.3327225970 | 0.3327225970 |
| delete_lines | 0.3327225970 | 0.3327225970 |
| add_lines | 0.3327225970 | 0.3327225970 |
| split_dup | 0.3327859431 | **0.3325564261** |

`split_dup` 的原始重复量只比 clean 多约 0.5099px。整图阈值把它计入，使其略高于 clean 而被排除；簇级阈值把这笔亚像素簇重复剔除后，**总线长增大反而让 split_dup 的 ratio 最小**：

- gap=0.02：该件最优类健康率 **0.8 → 0**；
- exact-top：该件最优类健康率 **1.0 → 0**；
- 两个统计组的总均值因此分别下降 2.22pp / 2.78pp，与复算差额完全一致。

**判 P0 的理由**：这是可复现的指标实现与声明不一致，并且直接推翻放行文档对核心数字的豁免。不是要求现在重写所有团求解；最低限度也必须撤销“69.4/91.5 不受影响”的表述并重新裁决。

补充：簇级修正对全池 per-kind 平均比值影响很小（add/clean≈1.8496，split/clean≈10.4501），但 tie-break 发生在最优值类边界，小差异也会翻转选择，不能用平均比值稳定来替代选择统计验证。

## 3. P0：不可见几何稀释 dup/node 比率，并直接反转 argmin 选择

位置：

- `scripts/eval_vector_metrics.py:473-476,542-554`：只过滤 display/visibility/白色背景，没有排除零绘制 paint。
- 同文件 `:694-750`：这些线段进入 dup 的总长分母。
- 同文件 `:795-809`：零绘制几何还被当作可映射 DXF 几何。

最小反例（`P(d)` 表示 `<path d="..." fill="none" stroke="#000"/>`）：

```python
H = P("M0 0L100 0") + P("M0 20L2 20") + P("M0 20L2 20")
U = (P("M0 0L100 0") + P("M0 0L100 0")
     + '<path d="M0 100L10000 100" fill="none" stroke="none"/>')
```

实测：

| 输入 | 可见真实重复 | 当前总分母 | 当前 dup ratio | argmin 结果 |
|---|---:|---:|---:|---|
| H | 2px | 104 | 0.01923077 | 未被选中 |
| U | 100px，另有完全不渲染的 10000px 线 | 10200 | **0.00980392** | **被选中** |

排除不可见线后，U 的可见重复比例应为 100/200=0.5，H 为 2/104≈0.01923，选择必须反转。单独一个 `fill="none" stroke="none"` path 也会得到 `vector_ok=true, dxf_n_geom=1`。

这是 3 个简单 path 即可触发的方向性错误，不是复杂重叠场景的精度问题。它不推翻当前 252 行中“没有此类不可见候选”的实测数字，但推翻把该 argmin/ratio 直接外推为一般结构健康过滤器的安全性；**在修复前，h005 RFT 过滤建议不能执行**。

## 4. 新发现 P1

### P1-1：F1 下降的因果解释被逐候选数据否定

位置：`research/h006-vector-eval/perturbation-conclusion.md:56-58,65-67`。

文中称 dup“会优先选到 selector 略低、但结构更干净的候选”，从而牺牲 F1。实际：

- 健康候选共 **104 个**；**104/104 的 selector 与 GT F1 都恰为 1**。
- 因而不存在“健康但 selector/F1 略低”的候选。

gap=0.02 的解析选择构成：

| 类别 | 头部随机 | dup 最优类 |
|---|---:|---:|
| 健康，F1=1 | 0.494444 | 0.693519 |
| 不健康，但 F1=1 | 0.343519 | 0.110185 |
| 不健康，且 F1<1 | 0.162037 | **0.196296** |

F1 下降来自低 dup 的 delete/translate/rotate 等**不健康**候选占比上升，而不是健康候选自身的 F1 代价。

最小件 `00001014_FrontTopRight`：dup 最优类为 clean、flatten、delete；其中 delete `changed=true`、F1=0.9974058061。随机 F1=0.9994811612，dup F1=0.9991352687，下降恰来自不健康的 delete。

**应改为**：dup 能过滤 F1 盲的重复线，但不能排除低 dup 的删除/平移/旋转损伤；两个总体均值此消彼长是候选构成变化，不是已证实的“干净候选换 F1”。

### P1-2：最终提交不含核心原始报告，独立审计链断裂

位置：

- `.gitignore:4` 的 `runs/*` 排除 `runs/h006/`；没有类似 h002–h004 的例外。
- `research/h006-vector-eval/perturbation-conclusion.md:3,6` 要求所有读数以该 JSON 为准。
- `_tmp/20261209-issue18/spec.md:91-96,116` 把两份 JSON 列为正式产物。

实测 `git ls-tree -r --name-only HEAD runs/h006` 为空；`perturbation_report.json` 与 `metrics_gt36.json` 均被 ignore。它们合计仅约 208KB，不属于大文件。

本机可以重跑，不等于最终 DIFF 可审计。建议把两份小 JSON 纳入版本库，或在入库文档中给出等价的、可获取且哈希绑定的证据位置。

### P1-3：当前 20 件 OOD 全部触发空白 glyph `<use>` 假性 unmapped

位置：

- `scripts/eval_vector_metrics.py:823-831`：`<use>` 展开未产出且内部未记失败时，额外给 wrapper 记一次 `unmapped`。
- 同文件 `:856-861` 又声明采用叶单位、use 只是 wrapper，二者矛盾。

最小反例：

```xml
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
  <defs><g id="space"/></defs>
  <path d="M0 0L10 0"/><use href="#space"/>
</svg>
```

当前结果：`geom=1, unmapped=1, coverage=0.5`；按叶单位应只有正常 path 一个叶，空白组不应制造一个“不可映射叶”。

实物证据：`_tmp/.../trident-buildplate-250.svg:50-52` 的 `glyph-1-13` 是空 `<g>`，`:1436` 等处被引用。独立遍历 20 件得到：

- 每件的 **空目标 use 数恰好等于 `dxf_n_unmapped`**；20/20 全部命中。
- Trident-250：98 个空白 use → `unmapped=98`、coverage=0.934448。
- v2-buildplate-350：106 个空白 use → `unmapped=106`、coverage=0.930217。

这不否定“20/20 源 PDF 提取 validated”，但会使后续在真实 OOD 上使用 `dxf_elem_coverage` 时产生系统性假扣分，且与 R5 #7“当前 OOD 无此组合”的宽泛印象不符。

### P1-4：rejected 后同名旧 SVG/PNG/TXT 仍留盘，可绕回目录消费

位置：

- `scripts/h006_ood_prepare.py:223-246`：PDF 缺失直接 continue。
- 同文件 `:273-285`：SHA 不符直接 continue。
- 旧产物删除在 `:188-195`，但 `extract()` 只在 SHA 通过后的 `:286-287` 调用。

最小复现序列：某件先 validated → 替换同名 PDF 为错误 SHA → 重跑准备脚本。新 manifest 正确记 rejected，但旧 SVG/PNG/TXT 全留盘。

当前 `eval_vector_metrics.py --svg-dir` 直接 glob 目录，不要求 validated manifest；所以“状态 rejected”不能阻止旧产物被另一条路径消费。当前 20 件未触发该序列，判 P1 是因为这是明确的假验证/污染通道，而非当前数据已受污染。

### P1-5：node_redundancy 混入了 flatten 采样节点，不能按源 SVG 拓扑解释

位置：`scripts/eval_vector_metrics.py:165-194,373-382,587-630`。

最小反例：20° 浅弧，源 SVG 只有弧两端，没有中间源节点：

```xml
<svg xmlns="http://www.w3.org/2000/svg" viewBox="-300 -300 600 600">
  <path d="M252.112289 -44.461861 A256 256 0 0 1 252.112289 44.461861"/>
</svg>
```

当前 flatten 成 64 段，得到 **65 节点、63 冗余、node_redundancy=0.96923**。半圆负对照为 0，说明触发依赖采样后相邻弦角差，而不是源节点语义。

若指标只打算描述“当前 flatten 近似中的局部共线点”，必须明确改名/登记；不能用该绝对读数评价源 SVG 的节点健康。此项不推翻“node 不推荐作为 tie-breaker”的决定。

### P1-6：基本形状的等价路径语义仍错误

位置：`scripts/eval_vector_metrics.py:418-446,555-560`。

三个已执行反例：

1. **闭合标记只认 polygon**：`<rect x="10" y="10" width="20" height="30"/>` 与等价 `M10 10H30V40H10Z` 几何相同，但 `n_nodes` 分别为 **5 vs 4**；circle 与等价闭合 48 边形为 **49 vs 48**。`closed` 目前写成 `tag == "polygon"`。
2. **SVG 2 单半径 ellipse 被抹掉**：`<ellipse rx="20" .../>` 在 SVG 2 中另一半径由 auto 继承，应成圆；当前 `vector_ok=false, coverage=0`。
3. **rounded rect 被当尖角 rect**：`rx="10"` 与无 rx 的输入输出完全相同，圆角几何被忽略。

这些不是复杂 SVG 特性；与“简单/中复杂度 SVG 上可信”的限定直接相关。当前 confirm36 全是 path，所以未改变本池报告。

### P1-7：根/嵌套/默认 use 视口映射均错误，R5 #6 的范围写过窄

位置：`scripts/eval_vector_metrics.py:455-470,490-512,577-579`。

- 根 `preserveAspectRatio="none"` 被忽略：`viewBox="0 0 100 50"` 的对角线当前映射为 `(0,128)→(512,384)`，在 512 方形输出且 none 时应为 `(0,0)→(512,512)`。
- 嵌套 `<svg x="100" y="50" width="100" height="50" viewBox="0 0 10 10">` 中 `M0 0L10 0`，当前输出 `(0,0)→(10,0)`；视口映射应为 `(100,50)→(200,50)`。嵌套 svg 被当普通 `<g>` 遍历。
- **默认 symbol 也错**：`<symbol viewBox="0 0 10 10">` + 未写宽高的 `<use>`，当前 10 单位线仍为 10；默认 100% 视口下应映射到 512。R5 #6 所说“只在非默认视口声明”不成立。
- `<use>` 引用 `<svg>` 时，非 symbol 分支直接跳过 width/height/viewBox 映射：`width="100" height="50"` 的 10 单位线仍输出 10，而应为 100。

默认 OOD 根视口及其实际 `<use>` 引用 `<g>` 不受影响；但通用指标遇到这些合法写法会算错几何。

### P1-8：合法 `!important` 隐藏声明失效；背景判断不处理继承

位置：`scripts/eval_vector_metrics.py:102-124,473-476`。

- `style="display:none !important"` 与 `style="visibility:hidden !important"` 都被当作普通可见内容：实测 `vector_ok=true, seg_total_len=100, dxf_n_geom=1`。`_style_map` 没有剥离 `!important`。
- `<g stroke="#000"><rect fill="#fff" .../></g>` 的 rect 继承黑色 stroke，实际有边；`_is_background` 只看元素自身属性，把 `stroke` 缺省当无描边，当前整件被丢弃。把 stroke 显式写在 rect 上又恢复，等价写法不同分。

零绘制 paint 进入分母并反转选择已单列为 P0；本项记录另外两个独立根因。

## 5. 新发现 P2 / P3

### P2

1. **Spearman 文档陈旧**：`perturbation-conclusion.md:51` 写 dup `+0.290`，原始 JSON 与独立秩复算均为 **+0.275359**。
2. **“不受影响”自相矛盾**：`review-limitations.md:36` 把 dup 平均倍数列入不受影响，`:38-39` 又说 dup 绝对读数受影响；结合本报告 P0，应只保留“F1/selector 盲区与顺序敏感性不受影响”，所有 dup 数字绑定算法版本。
3. **R5 #5 严重度建议降为 P2**：`eval_vector_metrics.py:665-676,736-746` 的 O(k³) 是性能/健壮性问题；未证明当前管线假通过或结论错误，符合用户给出的 P2 定义。R5 的 100/200 线计数与代码结构一致。
4. **#14 的“现有数据无额外文件”已失真**：`review-limitations.md:32` 的说明与当前目录不符；`svg/png/txt` 各 21 个，额外为 `test_build_plate.*`，且与 `v2-buildplate-350` 逐字节相同。`eval_vector_metrics.py:941-943` 的 `--svg-dir` glob 实测输出 **21 行**而 manifest 为 20。20/20 对 SOURCES/manifest 集合仍成立，但目录消费会重复计件。
5. **OOD 派生物复现锚不足**：`h006_ood_prepare.py:298-305,335-341` 只记派生路径/统计，不记 SVG/PNG/TXT SHA；`:215-217` 只查 poppler 存在，不记版本。按源 PDF 可重取成立，逐字节重建派生物不成立。
6. **GT 自检报告缺代码/输入哈希**：`eval_vector_metrics.py:974-981` 的 config 只有路径和参数；扰动报告已有五个代码 SHA，GT 报告没有同等级绑定。此次本机重放通过，属于证据链改进而非当前数值错误。
7. **exact-top 的 F1 表述应并列对照**：`perturbation-conclusion.md:49` 只写 dup=1.0；随机、node、dxf 也全为 1.0，不能读成 dup 的 F1 优势。
8. **依赖版本未绑定到重跑报告**：`h006_perturbation.py:569-585` 只绑代码与数据 SHA；虽然本机 CairoSVG 2.8.2 / Pillow 13.0.0 / SciPy 1.14.1 / ezdxf 1.4.5 重放一致，报告没有记录这些会影响渲染/统计的环境版本。

### P3

1. `perturbation-conclusion.md:33,36` 的 split/clean **10.4×** 是向下截断；独立值为 **10.454604×**，一位小数应为 **10.5×**，两位为 10.45×。add 的 1.85× 正确。
2. `eval_vector_metrics.py:10-15` 仍描述旧 dup 算法，`h006_perturbation.py:15` 仍写 split_dup 0.6px；这些已在 R5 #13 登记，不再另计新问题。
3. `eval_vector_metrics.py:532` 的拓扑 `walk(depth=...)` 参数与 `:633-646` 的 `_interval_union_len` 已无实际用途，可清理但不影响结果。

## 6. R5 十四条登记逐项核验

| # | 独立核验 | 严重度复核 |
|---|---|---|
| 1 首个匹配分簇 | **成立**：给定反例正向 0/30、整体取负 10/30；当前池另有 2 个 split_dup 检出 3 对跨簇合法重合 | P0 合理；3 条线即可失败，“当前简单/中复杂度不受影响”不能保留 |
| 2 贪心最大团 | **成立**：七线例当前 dup=115.001696，独立穷举最大团=5；当前 252 池未触发 | P0 合理（定义错误可复现） |
| 3 团内漏角度 | **成立**：三角例 dup=19.999383；当前 252 池未触发 | P0 合理 |
| 4 整图阈值 | **成立且影响核心数字**：当前池 12 次触发，修正后 69.35→67.13、91.48→88.70 | **升级为 P0** |
| 5 O(k³) | 代码结构成立，当前池无大团 | 建议 P2 |
| 6 use 视口 | **成立**：preserveAspectRatio=none 得 `(25,0)→(75,50)`；无 viewBox 且 width=0 仍出线；省略尺寸/引用 svg 也错 | P1 合理；“只在非默认视口”范围过窄 |
| 7 DXF 叶分母 | **成立**：empty path use coverage=1/3；visible tspan 被漏计；另有本报告 P1-3 的当前 OOD 空组反例 | P1 合理 |
| 8 闭合扰动 | **成立**：强制复制闭合边 `seg_delta=+2`；零长尾段 flatten 后 `seg_delta=-1` | P1 合理 |
| 9 扰动可见性/局部容差 | **成立**：hidden 父下 visible path 的 translate 返回 `changed=false,n_segs=0` | P1 合理 |
| 10 弧行列式尺度 | **成立**：`scale(16 1)` 示例仅 26 段，未达到 64 上限 | P1 合理 |
| 11 OOD SVG 验收 | 代码路径确认：无命名空间、外部命名空间、残缺 d、隐式 L 的判断均如登记 | P1 合理（未来数据假验证） |
| 12 统计分母 | 代码路径确认；当前 36 件两组均 ≥2 候选且无指标缺失，现值未受影响 | P1 合理（通用统计口径） |
| 13 文档残留 | 成立，且 Spearman 另有本报告新发现的不一致 | P2 合理 |
| 14 OOD 拒绝路径 | 根因成立；“现有数据无额外文件”被当前 21 组派生物反证 | P2 合理，状态说明须改 |

## 7. OOD 与冻结链：明确通过的边界

### OOD

- public/local manifest 均为 20 件、20 validated、20 个唯一 ID；public 是 local 的字段投影，无本地路径泄漏。
- 20/20 PDF 的 SHA-256、字节数、repo/ref/commit/URL 与 `SOURCES/PIN` 匹配；全部单页。
- 现有 20 PNG 均可完整解码，20 SVG/TXT 重算统计与本地 manifest 一致，历史提取码均为 0。
- GPL-3.0 元数据一致；本次仅元数据入库，未发现许可 P0。训练集同源泄漏风险已在 `ood-prep.md` 正确登记，不能称严格未知盲测。
- “20/20 validated”指源文件与提取校验通过，**不等于目录只有 20 组，也不等于矢量/DXF 指标已在 OOD 上验证正确**。

### 冻结链

- h004 freeze-manifest 的 10 个脚本 SHA 全部匹配；`eval_render.py` 和 `deploy_bestofn.py` 未改。
- `ezdxf` 在独立 `requirements-eval.txt`，未进入 h004 Modal 的 `requirements.txt`。
- 本次复核全为本地 CPU；未启动模型、训练或 Modal 任务。

## 8. 最小处置建议（不代替 Sato 拍板）

1. **先把 R5 #4 升级为 P0**，撤销 README/review-limitations 中“69.4/91.5 不受影响”的豁免。簇级阈值是一行位置修复，但修复后必须重跑全部 dup 读数与选择统计；本报告给出的是隔离修正读数，不冒充同时修复 #1–#3 后的最终结果。
2. **暂停执行 h005 的 dup 上限过滤建议**：先排除零绘制几何并加入本报告的 H/U 反例测试，否则一条不可见长线即可反转过滤方向。
3. **保留两条最稳结论**：F1/selector 盲区；argmax 平局顺序敏感性。dup 的正向构造内信号可保留，但数字须按修复后报告改写。
4. **修正 P1-1 的机制措辞**，不要再写“健康但低 F1”；写“过滤重复线的同时，低 dup 的其他几何损伤仍可能入选”。
5. **把两份 h006 原始 JSON 纳入证据链**，并同步修正 Spearman、exact-top 对照和 10.5× 舍入。
6. **真实 OOD 在启用 dxf 指标前至少处理 P1-3/P1-4**；否则空 glyph 与 stale/rejected 产物会污染结果。
7. 其余解析/形状/视口/可见性问题可登记后放行，但“简单/中复杂度 SVG”不再足以概括覆盖范围，应明确支持的 SVG 子集。

## 9. 复核产物

均在 `_tmp/20261209-issue18/`（一次性证据，不入库）：

- `glm-perturbation-replay.json`：252 行全量重跑，与正式报告逐字节一致。
- `glm-metrics-replay.json`：36 件 GT 重跑，与正式报告逐字节一致。
- `glm_recompute_stats.py` + `glm-recomputed-stats.json`：不调用原统计函数的核心数字复算。
- `glm_dup_trigger_scan.py` + `glm-dup-trigger-scan.json`：252 候选的限制触发扫描、簇级阈值修正及具体翻转件。
- `glm_counterexamples.py` + `glm-counterexamples.json`：形状、视口、可见性、空 use 等最小反例。
- `glm_registered_limitations.py` + `glm-registered-limitations.json`：R5 条目独立复现。
- `glm-ood-metrics.json`：真实 OOD 目录指标诊断（21 行，含额外 test_build_plate）。

## 10. merge 前自查题

1. 为什么“252 行重跑逐字节一致”仍不能证明 69.4%/91.5% 符合已声明的指标定义？
2. `00038614` 中，为什么修复亚像素簇阈值反而会让 `split_dup` 成为 ratio 最小值类？（提示：分子与分母分别怎么变？）
3. 为什么 104/104 健康候选 selector=F1=1 能否定“更健康但 selector/F1 略低”的机制，却不能否定两个总体 F1 均值？
4. 为什么“20/20 validated”与“目录指标输出 21 行”可以同时为真？目录消费还缺哪一道约束？
5. 哪些结论可以在不重跑任何代码的情况下直接保留，哪些必须等 dup 修复后重跑才能恢复？
