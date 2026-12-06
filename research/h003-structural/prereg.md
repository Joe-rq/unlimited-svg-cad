---
# 状态：终止（2026-12-06），未冻结；见 hypothesis.md 终止记录
prereg_id: 20261205-h003-b-negative
hypothesis: "在冻结的 1,000 张干净 CAD-VGDrawing 图纸上，用『同一图 + 干净 SVG（chosen）/ 人工腐蚀 SVG（rejected）』的 pairwise margin 训练（LoRA r=16，500 步，seed 42，checkpoint-500），能相对同轮 base 把 h003-A 矢量仪器的 A+C 件数从矢量基线 17/50 降到 ≤8/50，且可渲染率 ≥0.980、全 50 记 0 线条 F1 ≥0.8564653866435797。结论仅声称这 50 张上的试点验收。"
foreknowledge:
  human: 7  # Sato 2026-12-05 填写
  ai: 7
  cutoff: ""
  note: "未用时间切分。Sato 与 AI 均已读：h002 结果（failure）、h003-A 仪器与 D 上界、**20 步 pairwise 冒烟读数（margin/CE）**；尚未见任何 500 步正式训练后的评测读数。冒烟为探索性，不进入三档宣判。"
design: "草案（未冻结；Sato 2026-12-05 拍板四项）：① 数据：pilot 5,000 中按 h002 冻结算法取 1,000 张；**A:C = 50:50**（各 500 对）——A 腐蚀=在 GT 上随机加 1 条不存在的边（长度 ≥20 单位）；C 腐蚀=按 y 方向线性收窄的楔形变形（顶面宽比 1.25–1.5）。chosen=原 GT SVG，rejected=腐蚀 SVG；图像输入=原 GT 渲染（与评测同分布）。② 训练：LoRA r=16，lr 1e-4，bs 1 × grad_accum 8，500 步，seed 42，唯一受评 checkpoint-500；**loss = -logsigmoid(0.1*(logp_chosen − logp_rejected)) + 0.1×CE(chosen)**。训练器为**新文件** scripts/train_pair_lora.py（不修改 h002 冻结文件）。③ 评测：与 h002 相同的 50 张 held-out、同一推理设置；A/C 用 h003-A 矢量仪器（A_frac>0.01、C_ang>10°）。④ **base 对照复用 h002 已注册 base 复测报告**（`runs/h002-finetune/base_retest_eval_report.json`，哈希登记）；成功阈值 A+C ≤8/50（矢量基线 17 的一半取整减一）且双守卫不降。⑤ **先跑 20 步 pair 冒烟**（已完成，探索性）：停止规则固定为——step20 的 margin 比 step1 大 ≥5，且 step20 的 chosen CE ≤ step1 的 chosen CE +0.5（只比较日志中 step1 与 step20 两个点，不挑选中间点）；未过不烧 500 步。冒烟读数已披露（见 foreknowledge.note），不进入宣判。⑥ **格式对称**：chosen 与 rejected 都先 flatten 为同风格 SVG（仅几何差异），避免 pairwise 学到格式偏好；评测仍用原始 GT 渲染与原始目标。"
instrument:
  needs: "Modal L4；pair 数据生成（CPU，本地可做）；train_lora.py 扩展 pair 模式；h003-A 仪器；50 张 held-out"
  have: "h002 冻结数据清单与 held-out；h003-A 仪器与验证；Modal 训练管线（SFT）+ binding/attempt 机制"
  swappable: "换得了——L4 可换 A100-40GB，但两臂评测须同 GPU"
variables:
  manipulated: ["LoRA adapter：无（base）vs pairwise 训练后的 checkpoint-500"]
  measured: ["h003-A 矢量 A+C 件数（A_frac>0.01 或 C_ang>10°）", "可渲染率（eval_render.py）", "全 50 记 0 线条 F1"]
sample_size: 50
sample_size_rationale: "沿用 h002 冻结的 50 张 held-out 与试点验收口径；与 h002 可直接对比。"
stopping_rule: "不适用：固定数据、单次注册运行、一次性 held-out 宣判。"
blinding: "矢量仪器为确定性计算（无人工评分）；阈值在 h002 基线上选定，已登记过拟合风险；本实验不再用视觉盲标。"
models: "h003-A 矢量 A/C 仪器；pairwise LoRA r=16；h002 同款 eval_render 守卫"
inference_criteria: "判定顺序：完整性 → 守卫（LoRA 臂渲染率 ≥0.980 且全 50 记 0 F1 ≥0.8564653866435797，零容差）→ 件数（**固定阈值**：N_vector 必须等于 17，否则 completeness→uncertain；L≤8 success；L≥17 failure；9–16 uncertain）。"
exclusions: "训练集与 held-out 不重叠；腐蚀仅用于 rejected 目标，不进入 chosen/评测 GT；A/C 仪器只对可渲染件计数，E 件由可渲染率守卫惩罚。"
missing_data: "沿用 h002 生成产物状态表（gen_status/svg_written/svg_present）；E 不进 A/C。"
exploratory: ["A-only 与 C-only 腐蚀的分别效应（不进结论）", "逐件 A_frac/C_ang 变化（描述性）", "训练 loss 与 pair margin（诊断）"]
verdict_rules:
  success: "完整性通过（含 N_vector==17），LoRA 臂可渲染率 ≥0.980、全 50 记 0 F1 ≥0.8564653866435797，且 L≤8/50。"
  failure: "完整性通过后，可渲染率 <0.980 或 F1 <0.8564653866435797，或 L≥17/50。"
  uncertain: "**仅当完整性与双守卫均通过时**：评测未完成；或 N_vector≠17（completeness）；或 L 在 9–16 之间；其余一切不落进 success/failure 的情形。"
limitations:
  - "矢量仪器阈值在 h002 的 50 张上选定，存在过拟合；B 的结论需在独立确认集（h004）复核"
  - "pairwise 训练器为新文件 scripts/train_pair_lora.py；训练成本约为 SFT 的 2 倍（$5–6）"
  - "腐蚀分布是人为设计的，可能与真实 A/C 错误不完全同分布"
---

# 草案说明（未冻结，待评审）

## 与 h002 的关键差异

1. 训练目标：pairwise（chosen 干净 / rejected 腐蚀）而非纯 SFT；图像输入仍是干净 GT 渲染，与评测同分布。
2. 主指标：h003-A 矢量仪器（可复算），不再用视觉盲标；守卫沿用 h002。
3. 腐蚀比例（A vs C）与 beta、lr 仍是开放参数；冻结前必须写死。

## 开放问题（冻结前需 Sato 拍板）

1. ~~A/C 腐蚀比例~~：已定 50:50（Sato 2026-12-05）。
2. ~~损失~~：已定 beta=0.1 + 0.1×CE(chosen)（Sato 2026-12-05）。
3. ~~base 对照~~：已定复用 h002 base 复测报告并登记哈希（Sato 2026-12-05）。
4. ~~冒烟~~：已定先跑 20 步，margin 上升且 chosen CE 不爆才继续（Sato 2026-12-05）。

## 风险

- 自定义 pairwise loss 可能不收敛或模式塌缩（chosen/rejected 都变差）；冒烟必须先看 margin。
- 矢量仪器与视觉标签仅 83.7% 一致，B 的件数结论有仪器误差；成功/失败边界附近（6–7 件）需谨慎解释。
