<!-- 评审留痕 · 谱系 B · 端点 opencode · 模型 magpie/stepfun-cn/step-5 · 20261205-230203 -->
> **本份评审由 `magpie/stepfun-cn/step-5`（opencode）产出。**
> ⛔ 双谱系的分量全在「两边是不是不同家」——⭐ 以这一行为准，别看文件名。

⛔ **不可放行。** 问题不在“建议补充”，而在主判据、三档逻辑和实际操纵实现都已经偏离预注册。

## 攻击清单逐条

| # | 结论 | 级 | 理由 |
|---|---|---|---|
| 1 | ⛔ 站不住 | P0 | 假设写死“17/50 → ≤8/50”，但 `prereg.md:22,27-29` 与 `h003_tally.py:68-79` 使用动态 `N` 计算阈值。N=20、L=9 时脚本判 success，却不满足假设的 ≤8/50；N=14、L=7 时脚本判 uncertain，却又满足固定阈值。 |
| 2 | ⛔ 站不住 | P0 | 三档不互斥：守卫跌破且 `|N−17|>3` 时同时满足 failure 与 uncertain；`|N−17|>3` 且 L 很低时同时满足 success 与 uncertain。`inference_criteria` 的“顺序”没有写进 `verdict_rules`。 |
| 3 | ✅ 站得住 | — | `uncertain` 的 9–16、未完成、N 偏离等条件均可达到，没有被架空；但受第 2 条重叠问题影响。 |
| 4 | ⛔ 站不住 | P0 | 实际操纵不是“同一 GT 仅加腐蚀”：`h003_make_pairs.py:27-44` 把 rejected 全部 flatten、重写 path 与样式，而 chosen 在 `:101` 保持原 SVG。pairwise 可以学到“原格式优于 flatten 格式”，而非 A/C 修复。 |
| 5 | ⛔ 站不住 | P0 | `prereg.md:8` 称“未见过本假设训练后的任何读数”，但证据包已有 20 步 pairwise smoke 读数，且 `hypothesis.md:35` 写明“冒烟通过”。作者必须明确区分探索 smoke 与正式 500 步训练，并重新举证 foreknowledge=7。 |
| 5b | ✅ 站得住 | — | 没有栏位填 8；但第 5 条的 note 与证据时间线冲突仍成立。 |
| 6 | ⛔ 站不住 | P1 | `stopping_rule` 写“不适用”，设计却保留“margin 上升、chosen CE 不爆才继续”的条件门；其中“不爆”无数值边界，也没有最多重试次数。 |
| 7 | ⛔ 站不住 | P1 | E 件排除可被利用：一个 A/C 件变成不可渲染后即从 A/C 计数消失，而 49/50=0.980 仍过渲染守卫。另仪器阈值在同一 50 张 held-out 上选题又复测，过拟合风险只被登记、未被控制。 |
| 8 | ✅ 站得住 | — | n=50 是冻结 held-out 的试点验收口径，且明确不做统计确认；对“试点”目标而言有依据。 |
| 9 | ⛔ 站不住 | P1 | 未说明分析脚本何时写完/冻结；`h003_tally.py:50` 虽读取 manifest，却完全不使用，labels 参数也未使用。训练脚本同样不验证 freeze manifest。 |
| 10 | ✅ 站得住 | — | A/C 分项、逐件变化、loss/margin 均未进入最终三档判决；smoke 门的问题已单列 P1。 |
| 11 | ⛔ 站不住 | P2 | 缺失数据规则不完整：缺 eval 行、缺 SVG、重复 part、畸形 SVG、评测未完成分别怎么判没有写全；脚本会把缺文件静默记为 E。 |

## P0 明细

1. **P0-1 主判据漂移**：固定“17→≤8”与动态 `⌈N/2⌉−1` 不是同一个假设。
2. **P0-2 三档重叠**：success/failure/uncertain 存在同时落档的结果。
3. **P0-3 操纵混淆**：chosen/rejected 之间存在表示级差异；C 腐蚀代码 `h003_make_pairs.py:58-78` 是透视缩放，不是预注册写的线性收窄，且 `:111-116` 明确不对 C 腐蚀做仪器验收。
4. **P0-4 foreknowledge 说明失真**：note 与已存在的 smoke 读数冲突。
5. **P0-5 完整性门未实现**：success 要求“完整性通过”，但 `h003_tally.py` 不检查 n=50、行完整性、part 唯一性或评测是否完成，可在不完整评测上宣判。

## 其他阻断项

- **P1-1**：`train_pair_lora.py:117-128` 没有设置 `torch.manual_seed(42)`，DataLoader shuffle 未播种；`:167` 只是把 seed 写进 binding，并未执行 seed。
- **P1-2**：分析/冻结链未强制：tally 不校验 manifest、base eval 哈希、data/model 身份；“同轮 base”与实际复用 h002 base 也不一致。
- **P1-3**：smoke 门“CE 不爆”无边界、无重试上限。
- **P1-4**：83.7% 验证的是 A/C **有无**，不是 A/C **类型**；`h003_vector_ac.py:209-215` 把 vector=A、truth=C 记为 match。
- **P1-5**：E 排除规则可让一个目标件退出主指标而仍过守卫。

## P2 / P3

- **P2-1**：缺失、重复、畸形 SVG 的处理未定义。
- **P2-2**：矢量解析忽略 transform、非 `<path>` 元素和 arc，可能漏算/误算。
- **P2-3**：`save_steps` 未实现、无 attempt_id、`h003_verify_freeze.py` 不校验 data/base_eval 哈希、gen 目录未绑定。
- **P3-1**：manifest 的 `hypothesis_id=h003-structural` 与 `prereg_id=20261205-h003-b-negative` 不一致。
- **P3-2**：`design-proposal.md:3` 写 13/50，prereg 写 17/50，未标明视觉/矢量口径；风险段写“6–7 件边界”，与阈值 8 也不一致。

## 三个开放问题

1. **最可能一句话被问倒**：“你的 success 究竟是固定的 17→≤8，还是按本次重算的 N 动态阈值？”
2. **结论最可能不成立的原因**：pairwise 学到的是 SVG 表示偏好，且半数 C 负例未验证为真正的 C 缺陷。
3. **清单未覆盖的 P0**：完整性门不存在，脚本可在缺行、缺件、未完成评测时给出 success。

VERDICT: FAIL
COUNTS: P0=5 P1=5 P2=3 P3=2
SUMMARY: 主判据动态漂移、三档重叠且干预实现偏离预注册，必须修复后重新评审。
