### P0

- **`scripts/h009_dim_metrics.py:578-581,666-670` — 不可见几何仍可支撑一致性通过。**  
  证据：`<line stroke="none">` 默认 `fill=black`，被解析为 1 条已绘线段，但 CairoSVG 渲染 alpha 全为 0；把合成样例的轮廓换成两条 `stroke="none"` 的线后，`cons["d_w"]=("pass",20.0,20.0)`。  
  修法：改为按图元类型判断绘制性，`line` 必须依赖 stroke；零面积开放路径不能仅凭 fill 计为已绘，并补渲染级负例。

- **`scripts/h009_dim_metrics.py:638-665` — `<use>` 实例忽略实例元素的 `visibility/fill/stroke`。**  
  证据：把正确圆放进 `<defs>`，用 `<use visibility="hidden">` 实例化，同时保留可见错误圆 `r=24`，直径仍 `pass 20.0`；`fill="none" stroke="none"` 的 use 同样如此，而 CairoSVG alpha 全为 0。  
  修法：按 use 的继承上下文实例化 shadow tree，或明确拒绝不支持的 use 绘制覆盖；补“隐藏正确圆＋可见错误圆”回归。

- **`scripts/h009_dim_metrics.py:645-653,1719-1721` — 家具过滤只识别特定 `<g>`，未分组尺寸家具仍会进入零件几何。**  
  证据：删掉零件轮廓并解开 `<g class="dims">` 包装后，`part_geom` 仍有 17 条尺寸家具线段，`d_w` 仍 `pass 20.0`。  
  修法：排除所有 `g[data-kind]` 子树及带家具 id/class 的图元，不依赖外层组名；主评分也应排除 frame/title/border 等非零件组。

### P1

- **`scripts/h009_dim_metrics.py:1683-1695,1722-1723` — 角/倒角/圆候选仍使用完整几何，零件删掉后可由尺寸家具通过。**  
  证据：合成 angle 删掉零件射线、只保留尺寸射线，仍 `pass 90.0`；合成 chamfer 删掉零件边、只保留尺寸组内同位置边，仍 `pass 10.0`。  
  修法：所有被测几何统一从 `part_geom` 取；完整几何只用于定位尺寸锚点。

- **`scripts/h009_dim_metrics.py:731-767` — 非等比变换下的折线椭圆仍会被拟合为圆。**  
  证据：96 点圆路径置于 `transform="scale(1 0.5)"` 后，`polyline_circle_cands()` 仍返回 11 个圆候选。  
  修法：给 subpath 保留累计变换的相似性标记，非相似变换的折线不进入圆拟合。

- **`scripts/h009_dim_metrics.py:844-859` — `CSK` 等限定词被拆成前缀 `C`。**  
  证据：`canon_fields("Ø8 CSK")` 的前缀为 `('Ø','C')`，因此无法与 `"Ø8"` 匹配，违反 README“限定词不参与比对”。  
  修法：按完整单词识别限定词，前缀只在词边界及合法前缀上下文生效。

- **`scripts/h009_dim_metrics.py:772-803` — `3cb6cb4` 尚未归一化微米符号。**  
  证据：`canon_fields("20 µm") != canon_fields("20 um")`。工作树已有未提交修正，但不属于被审提交。  
  修法：将工作树中的 `µ/μ → u` 修正纳入提交并保留回归断言。

- **`scripts/h009_dim_metrics.py:2485-2499`、`README.md:161-169` — 干净 checkout 无法复跑 K4。**  
  证据：`git archive 3cb6cb4` 后使用入库 fixture 目录运行 `--exp002`，退出码 1：`exp002 missing SVG for boss_plate.json`；仓内只有 10 个 JSON，默认路径仍指向被忽略的 `_tmp`。  
  修法：提交 SVG 打包 JSON，提供解包/加载入口与默认 fixture 路径，并从干净归档实跑一次。

### P2

- **`scripts/h009_dim_metrics.py:1735-1746` — label 与 dimension 未真正全局一对一。**  
  证据：参考尺寸和 label 同为 `"20"`、被评只保留一个 `"20"` 时，`hits["d_w"]=True` 且 `label_hits["title"]=True`。  
  修法：合并为一次带类型所有权的二分图匹配，或将被占文本从 label 映射中删除后再计命中。

- **`scripts/h009_dim_metrics.py:2120-2131` — 空对象基线文件绕过 schema 校验。**  
  证据：`--baseline-scores {}` 不报错，生成 `n_outputs_verified=0` 的 `baseline_binding`，且没有 `line_f1`。  
  修法：只要提供了基线路径就校验 schema/subset，不以 JSON 真值决定是否验证。

- **`scripts/h009_dim_metrics.py:2499-2506` — 报告的 SVG 哈希不是原始文件字节哈希。**  
  证据：`read_text()` 会把 CRLF 归一化为 LF，随后 `svg.encode()` 的 SHA-256 会与原文件不同。  
  修法：`read_bytes()` 后分别计算原始字节哈希并解码评分。

- **`scripts/h009_dim_metrics.py:851-864` — 数值相等仍是 float 相等，会吞掉高精度差异。**  
  证据：`1.00000000000000001` 与 `1.00000000000000002` 被判相等；`9007199254740992` 与 `9007199254740993` 也被判相等。  
  修法：四字段数字 token 使用 `Decimal` 保存和比较。

**总评：不能冻结。虽然本机 73 项单测、K1–K4 和 120 件输出哈希复跑通过，但上述 P0 仍能制造隐藏几何/尺寸家具假通过，P1 仍违反已冻结定义；K4 的通过还依赖被 `.gitignore` 忽略的本地 SVG。**
