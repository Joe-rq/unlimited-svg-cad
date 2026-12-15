# h005 implementation notes

## Deviations

### 2026-12-14 · 探索跑偏离与纠正重跑

- 首次工程完成的 adapter（`/data/runs/h005-rft/adapter`）29 step、train_loss 0.273808，但 4392 个 LoRA 权重键中 4224 个属于 routed experts；且只使用 2903 候选 / 363 件、232 个正样本，未执行首尾 smoke。它只保留为探索产物，不用于注册 Gate。
- Sato 选择“修正并完整重跑”：续采至 1000 件、全池重标定、只训练 attention q/k/v/o 与 shared experts、补首尾 8 件 smoke 和同平台 base/RFT/base-retest 配对评测。判据阈值不改。
- 原 receipt 的 `file_sha256=aaecbc…` 与当前 prereg 一致，但 `prereg_commit=528b07d` 的 blob SHA 实为 `81498a…`；包含 receipt 所签内容的提交是 `177b313`。旧 receipt 不改，新 manifest 以 `177b313` 为内容锚并保留该不一致记录；这不是判据变更。
- 原 `freeze-manifest.json` 绑定旧脚本 SHA、2903 候选和 232 行训练集；原 receipt 不覆盖纠正后的代码与 1000 件数据。**新训练与注册评测前必须生成新 manifest，并由 Sato 重新签 receipt；AI 不代签。** 续采使用未修改的 `modal/h005_sample.py`，可以继续。
- 新产物路径独立于探索产物：`train_rft_1000.jsonl`、`/data/runs/h005-rft-1000`、`/data/runs/h005-eval-1000`，不覆盖旧证据。
- prereg 的 failure 与 uncertain 对“仅显著性不足”有冲突。评测机械闸取保守解释：其他硬条件通过、仅精确符号检验不显著时判 `uncertain`，绝不判 success；该选择写入评估报告。
- 人工抽检仍由人完成；脚本只固定 `ceil(n/10)`、seed 42 的样本清单并标记 `pending_human`。
- 第一次已签纠正跑（manifest `4fbde5…`）完成训练前 smoke 8/8，可渲染守卫通过，但读取模型源码时因 Modal 默认 ASCII 触发 `UnicodeDecodeError`，正式训练 0 step。仅将模型补丁文件读写显式改为 UTF-8；因脚本哈希改变，旧 manifest/receipt 保留不覆盖，新跑使用独立 `freeze-manifest-1000-utf8.json` 与 receipt，需 Sato 再签。
