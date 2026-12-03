# h001 预注册 · 双谱系对抗评审（step-5 谱系，v6）

- 评审者：codex 0.172.0 / step-5（StepFun），在 Lenovo PC 上运行
- 时间：2026-12-01，耗时约 272 秒，54,827 tokens
- 材料：brief 文件 `/tmp/brief-h001-v6.txt`（攻击清单 + prereg.md、hypothesis.md、standard.md、negatives.md、check.sh、verify_smoke.py、train_lora.py、modal/app.py、configs/lora_pilot_modal.yaml、exp001 README、.gitignore 的逐字全文）
- 注意：PC 上的仓库副本是旧的（无 verify_smoke.py、非 git 仓库），评审只读 brief，不读 PC 本地文件；亦未读此前任何一轮评审文件（v1–v5），结论独立。
- 下文为模型输出逐字稿。

---

## 攻击清单逐条评审

| # | 结论 | 证据与理由 |
|---|---|---|
| 1 | **站得住** | 核心成功判据是数值化的：恰好 10 步、全程有限、末步 `<` 首步，并依赖机器退出码，见 `research/h001-pilot-smoke/prereg.md:22`、`research/h001-pilot-smoke/prereg.md:30`、`runs/r001-pilot-smoke/standard.md:32`。 |
| 2 | **⛔ 站不住（P0）** | 同一观察可落入不同档：`design` 说模型 revision 不一致判 `failure`，`limitations` 却说记 `uncertain`；而 `verify_smoke.py` 把 revision 放在约束 1，约束 1 失败又映射为 `failure`。见 `research/h001-pilot-smoke/prereg.md:9`、`research/h001-pilot-smoke/prereg.md:31`、`research/h001-pilot-smoke/prereg.md:38`、`scripts/verify_smoke.py:71`。 |
| 3 | **站得住** | `uncertain` 有多种现实触发条件：基础设施中断、辅助约束失败、GPU/adapter 问题、数据未就绪，并非架空。见 `research/h001-pilot-smoke/prereg.md:32`、`research/h001-pilot-smoke/prereg.md:55`、`research/h001-pilot-smoke/prereg.md:57`、`research/h001-pilot-smoke/prereg.md:59`。 |
| 4 | **站得住** | 假设检验的是 forward 契约；`manipulated` 描述的正是触发该 forward 的 Trainer 式 LoRA 训练，没有操纵另一个自变量。见 `research/h001-pilot-smoke/prereg.md:3`、`research/h001-pilot-smoke/prereg.md:15`。 |
| 5 | **站得住** | `human=7`、`ai=7`，且明确披露探索性冒烟已看到结果；不触发“ai<7 未填 cutoff”或“人类谎称未看数据”。见 `research/h001-pilot-smoke/prereg.md:5`、`research/h001-pilot-smoke/prereg.md:6`、`research/h001-pilot-smoke/prereg.md:8`。 |
| 5b | **站得住（按本项字面定义）** | 没有任一栏填 8；探索性结果被排除在三档宣判之外。但“探索性结果后完成的判据是否仍算确认性预注册”另有 P0，见下文 P0-1。证据：`research/h001-pilot-smoke/prereg.md:8`、`research/h001-pilot-smoke/prereg.md:47`。 |
| 6 | **⛔ 站不住（P0）** | 文本规则虽固定，但执行层只限制“总尝试数 ≤3”，没有锁定“代码失败/uncertain 后禁止重试”或“成功后禁止再跑”；且 attempt 目录在跑完后才 `volume.commit()`，被抢占的基础设施尝试可能不落盘，下一次调用仍可重来。见 `research/h001-pilot-smoke/prereg.md:19`、`modal/app.py:66`、`modal/app.py:87`、`modal/app.py:111`。 |
| 7 | **站得住** | 29 个渲染失败样本在数据准备期确定性剔除并补足，不是按训练结果设阈值；训练阶段无额外排除。见 `research/h001-pilot-smoke/prereg.md:12`、`research/h001-pilot-smoke/prereg.md:23`。 |
| 8 | **站得住** | 8 样本的理由是契约检查而非效应量估计，且来自已写死的 v1.a 标准。见 `research/h001-pilot-smoke/prereg.md:17`、`research/h001-pilot-smoke/prereg.md:18`、`runs/r001-pilot-smoke/standard.md:47`。 |
| 9 | **站得住（仅对注册重跑而言）** | 明确声明分析脚本写于注册跑之前。但 `check.sh` 是在探索性日志暴露误报后修复的，因此并非对探索性结果盲见；这加重 P0-1。见 `research/h001-pilot-smoke/prereg.md:20`、`docs/experiments/exp001-forward-smoke/README.md:66`。 |
| 10 | **⛔ 站不住（P1）** | 探索性的“换 8 个新样本”复核被明确用于削弱对立解释 3，并要求影响结论表述、“不得只报 PASS”；这已经参与结论解释，而不只是描述性探索。见 `research/h001-pilot-smoke/prereg.md:28`、`research/h001-pilot-smoke/hypothesis.md:22`、`research/h001-pilot-smoke/hypothesis.md:29`。 |
| 11 | **站得住** | 缺失数据处理已定义：样本缺失报错，pilot 不足 8 行记 `uncertain`。见 `research/h001-pilot-smoke/prereg.md:24`、`research/h001-pilot-smoke/prereg.md:32`。 |

## 补充发现

### P0-1：判据修订时点不可证明，确认性地位不成立

文件声称 7 条判据写在任何冒烟之前，但同段又承认评审中把“单条 loss 判据”修正为“7 条约束”；这是判据内容变化，不只是措辞变化。文件最终完成时探索性结果已经披露，却没有给出各次修订的时间戳，无法证明判据不是在看到 `3.7585→2.0953` 后定型。按“拿不准默认站不住”，不能冻结。

证据：`research/h001-pilot-smoke/prereg.md:45`、`research/h001-pilot-smoke/prereg.md:46`、`research/h001-pilot-smoke/prereg.md:47`、`docs/experiments/exp001-forward-smoke/README.md:30`。

### P0-2：PASS 判据缺乏测量效度，可能由噪声或未使用图像产生

成功只要求 10 步末值低于首值，没有最小下降幅度、对照臂或图像消融；在无真实训练效应的零假设下，末值 `<` 首值本身就可能偶然发生。与此同时，`verify_smoke.py` 核验的是 collator 自报审计字段，并未证明实际 forward 收到图像输入或图像路径参与 loss。因此 PASS 不能可靠证明“forward/image 接线正确”，FAIL 也可能只是优化噪声。

证据：`research/h001-pilot-smoke/prereg.md:22`、`research/h001-pilot-smoke/prereg.md:30`、`research/h001-pilot-smoke/hypothesis.md:22`、`scripts/verify_smoke.py:89`、`scripts/verify_smoke.py:93`、`scripts/train_lora.py:237`。

### P0-3：基础设施/代码缺陷分类可被混合信号操纵

代码缺陷被定义为“有 Python 异常且无基础设施信号”；因此异常日志里只要混入 `429`、`ConnectionError` 等任意基础设施token，就可能从不可重试的 `failure` 变成可重试的 `uncertain`。反过来，`RuntimeError` 被列为契约类，`CUDA error` 被列为基础设施类，而 CUDA 异常常可同时命中；规则又规定两类同时命中时契约类优先，可能把基础设施失败判成代码失败。此外，`verdict_rules` 无条件应用 check 模式，而映射表只在 train/verify 均过时应用 check，二者不一致。

证据：`research/h001-pilot-smoke/prereg.md:31`、`research/h001-pilot-smoke/prereg.md:32`、`research/h001-pilot-smoke/prereg.md:58`、`research/h001-pilot-smoke/prereg.md:64`、`runs/r001-pilot-smoke/negatives.md:43`、`runs/r001-pilot-smoke/negatives.md:50`。

### P0-4：注册 run 与数据身份未被钉死

Modal 挂载的是调用时的实时工作树，不是冻结 commit；报告中的代码/config/model 哈希由运行程序自报，且 `_file_sha()` 只保留 16 个十六进制字符。数据虽记录 `data_sha256`，预注册中没有冻结的期望数据哈希；代码/config 哈希也仅靠宣判时人工核对，`verify_smoke.py` 不校验，且没有定义哈希不一致时的统一档位。因此提交稿本身不能证明注册 run 的身份。

证据：`modal/app.py:26`、`scripts/train_lora.py:111`、`scripts/train_lora.py:479`、`scripts/train_lora.py:486`、`research/h001-pilot-smoke/prereg.md:38`、`scripts/verify_smoke.py:149`。

### P2-1：没有可信冻结时间戳

已承认本地 git 可被 amend/rebase 重写，真正冻结依赖受保护远端或 GPG tag，但本次未做。版本留痕不等于不可抵赖的预注册时间证明。

证据：`research/h001-pilot-smoke/prereg.md:34`、`research/h001-pilot-smoke/prereg.md:37`。

### P3-1：宣判映射表与脚本退出码不完全一致

映射表开篇说 train/verify/check 各自 exit 0/1，但脚本会 exit 2；数据未就绪的 train exit 2 也没有独立映射行，只能落到 `uncertain` 兜底档。

证据：`research/h001-pilot-smoke/prereg.md:51`、`research/h001-pilot-smoke/prereg.md:54`、`scripts/train_lora.py:291`、`scripts/train_lora.py:301`、`scripts/verify_smoke.py:38`。

### P3-2：负面模式条数前后不一致

`standard.md` 写“15 条负面模式”，`negatives.md` 的 PATTERNS 实际为 16 条，盘点表也写 16。

证据：`runs/r001-pilot-smoke/standard.md:18`、`runs/r001-pilot-smoke/negatives.md:73`。

## 三个开放问题

1. **最可能被同行一句话问倒的点**：
   “这个 PASS 只证明 8 个样本第 10 步 loss 碰巧低于第 1 步，凭什么证明 forward 真的接对了图像三件套？”
   见 `research/h001-pilot-smoke/prereg.md:30`、`scripts/verify_smoke.py:93`。

2. **结论不成立时最可能的原因**：
   更可能是 10 步优化噪声、学习率、目标截断或小样本波动导致 loss 不降，而不是 forward 契约本身坏了；当前判据把两者混为一谈。见 `research/h001-pilot-smoke/hypothesis.md:22`、`docs/experiments/exp001-forward-smoke/README.md:35`。

3. **攻击清单未覆盖的 P0**：
   有。最重要的是 P0-1（探索性结果后判据修订时点不可证）和 P0-4（注册 run/数据身份未钉死）；这两项都直接破坏“事后不可重新解释”的要求。

VERDICT: FAIL
COUNTS: P0=6 P1=1 P2=1 P3=2
SUMMARY: 判据存在模型版本档位冲突、探索性结果后修订时点不可证、loss下降判据缺乏测量效度、重试规则可被绕过且注册run与数据身份未钉死，因此不可冻结。
