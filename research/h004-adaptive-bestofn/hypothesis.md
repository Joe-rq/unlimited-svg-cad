---
status: open
---

# h004 · 部署一致的自适应早停 Best-of-N 能否保住质量并组合降本 ≥40%

## 假设

在 confirm 36 张 fresh 单视图机械工程图上，以 vLLM 0.33.0 实现的自适应早停 Best-of-N——同一张图先发一个 n=4 采样请求；若 4 个候选的输入图一致性 selector 最大值 ≥ tau 则停止并选该候选；否则再发一个 n=4 请求补到 8 个；贪心 base 仅在候选全部不可用时懒生成；tau 由 pilot 24 用同一 vLLM 实现按 prereg 规则标定并冻结——能达到 selection 线条 F1 均值 ≥ 0.960、严重退化（selected 比同实现贪心 base 低 >0.10）0/36；且组合部署（vLLM 早停）相对当前 HF 串行 N=8 部署（1 次贪心 base + 8 次采样）在 pilot 24 上的平均单图 GPU-seconds 下降 ≥40%。本轮验证的是 vLLM early harness 策略，不是生产部署命令；生产封装另立 follow-up，不声称生产命令已验证。

## 对立解释

1. **早停质量不足**：前 4 个候选的 selector 高分不等于 GT F1 高，停在次优候选会把均值拉低到 0.960 以下或产生严重退化。
2. **组合降本不达标**：vLLM 批处理虽快，但若 n=4 与 n=8 的墙钟接近、或 HF 基线本身被超时件抬高/压低，组合部署的平均 GPU-seconds 下降可能不足 40%。
3. **阈值跨集漂移**：pilot 24 上按 vLLM 新数据标定的 tau 在 confirm 36 上不成立（图纸分布不同）。
4. **vLLM 实现不稳**：批采样输出与串行实现不同，或请求级超时/候选缺失导致有效候选池变化。

## 判别预测

- 假设成立：confirm 36 的 vLLM early selection F1 ≥0.960、严重退化 0/36；pilot 24 的 vLLM early 平均 GPU-seconds 相对 HF 串行 N=8 下降 ≥40%。
- 对立 1：F1 <0.960 或严重退化 ≥1/36，而成本达标。
- 对立 2：质量达标但成本下降 <40%。
- 对立 3：confirm 的 F1 明显低于 pilot 同 tau 的预测（>0.01），或停 4 比例显著偏移。
- 对立 4：vLLM 运行出现请求失败、候选缺失超过 2 件，或与冻结 manifest 的 revision/命令不符。

## 三档判据

见 `prereg.md` 的 `verdict_rules`。主指标：confirm 36 的 vLLM early selection line_f1 均值 ≥0.960、严重退化 0/36；pilot 24 的 vLLM early 平均单图 GPU-seconds 相对 HF 串行 N=8 下降 ≥40%。机械终判器为 `scripts/h004_gate.py`。

## 边界

- 单视图 FrontTopRight；只声称线条 F1；不训练；不声称 A/C。
- confirm 36 只做一次质量 Gate，不在其上标定 tau；tau 只在 pilot 24 上标定。
- 成本 Gate 是「vLLM 批采样 + 早停」的组合部署相对当前 HF 串行部署；同后端归因差值只作探索。
- 历史 confirm 离线重放只作探索，不进入 Gate。
- 本轮只验证 vLLM early harness 策略；生产部署入口与命令不在验证范围，另立 follow-up。
- 不外推到多视图、真实机加工图纸或带文字/标注的图。
