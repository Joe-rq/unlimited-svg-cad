# h001 预注册 · 双谱系对抗评审（step-5 谱系，v5）

- 评审者：codex 0.172.0 / step-5（StepFun），在 Lenovo PC 上运行
- 时间：2026-12-01，耗时约 420 秒
- 材料：brief 文件 `/tmp/brief-h001-v5.txt`（攻击清单 + prereg.md、hypothesis.md、standard.md、negatives.md、check.sh、verify_smoke.py、train_lora.py、modal/app.py、configs/lora_pilot_modal.yaml、exp001 README、.gitignore 的逐字全文）
- 注意：PC 上的仓库副本是旧的（无 verify_smoke.py、非 git 仓库），评审只读 brief，不读 PC 本地文件；亦未读此前任何一轮评审文件（v1–v4），结论独立。
- 下文为模型输出逐字稿。

---

**攻击清单**

1. **站不住**：成功判据虽已数值化，但 failure/uncertain 依赖未操作定义的“基础设施错误信号／Modal 故障”，日志可事后两头归类。
2. **站得住**：有“其余一切情况”兜底，且所列条件在逻辑上互斥并穷尽。
3. **站得住**：uncertain 明确覆盖基础设施中断和辅助约束失败，不是空档。
4. **站得住**：manipulated 的 Trainer 式 10 步训练正是 forward 接线与 loss 条件的操作化。
5. **站得住**：human=7、ai=7，cutoff 仅在 ai<7 时必填；时间线也如实披露已看探索性结果。
5b. **站得住**：没有任一栏填 8；文本披露探索性结果不等于该清单定义的“分析已经做完”。
6. **站得住**：固定 10 步、最多 3 次且仅基础设施重试，代码缺陷或 loss 不降不重试。
7. **站得住**：29 个是渲染失败且已补足，训练阶段无额外排除，未见按结果调阈值。
8. **站得住**：8 样本／10 步由标准固定，理由是一次契约检查而非效应量估计。
9. **站得住**：明确说分析脚本在注册跑前写完且判据机验，无人工评分；探索性历史另披露。
10. **站不住**：探索性换样本／降 lr 复核被明确用于限定结论，已经跨入确认性解释。
11. **站得住**：缺失处理已预定为报错停跑；实际样本数未校验是另一条 P1。

**Findings**

- **P0-1**：核心 batch 契约违规被判为 uncertain。`research/h001-pilot-smoke/hypothesis.md:9` 把六键 batch 当作假设本体，`runs/r001-pilot-smoke/standard.md:38`、`runs/r001-pilot-smoke/standard.md:39`、`runs/r001-pilot-smoke/standard.md:40` 把键、图像 token、labels 掩码列为硬约束；但 `research/h001-pilot-smoke/prereg.md:32` 将任意“非 loss 约束”失败称为“辅助约束失败，未证伪假设”。因此 verify 3/4/5 失败不能落入 failure，直接削弱证伪能力。
- **P1-1**：failure/uncertain 边界不可操作。`research/h001-pilot-smoke/prereg.md:31` 用“无基础设施错误信号”划分 failure，`research/h001-pilot-smoke/prereg.md:32` 又把 OOM／超时／抢占／Modal 故障归 uncertain；`runs/r001-pilot-smoke/negatives.md:41` 起的模式未定义超时、抢占、Modal 故障的判定信号。
- **P1-2**：实际样本数未强制执行。`scripts/train_lora.py:397` 只检查 `len(ds)==0`，`scripts/train_lora.py:472` 把 CLI 请求值写成 `smoke_samples`，`scripts/verify_smoke.py:73` 只核对该值；JSONL 不足 8 行仍可报告“8 样本”并通过。
- **P1-3**：模型 revision 未钉死。`configs/lora_pilot_modal.yaml:2` 只有 repo 名，`scripts/train_lora.py:311` 使用 `snapshot_download` 默认分支；注册跑可能测到与 `research/h001-pilot-smoke/prereg.md:12` 不同的模型。
- **P1-4**：冻结绑定未进入自动放行链。`modal/app.py:29` 挂载当前工作树，`modal/app.py:104` 只按 train/verify/check 三个退出码退 0；`docs/experiments/exp001-forward-smoke/README.md:21` 的放行说明也只列“三过”，未提 `research/h001-pilot-smoke/prereg.md:38` 要求的人工哈希核对，照 README 操作可误报 PASS。
- **P1-5**：未验证“不做全量微调”。`runs/r001-pilot-smoke/standard.md:47` 是硬约束，但 `scripts/verify_smoke.py:142` 只检查 vision trainable 参数；语言层全量微调而 vision 冻结仍可能通过。
- **P1-6**：clone patch 可能被跳过。`scripts/train_lora.py:327` 只检查源码中是否已出现字符串 `inputs_embeds = inputs_embeds.clone()`，不检查是否位于指定锚点；若该字符串出现在注释或其他位置，必需 patch 不会插入。
- **P1-7**：探索性与确认性混用且复核规则不足。`research/h001-pilot-smoke/prereg.md:28` 把“换 8 个新样本或降 lr”复核结果用于限定结论，`research/h001-pilot-smoke/hypothesis.md:28` 也未定义选哪一项、如何选样本、通过后能排除什么。
- **P1-8**：README 的失败处置与注册 stopping rule 冲突。`docs/experiments/exp001-forward-smoke/README.md:85` 写“loss 不下降改 lr／掩码；OOM 改 batch/seq”，而 `research/h001-pilot-smoke/prereg.md:19` 规定 loss 不降即 failure、不重试，改码须开新版本。
- **P2-1**：可追溯性不足。`scripts/train_lora.py:117` 把 sha256 截成 16 位；`scripts/train_lora.py:448` 起的报告无数据哈希、样本 ID、依赖版本，`modal/app.py:18` 又动态安装 requirements，无法精确复现。
- **P2-2**：宣判不可独立重放。`research/h001-pilot-smoke/prereg.md:35` 承认三档仍是自然语言；`modal/app.py:95` 和 `modal/app.py:101` 的 verify/check 输出未持久化，只保留 train log/report/adapter。
- **P2-3**：attempt 上限存在缺口。`modal/app.py:70` 先建目录才计 attempt，`modal/app.py:75` 的上限不覆盖启动前失败；`modal/app.py:79` 起无锁，并发可复用同一 attempt。
- **P2-4**：负例比例算错。`runs/r001-pilot-smoke/negatives.md:74` 的 15 加 `runs/r001-pilot-smoke/negatives.md:75` 的 5 再加 `runs/r001-pilot-smoke/negatives.md:76` 的 0 等于 20，`runs/r001-pilot-smoke/negatives.md:77` 却写 21/7=3.0；按自定至少三倍当前不达标。
- **P2-5**：配套标准与注册判据不一致。`runs/r001-pilot-smoke/standard.md:65` 要求 CLI 与 Modal 结果一致“才算数”，`research/h001-pilot-smoke/prereg.md:22` 的 inference_criteria 只包含 Modal 链。
- **P3-1**：文档状态陈旧。`research/h001-pilot-smoke/prereg.md:9` 仍写探索性“当前正在跑”，`research/h001-pilot-smoke/prereg.md:39` 已写跑完。
- **P3-2**：成本估计不一致。`research/h001-pilot-smoke/prereg.md:12` 写约 $0.05–0.1，`docs/experiments/exp001-forward-smoke/README.md:30` 写 $0.1612。
- **P3-3**：对立解释可同时命中。`research/h001-pilot-smoke/hypothesis.md:26` 的 labels 错误与 `research/h001-pilot-smoke/hypothesis.md:27` 的首步 TypeError 可同时成立，无 tie-break。
- **P3-4**：标准核心人改节仍为空模板。`runs/r001-pilot-smoke/standard.md:70` 称“填不出来，定标就没开始”，但 `runs/r001-pilot-smoke/standard.md:79` 起仍是占位内容。

**开放问题**

1. 最可能被一句话问倒：“verify 3/4/5 失败是在直接否定六键 batch 契约，为什么判 uncertain 而不是 failure？”
2. 若结论不成立，最可能是 10 步 loss 下降只是同 8 样本、固定 seed 下的弱代理，换样本或降 lr 后消失；当前注册判据无法排除。
3. 清单外的 P0 是：核心契约约束被归为“辅助约束”，使装置无法按假设本体证伪。

**放行**

⛔ 不可放行；阻断项为 P0-1、P1-1 至 P1-8、P2-1 至 P2-5。

VERDICT: FAIL
COUNTS: P0=1 P1=8 P2=5 P3=4
SUMMARY: 不可放行：核心 batch 契约失败被判 uncertain，且样本数、冻结绑定、验证链和探索性/确认性边界存在阻断性缺口。
