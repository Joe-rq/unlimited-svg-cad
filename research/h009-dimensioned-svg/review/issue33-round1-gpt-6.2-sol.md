**第 1 轮结论：暂缓冻结。** 我只读核对了 `main...d26334b` 的 4 个新增文件，`eval_render.py`、`eval_vector_metrics.py`、`h006_ood_score.py`、`h009_score.py` 和 exp003 冻结文件均无改动。

内存复跑得到真值尺寸命中 **393/393**、label **59/59**、一致性 **389/389**、N/A **4**。五类扰动方向均通过，两个盲区例的 line F1 分别为 **1.000** 和 **0.349**，exp002 为 **73/73**。正式基线也已复跑，L1/L2 的命中分别为 **291/293、96/97**，一致性分别为 **234/290、74/96**。54 项单测通过，另 2 项需要写临时文件，本轮跳过。工作树保持干净。

### P0

- **[P0] [scripts/h009_dim_metrics.py:1660](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_dim_metrics.py:1660) — 并列报告只按 `item_id` 拼接，旧指标和新指标可能来自两份 SVG。** 证据：`--gen-dir` 可指向任意目录，缺失、替换或 sidecar 哈希失配的 SVG 仍能继承 exp003 的 line F1、召回和 `renderable`。本轮核对的本地正式目录 120 件均通过 #32 的 sidecar/SVG 校验，问题在于复跑入口没有绑定该批输出。建议校验基线 schema、子集哈希和逐件输出来源，复用 #32 的接纳规则，并在报告中记录基线文件及输出清单哈希。允许独立评分时，显式关闭旧指标拼接。
- **[P0] [scripts/h009_dim_metrics.py:469](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_dim_metrics.py:469) — 画布映射与冻结定义承诺的 CairoSVG 口径不一致。** 复现：`viewBox="0 0 200 100"`、圆心 `(100,25)` 时，默认模式双方同为 `(256,192)`。设置 `preserveAspectRatio="none"` 后脚本仍给 `(256,192)`，CairoSVG 实测为 `(256,128)`。逗号分隔的合法 `viewBox` 还会把合成样例的命中从 3/3 清零。本地基线的 122 份合法 XML 都使用默认贴合。建议接纳 SVG 合法坐标分隔符，并对非默认视口规则实现同构映射，或在冻结定义中明确限定并在入口拒绝。
- **[P0] [docs/experiments/exp004-dimension-metrics/README.md:49](/Users/qrq/AI/code/02-work/unlimited-svg-cad/docs/experiments/exp004-dimension-metrics/README.md:49) — 入库定义仍摘录了测试标注文字。** 对照确认，该字面片段出现在 3 条无数值 N/A 标注中的 2 条，属于原文片段。内存生成的正式 `scores` 中未发现该片段、raw SVG 或本机绝对路径。建议删掉摘录，只保留原因和 `item_id/spec_id`。

### P1

- **[P1] [scripts/h009_dim_metrics.py:1312](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_dim_metrics.py:1312) — 一致性读数会重复借用同一个文本，label 还可能覆盖尺寸文本的所有权。** 复现：两条同值参考标注和一个移出两者命中容差的被评文本，两个引用都能读到这个值。尺寸与 label 各自匹配后写同一个 `blocked_by`，后写的 label 也能覆盖已有的尺寸归属。建议保留尺寸命中的所有权，再对剩余引用和文本分两轮做一对一分配，先同字段、后位置回落。label 诊断独立计分。
- **[P1] [scripts/h009_dim_metrics.py:1245](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_dim_metrics.py:1245) — 缺失声明值槽位时会拿最后一个数字冒充声明值。** 复现：参考 `2×20` 的声明值槽位为 1，被评只剩 `2` 时仍读出 `2`。参考侧也有同类问题：通用数字扫描可把 `H7` 或 `±` 内的数字识别成声明值，随后回退到首槽。[参考侧实现](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_dim_metrics.py:895) 建议参考定位、被评读值和数字扰动共用带位置的字段解析，槽位缺失计 `no_value`，并按冻结定义区分参考文本无数值与槽位无法对齐。
- **[P1] [scripts/h009_dim_metrics.py:640](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_dim_metrics.py:640) — 四字段比较会吞掉前缀差异和数值差异，纯文字 label 也会误命中。** 复现：`R−6` 与 `-6` 得到相同字段，`1.0000001` 与 `1.0000002` 被舍入为同值，合成图的 label 由 `A` 改为 `Z` 后仍命中。建议统一解析有符号数和前缀，用精确十进制做字段等值比较，并为纯文字 label 指定独立的规范化等值规则。
- **[P1] [scripts/h009_dim_metrics.py:508](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_dim_metrics.py:508) — 不可见图元仍能支撑一致性通过。** 复现：给合成样例中唯一被标直径的圆加 `display="none"`，该直径仍通过，把外层 `<svg>` 改成 `<foo>` 后也仍是 3/3。建议检查根元素，并让几何与文本共用支持范围内的可见性规则。
- **[P1] [scripts/h009_dim_metrics.py:340](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_dim_metrics.py:340) — 曲线弦和无效 marker 可被当作真实跨距。** 复现：只有一条半圆弧的 SVG，linear 共线回退量出弦长 20。离参考线 50 mm 的线段带 `marker-start/end="none"`，marker 回退也量出 20；多段 path 的每段端点还会继承同一个元素的 marker 属性。[marker 回退实现](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_dim_metrics.py:1054) 建议区分实画直段与近似弦，保留 marker 的实际作用端点，校验引用及端点到参考尺寸线的法向距离。
- **[P1] [scripts/h009_dim_metrics.py:521](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_dim_metrics.py:521) — `<use>` 超深会静默截断，`symbol` 引用也会静默丢几何。** 复现：向能满分的 SVG 加入循环 `<use>` 后仍是 3/3，未标 `parse_error`。引用含圆的 `<symbol>` 则解析出零个圆。建议对循环和超深明确报解析失败，并实现 `symbol` 实例化或明确拒绝该引用形态。
- **[P1] [scripts/h009_dim_metrics.py:1760](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_dim_metrics.py:1760) — K2 会接受部分未施加扰动和错误的失败原因。** `fn` 返回 `None` 时原行进入汇总，剩余样本仍能撑过方向门禁。`change_digit` 也接受 `no_text`、`no_geom` 等任何非 `pass` 状态。本轮实际改数字的 113 条全是 `fail_geom`，删除的 113 条全是 `no_text`。建议按合格样本核对施加数，逐条断言预期状态和非目标项，并为 `scale_change` 输出按 kind 的检出计数。

### P2

- **[P2] [scripts/h009_dim_metrics.py:1896](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_dim_metrics.py:1896) — exp002 的 K4 是几何回归，覆盖范围应写清。** JSON 的 `p1/p2`、比例和直径中心映射与生成器一致。移除全部 SVG 图元后为 **0/73**，移除 `outline/hidden` 后为 **60/73**，说明直径依赖零件几何，linear 可以只靠尺寸延伸线通过。建议明确 K4 使用 JSON 声明值，覆盖 SVG 实测与换算，并锁定这 10 对输入的哈希；当前只锁件数和类型组成。
- **[P2] [docs/experiments/exp004-dimension-metrics/README.md:126](/Users/qrq/AI/code/02-work/unlimited-svg-cad/docs/experiments/exp004-dimension-metrics/README.md:126) — K3 例 b 的结论超出构造能证明的范围。** 移动零件后，两条尺寸仍通过，证明尺寸层保留时读数可与 line F1 分离。建议将「尺寸全对」改为「两项尺寸指标满分」，明确该构造未检验延伸线与移动后零件的附着关系。
- **[P2] [docs/experiments/exp004-dimension-metrics/README.md:165](/Users/qrq/AI/code/02-work/unlimited-svg-cad/docs/experiments/exp004-dimension-metrics/README.md:165) — S6 的完整复跑记录仍待补。** 本轮用本机已有依赖直接调用了三个评分函数。建议补齐正式评分、自检和 exp002 的命令、依赖版本、#32 输出目录及合成图重建入口，并写明 K1–K4 是独立执行的冻结门禁。单测本身不依赖 `data/` 私有文件。

无 P3 发现。

**总评：本轮不可冻结。修完 P0/P1 后，用同一批已校验的 #32 输出复跑 K1–K4 和并列报告，再做第二轮只读复核。**
