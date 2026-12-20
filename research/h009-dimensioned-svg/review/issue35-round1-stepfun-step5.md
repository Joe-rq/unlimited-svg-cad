# #35 h009 training probe — 独立对抗评审

审查对象：`h009-training-probe` HEAD `59e9289`，base `origin/main=457a560`。只读审查；未修改仓库文件。

## 结论

**尚不能冻结/开跑。** 发现 3 个可把无效实验判成 `supported` 的 P0，8 个冻结/运行前必须修的 P1。冻结文件本身未被改动，训练数据当前也未发现 test 泄漏；问题集中在报告的数据流/身份绑定和冻结链 fail-closed。

| 严重度 | 数量 |
|---|---:|
| P0 | 3 |
| P1 | 8 |
| P2 | 5 |
| P3 | 2 |

## P0

### P0-1 一致性主指标可以读取无效/陈旧 SVG，绕过“有效输出”定义

- 位置：`scripts/h009_probe_report.py:160-169,399-407`；`scripts/h009_probe_infer.py:146-148,239-242`；被冻结的 `scripts/h009_dim_metrics.py:2415-2435`。
- 问题：`recompute_dims()` 直接读 `gen/*.svg`，不校验 sidecar 的 `status/input_sha256/svg_sha256/config_fingerprint`；`h009_dim_metrics.mode_score()` 同样不读 sidecar。推理端在缺 env 但存在孤儿 SVG、或失败重试时不会删除旧 SVG，因此失败件仍可能被一致性尺子计分。P1 用 `h009_score` 行（无效件记 0），P2 却用原始 SVG，两臂不再是同一输出集合。
- 复现：合成 100 件 L1，其中 LoRA 10 件 sidecar 为 `error` 但保留可高分的陈旧 SVG；`valid_L1.lora=90`、P1 均值差 `+0.036`、P2 `Δ=1`、守卫过，报告实际输出 `supported`。
- 修复：报告按冻结 `h009_score` 的同一合法性规则验证每个 arm 的 sidecar，无效件向 `score_item_dimensions()` 传空 SVG；推理端每次尝试前/失败时删除旧 SVG，并拒绝孤儿 SVG；dim-scores 必须与有效件集合逐件交叉核对。

### P0-2 报告可把不同 run 的 scores、dim-scores、gen-dir、env 混成一次判决

- 位置：`scripts/h009_probe_report.py:95-116,381-420,440-449`。
- 问题：没有校验 `scores.inference_env.config_fingerprint` 是否等于对应 `env.json.config_fingerprint`，也没有把 dim-scores/gen-dir 与 scores 逐件绑定。只要 subset SHA 相同，P1 可来自 run A，P2 来自 run B，adapter/env 来自 run C。
- 复现：合成三个 run，score 内指纹故意写成 `SCORE-*-MISMATCH`，env 为 `ENV-*`；报告仍给 `supported`，`integrity.ok=true`。
- 修复：强制 score→env 指纹一致；用已验证 sidecar 的 SVG 哈希绑定 dim/gen，并由报告复算或逐件核对 line F1；把全部输入文件 SHA、binding SHA、freeze manifest SHA 写入报告。任何不一致应判 `uncertain` 或拒绝出报告。

### P0-3 训练 binding 未绑定“冻结配置 + 同一快照 + 完整注册训练”

- 位置：`scripts/h009_train_probe.py:49-50,193-235,242-276`；`scripts/h009_probe_report.py:263-295`。
- 问题：preflight `--max-steps 2`、非有限 loss 早停、plateau 早停都会保存 adapter/binding 并写 `status=finished`；报告只比较 adapter SHA 和 train.jsonl SHA，不检查 `global_step/max_steps/loss_report/config_sha256/snapshot_files_sha256`。三臂评测还只互相比模型摘要，不与训练 binding 的原快照比。
- 复现：`env_checks()` 对 `max_steps=2/global_step=2` 的 binding 返回 `ok=true`；训练 snapshot 摘要为 `TRAIN`、三臂评测摘要均为 `EVAL` 也返回 `ok=true`。
- 修复：preflight 使用独立输出/标记且不得进入注册评测；非有限 loss 必须非零退出且不写可注册 binding；报告要求预定 125 步（或 prereg 明确允许的早停）、loss 有限、config/data/bundle SHA 与冻结 manifest 一致、评测快照 SHA 与训练 snapshot SHA 一致、adapter 为合法 64 位摘要。

## P1

### P1-1 freeze builder 是 fail-open，可接受不存在的 prereg commit 和空评审

- 位置：`scripts/h009_probe_freeze.py:107-179`。
- 问题：只检查 `--review` 至少一个，不检查工作区干净、prereg commit 存在、commit 中 prereg 与工作副本一致、`foreknowledge.human` 已填、`check_prereg` 已过；也不验证 config 超参/data SHA、candidates 实际 SHA、1,000 视图/20 族/隔离 0、base env 非空。
- 复现：用全零 `--prereg-commit` 和当前空 GPT 评审文件，freeze 脚本成功生成 manifest。
- 修复：冻结闸 fail-closed：要求 clean tree；`git cat-file` 验证 commit 且 prereg blob SHA 匹配；恰好两份非空、不同谱系评审；重新执行 prereg 检查；逐项验证 config/train/candidates/model snapshot。

### P1-2 报告不验证已签 freeze manifest/receipt；冻结清单遗漏传递依赖和实际 bundle 收据

- 位置：`scripts/h009_probe_report.py:349-397`；`scripts/h009_probe_freeze.py:27-54,143-178`。
- 问题：报告没有 `--freeze-manifest/--receipt`，所谓“冻结哈希”只覆盖少量 base 产物。freeze 清单漏掉 `eval_vector_metrics.py`、`h009_fetch_draftforge.py`、freeze 脚本自身、length-smoke/train bundle 收据。实际 `length-smoke-bundle.json` 记录 `h009_probe_common.py=89bfff94…`，当前/训练 bundle 为 `6bdbb328…`；差异虽只是新增未用于冒烟的 `verify_bundle_files()`，但冻结清单不能把它写成实际执行脚本。
- 修复：报告强制读取并验证 Sato 已签 receipt→manifest→prereg/scripts/config/data；冻结所有传递依赖和实际执行 bundle 的 ZIP/manifest SHA；用最终 bundle 重跑冒烟，或明确登记旧 bundle 与当前脚本的行为等价证据。

### P1-3 文档中的训练 receipt 路径不存在，且 receipt 检查可被静默跳过

- 位置：`scripts/h009_probe_report.py:36,365-397,285-289`；`scripts/h009_train_probe.py:270-275`。
- 问题：报告示例传 `<train-out>/receipt.json`，训练脚本只写 `summary.json`；按文档运行会 `FileNotFoundError`。省略 `--train-receipt` 则完全跳过核对，且即使传入也只比 train.jsonl SHA。
- 修复：文档改用已存在的 `docs/experiments/exp006-training-probe/train-bundle.json` 或正式 freeze receipt；将其改为必需参数，并校验 schema、config SHA、脚本 SHA、ZIP SHA 与 binding。

### P1-4 `--retry-failed` 没有“只重试一次”的协议约束

- 位置：`scripts/h009_probe_infer.py:59,155-157`；被冻结复用的 `scripts/h009_modelscope_infer.py:219-220`。
- 问题：每次带 `--retry-failed` 启动都会重跑所有 timeout/error，次数无上限，也没有 attempt 历史；`empty` 反而不属于重试集合。操作者可以反复重试直到凑够有效件，报告无法识别。
- 修复：sidecar 记录 attempt/retry 历史，最多允许初始 + 1 次；明确 `empty` 是否算失败并一致执行；报告拒绝超过重试预算的 run。

### P1-5 训练 `--resume` 可接任意 checkpoint，且会重置早停守卫状态

- 位置：`scripts/h009_train_probe.py:51,159-184,218,264`。
- 问题：没有限制 checkpoint 位于本次 `out/train`，没有 registered-attempt marker、config/data/snapshot/checkpoint SHA 校验；恢复后 callback 的 loss 窗口与 `last_improvement` 从零开始，可通过反复 resume 绕过 50 步无改善停止规则。
- 修复：沿用 h005 的同 run marker + 路径约束 + checkpoint/bundle/config/data 绑定；持久化 callback 状态；若无法保证，注册 125 步跑禁止 resume。

### P1-6 line F1 均值阈值在四舍五入后比较，可让未达标结果通过

- 位置：`scripts/h009_probe_report.py:141-151`。
- 问题：`passes` 使用 `round(mean_diff,6) >= 0.03`，而不是原始均值。
- 复现：80 件各 `+0.0374995`、20 件持平，原始均值 `0.0299996`，报告记 `0.03`、p≈8.3e-25、`passes=true`。
- 修复：用未舍入均值做判定，仅在输出字段舍入；加边界回归测试。

### P1-7 全量 train/test 隔离是“断言”而非脚本计算

- 位置：`scripts/h009_make_train_subset.py:215-216,284,382-388`。
- 问题：候选阶段只检查抽中的 2,500 张，却硬编码 `train_part_ids_in_test: 0`；select 只再查选中的 1,000 个 part。当前数据经本次独立全量复算确实为 0，但脚本不能复现 prereg 的“全量核对”证据。
- 修复：派生前读取全部 train/test `part_id` 集合，计算并记录两侧数量与交集；对空/异常 ID fail loud。

### P1-8 pass-2 只比 4 个字段，却宣称“逐字段一致”

- 位置：`scripts/h009_make_train_subset.py:334-367`；`research/h009-dimensioned-svg/prereg.md:9`。
- 问题：pass-2 仅比较 `gt_gt_f1/box/foreign_ink/tokens`；候选阶段不保存 target/input PNG 哈希，故目标文本、样式、PNG 或标注变化可在统计量不变时通过。
- 修复：candidates 保存 target/input SHA 与完整相关字段，pass-2 逐项比对；或把 prereg 改成准确表述并在 limitations 登记不可检测范围。

## P2

### P2-1 env 检查仍过弱：缺摘要、缺 limits、非 900s/12288 协议也可通过

- 位置：`scripts/h009_probe_report.py:263-295`。
- 问题：三个 arm 的 `model_files_sha256` 都缺失时 `json.dumps(None)` 仍“相等”；缺 limits 键默认按 0 通过；未检查 base adapter 为空、`max_seconds=900`、`max_tokens=12288`、推理代码 SHA。
- 复现：三个 env 仅含 `limits:{L1:0,L2:0}` 与 adapter 字段，`env_checks.ok=true`。
- 修复：要求非空文件摘要表、严格 limits/schema，并逐项核对冻结生成协议与代码 SHA。

### P2-2 dim 交叉核对不检查行覆盖/层/完整状态，且不一致时直接退出而非 `uncertain`

- 位置：`scripts/h009_probe_report.py:172-185,399-407`。
- 问题：只遍历 dim-scores 现有行；缺行、错层、额外行、`consistency_na/status` 不一致可能漏检。哈希/交叉核对失败时脚本抛错，不生成 prereg 要求的 `uncertain` 报告。
- 复现：recomputation 只有 `a`、dim-scores 也只有 `a`，函数返回 `all_fields_match=true`，尽管计划中还有其他件。
- 修复：传入预期 L1/L2 ID 集合，严格比较集合、层和全部 summary/status 字段；完整性失败尽量落盘 `uncertain` 报告。

### P2-3 Voron 臂未绑定冻结 OOD 清单/sidecar/env，部分缺失值从均值剔除

- 位置：`scripts/h009_make_probe_bundle.py:58-67`；`scripts/h009_probe_report.py:298-331,505-518`。
- 问题：只检查 20 个 PNG，不核对 `research/h006-vector-eval/ood-manifest.json` 的 part_id；报告不验证 Voron sidecar/env/adapter，`geom/exact` 的 `None` 被均值排除，缺失输出不像 line F1 那样记 0。
- 修复：绑定 20 个 part_id 与输入哈希，验证两臂 env/adapter；所有均值明确 all-zero 口径并强制 n=20。该臂不进判决，故列为 P2。

### P2-4 8192 冒烟并非宣称的最坏长度，且冒烟产物缺少快照/bundle 身份

- 位置：`scripts/h009_length_smoke.py:117-130`；`docs/experiments/exp006-training-probe/length_smoke.json:78-99`；`prereg.md:9`。
- 问题：脚本只要求 `seq_len <= case`，8192 实际 `seq_len=8169/target_tokens=7108`，不是文档所说“序列长度 == max_seq_len”；冒烟 JSON 也不记录 snapshot digest 或 bundle manifest SHA。
- 修复：如实记录 8169 并删除“等于 max_seq_len”的声称；冒烟输出写入 snapshot/bundle/script SHA。若必须测严格 8192，需另建符合预算的真实样本或明确说明样本上限。

### P2-5 测试未覆盖本次 P0/P1 路径

- 位置：`scripts/test_h009_probe_pipeline.py:208-254`，以及 freeze/train/infer 现有测试。
- 问题：36 项现有测试全过，但只覆盖纯函数；没有 report main 的跨 run 指纹、无效 sidecar、env/snapshot/preflight binding、freeze fail-closed、retry 上限、resume 约束、均值舍入边界等回归。
- 修复：把本评审中的合成复现固化为测试，并增加一个小型端到端假数据 report 测试。

## P3

### P3-1 尾部严重退化计数与守卫在精确 `-0.10` 边界可能不一致

- 位置：`scripts/h009_probe_report.py:150,486-487`。
- 问题：守卫使用 `-SEVERE_DROP-eps`，尾部 `n_drop_gt_0.10` 直接 `< -0.10`；浮点误差可造成守卫 0 件而尾部 1 件。
- 修复：复用同一个带 eps 的判定函数。

### P3-2 两处注释/字段名与实际行为相反

- 位置：`scripts/h009_make_train_subset.py:93-98,436`；`scripts/h009_probe_freeze.py:14-15,134`。
- 问题：`select_views` 注释说不足配额不转给其他族，但 `ms.allocate()` 实际会再分配；`n_train_part_ids_sampled` 实际是最终选中数 1000，不是候选抽样数；freeze 文档称 deterministic，但 `created_at` 参与 receipt 哈希。
- 修复：改注释/字段名；若要求 manifest 确定性，去掉 hashed part 中的时间戳或明确 timestamp 也需重签。

## 验证记录

### 已完成

- 只读核对指定冻结路径：`git diff --exit-code origin/main...HEAD -- ...` 通过，零差异。
- 串行运行现有测试：11 + 9 + 16 = 36 项全过。
- 全量读取 DraftForge train/test parquet 复算：train 19,953 行 / 37 文件 / 16,625 part_id；test 2,218 行 / 20 文件 / 1,851 part_id；交集 0。
- 复算 candidates/subset：5,505 views、4,489 eligible、3,035 预算内 2,883 views；items/train/candidates SHA 与 summary 全匹配；prereg 中关键基线数字与 exp003/exp004 一致。
- 合成复现 P0-1/P0-2/P0-3、P1-1/P1-6、P2-1/P2-2。

### 已验证

- 当前训练数据没有 test part_id 泄漏；冻结评测脚本/产物未被本分支改动。
- 长度冒烟 4096 读数与选型规则一致；train config 与 `train-bundle.json` 的 config/items/train SHA 一致。
- 36 项测试通过，但未覆盖上述缺陷。

### 未验证

- base-retest 仍在远端运行，本地暂无结果，未核对 120 件实际 SVG 一致率。
- 训练、LoRA 评测、Voron 两臂均未运行；真实 GPU 上的 PEFT adapter 包装/梯度检查点行为未实跑。
- prereg/receipt 尚未签署；`check_prereg.py` 因 `foreknowledge.human=⬜ 待定` 如预期拒绝冻结。

### 被跳过

- 未修改任何仓库文件；未重跑 GPU 冒烟/训练/评测；未把临时合成产物写入仓库。
