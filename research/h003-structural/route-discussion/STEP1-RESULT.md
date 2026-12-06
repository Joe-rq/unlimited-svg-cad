# 步 1 结果 · fresh 24 × N=8 Best-of-N（魔搭免费 24GB）

> 日期：2026-12-06 ｜ 平台：ModelScope Notebook 免费 24GB GPU（PAI-DSW）｜ 模型：`baidu/Unlimited-SVG`（模型仓 master）
> 数据：fresh 24 张，与 50 张 held-out、1,000 张训练集按模型 ID 去重（`fresh24.ids`）
> 采样：N=8，T=0.7，top_p=0.95，max_new_tokens=12288，单样本 90s 硬顶；base 贪心同 cap
> 评分：oracle@8 用 GT 渲染 F1；selection@8 用「输出渲染 vs 输入图」线条 F1 + 墨量过绘惩罚（不用 GT）
> 原始报告：`runs/h004-bestofn/score_report.json`

## 读数

| 口径 | n | base F1 | oracle@8 | selection@8 | Δ(oracle−base) | 捕获率 |
|---|---:|---:|---:|---:|---:|---:|
| 全部 | 24 | 0.8035 | 0.9602 | 0.9582 | **+0.1567** | **98.7%** |
| 剔除 2 个 base 超时件 | 22 | 0.8766 | 0.9600 | 0.9578 | **+0.0834** | **97.4%** |

- oracle 提升 ≥0.05 的件：12/24。
- selection 只在 1 件上明显低于 oracle（00015385，差 0.048）。
- 192 个采样候选全部 `ok=True`，无 token 截断、无超时。
- **2/24 base 贪心在 90s / 3.3k tokens 触顶**（00021526、00038797），无 SVG；这两件的采样候选正常（oracle 1.0 / 0.9256）。全 24 的 +15.7pp 受此放大；**公平口径是 22 件的 +8.3pp**。

## 判定

按 SYNTHESIS 的步 1 门槛（oracle ΔF1 ≥ +0.02 且 selection 捕获 ≥50%）：**promising，过门**。

- 候选池里有明显更好的几何：同一图 8 次采样，oracle 从 0.8766 抬到 0.9600（公平口径）。
- 可部署选择器（只看输入图，不看 GT）捕获了 97.4% 的 oracle 增益；选择器目标没有明显偏向过绘（墨量惩罚有效）。
- 这**不是**模型能力提升，是推理期选择；不改变 base 模型，也不需要训练。
- A/C 未单独测量；本读数只声称线条 F1。

## 限制

- fresh 24 仍小；没有独立确认集，结论只能标「24 张试点」。
- 2 个 base 超时件说明贪心解码有 E 风险；Best-of-N 把推理成本乘以 N，且 E 成本也乘以 N（本次采样未触发，但不能假设永远不触发）。
- 选择器在 24 张上表现很好，但阈值/惩罚项未在独立集校准；需确认集复核。
- base 与采样共用 90s cap；若给 base 更长时间，公平基线可能更高，Δ 会缩小。
- 模型来自魔搭 master，未 pin revision；正式确认需记录 revision/哈希。

## 下一步（按 SYNTHESIS）

1. **确认集**：fresh 32–50 张（与 24 + 49 + 1,000 去重），冻结协议后再看输出；base + N=8 + 同一选择器；门槛：点估计 F1 ≥ +0.02、可渲染率不降、无新增严重结构破坏；报告逐件差值与区间。
2. 确认过门 → Best-of-N 作为部署候选；不过门 → 停 Best-of-N，回到 A2/训练讨论。
3. A2 保持条件触发（#13）：本次选择器没有依赖 A/C 仪器，A2 不是当前瓶颈。
4. 训练继续冻结。

## 成本

- 魔搭免费 GPU：约 40 分钟（含模型下载、安装、smoke、216 次生成、评分）；未花 Modal。
- 实例已关闭；`/mnt/workspace/usvg-step1/` 保留（base.jsonl / samples.jsonl / renders / full.log / score_report.json）。
