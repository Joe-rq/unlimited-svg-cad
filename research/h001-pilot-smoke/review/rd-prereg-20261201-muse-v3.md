# rd-prereg 对抗评审 — h001-pilot-smoke（Muse 谱系，v3）

- 评审对象：`research/h001-pilot-smoke/prereg.md`（修复轮次 2，2026-12-01 19:2x）
- 评审协议：rd-prereg attack list（`~/workspace/custom-skills/rd-prereg/references/attack-list.md`）
  逐条过，对照文件：`standard.md`、`verify_smoke.py`、`train_lora.py`、
  `check.sh`、`modal/app.py`、`docs/experiments/exp001-forward-smoke/README.md`、
  `.gitignore`、`hypothesis.md`、`CLAUDE.md`
- 评审方式：主会话直接审（Muse 谱系）；step-5 谱系平行复审见
  `rd-prereg-20261201-step5-v3.md`

## VERDICT: PASS

COUNTS: P0=0 P1=0 P2=1 P3=1

## 逐条核查（v2 的 P0 对照）

1. **判据口径（v2 P0-6）——已闭合。** standard.md §三第 3 条现为「判据是 §一的
   7 条硬约束（loss 下降是其中第 1 条）」，v1.a 行为「7 条约束全过即过」；
   prereg 正文删了「判据内容未变」并列出三处表述修改史（两处执行口径收紧、
   一处判据口径修正）。prereg 成功档「7 条全过 + check.sh 绿」与 standard
   现在逐条一致。hypothesis.md:25、CLAUDE.md:72 的旧说法已改。
2. **重跑与冻结（v2 P0-4）——已闭合。** prereg stopping_rule 现为：注册验证最多
   3 次尝试（首跑 + 最多 2 次基础设施重试）；基础设施重试用冻结代码原样重跑；
   代码缺陷不重试——该次注册验证即判 failure，修代码须开新版本。exp001 README
   的重跑规则与之逐字一致。「同一失败模式」已删，无分类表可钻。
3. **执行链（v2 P0-1 核心）——已闭合。** `modal/app.py::forward_smoke` 现把
   train → verify_smoke.py → check.sh 三步串在函数内，对同一批产物
   （/data/runs/r001-pilot-smoke/ 下的 smoke.log / smoke_report.json /
   adapter）跑，三者任一不过即整轮 exit 1。train() 的 checkpoint 路径同
   步改到 /data/runs/pilot（此前 docstring 称写 Volume 实为 ephemeral，
   已修）。产物路径三处说法统一为 Volume 上的 runs/r001-pilot-smoke/。
4. **判据执行工具（v2 P0-3）——已闭合。** verify_smoke.py：check 5 改为位置
   敏感（first_nonmasked == prompt_len 且 first-item 非掩码数 == target 长），
   反掩码夹具实测 FAIL；check 4 用实测计数的 image_tokens_counted（不再读
   collator 常量）+ 实测 crops；check 6 要求 adapter_config.json 或
   adapter_model.safetensors（不再只看目录非空）；check 7 用 `\bL4\b`
   词界匹配并拒 L40S（L40S 夹具实测 FAIL）；新增 check 2 的 log/report
   loss 对账与 check 3 的 audit 行键对账；缺失日志/坏 JSON 给 VERIFY_FAIL
   不抛 traceback；--steps 0 直接 exit 2。9 项夹具全过（/tmp/vsmoke2）。
   train_lora.py：LoRA 目标排除 vision 线性层（与冻结谓词共用 `_is_vision`），
   报告新增 lora_vision_trainable；collator 审计改为实测值并加
   prompt_len / labels_len / first_nonmasked；prompt 须恰含一个 `<image>`；
   空数据集与 --smoke-steps 0 提前 SMOKE_FAIL。
5. **runs/ 版本控制（pr-ready 新 P1）——已闭合。** .gitignore 改为
   `runs/*` + 否定式：每轮的 standard.md / negatives.md / check.sh 进仓，
   产物（adapter、日志、smoke_report.json）不进仓；`git check-ignore` 实测
   判据文件可跟踪、产物仍忽略；.claude/notes/ 与 dev-launch.review.md
   已忽略。
6. **L4-only 与 A100 fallback 互斥——已闭合。** prereg swappable 现写明注册跑
   内不许换 GPU，换了须开新版本；verify check 7 拒 A100 之外的 GPU 名字
   （L40S/T4 均拒），与「换仪器即新版本」一致。

## 未闭合（不挡冻结）

- **P2-1 代码哈希只记不校验。** smoke_report.json 记 code_sha256，但
  verify_smoke.py 不读它，forward_smoke 开跑前也不比对。冻结 receipt
  （文件哈希 + commit 哈希）与 issue #3 的同步核查是程序性保障，不是
  机械门禁。v1.a 可接受；若后续要机械化，应在 forward_smoke 开跑前
  对照 receipt 校验哈希。
- **P3-1 failure 档的接线/基础设施定性仍靠人工。** 规则已写死（TypeError/
  shape/labels/键错误 → failure；OOM/超时/抢占 → uncertain），但定性
  动作是人读日志。后续可给 check.sh 加接线错误与基础设施错误的两组
  模式做机械初筛。

## 其余 attack 项

- 操纵变量仍为单臂（无对照臂）——属契约检查的固有形态，对立解释与判别
  预测承担证伪载荷；不降级。
- 冻结时点红线、样本量 8（契约检查无功效主张）、blinding、uncertain
  非穷尽标注、models 字段均已站得住。
- prereg gate：`check_prereg.py check` exit 0。

## 建议

冻结前最后一步是 issue #3 的 PC 同步与跑前哈希核查（程序性），与本
评审无关。step-5 v3 若也 PASS，即可冻结。
