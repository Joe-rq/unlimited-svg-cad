# h008 结构评估（issue #26）

> 承接 #18 / 参考 #13；$0 CPU，无 GPU、无预注册实验。
> 首期**只定位可疑几何，不改写原图**；自动修复另案验证。

## 产物

| 文件 | 内容 |
|---|---|
| `scripts/eval_structure.py` | 结构异常检测器：逐图 JSON（`schema: usvg-structure-v1`），只读复用冻结的 `eval_vector_metrics.py` 解析器 |
| `scripts/test_eval_structure.py` | 35 项已知真值回归（正反例、变换、顺序/拆分不变性、不可评估状态） |
| `scripts/h006_structure_replay.py` | 确定性重生成 h006 扰动集并回放；同时跑干净 confirm36 GT 与 20 件 OOD Voron GT |
| `runs/h008/structure_replay.json` | 回放报告（SHA `f5f0f70b418c…`，可复算；OOD 行保留 summary + 前 10 条 issues 样例并记 `issues_omitted`，全量用 `eval_structure.py --svg-dir` 生成） |

复现：

```bash
.venv/bin/python scripts/test_eval_structure.py
.venv/bin/python scripts/eval_structure.py --svg path/to/file.svg
.venv/bin/python scripts/eval_structure.py --svg-dir dir --out report.json
.venv/bin/python scripts/eval_structure.py --data _tmp/20261206-confirm36/confirm36.jsonl --out report.json
.venv/bin/python scripts/h006_structure_replay.py   # ~53 s
```

## 定义（坐标统一为 512-px 归一化空间，原点左上、y 向下；与 `eval_vector_metrics.py` 同帧）

所有常量在 `eval_structure.py` 顶部与每图报告的 `thresholds` 中显式给出；逐条问题带 `type / severity / message / element(s){index,id,tag} / subpaths / position / measure / threshold`。

| 指标 | 定义 | 阈值 / 分母 / 不可评估 |
|---|---|---|
| 重复线段 `duplicate_segments` | 与冻结 `dup_seg_len_ratio` 同定义（共线聚类 + 重叠区间，局部化到重叠区域） | `OVERLAP_EPS=1.0`、`GROUP_OFF_EPS=0.5`、`ANG_EPS=0.5`；分母 = 全部线段长度；无几何 → `not_evaluable`。每个重复簇一条问题，含重叠位置 `measure.positions`。交叉验证：252 行扰动回放与冻结列 `dup_seg_len_ratio` 最大差 **0.0** |
| 轮廓闭合 | 开放子路径（无 Z/闭合形状标记）首尾距离 `gap` | `gap ≤ PT_EPS(0.5)` → `open_contour_not_closed`（`severity=info`）；`0.5 < gap ≤ GAP_WINDOW(4.0)` → `contour_gap`（warning）；`gap > 4.0` 视为有意开口，不计。分母 = 子路径数 |
| 端点连接 | 开放端点先在 `0.5 px` 内聚成 join node；node 间距 `(0.5, 4.0]` 且两侧外延方向都指向对方（±20°）→ `endpoint_gap`（断开的共线延续）；端点沿自身外延方向 `≤4 px` 打到另一线段内部 → `endpoint_off_segment`（T 接短接） | `GAP_WINDOW=4.0`、`JOIN_ALIGN_DEG=20`；分母 = 开放端点数；无开放端点 → `not_applicable`（`no_open_endpoints`） |
| 圆 / 圆弧 | 连续 ≥4 段且顶点到 Kasa 拟合圆的偏差 `≤0.5 px`、扫角 ≥30°、弧线偏离 `≤max(1.0, 10%·r)` 判为识别到的弧；偏离 `> max(1.0, 2%·r)` → `arc_distorted`。显式 `<circle>` 若累积变换各向异性 `>1.02` → `arc_distorted`（被压成椭圆）。`<circle>/<ellipse>` 按图元评估，不按段段扫描 | `ARC_VERTEX_TOL=0.5`、`ARC_RADIAL_TOL=max(1.0, 0.02r)`、`ARC_ANISOTROPY_TOL=1.02`；无任何圆弧图元/片段 → `not_evaluable`（`no_circular_geometry`） |

不可评估状态：XML 解析失败 → `xml_parse_error`；无可见几何（全隐藏/零涂装/白底）→ `no_visible_geometry`；均写入 `evaluable=false` 与每个指标 `reason`。

## 已知真值测试（35 项全过）

覆盖：重叠与共线/拆段等价路径（同一重复长度与 ratio）、邻近平行线不误报、闭合/近闭合缺口/几何闭合但无 Z/合法开口（5 px 缺口不报）、跨子路径共线断点、T 接短接与非共线近角不误报、不可见几何（display/visibility/零涂装/白底）、坐标变换（translate/scale/rotate/viewBox）、圆与 48 边形健康 / 12 边形失真（sagitta 2.73 px）/ 圆非均匀缩放各向异性、元素顺序与子路径顺序不变性。

## h006 扰动集回放（252 行，与冻结 dup 列逐行核对）

| kind | changed | 检测到 duplicate | 相对 clean 新增 duplicate / gap / arc_distorted | gt_f1 均值 | 备注 |
|---|---:|---:|---:|---:|---|
| clean | 0 | 0 | 0 / 0 / 0 | 1.0000 | 阴性对照 |
| flatten_only | 0 | 0 | 0 / 1 / 5 | 1.0000 | 见下“重平坦化效应” |
| delete_lines | 20 | 4（既有 GT 重复簇） | 0 / 2 / 5 | 0.9951 | 删段被 `_rewrite_subpaths` 的 Z 闭合吸收，多为大变形 |
| add_lines | 20 | **20/20** | 19 / 10 / 5 | 1.0000 | 偏移恰为 0.5 px 边界，1 件在 GT 已有重复簇故“新增”为 0；**19 件 gt_f1=1.0 仍检出重复** |
| split_dup | 36 | **36/36** | 34 / 24 / 5 | 1.0000 | 2 件 GT 已有重复簇，仍检出；**34 件 gt_f1=1.0 仍检出** |
| translate | 36 | 5（GT 既有） | 0 / 1 / 5 | 0.9913 | 刚性变换，无新增重复 |
| rotate | 36 | 5（GT 既有） | 0 / 1 / 5 | 0.9278 | 同上 |

- **误报/漏报结论**：重复线在 `add_lines` / `split_dup` 有效扰动行 20/20、36/36 检出，且其中 19/34 行渲染 F1=1.0（复现 h006 的 F1 盲区）；`clean` 无新增问题。`delete_lines` 新增 gap 仅 2 行（删段后多为大开口，超过 4 px 窗口，属设计边界而非漏报）。
- **重平坦化效应**：`flatten_only/translate/rotate/add_lines/split_dup` 都经 `h006_perturbation._rewrite_subpaths` 重写并重平坦化（在未缩放的 viewBox 空间用 0.5 px 容差），所以这三类都会带出同一组 1 个 gap + 5 个 arc_distorted 表示效应；不是变换敏感（translate/rotate 的新增 duplicate 为 0）。

## 真实图（自动结果；人工复核未执行，Sato 2026-12-17 决定接受自动证据关闭）

- **confirm36 GT**（36 件，35 件有 warning）：warning 30 条 = duplicate 9、endpoint_off_segment 9、endpoint_gap 3、contour_gap 2、arc_distorted 2；info 91 条 `open_contour_not_closed`（CAD-VGDrawing 导出器常用“回到起点”而非 Z 闭合，故降为 info）。这些是待复核嫌疑，含潜在误报。
- **OOD 20 件 Voron GT**（PDF 向量提取，含大量 `<use>` 字形轮廓）：warning 合计 8247 条（duplicate 3464、contour_gap 1518、endpoint_gap 2030、endpoint_off_segment 1235；info 2469）——稠密字形轮廓与 PDF 提取产生的微小缝隙使检测器噪点高，**不能直接当缺陷清单**。文档化限制：`<use>` 展开的字形路径与 CAD 几何未分层。
- **人工抽查（未执行，登记为限制）**：`runs/h008/structure_replay.json` 的 `manual_review` 给出 `random.Random(42)` 抽的 6 件（3 件 confirm36 + 3 件 ood20），状态保持 `pending_human`；2026-12-17 Sato 决定接受自动验证证据关闭 #26，人工记真/误报与漏报留待未来真实使用反馈。

## 限制

- 首期只输出嫌疑，不改写原 SVG；自动修复须另案验证。
- 只报告共线延续断点；垂直/斜角近缝隙（两段互相垂直、缺口 ≤4 px）不报，作为已知漏报边界。
- 圆弧失真只覆盖“顶点在拟合圆上但弦/弧偏离超阈”与显式 `<circle>` 各向异性；椭圆/样条本身不按失真报。
- OOD GT 中 PDF 字形轮廓噪声高（见上），h007 叠加界面需按 `severity` / 元素过滤。
