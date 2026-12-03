---
type: fix
number: "001"
date: 2026-12-01
title: 冒烟 verdict 链不执行判据：check.sh 与 SMOKE_PASS 的缺口
tags: [h001, smoke, prereg, verify]
related: ["experiments/exp001-forward-smoke/README"]
---

# 冒烟 verdict 链不执行判据：check.sh 与 SMOKE_PASS 的缺口

## 事件概述

- 发现时间：2026-12-01 18:27 CST，双谱系对抗评审（step-5 谱系）审 h001 预注册时发现。
- 影响：h001 预注册不可冻结；正在跑的探索性冒烟结果不能作注册宣判。
- 严重度：高（判据层——判据写了 7 条，实际执行的只有「loss 下降」一条）。

## 时间线

- 2026-12-01 15:5x：proto 立标准，`runs/r001-pilot-smoke/standard.md` 写 7 条硬约束，`check.sh` 自测通过（假日志）。
- 2026-12-01 18:0x：h001 prereg 起草，`inference_criteria` 写「check.sh 7 条硬约束全过（exit 0）」。
- 2026-12-01 18:20：Muse 谱系评审 FAIL（P1×2、P2×1）——未发现本缺口。
- 2026-12-01 18:27：step-5 谱系评审 FAIL（P0×5），其中 P0-A：`check.sh` 只查 15 条负面模式，7 条约束一条不验，空文件也能过；`train_lora.py` 的 SMOKE_PASS 只要 ≥2 步 loss 下降，不要求跑满 10 步。
- 2026-12-01 18:36：Sato 定方向——这次冒烟算探索性结果，改仪器不改判据。
- 2026-12-01 18:40：修复完成（见下），Muse v2 复审 PASS；step-5 v2 复审 FAIL（P0=6，见 issue #1——第二轮矛盾不在本文范围）。

## 根因

1. `check.sh` 的设计本就是负面模式 grep（读 `negatives.md` 的 PATTERNS 段，命中即失败），不是正向核验。standard.md 与 prereg 把「check.sh 跑得过」写成 7 条约束的执行者，是职责错配。
2. `train_lora.py` 的 pass 条件写的是「loss 下降」而非「10 步契约」：`len(losses) >= 1 and len(losses) > 1 and losses[-1] < losses[0]`——跑 2 步就过。
3. 判据文本各说各话：standard.md §三「判据只有一条：10 步 loss 下降」vs prereg 成功档「7 条全过 + check.sh 绿」。评审前没人逐条对过。

## 修复

临时：无（探索性冒烟继续用旧仪器跑，结果只作探索性记录）。

根本（2026-12-01 18:40，未提交）：

- 新增 `scripts/verify_smoke.py`：7 条约束逐条机验（log + `smoke_report.json` + adapter 目录），exit 0 为 `VERIFY_PASS 7/7`。
- `train_lora.py`：SMOKE_PASS 收紧为恰好 10 步（`len(losses) == smoke_steps`）；首批审计日志（batch 键、1057 token、crop、labels 计数）；`smoke_report.json` 补审计字段（batch_keys、token 数、crop、labels 计数、vision 参数、adapter 保存、代码文件哈希）。
- prereg：`inference_criteria` 改指 `verify_smoke.py`；failure 档纳入接线错误中断；stopping_rule 写进重跑上限（同一失败模式最多 2 次）。
- standard.md：约束 1「10 步内」→「恰好 10 步」；约束 2「可被 check.sh 解析」→「可被 verify_smoke.py 解析」；§二新增「v1.a 的 7 条约束一经冻结即不再改动」。

## 预防

- 判据执行工具须有假数据 PASS/FAIL 区分度自测（verify_smoke.py 已测：10 步 PASS、9 步 FAIL、pixel_values FAIL）。
- prereg 成功档与 standard 措辞须逐条对齐后才进评审——对齐检查进 pr-ready 的 sibling 审计。
- 执行链（`forward_smoke` 调用 verify/check、PC 同步哈希校验）须在冻结前落地，见 issue #1。
