# h006 Phase 2 · OOD 盲测结果（Voron 真实工程图 20 件）

> 2026-12-11 ｜ 数据：`runs/h006/ood_report.json` ｜ 执行：`modal/h006_ood_vllm.py`（vLLM 贪心，
> temp=0、max_tokens=12288）→ 本地 `scripts/h006_ood_score.py`
> 协议：`ood-eval-plan.md`（预登记）｜ 预算：约 $0.1（L4）

## 读数

| 指标 | 值 |
|---|---|
| n | 20 |
| 可渲染率 | **1.000（20/20）** |
| line_f1（渲染可渲染子集） | **0.8848** |
| 含可见 `<text>` 的件数 | **20/20（100%）** |
| token recall（唯一 token 覆盖率） | **0.9226** |
| 数字 token recall | **0.9863** |
| 平均 `<text>` 元素数 | 2–54/件（中位约 20） |
| dup_seg_len_ratio 均值 | 0.0211 |
| node_redundancy 均值 | 0.4073（flatten 弦节点口径，非源拓扑） |
| dxf_elem_coverage 均值 | 0.9977 |

逐件最低 F1：v0-mid-panel 0.705、v0-hotend-mount 0.708、v0-tophat-panels 0.746；
最高：v2-bottom-panel 0.982、v0-upper-rear-panel 0.980。

## 与预登记预期的对比（重点）

预登记写的是：「模型没有在真实标注图上训练过；预期 `text_present_rate` 低。这**不构成模型缺陷判决**，而是能力边界证据。」

**实际结果推翻了这条预期**：20/20 全部输出了可见 `<text>`，token recall 92.3%、数字 recall 98.6%。
Unlimited-SVG 自带的「小文字」能力在真实工程图（尺寸数字、`TYP/PLCS`、标题栏）上直接生效——
这是我们没有训练、只靠推理验证发现的正向能力。几何 F1 0.885 也高于预期（低于 CAD-VGDrawing
几何图的 0.85–1.0 区间上沿，但真实图包含文字轮廓、剖面线、图框等额外墨量）。

## 解释边界（防过度声称）

- **非盲**：Voron 图纸在网上公开；训练集（CAD-VGDrawing）是否含同源几何无法完全排除。
- **token recall 是宽松口径**：大写子串匹配；短 token（如 `A`、`M`）容易被子串命中。
  数字 recall（98.6%）比 token recall 更扎实（数字 token 如 `355.0` 的子串误匹配概率低）。
- **未做人工核对**：`text_preview` 已存入报告的逐件 rows，供抽检；本期不声称「文字内容完全正确」。
- **GT 是 pdftocairo 提取的矢量**（PDF 打印产物），与原始 CAD 有格式化差异；line_f1 的墨量分母含文字轮廓。
- **不宣称**：不把 OOD 数字与 CAD-VGDrawing 的 F1 直接比较（分布不同）；不做 A/C 声称。
- node_redundancy 的 0.41 是「flatten 后弦节点」读数，不能按源 SVG 拓扑解释（见 review-limitations #5）。

## 对 h005 的直接含义

1. **模型在真实图上的文字能力可用**：h005 的 Gate 不必为「文字能力缺失」预留豁免；
   但评估时仍应保留文字 recall 口径作为独立读数（它比 F1 更早暴露文字退化）。
2. **几何 F1 在真实图上 0.885**：h005 的 confirm 36 Gate（F1 ≥ 0.910）是在 CAD-VGDrawing 域上的判据；
   若未来要在真实图域评估，需要单独的（更低的）阈值——本期不设，登记为待定。
3. OOD 是单次 base 模型的横断面，没有训练；不构成对模型升级方向的建议。

## 产物

- `runs/h006/ood_report.json`（入库，逐件 rows + summary）
- 生成 SVG：`_tmp/20261209-issue18/ood-eval/gen/`（过程文件）
- 执行脚本：`modal/h006_ood_vllm.py`（vLLM 路径）、`modal/h006_ood_eval.py`（HF 路径，备用）
- 评分脚本：`scripts/h006_ood_score.py`
