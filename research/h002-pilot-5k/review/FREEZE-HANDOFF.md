# h002 冻结交接单（2026-12-04 晚，交给 Sato）

> AI 已把不依赖签名的部分全部完成。**冻结的最后一步（receipt 签名）只能由 Sato 执行**；在 R/tag 完成前，任何注册训练都不会启动（`h002_verify_freeze.py` 会拒跑）。

## 当前状态

- 本地 main 领先远端 2 个 commit（push 被权限闸拦下：C 未配 signed receipt 前不推）：
  - `322b089` h002: freeze preparation（仪器、校准、tally、waivers；26 文件）
  - `cb7a6ca` freeze h002 prereg（C，仅 prereg）
- prereg 机验通过；tally/pipeline 自测全过。
- 历史 F1 复算：Modal CPU 17.3s，`0.8564653866435797`，与冻结报告逐位一致；报告在 Volume `runs/h002-baseline/recompute/eval_report.json`。
- receipt 草稿已生成（**占位签名，不可用于冻结**）：`research/h002-pilot-5k/prereg.receipt.json`。
- 待提交/待打 tag：`research/h002-pilot-5k/freeze-manifest.json`（`freeze_commit=cb7a6ca`；当前 manifest sha256 = `e10eeeb96b70563e61f4534825caeb5178ff3bc83f1b294f7cdf5fd944809238`）。

## 明早三步（你来跑）

1. **签 receipt**（覆盖草稿；AI 不代签）：
```
! uv run --no-project python3 ~/.claude/skills/rd-prereg/scripts/check_prereg.py receipt research/h002-pilot-5k/prereg.md --signed-off-by "Sato" --review research/h002-pilot-5k/review/rd-prereg-20261204-230430-gpt-6.2-sol.md --review research/h002-pilot-5k/review/rd-prereg-20261204-230430-magpie-stepfun-cn-step-5.md --commit cb7a6ca
```
2. 告诉我「继续」，我做 R commit + tag + push + 校验：
   - commit R：`prereg.receipt.json` + `freeze-manifest.json`
   - `git tag -a h002-freeze -m "manifest-sha256: e10eeeb96b70563e61f4534825caeb5178ff3bc83f1b294f7cdf5fd944809238"`
   - push main + tag；跑 `h002_verify_freeze.py` 校验
3. 校验通过后启动注册训练（已授权，约 $7–9）：`modal run modal/app.py::train --config configs/lora_h002_finetune.yaml`；训练完成后按冻结时序做盲标评测。

## 不要做的事

- 不要用草稿 receipt 打 tag（占位签名，等于伪造）。
- 不要在 tag 校验前跑训练（脚本会拒绝，且违反先冻后跑）。
