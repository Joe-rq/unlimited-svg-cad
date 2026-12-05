# h002 微调段评测结果（2026-12-05）

- 训练：attempt `20055d77…`，500 步 / 4 epoch / L4 / 4h21m；adapter binding：checkpoint-500，seed 42，config/data/base revision 与冻结 manifest 一致；adapter_sha256 `3fbf5010…`。
- 评测：base attempt `43bcedfd…`（`base-4sp4p9qt`）、LoRA attempt `b4075c71…`（`runs/h002-finetune/adapter`）；两臂均 registered、device NVIDIA L4、dtype bfloat16、全行 gen_status/svg_present 完整。
- 冻结判据（prereg 判定表第 2 行，守卫优先）：可渲染率 ≥0.980、全 50 记 0 F1 ≥0.8564653866435797。

| 指标 | base（复测） | LoRA | 守卫 |
|---|---|---|---|
| 可渲染率 | 0.980（49/50） | **0.940（47/50）** | **跌破** |
| 全 50 记 0 F1 | 0.8564653866435797 | **0.716147646081049** | **跌破** |
| 可渲染子集 F1 | 0.8739 | 0.7619 | — |
| F1 中位数 | 0.9282 | 0.7612 | — |
| E 件 | 00306516 | 00829088、00650767、00544431 | — |

- 配对比较：21 件 LoRA 比 base 低 >0.1，仅 7 件高 >0.1；最差 00593240（0.98→0.13）、00822945（→0.31）、00573897（→0.31）。
- base 复测与冻结基线逐位一致（0.980 / 0.8564653866435797），仪器与数据链无漂移。

## 判决

按冻结判定表：**failure（守卫跌破，先于件数分档）**。A+C 盲标计数为主指标，但判定顺序中守卫优先，故未执行盲标（约 96 张三联图 × 两谱系视觉调用）；这是相对冻结方案的执行偏差，已如实记录，待 Sato 决定是否补做描述性计数。

## 产物

- `runs/h002-finetune/eval_report.json`（LoRA 臂）
- `runs/h002-finetune/base_retest_eval_report.json`（base 同轮复测）
- Volume 原件：`runs/h002-finetune/adapter/eval_report.json`、`runs/h002-baseline/base-4sp4p9qt/eval_report.json`
