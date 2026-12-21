# research/ — 假设

每个假设单独占一个目录 `research/hNNN-<slug>/`。编号从 h001 起，顺序使用，不复用；被证伪的假设也留在这里，它是结果的一部分。

## 目录里有什么

| 文件 | 谁创建 | 放什么 |
|---|---|---|
| `hypothesis.md` | 人 + AI | 假设卡：假设、对立解释、判别预测、三档判据、边界。状态记在文件头的 `status:` |
| `prereg.md` | rd-prereg | 预注册（YAML 头 + 正文），冻结之后就是判据的事前版本 |
| `prereg.receipt.json` | rd-prereg | 冻结收据：文件 sha256 + 预注册 commit 哈希 + 人工签名 + 评审产物 |
| `studies/sNNN-<slug>/record.md` | rd-verify | 研究记录。编号 s001 起，全项目连续 |
| `conclusion.md` | rd-verify | 三态结论、证据、边界、下一步 |

## 怎么推进

1. 建假设卡（`hypothesis.md`）：假设、对立解释、判别预测、判据、边界。
2. `python3 ~/workspace/custom-skills/rd-prereg/scripts/check_prereg.py init research/hNNN-<slug>/prereg.md` 出骨架，填好；`foreknowledge.human` 与签名只能 Sato 填。
3. 对抗评审（双谱系，`bash ~/workspace/custom-skills/rd-prereg/scripts/review.sh <prereg.md>`）到无 P0/P1/P2 或逐条处置。
4. 冻结：单独一个 commit 只含 prereg.md，再出 receipt（`check_prereg.py receipt`）另 commit。冻结之后改判据 = 事后改写，不许。
5. 跑验证（rd-verify），按冻结的三档宣判，写 `conclusion.md`。

## 状态

| 假设 | 状态 | 说明 |
|---|---|---|
| h001-pilot-smoke | open（prereg 待签） | 判据已齐，只差 Sato 的 `foreknowledge.human` + 签名；冒烟正在跑 |
| h002-pilot-5k | open（草稿） | 评测度量与阈值未定，`verdict_rules` 等三处待定，不可冻结 |
| h009-dimensioned-svg | inconclusive | #32 基线、#33 尺寸级指标、#34 工具定标、#35 训练探针均已完成；#35 训练探针完整性失败（LoRA 有效输出 L1 70<90、L2 14<18）→ 按冻结规则判无法判定，见 `h009-dimensioned-svg/conclusion.md` |

状态记在 `hypothesis.md` 文件头的 `status:` 一行：open → testing → supported / refuted / inconclusive。parked 表示暂时搁置：写清为什么停、什么条件下重启，目录和记录保留。

## 接法：三套 skill 在这里怎么分工

| 层 | 谁 | 在本项目里的落点 |
|---|---|---|
| 外框与门禁 | research-workflow（academic-paper-workflow） | `brief.md`、`research/`、`papers/`、`registry/`、`log/`；G1–G6 门禁 |
| 执行发动机 | aias-rd（rd-hypo → rd-triage → rd-prereg → rd-verify） | 假设生成 / 排序 / 预注册 / 验证与宣判；每步双谱系对抗评审 |
| 工程底座 | aias-meta（init / research / proto / evolve） | `.42cog/`、`runs/`、`vault/`、`state/`；标准样本与负例护栏 |
| 工程文档与发版 | aias-dev（dev-req / dev-launch / dev-docs / pr-ready） | `docs/` 编号文档；每次 GitHub 推送前过 pr-ready |

两处有意的偏离（已定，不算违规）：

1. **冻结用 receipt，不用 lock.json**：research-workflow 默认 `prereg.lock.json`（文件 sha256 + 冻结时间）；rd-prereg 的 `prereg.receipt.json` 在此之外多带预注册 commit 哈希、人工签名与双谱系评审产物。账本（`papers/<slug>/ledger.json`）生成时以 receipt 为准。
2. **standards 不另建目录**：命名与格式规约沿用 `specs/`（aias-meta）；研究记录沿用 `docs/experiments/exp001` 的形状（假设 → 做法 → 结论 → 改变哪一个取舍），再补 rd-verify 要求的逐条落盘（输入、耗时、`finish_reason`）。

已有的 aias-meta 记录与这套架子的对应关系：`.42cog/intent.md` ≈ 简报；`docs/research/001_github-refs/` ≈ 调研 + 决策登记；`runs/r001-pilot-smoke/standard.md` ≈ h001 的冻结判据（已转成 prereg.md）；`docs/experiments/exp001-forward-smoke/README.md` ≈ h001 的研究记录初稿；`state/board.md` ≈ 工程状态（研究状态见 `log/status.md`）。
