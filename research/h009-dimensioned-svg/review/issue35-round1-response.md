# #35 双谱系评审 · 第 1 轮响应记录

> 2026-12-20。评审对象：`h009-training-probe` 的 prereg（草稿）+ 探针脚本（`d340346`、`34ecb86`、`59e9289` + 工作区 prereg 草稿）。
> 两谱系：codex `gpt-6.2-sol`（`issue35-round1-gpt-6.2-sol.md`）· opencode `stepfun-step-plan/step-5`（`issue35-round1-stepfun-step5.md`）。
> 预算：开工前定 ≤2 轮（只修 P0/P1，P2/P3 登记）；本轮为第 1 轮。

## 汇总

| 谱系 | P0 | P1 | P2 | P3 |
|---|---:|---:|---:|---:|
| gpt-6.2-sol | 6 | 6 | 2 | 2 |
| step-5 | 3 | 8 | 5 | 2 |

两谱系的重叠核心：报告把不同输出集/不同 run 混判、F1 阈值在舍入后的均值上比较、训练身份（binding / 冻结配置 / 完整 125 步）没有进入判决、非有限 loss 守卫失效、冻结链 fail-open、训练包缺 `eval_render.py`。
处置：P0 与 P1 全部修复（提交 `d4950bd` 与后续提交）；P2 中与判决正确性/可复现性相关者一并修复，其余登记；P3 两条已改。

## P0（全部修复）

| # | 评审意见（去重） | 处置 |
|---|---|---|
| P0-a | 训练包缺 `eval_render.py`（`deploy_bestofn` 顶层 import），干净解包导入即失败（GPT P0-1） | 修复：`h009_make_train_bundle.FILES` 加 `eval_render.py` 并重建训练包；收据记录 `bundle_manifest_sha256` |
| P0-b | 报告未校验冻结链与训练身份；可把无 adapter / 2 步 preflight / 无收据的 binding 判成「证伪」（GPT P0-2、StepFun P0-3） | 修复：`h009_probe_report.py` 强制读取并校验 prereg↔receipt↔freeze manifest↔磁盘文件；`training_checks` 校验 config/train.jsonl/bundle manifest/adapter/快照 SHA、`global_step=max_steps=125`、loss 有限、0 超长、`summary=finished`、train receipt schema；`env_checks` 要求 adapter 摘要为 64 位十六进制且与 binding/adapter 文件一致、base/复测 adapter 为空 |
| P0-c | 两项主指标可来自不同输出集；dim 交叉核对允许空表/缺行（GPT P0-3、P0-6；StepFun P0-1、P0-2） | 修复：`sidecar_valid_outputs` 按 sidecar+env 独立重建每臂合法输出集合，必须等于评分行的 `svg_present/status=ok` 集合；无效/缺失输出在 P2 掩码为 `no_text`（与 P1 记 0 一致）；行覆盖/层/重复校验；逐件 line F1 与逐标注 #33 状态用冻结函数复算并交叉核对 scores/dim-scores；`scores.inference_env` 指纹/limits 必须等于该臂 env.json；全部输入 SHA 记入报告；任何异常均落盘结构化 `uncertain` 报告 |
| P0-d | 非有限 loss 守卫失效（Trainer 过滤 NaN/Inf 日志；后续仍保存 adapter）及 plateau 早停/续跑可绕过（GPT P0-4、P1-2；StepFun P0-3、P1-5） | 修复：`ProbeTrainer.compute_loss` 在反向/优化器步前检查每个 microbatch 原始 loss，非有限即抛错；失败时写失败 `loss_report.json`/`summary.json`、不写 adapter/binding 并退出 1；移除 plateau 早停与 `--resume`；`set_seed` 提前到模型/LoRA 初始化之前 |
| P0-e | line F1 均值先舍入到 6 位再与 0.03 比较（GPT P0-5、StepFun P1-6） | 修复：判定在 1e-6 整数上精确做（胜 >+5,000、负 <−5,000、严重 <−100,000、Σmicro ≥ 30,000×n），仅显示字段舍入；边界回归测试 |

## P1（全部修复）

| # | 评审意见（去重） | 处置 |
|---|---|---|
| P1-a | base 复测「缺件」与「哈希不符」口径不一致（GPT P1-1） | 修复：缺失与哈希不符都计不匹配，分母固定 120，≥0.99 通过；测试覆盖 |
| P1-b | 推理参数/边界：`--max-seconds` 可改、绝对路径 adapter 绕过 bundle、`empty` 不重试、失败可无限重试、失败后残留旧 SVG（GPT P1-3、StepFun P1-4） | 修复：adapter 必须在 bundle 内且列于 manifest；`load_done_probe` 记录 `attempts`（1–2），timeout/error/empty 最多重跑一次；非 ok 时删除旧 SVG；报告校验 env `max_seconds=900`、`max_tokens=12288`、limits、推理代码 SHA、`attempts` 预算 |
| P1-c | 派生证据弱于预注册声明：候选摘要未校验、全量隔离是断言、pass-2 只比 4 字段、排序键写法（GPT P1-4、StepFun P1-7、P1-8、P3-2） | 修复：candidates 阶段真正读取 37 个 train 与 20 个 test 分片的 `part_id` 列做全量隔离扫描并断言交集为空；候选记录写入 input/target SHA-256；select 校验候选摘要（seed/tokenizer/manifest/candidates SHA/test part 数）；pass-2 比对身份、统计与 input/target SHA 全部字段；prereg 写明实际排序键（图纸 `seed|drawing|drawing_id`、视图 `seed|drawing_id|view`）；字段更名 `n_train_part_ids_selected` |
| P1-d | 冻结器 fail-open：接受不存在的 commit、空评审、缺数据校验；清单漏传递依赖与 bundle 收据；冒烟缺三档齐全约束（GPT P1-5、StepFun P1-1、P1-2） | 修复：`h009_probe_freeze.py` 重写为 fail-closed（clean tree、commit 只含 prereg 且 blob 一致、`check_prereg.py check` 再跑、receipt 签名与 SHA、≥2 份非空评审、三档齐全且 status∈{ok,oom}、冒烟 bundle 收据 tokens 对齐、config 等于冻结默认值与数据 SHA、subset 1000/20 族/隔离 0/candidates SHA、快照摘要、全部脚本/产物哈希）；清单加入 `h009_probe_freeze.py`、`eval_vector_metrics.py`、`h009_fetch_draftforge.py`、冒烟与训练 bundle 收据；去掉时间戳使清单确定 |
| P1-e | 报告不验证准印 manifest/receipt；训练 receipt 路径不存在且可跳过（StepFun P1-2、P1-3） | 修复：报告 `--freeze-manifest/--prereg/--prereg-receipt/--train-receipt` 均为必需（默认指向已提交路径），逐项验证；`--train-receipt` 校验 schema/config/train.jsonl/bundle manifest/zip |
| P1-f | Voron 臂口径未闭合：缺 pdftotext 可比列、缺件从均值剔除、无输入/ sidecar/ env 绑定（GPT P1-6、StepFun P2-3） | 修复：两组真值列（pdftotext 与 PyMuPDF）、全部均值按 20 件零填、报告 coverage/分母、sidecar 合法性、两臂 env/adapter/快照摘要、`ood-manifest.json` part_id 对齐；该臂仍不进判决 |

## P2 / P3（处置登记）

| # | 意见 | 处置 |
|---|---|---|
| P2-a | 聚类 bootstrap 实际重抽 94 个有可评标注的 L1 件；分位数算法未写（GPT P2-1） | 已修：报告输出 `n_items_resampled` 与线性插值说明；prereg limitations 写明 |
| P2-b | 0.97561 是数字召回而非 token recall（GPT P2-2） | 已修：prereg 写明尺寸数字召回 0.97561、尺寸整串精确 0.978947、全部文字 token recall 0.978245 |
| P2-c | env 检查过弱（缺摘要 / limits / 900s / 12288 / 代码 SHA）（StepFun P2-1） | 已修（见 P0-b / P1-b） |
| P2-d | dim 交叉核对缺覆盖与层校验（StepFun P2-2） | 已修（见 P0-c） |
| P2-e | 8192 冒烟 seq_len=8169 非严格 8192；冒烟 JSON 无快照/bundle 摘要（StepFun P2-4） | 已修文档 + 登记：prereg 写明 8169 / 7108 of 7131；冒烟 bundle 收据与 #32 快照摘要进 freeze manifest；冒烟 bundle 的 `h009_probe_common.py` 与最终 HEAD 差一个未被冒烟路径调用的通用校验函数（其余 8 脚本 SHA 一致），已在 prereg limitations 登记，不重跑冒烟（重跑 = 新读数） |
| P2-f | 测试未覆盖 P0/P1 路径（StepFun P2-5） | 已修：新增 15 项回归（舍入边界、胜负/严重阈值、一致性掩码、复测口径、sidecar 校验、重试预算、训练身份变异、score↔env 绑定、冻结选型完整性、tri-state 报告）→ 探针管线 27 项 + 子集 11 项 + 取数 9 项全过 |
| P3-a | 尾部严重退化计数与守卫边界不一致（StepFun P3-1） | 已修：两处都用 micro `< -100000` |
| P3-b | 示例里的 8192 / `<train-out>/receipt.json`；注释与字段名（GPT P3-1/P3-2、StepFun P3-2） | 已修：示例改为 4096 与已提交收据路径；`select_views` 注释改正；`n_train_part_ids_selected` 更名 |

## 未修 / 登记

- 无未修 P0/P1。P2/P3 全部已修或已在 prereg limitations 登记（冒烟 bundle 的 `probe_common` 差异、warm-up 步峰值未单独记录）。
- 评审中提到「8192 严格满预算样本」需要另建样本重跑冒烟：本轮按冻结规则已选 4096，不重跑，登记为限制。

## 下一轮

修后快照（提交 `d4950bd` + 本响应 + 数据重派生）送第 2 轮双谱系复审（只复审本轮 diff 与本轮已标记问题，预算 ≤2 轮）。
