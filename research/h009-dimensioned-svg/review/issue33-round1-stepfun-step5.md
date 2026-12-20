我会只读评审，不修改仓库文件。先核对冻结定义与实现，再检查评分语义、几何测量、扰动/自检和产物安全。

1. 确认评审范围与仓库状态 → verify: `git status`、提交列表、diff 文件清单。
2. 逐条对照 exp004 定义与代码/测试 → verify: 常量、分支、分母与状态计数。
3. 对可疑边界做只读复现 → verify: 用 `python -B` 跑最小用例，不写缓存或产物。
4. 检查产物安全、exp002 适配与冻结文件完整性 → verify: diff、JSON 字段、文件哈希/状态。
5. 汇总 P0–P3 与冻结结论 → verify: 每条给出文件行号、证据和修法。
Checkpoint：分支 HEAD 与题述一致，diff 仅新增 4 文件；但工作区另有 3 个已修改文件和 1 个未跟踪 JSON。我会把它们与 HEAD 分开核对，只读、不覆盖，并在结论中明确评审基线。
Checkpoint：定义与代码主体已核对，HEAD 没有冻结收据/自检 JSON，符合“待冻结”阶段；未跟踪的 `baseline-outputs.json` 是脏工作区新增，不计入 HEAD 结论。接下来用内存加载 HEAD 源码跑回归，避免生成仓库缓存。
Checkpoint：HEAD 的 56 项单测、K1–K4 已复现通过；实际基线读数为 L1 命中 291/293、一致性 234/290，L2 命中 96/97、一致性 74/96。已确认冻结文件零改动、当前 JSON 无 raw/canary/绝对路径泄漏；但发现复跑依赖与若干评分边界问题，正在交叉核验。
评审基线严格为 **HEAD `d26334b`**；工作区未提交修改及未跟踪的 `baseline-outputs.json` 不计入结论。全程未修改仓库文件。

## P0

- **[P0] `scripts/h009_dim_metrics.py:508-564,724-755` — 不可见文字/几何仍参与计分，空白图可拿尺寸满分** — 复现：给真值根节点加 `fill="none" stroke="none"` 后，`dim_hit=3/3`、`consistency=3/3`，但 line F1=`0.0`；隐藏正确圆＋可见错误圆也会假通过 — 修法：几何与文本共用可见性/绘制语义过滤，至少处理 `display/visibility/opacity/fill/stroke`，补空白图与隐藏几何负例。

- **[P0] `scripts/h009_dim_metrics.py:1021-1108,1261-1263,1911-1916` — linear/aligned 量的是尺寸家具，不是零件几何** — 证据：零件移走或轮廓画错，只要延伸线/尺寸线跨距正确仍通过；`test_h009_dim_metrics.py:287-290` 明确固定了这一行为，K3-b 与 exp002 的 60 条 linear 同样只验证家具自洽 — 修法：从目标零件几何保存真实特征边/端点并只测被评零件几何；若坚持现口径，必须改名为“尺寸家具自洽”，不能作为“数值—几何一致性”冻结。

- **[P0] `scripts/h009_dim_metrics.py:1653-1688` — 并列报告未绑定被评 SVG 身份，可拼接另一套输出的旧 F1/召回** — 证据：`--gen-dir` 指向任意同名 SVG 目录仍按 `item_id` 拼接 exp003；缺输出时尺寸指标记 0，却仍附旧基线指标 — 修法：校验 exp003 schema/子集哈希及每个输出 SVG 的 SHA-256；不匹配时拒绝拼接，或显式使用独立评分模式。

## P1

- **[P1] `scripts/h009_dim_metrics.py:343-365,1023-1108` — linear 候选混入箭头头部、弧弦与路径中间顶点，产生假通过/假失败** — 证据：仅保留正确箭头时测得 `16 vs 20`；半圆弧被当成共线尺寸线测得 `40 mm`；`M20 L60 L100` 的 marker 只在两端，却用中间 `x=60` 假通过 — 修法：保留 subpath 边界，排除箭头头边与 A 弧弦，marker 只取真实 subpath 首末点并拒绝 `none`。

- **[P1] `scripts/h009_dim_metrics.py:640-696` — 四字段解析会丢单位、丢无数字前缀，并错误归一化数字** — 证据：`20 mm == 20 cm`、`R FULL == FULL`、`1.0000001 == 1.0000002`；`2×R2` 不等于 `2X R2` — 修法：前缀独立于数字解析；建立单位词表；取消六位小数 rounding；修正 `X` 与前缀相邻时的分词，并补正反例。

- **[P1] `scripts/h009_dim_metrics.py:911-920,1217-1250,1329-1331` — 一致性数值定位既非全局一对一，也会按裸下标取错数** — 证据：两个参考标注可共用远处同一文本；参考 `2X Ø20`、被评改为 `Ø20 2X` 且圆直径画成 `2` 时仍 `pass`；下标越界还会取最后一个数 — 修法：按前缀/单位角色绑定数值 token，全局一对一分配文本；缺槽记 `no_value`，禁止借末数。

- **[P1] `scripts/h009_dim_metrics.py:1312-1315` — label 用四字段而非完整文本比对，任意纯字母 label 都可命中** — 证据：真值 label `A` 改成 `Z` 后 `label_hits["title"]` 仍为 `True` — 修法：label 使用规范化完整文本键；dimension 与 label 的匹配/占用规则分开并补负例。

- **[P1] `scripts/h009_dim_metrics.py:759-775` — 参考侧不继承祖先 `font-size/text-anchor`，与被评侧口径不一致** — 证据：祖先设置 `font-size=20,text-anchor=middle` 时，同一真值参考侧 `40.96px`、被评侧 `51.2px`，中心也不同，匹配返回空 — 修法：参考与被评共用同一个继承样式解析器。

- **[P1] `scripts/h009_dim_metrics.py:897-900` — N/A 规则把“数字与 meta 不一致”误判成“无数字文本”** — 证据：声明值 `20`、参考文字改成 `25` 后 `consistency_na=True, reason=non_numeric_text` — 修法：仅当文本完全没有数字 token 时记 N/A；声明值与图值不符应大声报参考错误。

- **[P1] `scripts/h009_dim_metrics.py:469-488,493-495` — 画布映射忽略 `preserveAspectRatio`，且拒绝合法的逗号 viewBox** — 证据：`preserveAspectRatio="none"` 仍按 `meet` 映射；`viewBox="0,0,200,100"` 直接 `parse_error`；无 viewBox 时固定默认 1024 也与实际视口不同构 — 修法：解析 align/meet/slice，不支持的显式拒绝；无 viewBox 时从根视口属性推导。

- **[P1] `scripts/h009_dim_metrics.py:514-525` — `<use>` 实例化 `<symbol>` 被跳过，超深/循环链又不报 `parse_error`** — 证据：`<use href="#s">` 引用 symbol 内圆得到 0 个圆；10 层 use 链静默截断，`parse_error=False` — 修法：区分 symbol 本体与 use 实例根；深度超限/循环/悬空引用按冻结策略明确失败。

- **[P1] `scripts/h009_dim_metrics.py:518-519,545-563` — 非等比 transform 把椭圆当圆，可假通过半径/直径** — 证据：`scale(1 0.5)` 下 `r=10` 实际渲染为 `5×2.5` 椭圆，却被测成 `R5` 并通过 — 修法：仅相似变换按圆处理；非相似变换拒绝圆候选或先采样再判别/拟合。

- **[P1] `scripts/h009_dim_metrics.py:1821-1826,1843-1844` — K2 会静默跳过失败扰动，scale_change 也没有逐标注证据** — 证据：扰动函数返回 `None` 仍 `continue`；scale_change 的 `detections=None`，与 README“逐标注检出数”不一致 — 修法：扰动失败立即退出，断言实际 target 集合，并记录每条标注扰动前后状态。

- **[P1] `scripts/h009_dim_metrics.py:64-67`、`scripts/test_h009_dim_metrics.py:4-5`、`README.md:129-132` — 复跑链不完整** — 证据：命令未声明 `pillow/cairosvg`，当前 `.venv` 掩盖了干净环境缺依赖；K4 输入位于被忽略的 `_tmp/`，HEAD 无生成命令或输入哈希 — 修法：声明完整依赖；入库可重建 fixtures/生成器与 manifest，给评分、自检、exp002 三条可执行命令并实跑。

## P2

- **[P2] `scripts/h009_dim_metrics.py:1925` — exp002 diameter 的 `p1` 计算后未使用，13 条只检查附近存在正确圆** — 证据：删掉引线、箭头和文字仍可通过 K4 — 修法：用 `p1` 验证引线尖端与所选圆/弧的关系，或明确收窄 K4  claims 为“圆几何存在性检查”。

- **[P2] `scripts/h009_dim_metrics.py:724-755` — `<use>` 实例化文本完全不展开** — 证据：`<defs><text id="t">20</text></defs><use href="#t">` 在实际渲染中有文字，但 `parse_texts()` 返回空 — 修法：文本解析复用 use shadow tree、transform、可见性与预算逻辑。

- **[P2] `scripts/h009_dim_metrics.py:1007-1008` — `VALUE_MATCH_REL` 实现含未文档化的 `1e-6` 绝对下限** — 证据：接近零时允许大于纯相对 `1e-4` 的差异 — 修法：要么删除绝对下限，要么把零值规则写进冻结定义与 `FROZEN_RULES`。

**无 P3 发现。**

已验证：HEAD 单测 **56/56**；K1 **393/393 命中、389/389 一致性**；K2 五类方向均通过；K3 两例 F1 为 `1.0` / `0.348979`；K4 **73/73**。实际 HEAD 基线读数为 L1 `291/293、234/290`，L2 `96/97、74/96`。冻结文件零改动，当前 JSON 未发现 raw SVG、标注文字、canary 或绝对路径泄漏。

总评：**当前 HEAD 不能冻结；先修 3 个 P0 与上述 P1，再重跑 K1–K4、绑定输入/输出哈希并补冻结收据。**
