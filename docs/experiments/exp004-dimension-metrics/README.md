# exp004 · 尺寸级指标：尺寸命中率与数值—几何一致性

> 2026-12-20 起。对应 issue #33（h009 尺寸级指标）。假设卡：`research/h009-dimensioned-svg/hypothesis.md`；
> 偏离登记：`research/h009-dimensioned-svg/implementation-notes.md`；基线读数：`exp003-dimensioned-baseline/`。
> **「跑前冻结」到「限制」各节为跑前冻结的判据，由单独一个 commit 冻结；冻结之后只许在「结果」与「复跑记录」
> 两节追加。** 脚本：`scripts/h009_dim_metrics.py`；单测：`scripts/test_h009_dim_metrics.py`。
> **状态：已冻结（2026-12-20）。冻结 commit 即写入本行的 commit；判据文件 SHA-256、冻结 commit 哈希、
> 评审产物与登记限制见 `freeze-receipt.json`（下一提交）。**

## 要回答的问题

高基线的 line F1 与 h006 宽松文字召回都判不了「尺寸标注与几何的对应关系」：line F1 对数字错几乎不敏感
（#32 实测数字全改错 F1 仍 0.995）；文字召回只看子串、不看位置、不判归属。本实验造一把独立、确定性的
尺寸级尺子，先在真值与已知扰动上自检，再在 #32 冻结子集与基线输出上给出读数，与 line F1 / 文字召回并列报告。

## 跑前冻结：定义与口径

### 参考集合（只对着图上实际画出的那套）

- 冻结单视图子集：`data/draftforge-subset/`（`items.jsonl` SHA-256 `f620834a…fce14`，与 #32 相同）。
- 参考标注 = **该视图目标 SVG 里实际画出的标注**：`<g id="view-…">` 内的 `<g data-kind="…"
  data-text="…">`。`meta.annotations`（DraftForge v2.0 test 分片）提供每条标注的 `value`、视图
  `px_per_mm` 与折断信息 `drawing.break`。同一零件有多套标注方案时**只对着这一张图上画出的那套比**，
  不判等价类，不评价标注方案本身的优劣。
- 按 `data-kind` 分层：尺寸类 `linear / aligned / diameter / radius / fillet / angle / chamfer`；
  `label`（剖切符号与视图标题）**不是尺寸**，单列为诊断层，不进主命中率分母。
- **`note` 层在本子集无可评对象**：4 条 `meta.annotations.kind="note"` 在整页 SVG 里画在页级
  `<g id="notes">`，不在任何 `<g id="view-…">` 内；冻结视图目标 SVG 里 `data-kind="note"` 为 0
  （`items.jsonl` 的 `n_annotations` 按 meta 视图归属把它们算进去了——4 件各多 1 条，本实验如实登记，不改冻结子集）。
- L1+L2 实点：尺寸标注 **390** 条（linear 217 / diameter 107 / radius 45 / chamfer 7 / fillet 6 /
  angle 6 / aligned 2）+ label 59 条（另有 smoke 3 条尺寸，不入评）。

### A · 尺寸命中率（dimension hit rate）

分母 = 实点尺寸类标注数（L1+L2 = 390）。一条标注**命中**，当且仅当它的每一条文本行都一对一匹配到
一个不同的被评 `<text>` 元素，且该行满足：

1. **四字段逐项相等**：数值用**精确十进制**（Decimal）比较，容忍小数尾零（`15` = `15.0`），
   不做二进制浮点近似的合并（`1.00000000000000001` ≠ `1.00000000000000002`）；前缀符号
   （`Ø R SØ SR C M`）独立于数字解析：数字前可跟有符号数；无数字的独立前缀仅 `Ø/R/SØ/SR` 保留为
   `PFX` token（如 `R WORD` ≠ `WORD`），`C`/`M` 等须后接数字或词边界（`CSK` 等限定词、含撇号的限定词不拆前缀）；
   公差（ISO 配合如 `H7` / `±` 偏差）；单位（小词表：`mm / cm / m / µm(um) / in(inch) / deg / °` 归一同义，
   微符号 `µ/μ` 归一为 `u`；`mm` 与 `cm` 不同；`°` 与 `DEG` 同义；未知限定词不计单位）。
   计数前缀 `2×` / `2X`（后接前缀或字母时）记作独立计数 token：`2×R2` = `2X R2` ≠ `R2`。
   归一化：大小写、空白、`×`/`x`、连字符/破折号、小数点两侧空白（`6 . 5` = `6.5`）。限定词
   （`THRU / TYP / CSK / …`，含撇号的字母限定词同理）不属于这四个字段，不参与比对。多行标注（如两行沉头孔标注）须逐行命中。
2. **文字位置在容差内**：两侧用同一估计器算文字的视觉中心（x/y、`text-anchor`、`font-size`、transform；
   宽 ≈ 0.58 em × 字数，基线中心上移 0.35 em），映射到 512×512 画布（与 line F1 同一 cairosvg 等比贴合
   居中规则）。容差 = `max(2 × 参考文字在 512 画布上的字号, 8 画布 px)`。

匹配是全局一对一的（按距离最小化二分图匹配；dimension 与 label 共用同一批被评文本的所有权，
dimension 优先，已被 dimension 占用的文本不能同时算 label 命中）；同一张图里重复的相同标注各占一个位置。

### B · 数值—几何一致性（value–geometry consistency）

分母 = **可评**尺寸标注（L1+L2 = 386）。可评 = 尺寸类标注扣掉 N/A：
- 3 条图上未写数值的半径标注（图上无数字文本；具体 `(item_id, spec_id)` 见 `ruler_selftest.json`
  的 `consistency_na_ids`；图上没有写出数值，一致性无「标注数值」可比）；
- 1 条跨折断线的 linear：`shaft-801751-d0__front` / `d_length`（折断画法下实长 ≠ 画长×比例）；
- `label`（非尺寸）与 `note`（本子集不在视图内）不进此分母。

一条可评标注**一致性通过**，当且仅当：在被评 SVG 里找到该标注位置的**数值**（先按四字段相等找最近文本——
所以文字被挪动仍按它写的值评；找不到则取位置容差内最近文本——所以改了数字/前缀仍读得到新值；已被四字段
匹配给其它参考标注的文本不被借用（同字段优先与位置回落查找都排除），防重复文本或删标注时张冠李戴；
声明值按**前缀角色**在被评行定位：先看参考原下标位置的前缀角色是否一致；否则在被评行找同角色的唯一
数字 token（`Ø/R/SØ/SR` 同属一个角色，其它前缀与无前缀各自成角色）；缺失或同角色多 token 有歧义记
`no_value`，不借末数、不读别的字段数字），
与**被评 SVG 自己画出的零件几何**实测值比较（不是只量尺寸家具），按该视图 `px_per_mm`
（已含 2:1 / 1:5 / 剖视放大）换算回实际 mm，在容差内：

- 长度 / 直径 / 半径 / 圆角 / 倒角：`max(2% × 标注值, 1 画布 px 折算的图上 mm)`
  （1024 栅格整数坐标渲到 512 画布：每端点量化 ≤0.25 画布 px，长度误差 ≤0.5 画布 px；1 px 留 2× 余量）；
- 角度：`max(2% × 标注值, 0.5°)`。
- chamfer：按 45° 倒角 `边长 = 标注腿长 × √2` 换算后比腿长。
- 缺文本 / 找不到数值（`no_value`）/ 找不到几何 / 无法解析（XML 坏或超解析预算）一律**不通过**（不记 N/A）。

**各类型实测规则（参考锚点取自真值，被测几何取自被评 SVG，确定性）：**

| kind | 被测几何 | 规则 |
|---|---|---|
| linear / aligned | **零件几何**上两特征点的跨距 | 从被评尺寸家具定位锚点：先找与标注方向垂直、穿过参考尺寸线的两条延伸线，取各延伸线位于尺寸线内侧的端点（内侧符号取自目标延伸线；生成图无该符号时取离尺寸线更远的端点）；没有延伸线时依次取箭头 marker 端点、参考箭头端点。再从每个锚点沿垂直标注方向的两向射线（上限 6 mm）只接受**特征边界**交点：与射线共线的线段/曲线、线段端点（多边形顶点）、圆/弧切点（切线平行射线）、以及中心线（构造十字）交点；横穿无关轮廓边的内部交点不算。无射线交点时取 6 mm 内与射线平行（或圆/弧切点）的最近零件几何点。两交点沿标注方向的投影差 × 比例 = 实测长度。零件轮廓缺失、移走、画错宽度或只靠同一条连续边上的两交点冒充宽度端点 → `no_geom` / `fail_geom`。 |
| diameter（单箭头 leader） | 圆/弧的直径族 | 候选 = `<circle>` / 椭圆（近似圆）/ path `A` 弧 / Q/C 曲线拟合弧 / 离散折线拟合弧；在参考特征中心附近（窗口 max(12 mm, 0.5×参考半径)）按 `|r − 参考半径| + 0.2×中心距` 选特征；同心候选（≤1 mm）只保留与所选特征半径相差 ≤`max(2%×半径, 0.5 mm)` 的同类候选构成直径族（不把同心的其它直径当本标注的答案）。 |
| diameter（双箭头） | 若目标几何中两箭头尖端落在同一圆上：圆直径族；否则跨距 | 同单箭头选圆；否则按 linear 几何跨距规则量两箭头尖端跨距。 |
| radius / fillet | 圆弧半径 | 候选同上（均取自**零件几何**）；按参考特征半径/中心选；Q/C 贝塞尔弧用**切线交点半径**（四分之一圆二次贝塞尔给出设计半径 R；最小二乘拟合会低估约 10–12%）。 |
| angle | 两射线夹角 | 参考顶点与两方向附近（≤4 mm）的**零件几何**直线段两两夹角，取与参考两射线方向最一致的那对。 |
| chamfer | 倒角边 | 参考倒角边中点附近（≤6 mm）、方向差 ≤12° 的**零件几何**线段，取最近者，`边长 / √2` 与标注值比。 |

**实现参数（启发式，非判据；与脚本常量一致，S1 逐条核对）：**

- 文本视觉中心估计：字宽 `0.58 em`（`TEXT_CHAR_W`）、基线以上 `0.35 em`（`TEXT_CENTER_Y`）；两侧同一函数；
  参考侧与被评侧都继承祖先 `font-size` / `text-anchor`，缺省 16；`<defs>/<marker>/<pattern>/<clipPath>/
  <mask>/<symbol>` 内文本不算可见文本。
- **简化绘制可见性模型（几何与文本共用）**：`display:none` 与 `opacity<=0` 屏蔽整棵子树；
  `visibility:hidden/collapse`、`fill`、`stroke`、`fill-opacity`、`stroke-opacity` 可继承并可被子孙覆盖；
  属性优先级 inline style > `<style>` 里的 `.class` 规则 > presentation attribute（其它 CSS 选择器不解析）。
  按图元类型判已绘：`line` 必须有有效 stroke（fill 不画线）；`polyline/polygon/path` 要有有效 stroke，
  或有效 fill 且面积非零（零面积开放线路径不算已绘）；圆/椭圆/文字有有效 fill 或 stroke 即可。
  `<use>` 把 use 元素当前计算样式带入 shadow tree（含其 visibility/fill/stroke/opacity），引用内容可覆盖。
  根节点 `fill="none" stroke="none"`、`fill-opacity="0" stroke-opacity="0"`、`stroke="none"` 的线等
  空白图不拿任何命中/一致性分。
- linear/aligned：延伸线与标注方向垂直容差 8°，穿过参考尺寸线 ±3 mm，两端评分 ≤ `max(0.25 L, 8 mm)`，
  两端最小间距 0.15 L；延伸线端点内侧符号取自目标延伸线（端点离参考线更远的一侧），生成侧缺失时取
  离尺寸线更远的端点；射线搜索半径 6 mm（`LINEAR_FEATURE_RADIUS_MM`）；射线只接受平行/共线边界、
  线段端点、圆/弧切点与中心线交点（中心线 = class/id 含 `center` 的几何）；零件几何 = 解析时排除
  `g[data-kind]`、`class="dims"`、`FURNITURE_RE` 命中的 id/class（dimension/dim/ext/extension/arrow/
  arrows/arrowheads/leader/extension/label/callout/indicator 及其复数/连字符形式）以及这些 class 的图元，
  另排除 frame/title/title-block/border 组；直径/半径/圆角/角度/倒角同样只从该零件几何取候选（完整几何
  只用于定位尺寸锚点）；exp002 合成图纸张单元间距大，K4 专用搜索半径 50 mm（`EXP002_LINEAR_RADIUS_MM`）。
- diameter/radius/fillet：参考特征候选值匹配容差 `max(5%×val, 1 mm)`；`near` 门槛：双箭头
  `max(2%×val, 0.5 mm)`、单箭头 `max(1 mm, 10%×val)`；单箭头多直径复合标注优先取与箭头所指候选
  **同心**且直径等于声明值的候选；半径窗口 `max(12 mm, 0.5×参考半径)`；
  选择代价 `|r − 参考半径| + 0.2×中心距`；同心直径族中心距 ≤1 mm 且半径差 ≤`max(2%×r, 0.5 mm)`；
  chamfer 参考边取距参考箭头尖端最近的几何段。
- chamfer：被评段长度 ≥0.05 mm；angle：候选线段距顶点或两射线 20 mm 探针点 ≤4 mm；成对匹配按线方向
  （模 180° 折叠）评分，量角沿匹配的参考射线定向后取 0–180°。
- 拟合：Q/C 贝塞尔切线交点半径 RMS ≤6%R；最小二乘拟合 RMS ≤2%R；折线圆窗口 10 点（步长 4，起止
  `n ≥ 8`）、RMS ≤3%R+0.3、半径 ≤500 mm；椭圆近似圆容差 2%。
- 数值匹配：数字 token 以精确 Decimal 保留与比较；meta 声明值与图上数字满足
  `|n − value| ≤ max(1e-6, 1e-4 × |value|)`（`VALUE_MATCH_ABS=1e-6`、`VALUE_MATCH_REL=1e-4`，写入
  `FROZEN_RULES`）；数字允许正负号；`H7` 类配合公差可在数字后紧邻。
  参考文字含数字 token 但无一个匹配 meta 声明值时，视为参考数据错误并**大声报错退出**（不记 N/A）；
  只有参考文字完全没有数字 token 才记 `non_numeric_text` N/A。
- 盲区构造例通过线：例 a line F1 ≥0.90 且命中/一致性 = 0；例 b line F1 ≤0.75 且命中/一致性 = 1。
- 解析防护（防畸形/超长输入）：XML 嵌套 ≤200、节点 ≤10,000、线段 ≤5,000、点 ≤50,000、文本 ≤1,000、
  `<use>` 链深 ≤8（超深/循环即 `parse_error`，不静默截断；`<symbol>` 经 `<use>` 可实例化）；超限按
  `parse_error`（不通过）；根元素必须是 `<svg>`，`preserveAspectRatio` 仅接受默认 `xMidYMid meet`
  （其它值按 `parse_error`，不静默错映射）；无 `viewBox` 时取根 `width/height`（无单位或 px），
  再缺省 SVG 视口 `300×150`；不支持 `skewX/skewY`、百分比坐标、`<tspan>` 多行、
  祖先 `<g transform>` 作用于 `<text>`、嵌套 `<svg>` viewBox（冻结数据均不涉及）。
- **非相似变换**（如 `scale(1 0.5)` 或斜切）下圆/弧会变椭圆：只有相似变换（旋转/反射/等比缩放）
  才把 `<circle>`、近圆 `<ellipse>`、`A` 弧、Q/C 曲线记入圆候选，折线圆拟合也跳过非相似变换产生的
  subpath 采样点；非相似变换不产出圆候选（按 `no_geom` 计，不把椭圆当圆假通过）。
- 并列报告绑定：`--baseline-scores`（默认 exp003 `scores.json`）的原始字节 SHA-256 必须等于冻结凭据
  `EXP003_SCORES_SHA256`（并校验 schema/subset）；`baseline-outputs.json` 必须记录同一
  `baseline_scores_sha256` 与 `source_zip_sha256`（`EXP003_SOURCE_ZIP_SHA256`），并逐件校验 120 个
  #32 输出 SVG 原始字节 SHA-256 后才拼接；空/篡改 scores、输出目录不同或改动任一 SVG 都会退出，
  要求 `--baseline-scores ""` 独立评分（不拼接旧指标）。
- `<defs>/<marker>/<pattern>/<clipPath>/<mask>/<symbol>` 本体与 `display:none` / `visibility:hidden` /
  `opacity:0` 的几何与文本都不算已绘（可见性对几何与文字同一条规则）。

几何解析覆盖：`<line> / <polyline> / <polygon> / <path>（M L H V A C Q Z；S/T 退化为弦）/
<circle> / <ellipse>（近圆） / <use href="#…">`（解析 `<defs>` 内引用）；`<defs>/<marker>/<pattern>/
<clipPath>/<mask>/<symbol>` 本体不作为已绘几何。坐标变换支持 `translate / scale / rotate / matrix`；
圆/弧/曲线候选只在相似变换（旋转/反射/等比缩放）下成立。

### 尺子先自检（K1）

在全部 123 件目标 SVG 上（真值扮演被评对象）：尺寸命中率必须 **1.0**，label 命中率 1.0，可评一致性
**全部通过**（389/389 可评；4 条 N/A）。不过则评分脚本退出。

### 扰动敏感性（K2）

对 L1+L2 目标 SVG 每件施加 5 类已知扰动（每类作用于每件第一条合格尺寸标注；改比例尺作用于整件）：

| 扰动 | 做法 | 预期方向 |
|---|---|---|
| change_digit | 把该标注的声明数值 +`max(1, 10%)`（改文本） | 命中率↓ 且 一致性↓ |
| move_text | 该标注文字整体平移 5 × 位置容差 | 命中率↓，一致性不变 |
| swap_prefix | 首个 `Ø`↔`R` 前缀互换 | 命中率↓，一致性不变 |
| delete_dimension | 删掉该标注整组 | 命中率↓ 且 一致性↓ |
| scale_change | 比例尺 ×2（几何不动、换算加倍） | 命中率不变，长度/半径类一致性↓；angle 不随比例尺变（6/6 保持 pass），单独断言列在 `by_kind` / `detections` |

逐标注扰动前后状态写入 `ruler_selftest.json`：单标注类 4 项各记目标标注 before/after；`scale_change`
记全部 386 条可评标注的 `cons_before/cons_after/measured_before/measured_after`（`detections`）与按 kind
汇总（`by_kind`）；任一预期方向不成立（含非 angle 仍 pass 或 angle 掉分）则脚本退出。

### 盲区构造例（K3）

固定两件 L1 真值构造，结果写入 `ruler_selftest.json`（只存数字，不存 raw SVG/标注文字）：
1. **F1 高但尺寸错**：`conrod-2800076-d1__top`，所有尺寸标注里的每个数字 +`max(1, 10%)` → line F1 仍高、
   尺寸命中率 0、一致性 0。
2. **F1 低但两项尺寸指标满分**：`shaft-800114-d1__section_A`，把整张视图（零件几何 + 尺寸家具 + 文字）
   一起平移 2% 视口宽 → line F1 低、尺寸命中率 1.0、一致性 1.0（几何与标注保持真实附着，整体平移在
   文字位置容差内，跨距实长不变）。

### exp002 合成图（K4）

在 exp002 的 10 张合成图（73 条尺寸：linear 60 / diameter 13；JSON fixtures 入库于
`docs/experiments/exp004-dimension-metrics/fixtures/exp002_synth/`，SVG 被 `.gitignore` 忽略故打包为
`fixtures/exp002_synth_svgs.json`；`--exp002` 默认读这对入库 fixtures，缺 `.svg` 时自动从 bundle 取并校验
其 SHA-256；JSON 为真值参照、SVG 几何为实测对象）上，一致性必须 **73/73** 通过，且组成锁死 10 件 /
73 条（linear 60 / diameter 13）；`exp002_check.json` 记每件 JSON/SVG **原始字节** SHA-256，
输入目录与 `synth_drawing.py` 生成命令写进复跑记录。
**K4 的覆盖范围**：回归 JSON 声明值、SVG **零件几何**实测与比例换算（linear 量零件轮廓特征跨距，
移除轮廓不再通过；diameter 候选只取零件几何并检查 JSON 引线尖端落在**最终选中的实测圆**上）；
**不**检查 exp002 SVG 的文字/引线/箭头是否实际画出（那部分由 K1–K3 与 DraftForge 命中指标覆盖），
不是完整语义测试。合成图可重生成：
`uv run --no-project --python 3.12 --with cadquery --with ezdxf python
docs/experiments/exp002-dimensioned-svg-smoke/synth_drawing.py --out <dir> --summary <json>`。

### 完成标准

| # | 标准 | 判法 |
|---|---|---|
| S1 | 定义先冻结 | 本文件跑前部分单独 commit；脚本常量与本文逐条一致 |
| S2 | 尺子自检 | 真值命中率 1.0、可评一致性 389/389 |
| S3 | 扰动敏感性 | 5 类方向全符合预期 |
| S4 | 盲区构造例 | 两例达到各自目标（F1 高/尺寸错、F1 低/尺寸全对） |
| S5 | exp002 | 73/73 |
| S6 | 并列报告 + 单测 + 复跑命令 | L1/L2 与 exp003 line F1、文字召回按 item_id 并列；单测全过；命令可复跑 |

### 限制（跑前已知）

- **非盲**：开发尺子期间 AI 已看过 DraftForge 测试分片统计与 #32 基线输出（用于确认几何抽取可行与
  调试确定性规则）；冻结后口径不再改，正式读数由冻结脚本一次重跑。规则只在冻结前依据输出结构调试过，
  未按输出读数调阈值（阈值由容差推导与真值误差决定）。
- `label`（非尺寸）只作诊断层；4 条 `note` 不在视图目标里，本子集无 note 读数。
- 参考集合由目标 SVG + meta 重建；`items.jsonl` 的 `n_annotations` 对 4 件含 note 的图多计 1。
- 生成 SVG 的几何抽取是确定性启发式（按参考锚点选特征）；对完全不同的绘制习惯、非圆椭圆、S/T 曲线
  （退化为到终点的弦）、缺延伸线又缺箭头标记的 linear、无任何圆/弧/曲线的 diameter/radius，可能落到
  `no_geom`（按不通过计）。linear 的零件几何锚定依赖“延伸线脚 + 垂直方向射线/最近点”启发式：生成图把
  延伸线放得离轮廓较远（>6 mm）或延伸线/零件分组名命中 `FURNITURE_RE` 时可能误判 `no_geom`。
- 简化可见性模型只解析 `<style>` 中的 `.class` 规则与 inline style，不解析 id/标签/后代/属性等其它 CSS
  选择器；不展开 `<use>` 实例化文本（`<use>` 几何已展开且继承 use 样式）。非相似变换下的圆/弧/曲线及
  其折线采样点不作为圆候选（保守拒绝）。`center` 类/名几何按中心线参与 linear 交点；frame/title/
  title-block/border 组不作为零件几何。
- 本尺子是矢量/XML 级：只要求被评 SVG XML 可解析，不调用 cairosvg 判可渲染（与 #32 的 line F1 / 召回口径
  不同——#32 把不可渲染记 0）。本子集唯一的不可渲染件同时 XML 不合法，按解析失败记 0。
- L2（预算外、输出更长）结构更杂；失败类型分开报告（fail_geom / no_geom / no_text / no_value）。
- 测试行带 canary：入库产物只有计数、比率、状态、id、哈希；不含 raw SVG、标注文字、canary。N/A 例在文档里以
  `item_id / spec_id` 登记（不抄图上文字）。exp002 合成 fixtures 为无 canary 的参数化合成图。
- 轻量冻结：无人工签名 receipt；冻结强度 = 单独 commit + 冻结收据 JSON（哈希）+ 双谱系评审留痕。

## 结果

### 结果（冻结后正式运行）

冻结脚本 `scripts/h009_dim_metrics.py`（SHA-256 见 `freeze-receipt.json`）；输出：
`ruler_selftest.json`、`scores.json`、`exp002_check.json`。

#### 尺子自检（`ruler_selftest.json`）

- 真值扮演被评对象（全部 123 件）：尺寸命中 **393/393 = 1.0**；label **59/59 = 1.0**；
  一致性可评 **389/389 全过**（4 条 N/A：3 条无数字 token 文本 + 1 条折断跨距）；所有类型逐项满分。
  逐类型：linear 217/217、diameter 108/108、chamfer 8/8、radius 42/42（N/A 3）、fillet 6/6、angle 6/6、aligned 2/2。
- 扰动（L1+L2；单标注类每件 1 条，比例尺整件全部 386 条可评标注）：

| 扰动 | 作用标注 | 命中率 前→后 | 一致性 前→后 | 方向 |
|---|---|---|---|---|
| change_digit | 113 | 1.000 → 0.710256 | 1.000 → 0.707254 | 命中↓ 且 一致性↓（113/113） |
| move_text | 113 | 1.000 → 0.710256 | 1.000 → 1.000 | 命中↓（113/113），一致性不变 |
| swap_prefix | 66 | 1.000 → 0.830769 | 1.000 → 1.000 | 命中↓（66/66），一致性不变 |
| delete_dimension | 113 | 1.000 → 0.710256 | 1.000 → 0.707254 | 命中↓ 且 一致性↓（113/113） |
| scale_change ×2 | 386 条可评 | 1.000 → 1.000 | 1.000 → 0.015544 | 命中不变；非 angle 全掉，angle 6/6 保持（`by_kind`、386 条 `detections`） |

- 盲区构造例（line F1 = `eval_render.score_one` 512/2/200；文字召回 = h006 / #32 口径）：

| 构造例 | line F1 | 尺寸数字召回（宽松） | 整串精确（尺寸） | 尺寸命中率 | 一致性 |
|---|---|---|---|---|---|
| F1 高但尺寸错（`conrod-2800076-d1__top`，全部尺寸数字改动） | **1.000** | 0.000 | 0.000 | **0.000** | **0.000** |
| F1 低但尺寸全对（`shaft-800114-d1__section_A`，整视图几何+家具+文字平移 2% 视口宽） | **0.342468** | 1.000 | 1.000 | **1.000** | **1.000** |

- exp002 合成图（`exp002_check.json`）：10 件 **73/73** 一致性通过（linear 60 / diameter 13；每件 JSON/SVG 原始字节 SHA-256 入库）。

#### 基线读数（`scores.json`；与 #32 冻结读数按 item_id 并列，原口径未改）

输入：`_tmp/20261219-issue32/modelscope/usvg-h009-results.zip`（SHA-256 `00935cd9…a10214`）解压的
`out/gen`（120 件 L1/L2 生成输出）；baseline 读数取自 `exp003-dimensioned-baseline/scores.json`
（SHA-256 `69320c1a…f7709e`）。凭据绑定：脚本校验 exp003 scores 原始字节哈希与 manifest 中的
`baseline_scores_sha256` / `source_zip_sha256`，并逐件校验 **120/120** 输出 SVG 哈希通过（`baseline_binding`）；
换输出目录、改任一 SVG 或改 scores 文件会被拒绝，需 `--baseline-scores ""` 独立评分。

| 层 | n 件 | 尺寸标注 | 命中率 | 一致性（可评） | 一致性率 | line F1（全样本） | 尺寸数字召回（宽松，n） | 整串精确（尺寸） |
|---|---|---|---|---|---|---|---|---|
| L1 | 100 | 293 | **291/293 = 0.993174** | **189/290 = 0.651724** | 0.651724 | 0.863329 | 0.97561（82） | 0.978947 |
| L2 | 20 | 97 | **96/97 = 0.989691** | **56/96 = 0.583333** | 0.583333 | 0.907642 | 0.997356（18） | 0.996101 |

按类型（L1 / L2）：

| kind | 命中 L1 | 命中 L2 | 一致性 L1（通过/可评） | 一致性 L2（通过/可评） |
|---|---|---|---|---|
| linear | 149/150 | 66/67 | 92/149 | 37/67 |
| aligned | — | 2/2 | — | 2/2 |
| diameter | 95/95 | 12/12 | 68/95 | 9/12 |
| radius | 34/34 | 11/11 | 19/32 | 4/10 |
| fillet | 6/6 | — | 5/6 | — |
| angle | 3/3 | 3/3 | 1/3 | 2/3 |
| chamfer | 4/5 | 2/2 | 4/5 | 2/2 |
| label（诊断，不进主分母） | 54/55 | 4/4 | — | — |

- 一致性状态（L1 / L2）：pass 189/56 · fail_geom 70/27 · no_geom 29/12 · no_text 2/1 · na 3/1。
  L1 的 no_text 2 来自那件 XML 不合法输出 `locknut-1400281-d0__front`（#32 已记不可渲染）。
- 命中率：L1 仅 2 条未命中——同一件 `locknut-1400281-d0__front`（XML 坏）的 linear 与 chamfer；
  L2 仅 1 条未命中——`plate-600810-d0__top` 的 linear `107`（输出漏写）。
- 读法：文字几乎全对（命中率 > 0.98）；按冻结口径量被评零件几何后，**数值与画出的零件几何对不上的标注
  约占三到四成**（L1 通过率 0.652、L2 0.583），集中在 linear（92/149、37/67）、diameter（68/95、9/12）、
  radius（19/32、4/10）与 angle（1/3、2/3）；部分生成图的零件轮廓组为空或与标注尺寸/延伸线不附着
  （如 `outline` 组为空、延伸线未连到孔中心线），只量尺寸家具会假通过。这是 #32 的宽松数字召回 0.976
  与整串精确 0.979 未揭示的第三层。
- 边界：与 #32 同（L1 仅 17 族、非盲、单次贪心采样）；本指标为确定性矢量尺子，不评价标注方案优劣；
  `note` 在本子集不在视图目标里，无读数；`label` 只作诊断层。

### 复跑记录

完整依赖（每条命令都用 `uv run --no-project`，不依赖 `.venv`）：
`--with numpy --with scipy`（评分/拟合/匹配）、`--with pyarrow`（读 DraftForge meta 分片）、
`--with pillow --with cairosvg`（仅 K3 构造例的 line F1 / 文字召回，经 frozen `eval_render.py`；
cairosvg 另需系统 cairo/pango 与字体，macOS 上设 `DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib`）。

数据准备（一次性；与 exp003 相同，产物不入库）：
```bash
uv run --no-project --with pyarrow python -I scripts/h009_fetch_draftforge.py \
    --out data/draftforge --manifest research/h009-dimensioned-svg/draftforge-test-manifest.json
DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib uv run --no-project --with pyarrow --with "tokenizers<1" \
    python -I scripts/h009_make_subset.py --data data/draftforge \
    --manifest research/h009-dimensioned-svg/draftforge-test-manifest.json \
    --tokenizer _tmp/20261219-exp002/usvg-tokenizer/tokenizer.json \
    --out data/draftforge-subset --summary docs/experiments/exp003-dimensioned-baseline/subset.json
```
（`data/draftforge-subset/items.jsonl` 必须匹配 SHA-256 `f620834a…fce14`，脚本启动时会校验。）

单测：
```bash
DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib uv run --no-project --with numpy --with scipy \
    python scripts/test_h009_dim_metrics.py
```

三条正式命令（按顺序；均可用冻结脚本重跑，读写本目录内产物）：
```bash
# 1) K1–K3 尺子自检
DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib uv run --no-project \
    --with numpy --with scipy --with pyarrow --with pillow --with cairosvg \
    python -I scripts/h009_dim_metrics.py --selftest \
    --subset data/draftforge-subset --data data/draftforge \
    --out docs/experiments/exp004-dimension-metrics/ruler_selftest.json

# 2) K4 exp002 合成图（默认读入库 JSON fixtures + SVG JSON bundle，缺 .svg 自动从 bundle 取并校验哈希）
DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib uv run --no-project \
    --with numpy --with scipy --with pyarrow --with pillow --with cairosvg \
    python -I scripts/h009_dim_metrics.py --exp002 \
    --out docs/experiments/exp004-dimension-metrics/exp002_check.json

# 3) 基线并列评分（取回 #32 冻结输出 zip 并校验哈希）
shasum -a 256 _tmp/20261219-issue32/modelscope/usvg-h009-results.zip
# 应为 00935cd97d92fb13ff651c4808ba326b731cde19d8eee0b20cad9a5a83a10214
rm -rf _tmp/h009-exp003-out && mkdir -p _tmp/h009-exp003-out
unzip -q _tmp/20261219-issue32/modelscope/usvg-h009-results.zip -d _tmp/h009-exp003-out
DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib uv run --no-project \
    --with numpy --with scipy --with pyarrow --with pillow --with cairosvg \
    python -I scripts/h009_dim_metrics.py --subset data/draftforge-subset --data data/draftforge \
    --gen-dir _tmp/h009-exp003-out/out/gen --layers L1,L2 \
    --baseline-scores docs/experiments/exp003-dimensioned-baseline/scores.json \
    --baseline-outputs docs/experiments/exp004-dimension-metrics/baseline-outputs.json \
    --out docs/experiments/exp004-dimension-metrics/scores.json
```
K4 输入说明：`fixtures/exp002_synth/*.json` 为入库真值元数据；同名 `.svg` 因 `.gitignore` 忽略不入库，
内容与 SHA-256 打包在 `fixtures/exp002_synth_svgs.json`（`--exp002` 默认读取该 bundle）；生成器重生成命令：
`uv run --no-project --python 3.12 --with cadquery --with ezdxf python
docs/experiments/exp002-dimensioned-svg-smoke/synth_drawing.py --out <dir> --summary <json>`。
复跑核对：`scores.json` 的 `baseline_binding.n_outputs_verified=120` 且 manifest 凭据匹配；
`exp002_check.json` 为 10 件 73/73、每件原始字节 JSON/SVG SHA-256 与 fixtures 一致；
`ruler_selftest.json` 的 `truth_self_check` 为 393/393、389/389 且 5 项 `perturbations[*].passed=true`。
干净检出验证：`git archive 043de0d | tar -x -C <tmp>` 后直接跑 `--exp002` 得到 73/73（不依赖 ignored `_tmp` SVG）。
