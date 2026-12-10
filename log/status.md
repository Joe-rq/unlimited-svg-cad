# 当前状态

最近更新：2026-12-06（h002 收口、h003 终止与 A2 暂停后）

只放当前状态：每轮工作结束覆盖更新，不追加历史，全文不超过 200 行。历史看 git log，工程接续看 `state/board.md`。

## 假设

- `research/h001-pilot-smoke` — **supported**（2026-12-02，c43b100）。冻结 d507706 + receipt 6716876（Sato 签名）；s001 注册重跑 SMOKE_PASS（loss 3.7585→2.0992，10 步严格单调、全有限）、VERIFY_PASS 7/7，L4 466 秒 $0.162。成本实测 4.95 s/sample，是预估的 10 倍；20k ~$34、全量 ~$270 超预算。
- `research/h002-pilot-5k` — **failure，已收口**（2026-12-05）。基线段：50 张 held-out 可渲染率 0.980，线条 F1（可渲染子集）均值 0.8739、全 50 记 0 为 0.8564653866435797，错误五类锁定 A+C=7/50。微调段：prereg 冻结 cb7a6ca，receipt a19ebd7，tag `h002-freeze`；500 步 LoRA 后守卫跌破——可渲染率 0.940 < 0.980、全 50 记 0 F1 0.7161 < 0.8565 → 按判定表第 2 行判 failure。base 复测与基线逐位一致。A+C 盲标经 Sato 决定不补。结论见 `conclusion.md`，P2/P3 豁免见 `review/waivers-20261204.md`。
- `research/h003-structural` — **B 终止，以 A+D 收尾**（2026-12-06，Sato 决定）。
  - A：矢量 A/C 仪器与 h002 标签一致 41/49 = 83.7%（后查实该数字是并集一致率，掩盖了 C 召回 0/3）。
  - D：零训练修复上界——10 个 A 件仅 2 件可安全剪；C 件 3/3 可吸附，但同一操作误触 6 个非目标件，后处理价值有限。
  - B：pairwise 负例训练经 3 轮双谱系评审仍 FAIL（剩余 P0：uncertain 三档矛盾、tally 两套 SVG 路径、产物绑定不足、仪器对 SVG 写法敏感）；不冻结、不训练，仅花冒烟 $0.3。重启条件见 `hypothesis.md` 终止记录。
  - A2：表示无关矢量仪器 WIP 已存档（71c7260）——C 召回 3/3（旧仪器 0/3），但并集一致率仅 28/49 = 57%，B 局部漂移与 C 长边错配仍有假阳。重启时先建合成开发集（A/C/B/D/E/F + 表示变换），49 张只做最终验收。

- `research/h004-adaptive-bestofn` — **supported**（2026-12-08）。冻结 prereg commit `03e3108` + Sato receipt；tau=0.90；confirm 36 件 F1 **0.99691**、严重退化 **0/36**；vLLM early **4.598s/图** vs HF 串行 **164.213s/图**，降 **97.2%**；机械终判 `h004_gate.py` = **success**。边界：非盲、组合部署归因（批采样为主）、prefix caching 未证实、可信运行者、验证对象是 vLLM early harness 非生产命令。
## 研究记录

- exp001 探索性冒烟（2026-12-01）：SMOKE_PASS，loss 3.7585→2.0953；结论 `docs/experiments/exp001-forward-smoke/README.md`。
- s001 注册冒烟（2026-12-01 23:55）：success，见 h001。
- h002 基线：probe3（5 张，F1 0.9252）→ full50（50 张，数字见 h002）；probe1/2 因 Volume 路径问题失败，教训见 `baseline-report.md`。
- h002 微调：attempt `20055d77…`，500 步 / 4h21m / L4；评测结果 `runs/h002-finetune/eval-summary.md`。
- h004 自适应早停：正式 pilot vLLM `n4+n4+base`；confirm 质量与 pilot 成本 Gate；verdict 与证据在 `runs/h004-bestofn/h004-gate/final/`；4 轮双谱系评审与响应在 `research/h004-adaptive-bestofn/review/`。
- h006 评估侧准备（2026-12-09，$0 CPU）：`scripts/eval_vector_metrics.py`（结构感知的节点冗余/重合线段/SVG→DXF 完整性）+ 252 行扰动实验（dup 头部组期望 67.1% vs 随机 49.4%；**F1/selector 盲区实证**；argmax 顺序红利实证 36/36 vs 0/36）+ 20 件 Voron GPL-3.0 OOD 图纸数据准备（commit pin + sha256 校验，20/20 validated）；5 轮 codex/GPT 评审 + Kimi 第二谱系独立复核（发现 2 P0 已修，dup 修正为 67.1%/88.7%），带登记限制放行（`review-limitations.md`）；见 `research/h006-vector-eval/`。
- h003：A 仪器 `scripts/h003_vector_ac.py`；D 上界 `runs/h003/repair_bound.json`；B 冒烟曲线与 3 轮评审留痕在 `research/h003-structural/review/`；A2 WIP `scripts/h003_vector_ac2.py`。

## 论文

- `papers/` 尚无账本与报告。h001/h002 均已结论，「先有结论再写报告」的门禁已满足；开写前先建 `papers/<slug>/ledger.json`，报告数字只准来自账本。

## 阻塞与下一步

- **当前无在跑实验**。总花费约 $9（h002 训练+评测 ~$6.5–7，h003-B 冒烟 $0.3，h004 ~$1.5），在 $30/月预算内。h004 已于 2026-12-08 判 supported，结论 `research/h004-adaptive-bestofn/conclusion.md`。
- 待 Sato 决策：路线讨论已完成（`research/h003-structural/route-discussion/SYNTHESIS.md`）。三家共识：A2 不当主线、训练冻结。**步 0 完成**：B 未过继续门（A/C 缺口 3.526 vs B 2.191；B 对齐 5/17，均值 +0.031）→ A/C 仍是最大损失池。**步 1 完成（promising）**：fresh 24 × N=8；全 24 base 0.8035 → oracle 0.9602 / selection 0.9582（捕获 98.7%）；剔除 2 个 base 超时件后 22 件 Δ +0.083、捕获 97.4%。**确认集完成（confirm）**：36 张 fresh，base 0.8499 → selection 0.9669（Δ +0.117，95% CI +0.076..+0.163，捕获 99.1%，严重退化 0/36，可渲染 36/36）。**部署评估完成**：N=8 默认；N=6 成本备选；N≤4 不推荐。**部署接口 smoke 通过**（Modal L4）：N=8 单图约 166s（约 $0.037），选中 s7，无回退/超时。**部署决策**：部署优先；暂不 pin revision（不可复现风险已知）；F1-only；预算冻结，不再主动跑新实验。**Roadmap 登记**：h004 #16（自适应 Best-of-N 降本）、h005 #17（RFT/DPO 自蒸馏）、h006 #18（矢量评估/OOD）；规划未开工，开工前需 Sato 解冻/拍板。实例已关。
- 预算：20k ~$34、全量 ~$270 超 $30/月，未拍板。
- GitHub issues：**#13 OPEN**（h003-A2 重启钩子，状态评论已留）、**#18 OPEN**（h006 评估准备，规格评论已发，结果待回填）、#16 CLOSED（h004 完成）；#1 #2 #5 已于 12-06 评论并关闭；#4 #6 #8 已于 12-05 关闭；#3 CLOSED。
