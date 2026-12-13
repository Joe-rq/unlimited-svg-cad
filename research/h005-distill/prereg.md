---
prereg_id: 20261212-distill-rft
status: draft_not_frozen
hypothesis: "在 1,000 张训练图上用 Best-of-N（T=0.7、N=8、vLLM 批量）自产候选，按 renderable 且 selector≥0.95 且 dup_seg_len_ratio ≤ τ_dup 筛选正样本做 RFT（LoRA ≤1 epoch），N=1 在 confirm 36 上达到 renderable_rate ≥ 0.980 且 line_f1（全 36 件记零，不可渲染记 0）≥ 0.910，且相对 base 的配对胜负比显著为正（Wilcoxon signed-rank p<0.05 且胜>负）。"
foreknowledge:
  human: 7
  ai: 7
  cutoff: ""
  note: "AI 已读过 h004 的 Best-of-N 收益、selector 定义与部署口径，h002 的外部数据域偏移失败，h006 的 F1 盲区与 dup 指标。这些前见影响了正样本筛选规则与判据设计。confirm 36 在历史 Best-of-N 评估中已被看过；本实验的 N=1 训练后评估是新生成，但不是盲集。human 由 Sato 填。"
design: "数据：训练集 _tmp/20261204-ac-overlays/data/h002_finetune_1000.jsonl（1,000 张，待 SHA 绑定），与 held-out 50 / confirm 36 / fresh 24 按 part-level SHA-256 去重，**且按目标 SVG 的 SHA-256 去重**（同一 CAD 模型的不同视图可能共享同一目标几何；零件 ID 去重不等于几何去重）。**冻结前绑定去重后的清单与被排除行**：实测训练源有 11 行命中 confirm 的 5 个目标、8 行命中 fresh 的 2 个目标，排除后剩 981 图；补样走同一检查。采样：每图 N=8（T=0.7、top_p=0.95、max_tokens=12288）vLLM 批量（同 h004 服务端配置）。RFT 正样本：renderable==True 且 selector ≥ 0.95 且 dup_seg_len_ratio ≤ τ_dup。训练用**独立的自产 JSONL**（不直接复用 h002 源 JSONL 的 target 字段），逐行验证候选来源与 tokenizer 后的完整长度（超过实际容量的截断判 uncertain）。评估用独立 attempt 目录，输出逐件绑定到实际输入、推理配置、adapter 与终态。τ_dup 标定顺序：在任何付费采样前冻结输入、采样参数、评分代码和标定算法，并取得预算授权；采样完成后在同一候选池上标定（分位数实现固定为 numpy `linear`，即线性插值；候选数与独立零件数分别记录；空值剔除并记数）；τ_dup = min(候选池 renderable 且 selector≥0.95 候选的 dup 分布的 75 分位数, 0.10)，候选数 < 20 或独立零件数 < 10 判 uncertain；落选比例 > 50% 判 uncertain（先查候选池污染）；落选分母固定为「全部采样候选数」而非「筛选后正样本数」。DPO 对（第二段可选）：同图 winner_selector − loser_selector ≥ 0.10，优先难例。训练：LoRA r=16 alpha=32 dropout=0.05，Attention q/k/v/o + Shared Experts，首轮不挂 routed experts；lr 1e-5~2e-5 cosine + warmup 5%，batch 1 × grad_accum 8，≤1 epoch，bf16，max_new_tokens 30000（评估时）；**save_steps=125 或最终保存**（1,000 条单轮约 125 优化步，250 步保存间隔不会产生周期 checkpoint；若实际步数 < 125，以最终保存为准并绑定 adapter）；LoRA 目标模块按实际命中的全名断言（q/k/v/o + Shared Experts 的完整路径；**打印并断言不包含任何 routed expert 路径**），训练前打印断言；DeepEncoder 冻结断言。评估：confirm 36 上 N=1 贪心，同 h002/h004 的 line_f1 口径（512px/2px/ink 200）。"
instrument:
  needs: "Modal L4；Modal Volume 模型缓存；vLLM 0.33.0 镜像（采样）+ transformers 4.46.3（训练与评估）；训练 JSONL 与去重证明；RFT 筛选与 dup 阈值标定脚本；confirm 36 输入 PNG 与目标 SVG。"
  have: "h004 已验证 vLLM 批量与 selector；h002 已有 LoRA 训练管线与 eval_render 评估链。缺口：RFT 筛选脚本与 dup 阈值标定未实现；训练 revision 与部署 revision 的一致性需显式声明。"
  swappable: "换得了——L4 若 OOM 可换 A100-40GB（同代码路径、费用更高），但属换仪器，两臂必须整套同平台重测；不混同模型快照。"
variables:
  manipulated: ["训练数据（自产 RFT 正样本 vs base 无训练）", "τ_dup 阈值（冻结前标定后唯一）"]
  measured: ["confirm 36 的 N=1 renderable_rate", "confirm 36 的 line_f1 均值", "逐件配对 F1 差与胜负比", "严重退化件数", "训练 smoke 的 loss 轨迹"]
sample_size: "1,000 训练图（采样与训练）；36（confirm 评估）"
sample_size_rationale: "训练集沿用 h002 的 1,000 张；confirm 36 只做一次评估。不做功效计算：判据是固定 Gate，检验功效不足时报告 CI 而非仅 p 值。"
stopping_rule: "训练中：smoke renderable < 0.970 立即停；loss 非有限或连续 50 步不下降停；预算耗尽停。训练中只跑一次 pilot（1,000 条单轮）；评估 confirm 36 一次；不重复调参。"
blinding: "非盲：AI 已看过历史 confirm 与 h004 结果；confirm 集已见。本实验的 N=1 评估是新训练后的新采样，但非独立盲集。τ_dup 标定只用候选池，不用 confirm；confirm 只执行一次冻结判据。"
models: "baidu/Unlimited-SVG，HF revision b639846504cd82058351bd2db65da17c4a848b6c；采样 vLLM 0.33.0 + torch 2.14.0（同 h004）；训练与评估 transformers 4.46.3 + torch 2.6.0（同 h002）。不混同模型快照。"
inference_criteria: "主 Gate：confirm 36 N=1 renderable_rate ≥ 0.980 且 line_f1（全 36 件记零，不可渲染记 0）≥ 0.910 且**单侧精确符号检验 p<0.05**（胜/负按 ±0.005 定义，平局剔除，W+L=0 时 p=1）且严重退化 0/36。Wilcoxon 只作补充参考。守卫：独立 smoke 集（与 confirm 去重）的 renderable < 0.970 停训；smoke 样本数与检查时点固定（smoke 集 8 件，训练开始与结束各评一次；loss 用滑动 20 步均值比较，连续 50 步不下降停）。完整性：base 复测与**同平台同配置**的 h005 专属 base 参照逐位一致（不复用 h002 held-out 50 或 h004 vLLM 参照；h005 用 HF 路径 + 同一 confirm 36 输入 + 同一 max_tokens 配置重新建立 base 参照），adapter binding 校验，part-level 去重证明，τ_dup 标定记录随 prereg 入库。统计：配对 bootstrap 95% CI（1e4 次，种子 42，统计量为全 36 件平均 F1 差）；**冻结阈值后的单侧精确符号检验为主**（胜/负按 ±0.005 定义，平局剔除），Wilcoxon signed-rank 作补充。不做子群挑选，不做多重比较；若叠加 DPO 或多 checkpoint，须事前规定检验顺序。"
exclusions: "confirm 36 全件保留；缺图或缺失候选按 missing_data 计入完整性，不静默跳过。终态分类：模型输出不可渲染记 F1=0；任务超时且没有终态凭据、或目标 SVG 渲染报错，判 uncertain。"
missing_data: "任一 part 缺图、候选缺失、selector 或 F1 非有限、adapter 哈希不符、去重失败，均判 uncertain；单件基础设施中断允许固定粒度重试一次，仍失败判 uncertain。"
exploratory: "DPO 叠加（第二段）；不同 τ_dup 的敏感性（登记为探索）；RFT 正样本的 dup 分布与落选比例报告。"
verdict_rules:
  success: "完整性校验通过；confirm 36 主 Gate 通过（renderable ≥ 0.980、line_f1（全 36 件记零，不可渲染记 0）≥ 0.910、配对胜负显著为正）；训练 smoke 完成且 loss 有限且下降。"
  failure: "有证据的训练守卫触发，或完整数据触及硬失败条件（renderable < 0.980 或 line_f1 < 0.910 或精确符号检验不显著或胜≤负）。"
  uncertain: "无法验证的中断或证据缺失（超时、预算耗尽、证据缺失或畸形、冻结链不一致）；τ_dup 标定样本不足或落选比例 > 50%；或其余硬条件通过但显著性不足。其余一切未落入 success 或 failure 的情形一律判 uncertain。"
limitations:
  - "本地 git 不提供不可抵赖性；receipt 签名仅证明 Sato 在该时刻签收了冻结内容。"
  - "威胁模型：运行者与数据生产者可信。Gate 校验结构、哈希与复算，不防恶意伪造。"
  - "非盲：AI 已看过历史 confirm 与 h004 结果；confirm 集已见。本次是新训练后新采样，非独立盲集。"
  - "**归因收窄**：0.8499→0.9969 是历史拼接；h004 同轮同口径参照是 0.97892→0.99691（vLLM 早停）；164s→4.6s 同时换了串行与批量后端。本实验不声称收回全部选择收益或部署降本，只评估 RFT 后 N=1 的 confirm 配方效果。"
  - "F1/selector 对重复画线盲（h006 两谱系确认）；τ_dup 标定只在候选池上，dup 指标在复杂重叠边界有登记限制。**最终两臂同时报告结构退化**（dup_seg_len_ratio 与人工抽检），不只报 F1。分母固定为 confirm 36 件；dup 不可测（vector_ok=false）的件单列并记为不可评估；配对摘要与人工抽检取样规则固定（每 10 件抽 1 件，种子 42）。"
  - "自产样本的同模型循环偏差；保留 10% 样本人工抽检。"
  - "**归因收窄**：本实验只报告「RFT 配方在 confirm 上的效果」，不声称收益归因于 Best-of-N 筛选机制；要区分「筛选 vs 随机自产」需同预算同训练步数的随机自产对照（本预算不支持，登记为后续）。"
  - "**泛化证据**：fresh/held-out 已被历史实验看过；若需要泛化结论，须新隔离评估集与两臂同跑，本预算不支持，结论收窄到 confirm 配方效果。"
  - "LoRA 稳定性：h002 的外部域偏移教训，本方案只用模型原生语法。"
  - "confirm 通过要求 **36/36 可渲染**（35/36≈0.97222 < 0.980）；N=1 贪心为重新生成。"
  - "成本约 $5.5–8.5（含数据收集、训练、评估的 GPU 秒与启动开销；按 4 CPU 核 32 GiB 容器约 $1.186/容器小时，$1 只覆盖约 3,035 容器秒），超出当前 $1 解冻；冻结前须 Sato 单独拍板。更省路径：先本地去重与评分复算，获批后用固定训练子集测实际账单与正样本产率，按可计费秒数做停机上限。"
  - "0/36 严重退化的零事件单侧 95% 精确上界约 8%；n=36 的功效有限（真实胜率 0.65 时单侧符号检验功效约 49%），功效不足时报告 CI 而非仅 p 值。"
  - "天花板预警：h004 同口径 vLLM 贪心 base 均值 0.97892，23/36 已满分，只有约 10 件可能取得 >0.005 的胜；本假设的配对收益空间受此约束。"
---

# 预注册正文

## 判据怎么来的

判据来自 issue #17 的 Gate：N=1 在 confirm 集 `renderable_rate ≥ 0.980` 且 `line_f1（全 36 件记零，不可渲染记 0）≥ 0.910`，配对胜负比显著为正；`renderable_rate < 0.970` 停训。

h004 已证 Best-of-N 的推理期收益（confirm F1 0.9969）；h005 的目标是把这份收益蒸馏回单次生成。h002 的外部简化 SVG SFT 失败（域偏移）排除了「用外部 CAD 数据」这条路，因此本方案只用模型自产的原生语法样本。h006 发现 F1/selector 对重复画线盲，故正样本必须加 dup 过滤。

## 与 h004 的关系

h004 的 vLLM 批量与 selector 是采样与筛选的基础设施；h005 的评估沿用 h002/h004 的 line_f1 口径与 confirm 集，但训练数据完全自产。confirm 集在 h004 已被看过（非盲），本实验的 N=1 是新训练后采样。

## 冻结顺序（待 Sato 启动）

Sato 填 foreknowledge.human → 格式闸 `check_prereg.py` → prereg 单独 commit → τ_dup 标定（候选池）→ freeze-manifest → Sato 签 receipt → 采样与训练 → 评估。

## 修订记录

（待评审）
