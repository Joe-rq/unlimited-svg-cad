# 确认集协议 · Best-of-N（先冻后跑）

> 冻结时间：2026-12-06 ｜ 目的：把「24 张试点」升级为独立确认；本协议在看到任何确认集输出**之前**写定并提交。
> 冻结后改判据 = 事后改写；若必须改，升版本并作废旧验证。

## 1. 样本选择（确定性）

- 来源：`pilot.jsonl` 的 5,000 个 part。
- 排除：50 张 h002 held-out、1,000 张 h002 训练集、24 张 step-1 pilot（`fresh24.ids`）。
- 选择：按 `SHA256("h004-confirm-1|" + part_id)` 升序取前 **36** 张；不替换、不看输出。
- 产物：`confirm36.ids`、`confirm36.jsonl`（image/prompt/target）、`images/`（36 张输入 PNG，从 Modal Volume `/cadvg/images` 取）。

## 2. 推理

- 模型：`baidu/Unlimited-SVG`（ModelScope，master；记录 snapshot 路径与 modelscope 版本）。
- 环境：魔搭免费 24GB GPU；torch 2.13 / transformers 4.46.3 / modelscope 1.40.1 / cairosvg 2.9.1（与 step 1 同）。
- base：贪心，max_new_tokens=12288，单件 90s 硬顶。
- 采样：N=8，temperature=0.7，top_p=0.95，max_new_tokens=12288，单样本 90s 硬顶；seed 从 43 起（每样本 +1）。
- 不做 base 重试；base 超时记 E，不替换。
- 脚本：`step1_modelscope.py`（sha256 记入 receipt）。

## 3. 评分

- oracle@8：8 个候选的 GT 渲染线条 F1 最大值（512px / 2px 容差 / ink<200）。
- selection@8：候选渲染与**输入图**的线条 F1（同容差），减去墨量过绘惩罚（ratio>1.10 罚 0.5×(ratio−1.10)；ratio<0.60 罚 0.5×(0.60−ratio)）；取分数最高者。
- 脚本：`step1_score.py`（sha256 记入 receipt）。
- 报告：逐件 base/oracle/selected F1、Δ、候选明细；全 36 与「剔除 base E」两个口径；配对 bootstrap 95% CI（10,000 次重采样，按件配对）。

## 4. 判定（通过/不通过）

**通过（confirm）** 需同时满足：

1. 「剔除 base E」口径的 selection−base 点估计 **≥ +0.02**；
2. selection 捕获率 = (selection−base)/(oracle−base) **≥ 50%**；
3. 可渲染率（selection 选中的候选存在且有效）**不低**于 base 可渲染率；
4. 无新增严重结构退化：逐件 selected F1 比 base 低 >0.10 的件 **≤2/36**，且人工复核这 ≤2 件不出现断连/错交点之外的不可接受破坏（只看叠图，不看臂别）。

**不通过**：任一条件不满足 → 停 Best-of-N，不进入部署/训练；记录为负结果。

## 5. 边界

- 结论只声称本 36 张上的推理期选择收益，不证明模型能力、不外推到真实机加工图纸。
- A/C 未单独测量；本协议只测线条 F1。
- 选择器阈值/惩罚项沿用 step 1，不在确认集上调参。
- 若 base/sample 出现 E，如实记录并计入「全 36」口径；「剔除 base E」仅作公平性参考，不替代全 36 报告。
- 魔搭实例用完即关；`/mnt/workspace/usvg-step1-confirm/` 持久化保留。
