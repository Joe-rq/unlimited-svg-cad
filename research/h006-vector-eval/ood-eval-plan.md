# h006 Phase 2 · OOD 盲测协议（预登记）

> 2026-12-11 ｜ 状态：协议已定，执行待 Modal（`modal/h006_ood_eval.py`）
> 预算：≤$1 解冻授权内（预计 L4 约 15 分钟 ≈ $0.2）

## 目的

回答两个问题：
1. base 模型（`baidu/Unlimited-SVG` @ h001 revision）在**真实工程图**（Voron 图纸：尺寸标注、文字、中心线、剖面线、图框）上的几何还原能力如何？
2. 模型输出能否保留**可编辑文字**（`<text>` 元素），而不是只画出文字形状？

这是 h006 Phase 2 Gate 的「OOD 盲测报告」部分；Phase 1 已完成。

## 数据（20 件，已入库清单 `ood-manifest.json`）

- 输入：`_tmp/.../ood/png/<part>.png`（pdftocairo -r 300 栅格化）。
- 几何 GT：`_tmp/.../ood/svg/<part>.svg`（pdftocairo -svg 矢量）。
- 文字参考：`_tmp/.../ood/txt/<part>.txt`（pdftotext 文字层，含尺寸数字/注释/标题栏）。
- 全部 20 件 commit pin + sha256 校验通过；与训练/held-out 无同源（Voron 图纸，非 CAD-VGDrawing）。

## 执行

```
modal run modal/h006_ood_eval.py
```

- 模型：base（无 adapter），HF 路径（同 eval_render），revision 由 `eval_render.BASE_MODEL_REVISION` 固定。
- 生成：greedy、max 30k tokens、输入 pad 2048。
- 输出：`_tmp/.../ood-eval/gen/<part>.svg` + `report.json`（逐件 renderable/line_f1/耗时）。

## 评分（本地，`scripts/h006_ood_score.py`）

| 维度 | 指标 | 定义 |
|---|---|---|
| 几何 | `renderable_rate` | 生成 SVG 可解析且可 CairoSVG 渲染的件数 / 20 |
| 几何 | `line_f1_renderable_mean` / `line_f1_all_mean` | 512px、tol=2px、ink=200；GT 为 pdftocairo 矢量渲染 |
| 文字 | `text_present_rate` | 含 ≥1 个非空可见 `<text>` 的件数 / 20 |
| 文字 | `token_recall` | pdftotext 唯一 token 被生成 `<text>` 覆盖的比例（大写归一、子串匹配） |
| 文字 | `numeric_recall` | 参考数字 token（如 `355.0`）被覆盖的比例 |
| 矢量 | `dup_seg_len_ratio_mean` / `node_redundancy_mean` / `dxf_coverage_mean` | 复用 `eval_vector_metrics`（登记限制见 `review-limitations.md`） |

## 预期与解释边界（先写死，防事后解释）

- **几何**：真实图复杂度远高于 CAD-VGDrawing（文字轮廓、虚线、图框）；预期 line_f1 明显低于 confirm 36 的 0.85–1.0 区间。**低不奇怪，重要的是记录低在哪类元素**（逐件 rows 保留 ink_gt/ink_gen）。
- **文字**：模型没有在真实标注图上训练过（intent 明确不训这类数据）；预期 `text_present_rate` 低。这**不构成模型缺陷判决**，而是「能力边界」证据。
- **非盲因素如实登记**：Voron 图纸公开，训练集是否含同源几何无法完全排除；GT 是「打印到 PDF」再提取的矢量，与原始 CAD 有格式化差异。
- **不宣称**：不把 OOD 数字与 CAD-VGDrawing 的 F1 直接比较（分布不同）；不做 A/C 声称；不据此调整模型。
- **用途**：为 h005 提供「真实图边界」参考；决定是否需要在 h005 的 Gate 中分域报告。

## 产物

- `runs/h006/ood_report.json`（入库，逐件 rows + summary）
- `research/h006-vector-eval/ood-results.md`（一页结论 + 限制）
- issue #18 补充评论
