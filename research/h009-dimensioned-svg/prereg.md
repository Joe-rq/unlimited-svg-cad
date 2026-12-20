---
prereg_id: 20261220-h009-training-probe
hypothesis: "在 DraftForge v2.0 train 分片的预算内单视图（1,000 个，按族等额、一图一视图、part_id 唯一、与 test 分片 part_id 交集为 0）上做一次有界 LoRA SFT（max_seq_len=4096 由长度冒烟按冻结规则选定、1 epoch = 125 优化步、lr=1e-4），能在 #32 冻结的 L1 评测子集（100 件）上把 line F1 全样本均值与 #33 数值—几何一致性率同时显著抬过 base（阈值见 inference_criteria），同时不伤可渲染率与尾部（守卫见 inference_criteria）。"
foreknowledge:
  human: 6
  ai: 7
  cutoff: ""
  note: "AI 已看过 DraftForge v2.0 测试分片的全部统计与 #32 基线输出 / #33 尺寸级读数（exp003 / exp004 冻结结果）、#34 工具定标、h005 自蒸馏失败结论、DraftForge README 与 train 分片候选统计（本实验的派生与抽样规则由这些前见决定）。#32 评测子集与 train 候选统计均非盲。无时间切分（cutoff 空）：时间切分挡检索、不挡预训练。"
design: "数据：DraftForge v2.0 train 分片（20 族 37 个 parquet，19,953 行，commit c9bd71ea，CC BY 4.0；与 test 分片按 part_id 隔离，README 写明且本地全量核对交集 0：test 1,851 个 part_id、train 16,625 个；只取 clean train，dirty 不取）。单视图定义、裁图框（视图组光栅包围盒 + 12 px）与准入（邻视图墨 ≤3%、GT 对 GT line F1 ≥0.95）与 #32 冻结子集同一套（只读复用 scripts/h009_make_subset.py 的函数，该文件不改）。候选阶段先读取全部 37 个 train 分片与 20 个 test 分片的 part_id 列做全量隔离扫描（断言交集为空并记数），再按 sha256(seed|drawing|drawing_id) 顺序每族取约 125 张 train 图纸（seed 20261220，共 2,500 张按族等额分配），派生 5,505 个视图、合格 4,489 个；select 阶段先核对候选摘要的 seed、tokenizer SHA、train manifest SHA、candidates.jsonl SHA 与 test part_id 计数与本次调用一致，再按 budget = max_seq_len − 1 − 1057 − 2 − 1 = 4096 − 1 − 1057 − 2 − 1 = 3,035（与 train_lora.SvgCollator 同构）筛 eligible 且 tokens_view ≤ 3,035，按 sha256(seed|drawing_id|view) 顺序、按族等额配额抽出 1,000 个视图（一图一视图、part_id 只用一次；20 族，17 族 53–54 个、locknut 48、pin 34、masterrod 13；tokens 中位 2,066、最大 3,035；标注 4,392 条），pass-2 重派生并对身份（part_id/family/projection/view_kind/标注数/标注类型/整页 strip 后 token 数/内嵌图标记）、统计（gt_gt_f1/box/foreign_ink/tokens）与 input/target SHA-256 逐字段比对、断言无 test part_id、无 canary；冻结摘要 docs/experiments/exp006-training-probe/train-subset.json（items.jsonl SHA-256 0722b672…、train.jsonl SHA-256 6605ce53… 写入 freeze manifest）。训练：base 为 ModelScope 本地快照（与 #32 同一份；copy 出工作目录并在副本上打 exp001 inputs_embeds clone 补丁，快照不动），seed 42 在模型/LoRA 初始化前设置，LoRA r=16 alpha=32 dropout=0.05，targets 同 h005（attention q/k/v/o + shared experts，断言 routed expert 0），vision 冻结，bf16，gradient checkpointing（use_reentrant=False），AdamW fused，lr=1e-4 cosine + 5% warmup，batch 1 × grad_accum 8，1 epoch = 125 步，无续跑（no resume）、无 plateau 早停；每个 microbatch 的原始 loss 在反向/优化器步前检查，非有限值即中止（不写 adapter/binding，写失败 loss_report/summary）；最终 adapter 落盘并写 binding（train.jsonl SHA、config SHA、bundle manifest SHA、adapter SHA、快照 SHA、loss/length report SHA、global_step）。长度冒烟（先于训练，在 24GB A10 上、同一训练态、每档一条预算内最长的真实 train 视图、每档独立子进程、warm-up 优化器步后 3 次计时）：3072 ok（target 2,011/2,011，序列 3,072）peak_alloc 12.682 GiB / peak_reserved 14.760 GiB / 2.093 s 每样本；4096 ok（target 3,035/3,035，序列 4,096）14.476 / 17.234 GiB / 2.557 s；8192 OOM（target 7,108/7,131，序列 8,169；要 3.94 GiB，总容量 22.30 GiB）。按冻结选型规则（从 8192 往下选第一个不 OOM、peak_reserved ≤22.5 GiB 且 1,000 样本折算 ≤4 h）选中 4096（peak_reserved 17.234 GiB，折算 1,000 × 2.557 s = 0.71 h）。评测三臂：base = #32 冻结输出（exp003 / exp004 scores，SHA 绑定）；base 复测 = 同一 ModelScope A10、同一 HF 路径 / 贪心参数（T=0、seed 42、max_tokens 12,288、900 s、env limits {L1:0,L2:0}）重跑 120 件；LoRA = 同路径加载 adapter（adapter 文件在 bundle 清单内）重跑 120 件；失败件（timeout/error/empty）经 --retry-failed 最多重跑一次（sidecar attempts ≤2）。评分用冻结的 h009_score.py 与 h009_dim_metrics.py（独立评分，不拼接旧指标）；报告脚本 scripts/h009_probe_report.py 独立按 sidecar 重建每臂合法输出集合（与评分行的 svg_present/status 集合必须相等，无效/缺失输出在两个主指标里一律按失败计），用冻结函数复算逐标注 #33 状态与逐件 line F1 并交叉核对 scores/dim-scores 行，逐项验证冻结链（prereg SHA == receipt.file_sha256 == manifest.prereg.sha256；manifest 中脚本/config/数据 SHA 与磁盘一致；receipt signed_off_by 非空；训练 binding/receipt/train-out 的 config/train.jsonl/bundle manifest/adapter/快照 SHA、global_step=125、loss 有限、0 超长；三臂 env 的 snapshot digest 一致且等于 binding、max_seconds=900、max_tokens=12,288、limits 0/0、推理代码 SHA 等于 freeze manifest、base 与复测 adapter 为空、LoRA adapter 摘要等于 binding；scores.inference_env 指纹/limits 等于各自 env.json）。Voron 20 张作分布外诊断臂（同 HF 路径跑 base 复测与 LoRA，cairo + PyMuPDF 真值，沿用 h006 口径），不进判决。随机自产对照：不适用——本实验训练目标是 DraftForge 外部真值而非模型自产，h005 针对「自产样本筛选 vs 随机自产」的对照在此没有对应物；以 base 复测臂做漂移对照、part_id 隔离做泄漏对照，并把「自产 vs 真值」的归因登记为限制。"
instrument:
  needs: "ModelScope 免费 24GB GPU（A10）——长度冒烟（显存 / 耗时）、1 次 LoRA 训练（1–4 h）、三臂评测（各约 35–50 min）与 Voron 两臂；ModelScope 本地快照 baidu/Unlimited-SVG（与 #32 同一快照，逐文件 SHA 记录）；DraftForge v2.0 train 分片（2.26 GB）；#32 冻结评测子集（123 件，items.jsonl SHA-256 校验）；冻结评测脚本 eval_render.py / h009_score.py / h009_dim_metrics.py / h006_ood_score.py。"
  have: "24GB 显存已实证可训 max_seq_len 3072（h002 / h005 在 L4 24GB 上 500 / 85 步完成训练且 0 条超长）；4096 经长度冒烟实测可训（peak_reserved 17.234 GiB，2.557 s/样本）；8192 实测 OOM；#32 已在魔搭 A10 上以 HF 路径完成 120 件 base 推理（35 min，p50 16.8 s/件），base 臂读数已冻结；评测集与指标已冻结（exp003 / exp004，SHA 绑定）；train 分片与 #32 同 commit，全量 part_id 交集实测 0。"
  swappable: "只有这一台且换不了——当前预算内唯一可用 GPU 是魔搭免费 24GB（A10，约 27h 剩余）；Modal 已达 spend limit，更大显存超出 $30/月 预算。长度冒烟的 8192→4096→3072 降级规则已内建并按实测选定 4096；若 3072 也不可训则停止、不训练、判无法判定。"
variables:
  manipulated: ["是否挂 LoRA adapter（base / base 复测 / LoRA 三臂）", "max_seq_len（仅长度冒烟阶段；训练前由冻结规则唯一选定为 4096）"]
  measured: ["L1 逐件 line F1（512px / 2px / ink 200，不可渲染记 0）与可渲染", "L1 #33 尺寸级命中率与数值—几何一致性（逐标注状态）", "尺寸数字召回 / 整串精确召回（诊断）", "逐件配对差、胜负计数、单侧精确符号检验 p、bootstrap 95% CI", "严重退化件数（逐件 F1 差 < −0.10）、p10、最差 3 件", "base 复测与 #32 输出的逐件 SVG sha256 一致率", "Voron 20 件 OOD 读数（诊断）"]
sample_size: "训练 1,000 个单视图（按族等额约 50/族，按合格池重分配）；评测 #32 冻结子集 L1 100 件（主读数）+ L2 20 件（描述）；Voron 20 张（OOD 诊断）。"
sample_size_rationale: "训练 1,000 视图 × 1 epoch = 125 优化步（batch 1 × grad_accum 8），与 h005 的 85 步同量级，是免费 GPU 单次会话 ≤10 h 内可完成的「小规模」探针；1,000 是按族等额约 50/族的可容纳规模（候选阶段扫描 2,500 张 train 图纸，预算 3,035 内合格池 2,883 个视图，逐族 13–325 个）。评测 L1 100 件沿用 #32 冻结子集（不重选，避免选择偏差）；功效不足时报告 CI 而非仅 p 值（见 limitations）。"
stopping_rule: "长度冒烟：任一档 OOM 记为读数并转下一档；三档必须齐全（ok|oom）；按冻结规则选 max_seq_len=4096，3072 仍不可训则停。训练：每个 microbatch 原始 loss 非有限立即中止（不写 adapter/binding，写失败记录 → 无法判定）；无 plateau 早停、无续跑；数据长度任一超 max_seq_len 大声失败（不截断）；必须跑满 125 步、loss 全部有限并写入 binding 后才进入评测。评测：一次性跑完 120 件（失败件 timeout/error/empty 允许 --retry-failed 重跑一次，attempts ≤2；重跑后仍缺按失败计），不调参、不挑 checkpoint、不重复采样；不叠加 DPO 或第二轮 RFT。"
blinding: "不适用：单次冻结判据的自动评分与固定规则判决，没有人工施测者或人工判分；但分析阶段非盲——AI 已看过 #32 / #33 基线读数与测试分片统计，判决由冻结脚本按预注册阈值机械给出。"
models: "无统计模型。判定流程：h009_score.py（冻结）给逐件 line F1 / 可渲染 / 召回；h009_dim_metrics.py（冻结）给逐标注 #33 命中与一致性；h009_probe_report.py（冻结）复算逐标注状态（逐字段与 dim-scores 行交叉核对）并执行：完整性检查（冻结哈希、有效件数、base 复测逐件 SVG sha256 一致率 ≥0.99、env / adapter 身份）→ 守卫（L1 可渲染件数 LoRA ≥ base；严重退化 0 件）→ 主指标（line F1 配对 ±0.005 胜负、单侧精确符号检验、bootstrap 1e4 种子 42；一致性 fail→pass 减 pass→fail 除以可评标注数、按件聚类 bootstrap 1e4 种子 42）→ 三态判决。"
inference_criteria: "主指标（L1，n=100，LoRA 对 base）：P1 line F1 全样本均值——配对差（逐件 F1 差）胜 >+0.005、负 <−0.005，单侧精确符号检验 p<0.05 且均值差 ≥+0.03；P2 #33 一致性——L1 可评标注（约 290 条）逐标注 pass 状态对比，Δ=(fail→pass − pass→fail)/n_evaluable >0 且按件聚类 bootstrap 95% CI 下限 >0。守卫（L1）：可渲染件数 LoRA ≥ base（base 99/100）；严重退化（逐件 F1 差 <−0.10）0 件。完整性：冻结 items SHA 匹配；每臂评分行与 dim-scores 行覆盖全部 120 个冻结 L1/L2 件且无重复/错层；每臂按 sidecar 独立重建的合法输出集合与评分行 svg_present/status 集合完全相等（attempts 1–2）；逐件 line F1/可渲染与冻结函数复算一致；L1 有效输出 ≥90、L2 ≥18（base / 复测 / LoRA 三臂）；base 复测 120 件 SVG sha256 与 #32 冻结 manifest 一致率 ≥0.99（缺失或哈希不符均计不匹配，分母固定 120）；冻结链（prereg→receipt→freeze manifest→磁盘文件）与训练身份（binding/receipt/train-out：config/train.jsonl/bundle manifest/adapter/快照 SHA、global_step=max_steps=125、loss 有限、0 超长、summary=finished）全部通过；scores.inference_env 指纹/limits 等于各臂 env.json；三臂环境 model_files_sha256 一致且等于 binding 快照摘要；max_seconds=900、max_tokens=12,288、limits 0/0；推理代码 SHA 等于 freeze manifest；base/复测 env.adapter_sha256 为空、LoRA env.adapter_sha256 与 adapter 文件 SHA 等于 binding。"
exclusions: "不适用：样本与评估集合在预注册前冻结，无事后排除；不可渲染输出按 0 计入（不剔除）；不挑选子群或事后排除极端件；尾部件只报告不调整。"
missing_data: "有效输出定义：合法 sidecar、input hash 相符、status=ok、svg 存在且 sha256 相符（与 #32 同口径）。缺件允许对失败件 --retry-failed 重跑一次；重跑后仍缺的件按 0 计入（line F1 / 召回 / 可渲染均按失败算），若 L1 有效件数 <90 或 L2 <18 则完整性失败 → 无法判定。"
exploratory: "不适用：本预注册只登记确认性主指标与守卫；L2 分层、按族 / 放大倍数 / 投影法的分项、Voron 20 件 OOD 读数全部标注为描述性 / 探索性，不进入三态判决。"
verdict_rules:
  success: "完整性通过、守卫通过、且 P1 与 P2 两个主指标均通过。"
  failure: "完整性通过，但守卫失败（L1 可渲染件数 LoRA < base 或严重退化 ≥1 件）或任一主指标未通过。"
  uncertain: "其余一切情形：完整性失败（冻结哈希不符、有效件数不足、base 复测一致率 <0.99、env / adapter 身份不符、缺件超限），或环境 / 额度中断导致有效读数不全；凡不落进 success 或 failure 的其余情形一律判无法判定。"
limitations:
  - "本地 git 只提供版本留痕，不提供不可抵赖性（amend / rebase / 删 ref 都能重写历史）；receipt 签名只证明 Sato 在该时刻签收了冻结内容。"
  - "威胁模型：运行者与数据生产者可信；机械校验结构、哈希与复算，不防恶意伪造。"
  - "非盲：AI 已看过 #32 / #33 基线读数、测试分片统计、train 候选统计与 #34 工具定标结果；L1 / L2 在 #32 已被评估过（非独立新集），但训练数据来自 train 分片且与 test 分片 part_id 交集为 0（独立于训练）。"
  - "随机自产对照不适用（训练目标是外部真值，不是模型自产）：不能区分「学到真值新能力」与「同域数据通用微调效应 / 任何外部监督」；「自产 vs 真值」归因不在本实验范围（h005 已证自产 RFT 配方失败）。"
  - "训练集只含预算内单视图（短输出、标注少，选择偏差同 #32）：结论只对预算内单视图声称；整页、预算外长视图、预算内合格池不存在的族不在声称范围。"
  - "1,000 视图 / 125 步的单次探针，功效有限；不显著或 CI 跨 0 时不能区分「无效」与「功效不足」（判决按冻结阈值，读数照实报告 CI 与效应量）。"
  - "长度冒烟只测单步显存与每样本秒（base+LoRA 训练态，batch 1，步内含优化器步，比 grad_accum=8 的实际训练略保守）；多 GPU / 长跑稳定性、真实训练序列长度分布（中位低于冒烟最坏长度）的换算误差登记为估算不确定性。"
  - "评测用 HF 兼容入口贪心采样（T=0、seed 42、max_tokens 12,288、900 s 时限）；非 vLLM 部署路径；hit_token_limit 可能截断 L2 长视图；与 #32 同一路径同参数。"
  - "冻结评测脚本不改（eval_render.py / h009_score.py / h009_dim_metrics.py / h006_ood_score.py / h009_make_subset.py 的 SHA 见 freeze manifest）；#33 尺子已知盲区与简化可见性模型按其 README 登记不变。"
  - "Voron 20 张仅作 OOD 诊断臂（单一来源、钣金 / 铝板切割件、GPL-3.0），不进判决，不宣称真实图准确率。"
  - "DraftForge 训练 / 测试行为合成数据，与真实工程图分布有差异；训练数据为 CC BY 4.0 公开数据，测试行带 canary 不入训练与公开产物。"
  - "长度冒烟峰值取自 warm-up 优化器步（分配 optimizer state）之后的 3 个计时步，optimizer state 已驻留；未单独记录 warm-up 步峰值（LoRA 可训练参数 3.59M，AdamW 状态约 29 MB，量级可忽略）。8192 档样本 target 7,108/7,131 tokens（序列 8,169），不是严格 8,192。冒烟 JSON 未含快照 / bundle 摘要：快照身份由 #32 env.json 的 model_files_sha256 记入 freeze manifest，bundle 身份由 length-smoke-bundle.json 收据绑定；该 bundle 的 h009_probe_common.py 与最终 HEAD 差一个未被冒烟路径调用的通用 bundle 校验函数（其余 8 个脚本 SHA 一致，见收据 scripts_sha256）。"
  - "base 复测一致率口径：与 #32 冻结输出逐件 SVG sha256 相等计 1、缺失或哈希不符计 0，分母固定 120，≥0.99 通过。bootstrap 聚类单位为有 ≥1 条可评标注的 L1 件（本子集 94 件；无可评标注的件不进重抽），分位数为线性插值。"
  - "训练为单次 125 步尝试：无续跑、无 plateau 早停；seed 在模型 / LoRA 初始化前设定；逐 microbatch 原始 loss 在反向 / 优化器步前检查，非有限即中止且不写 adapter / binding。base 复测与 LoRA 推理各为独立一次运行，失败件最多重跑一次（sidecar attempts ≤2）。"
  - "推理入口（h009_probe_infer.py）的 attempts 计数在单次尝试结束时落盘：若某件在重跑过程中进程崩溃，计数可能不反映已开始的尝试（报告端仍拒绝 attempts>2）；已用满预算且 SVG 损坏的件会中止当次运行而非跳过该件（需人工裁决）。正式运行不计划重试：base-retest-v2 120/120 首次尝试 ok；同一入口用于 LoRA 与 Voron 运行。"
  - "冻结链核对含：prereg→receipt→freeze manifest→磁盘文件；三份推理 bundle 的实体收据与内部清单（docs/experiments/exp006-training-probe/probe-bundles.json，含 bundle_manifest_sha256 / zip_sha256 / scripts_sha256 / adapter_sha256）逐臂与 env.json 核对；L1/L2 评测包的 packed_items_sha256 两臂相同。"
---

# 预注册正文

## 判据怎么来的

- 主指标与三态规则来自 2026-12-20 Sato 拍板（#35 triage F5）：**双主指标**——line F1（L1 全样本均值）与 #33 一致性率（L1）并列；守卫为可渲染率不低于 base 且严重退化 0 件；尾部处理为不可渲染记 0、不剔除、不挑子群、p10 与最差 3 件强制报告、任一严重退化件即不支持。
- 阈值 +0.03（line F1 均值差）取「可感知、高于 L1 逐件 F1 离散（可渲染均值与全样本均值差约 0.009，p10–中位跨度约 0.22）」的量级；±0.005 胜负阈值沿用 h005；严重退化 < −0.10 沿用 h004/h005。逐件 F1 行值是冻结评分器给的 6 位小数，判定在 1e-6 整数（micro）上精确做：胜 > +5,000、负 < −5,000、严重 < −100,000、均值差用 Σmicro ≥ 30,000×n，不对均值先舍入。
- 一致性主指标取「逐标注 pass 状态」的配对转移（fail→pass 减 pass→fail）除以可评标注数，按件聚类 bootstrap（同一件内标注相关）；CI 下限 > 0 为通过。这是 #33 尺子自身口径的边界配对化，不引入新阈值。
- #32 基线（L1）：line F1 全样本均值 0.863329（可渲染 0.87205，p10 0.6915）、#33 一致性 189/290 = 0.651724、尺寸命中率 291/293 = 0.993174、可渲染 0.99；尺寸数字召回（dim_numeric_recall，宽松子串，n=82）0.97561、尺寸整串精确 0.978947、全部文字 token recall 0.978245——后三项近天花板，只作诊断，不进判决。
- 冻结前先跑长度冒烟（选定 max_seq_len=4096）与 train 子集派生（1,000 视图），读数与哈希写进 freeze manifest。

## 与 #32 / #33 / #34 / h005 的关系

- 评测子集、评分脚本、基线读数全部沿用 #32 / #33 冻结产物；三臂在同一子集上读数，不改被冻结的脚本与数据。
- #34 的工具定标（分层结构检查与掩码口径）不在本实验主指标内；本实验主指标只用 #32/#33 两把冻结尺子。
- h005 的自蒸馏 RFT 配方已在 confirm36 上失败；本实验学的是 DraftForge 外部真值的新能力，不是重复同类 RFT；h005 重启条件中的「随机自产对照」在此不适用（理由见 design 与 limitations），「独立评估集」= train/test part_id 隔离的 #32 冻结子集（非盲登记），「尾部风险守卫」= 可渲染率与严重退化守卫。

## 长度冒烟结果与选型（2026-12-20，魔搭 A10 24GB）

| max_seq_len | 状态 | peak_allocated | peak_reserved | 中位步秒（1 样本） | 1,000 样本折算 |
|---|---|---|---|---|---|
| 3072 | ok | 12.682 GiB | 14.760 GiB | 2.093 s | 0.58 h |
| **4096** | **ok（选中）** | **14.476 GiB** | **17.234 GiB** | **2.557 s** | **0.71 h** |
| 8192 | OOM（target 7,108/7,131；seq 8169；要 3.94 GiB；总 22.30 GiB） | — | — | — | — |

选型规则（跑前写死）：从 8192 往下，选第一个「不 OOM 且 peak_reserved ≤22.5 GiB 且 1,000 样本折算 ≤4 h」的档 → **4096**（budget 3,035 tokens）。原始读数：`docs/experiments/exp006-training-probe/length_smoke.json`；冒烟 bundle 收据：`docs/experiments/exp006-training-probe/length-smoke-bundle.json`。

## 冻结顺序

Sato 填 `foreknowledge.human` → 双谱系评审（原预算 ≤2 轮；第 2 轮后经 Sato 2026-12-20 批准做第 3 轮窄复审，仅核对第 2 轮修复；全局硬上限 3 轮；每轮只修 P0/P1，P2/P3 登记）→ `check_prereg.py check` 过闸 → prereg 单独 commit（只含 prereg.md）→ Sato 签 receipt（`check_prereg.py receipt`，单独 commit）→ freeze manifest（`scripts/h009_probe_freeze.py`，单独 commit；核对 receipt、双谱系评审、prereg commit 与磁盘文件、冒烟 / 训练 bundle 实体 zip 与内部清单）→ 训练 → 评测 → 三态判决。

## 修订记录

（首版）
