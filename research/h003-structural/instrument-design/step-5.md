我先按仓内约束核对现状与基线，再把设计收敛成一份只读 memo；不会改任何文件。重点会放在可计算的匹配定义、不可复用的 gen 边约束，以及不被 49 张标签污染的阈值选择。
# 设计 memo：表示无关的矢量 A/C 仪器

## 诊断先定性

当前 **41/49=83.7%** 是“A/C 并集存在性”一致率，不能说明仪器判对了 A 和 C。分类别看：最终输出 **A 召回 8/10、假阳 6；C 召回 0/3**。三件真 C 都被 `A if ... else C` 的优先级吞掉；内部角度标志也仅 1/3 越过 10°，另两件为 6.07°、5.39°。因此新仪器必须 **A、C 独立判旗**，并把 C 召回作为共同验收闸。

## 1. SVG 规范化

用 XML 解析，不再正则扫 `<path>`。支持：

- 元素：`path`（M/L/H/V/C/S/Q/T/A/Z）、`line`、`polyline`、`polygon`、`rect`、`circle`、`ellipse`；`use` 若出现应展开，否则明确报 unsupported。
- 属性：`d/points/x/y/x1/y1/x2/y2/width/height/rx/ry/r/cx/cy`、`transform`、`viewBox`、`preserveAspectRatio`，以及继承的 `stroke/fill/stroke-width/opacity/display/visibility`。
- 变换：`matrix/translate/scale/rotate/skewX/skewY`，嵌套 `<g>` 按 `M := M_parent · M_local` 组合；相对路径先转绝对坐标，再应用仿射矩阵。

规范化流水线：

```text
viewBox → 200×200 等比居中坐标 → 嵌套 transform → 曲线自适应离散
→ 去重/共线合并 → 带方向线段 + 无向匹配键
```

`viewBox=(minx,miny,w,h)` 时取 `s=200/max(w,h)`，再居中；`width/height` 只决定视口，不直接决定几何。曲线用 De Casteljau 或 arc→cubic，弦高误差固定 ≤0.5px；方向取局部 ±5px 窗切线，避免固定 16 段造成写法敏感。共线重叠段做区间并集，曲率突变处不合并。保留遍历方向用于诊断，但匹配使用端点字典序规范化的无向边；C 的端点对应靠投影，不靠 path 方向。

填充与描边分开：白底黑 stroke 取 stroke 中心线；深色面状 fill 进 D 守卫，不进入 A 的笔画长度分母。

## 2. A 指标：单向覆盖 + 区间互斥

A 是“gen 多画”，不是对称误差；`GT→gen` 的缺失应记 F。因此不建议双向覆盖，也不建议端点最近邻。推荐：

```text
cand(g,t) := Δθ≤10° ∧ projection_overlap≥20% ∧ tube_distance≤τB
A_flag   := max_component_length(uncovered(gen)) > εA
```

`tube_distance` 是 gen 在重叠区间内到 GT **有限线段**的最大法向距离，不是端点距离；先裁掉 <5px 的端点延长。gen 按长度降序处理，GT 投影区间容量为 1：同一区间不能被两条 gen 重复解释，不重叠的断笔可以各占一段。精确重复先规范化去重。

```python
for g in sorted(gen_dedup, key=-length):
    for t in candidates(g, gt):
        interval = projected_overlap(g, t)
        if gt_interval_free(t, interval):
            claim(g, t, interval)
            break
extra_components = subtract_claimed(gen)
A = max(map(component_length, extra_components)) > EPS_A
```

`a_frac` 只作诊断，不用 1% 这类相对阈值判旗。C 匹配中的两条 gen 长边应先标记为“形变已解释”，从 A 的额外集合剔除；其余分叉仍可判 A。A 之前再做稳健相似对齐，吸收整图平移、旋转、等比缩放，避免 B 被误报为 A。

## 3. C 指标：宽比优先，角度仅诊断

先把 GT 断笔拼成最大共线链，选取最长的近平行对；要求长度 ≥ `max(5px, 0.1×GT bbox 对角线)`、夹角 ≤3°、两线不重合。候选对按 `(短边长度, 两线间距, -长度差)` 排序。

gen 同样拼链，要求沿 GT 长轴投影覆盖 ≥80%、端点缺口 ≤10px。对两条 GT 边做 **2×2 枚举匹配**，强制 `g1.id != g2.id`：

```python
for a, b in permutations(gen_candidates, 2):
    if a.id == b.id: continue
    cost = distance(gt1, a) + distance(gt2, b)
choose minimum feasible cost
```

在 GT 两端站点上求两条 gen 链的交点，得端宽 `w0,w1`：

```text
r = max(w0,w1) / max(min(w0,w1), ε)
Δθ = acute_angle(fit(g1), fit(g2))
C = (r ≥ 1.2) or (min(w0,w1) ≤ ε)
```

**不能用 Δθ≥10° 单独判 C**：长边轻微收窄也会宽比达标，短边抖动则可能角度很大。GT 非直线或 gen 链曲率过大时记 borderline，不强行判 C。分叉取重叠更长支，另一支回 A。

## 4. 判旗与阈值

阈值全部从 h002 操作化规则继承，不在 49 张上调：

- `τB=10px→3.906` 个规范单位；`εA=5px→1.953`。
- A 候选：方向差 `10°`、投影重叠 `20%`。
- C：宽比 `1.2`；窄端为零直接 C。
- 曲线离散误差 `0.5px`；C 端点缺口 `10px`。

禁用分位数：49 张中 C 仅 3 件，分位数会随患病率漂移。若必须校准，只在合成开发集校准离散误差、对齐内点率等 nuisance 参数；分类阈值固定。运行前冻结脚本、阈值、切分种子和合成变体的哈希；看验证后改任何判据即升新版本，旧验证作废。

## 5. 验证协议

49 张已被当前仪器看过，不能再称为独立验证。建议：

1. 三件真 C 全部留作 validation sentinel，不参与调参；其余 46 件按 `SHA256("h003-ac-v1|"+part_id)` 确定性切 24 开发 / 22 验证，开发集用合成 C 补足。
2. **表示不变性测试**：同一 SVG 做 path↔line/polyline/rect、反向、拆段/合并、不同 flatten 精度、嵌套 transform、viewBox 200↔1024；A/C 分数和旗标必须不变。
3. 负例：B 整体平移/旋转、局部 9px 偏移；D 加粗或黑色面状填充；E 缺失/非法 SVG；F 删边；none 原样 GT。B/D/E 不得产生 A/C 假阳。
4. 正例：注入 >5px 独立边= A；注入宽比 1.2、1.35、1.5 且角度 <10° 的楔形= C；再加 A+C 混合例。

报告不能只有一个并集一致率：

```text
acc_union = mean((A_pred or C_pred) == (A_true or C_true))
验收 = acc_union ≥ 0.80 且 C_recall = 3/3
```

同时列出 A/C 各自混淆矩阵、B/D/none 假阳率、borderline 数和 Wilson 95% CI。E 单列可渲染率，不能靠排除 E 提高一致率。`00138560` 是已知 borderline，不用于调参。

## 6. 失败模式清单

- transform 顺序、viewBox 宽高比错误 → 用嵌套变换与缩放 metamorphic 测试。
- arc、S/T 反射、CSS 继承、`use` 未支持 → 解析覆盖率报告，unsupported 必须 fail loud。
- 曲线离散/拼链不稳定 → 多精度 flatten 下分数应一致。
- 多盒体选错 GT 长边对 → 检查前两名得分差；低 margin 记 borderline。
- gen 边复用、端点反向 → 匹配断言 ID 不同，做路径反向测试。
- B 全局旋转被当 A、D 面状填充被当红边 → 相似对齐与 D 守卫负例。
- 5px 边界抖动 → 合成 4.9/5.1px 案例。

## 7. 最小实现优先级

1. **XML 规范化器**：path/line/polyline/polygon/rect、transform/viewBox、自适应 flatten、去重拼链；先过表示不变性测试。
2. **C 管线**：长边对选择、gen 边互斥匹配、端宽比判旗；确保三件 C 全部找回且不重用 gen 边。
3. **A 管线**：全段管状距离与投影重叠、区间互斥、先剔除 C 解释边和 D 面状区域；再跑 B/D/E 负例。

未修改仓内任何文件。
