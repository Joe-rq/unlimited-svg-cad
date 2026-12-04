---
prereg_id: 20261201-pilot-5k   # 历史 ID 沿用（初稿为 5k）；实际训练集为 1,000 张，见 design
hypothesis: "原版 Unlimited-SVG 在 held-out 单视图机械工程图上有反复出现的形状保真错误：多画不存在的边/结构（A 类）与长方体画成楔形（C 类）——基线段（已完成探索，不进入三档宣判）全 50 重标实测 A 10 + C 3 = A+C 并集 13/50。本预注册的宣判对象仅为微调段：在同一 held-out 集上，冻结的 1,000 张训练集（configs/h002_finetune_1000.parts）、LoRA r=16、固定 500 步、seed 42、唯一受评 checkpoint-500，能把复测 A+C 件数压到不足同轮盲标 base 件数的一半（N_blind=13 时 ≤6/50），且可渲染率 ≥0.980、全 50 记 0 线条 F1 ≥ 冻结基线原始浮点值（0.8565 为四位显示值）。结论仅声称在这固定 50 张上 **A/C 标记件数低于同轮盲标基线件数的一半且通过两项守卫**（试点验收），不做统计确认、不外推，不证明逐件几何修复，也不声称整体净收益为正（双守卫只是下限约束）。"
foreknowledge:
  human: 7  # Sato 2026-12-04 本人填写：已亲看基线叠图与错误分类（A+C 病图及满分/中档/B 类对照），看过数据故为 7
  ai: 7            # ⭐ 默认 7；用了 cutoff 才可下调
  cutoff: ""           # ai < 7 时必填
  note: "未用时间切分。AI 已读过基线模型源码、CAD-VGDrawing 数据说明、pilot 配置、外部评审（issue #6）、满 50 张基线结果与 2026-12-04 第一轮双谱系评审（本文件即按该评审修订）；AI 执行了全 50 重标（ac-labels.json）；未见过任何微调后的评测读数。Sato 已亲看基线叠图与分类（2026-12-04，本机重渲染三联图 11 张 + error-classes.md），human=7 为本人自报。"
design: "两段式（基线先行，issue #6 采纳）：① 基线段——已完成探索（2026-12-02 满 50 张 + 2026-12-04 全 50 重标），其发现（A+C 13/50）作为既定前提登记，不进入三档宣判：可渲染率 0.980（49/50），全 50 记 0 线条 F1 均值 0.8565（可渲染子集均值 0.8739 仅作参考）；按操作化规则全 50 分类（runs/h002-baseline-full50/error-classes.md 文首规则 + ac-labels.json 逐件标签），A 10、C 3、B 17、D 1、E 1（00306516 跑飞）、F 附注 1、none 18。② 微调段（唯一宣判对象）——训练完全锁死：1,000 张（configs/h002_finetune_1000.parts，sha256 5938a53e79e70bdd2618af142049b1d0b8bb2f5a3693db56ab0f40c47c7426a8；抽样算法 random.Random(42).sample(sorted(pilot_ids), 1000)，行序=训练行序；训练 jsonl data/cadvg/h002_finetune_1000.jsonl，sha256 cbf7074c57b6bec93d70a5ad221894303f485376af5f1f3418812fb815644cf4；源 pilot.jsonl sha256 6fdc99bf83dd88f7143b5bebabc817ef1b89a852db928b10a6ba6f0eecf280da）；configs/lora_h002_finetune.yaml（max_steps=500，save_steps=100 供 --resume；**唯一受评 checkpoint 仍是 checkpoint-500**；seed=42，r=16，lr 1e-4，bs 1 × grad_accum 8，500 步 × 8 = 4000 样本 = 4 epoch；train_lora.py 已修 max_steps 从 config 读取，冻结时登记代码哈希）；唯一受评 checkpoint = checkpoint-500（save_steps=100 仅供续跑，checkpoint-500 是唯一受评产物，其余 checkpoint 不进入评测）；单次注册运行，失败恢复只允许 --resume 续同一运行，不允许换参重跑（改参 = 探索性，不进入宣判）。复测：同一 held-out 50、同一推理设置（贪心，30k token 上限）；base 与 LoRA 两臂输出统一用 cairosvg 官方管线渲染叠图、匿名混合乱序，全部 50 张按操作化规则分类（不再用 F1 筛选），两谱系 AI（模型版本与提示词随本文件冻结）独立分类、不一致件与 borderline 由第三谱系终裁（终裁只看该件叠图与双方理由；Sato 不参与逐件裁决）；件数由 scripts/h002_tally.py 计算锁定后才解盲（训练 attempt_id 经 binding 写入 report 的 training_attempt_id；评测 attempt_id 独立，二者不要求相等）。**比较基准 = 同轮盲标的 base 件数 N_blind**（与 LoRA 同渲染器、同规则、同裁决流程），历史 13 仅作参考；N_blind 与历史 13 不一致时如实记录差异、不改公式、只用同轮数字宣判。评测侧冻结清单：heldout.jsonl sha256 45e1a29670665937582a0602435f3d50772413c19f8a3a89f1eb135ef4e35b58（50 件输入与 GT）；基座 revision b639846504cd82058351bd2db65da17c4a848b6c（满 50 基线与复测一致，报告登记核对）；推理/评分/渲染代码以冻结 commit 为准；F1 比较用 eval_report.json 原始浮点值（0.8565 等为四位显示值）。"
instrument:
  needs: "Modal L4（或 A100-40GB）；held-out 集 50 零件（已生成，pilot∩heldout=0）；scripts/eval_render.py（可渲染率 + 线条 F1；ReJev 式路径修法已验证）；冻结训练集与配置（见 design，训练 jsonl 需上传 Volume data/cadvg/）；固定 500 步训练约 $7–9"
  have: "L4 可用；held-out 集就绪（50 零件，验过无交集）；eval_render.py 已跑通满 50 张基线（Volume runs/h002-baseline/base-for6faoe，主机 runs/h002-baseline-full50/）；全 50 重标完成（ac-labels.json + ac-relabel-notes.md，计数自检通过）；1,000 张清单与训练 jsonl 已生成并记哈希（本机 _tmp，待上传 Volume）；configs/lora_h002_finetune.yaml 已建"
  swappable: "换得了——**同轮复测两臂固定同一 GPU 型号（L4）与同一 dtype（bf16）**，eval_report 记录 device_name/model_dtype，tally 校验两臂一致（不一致 → uncertain）；训练可换 A100-40GB 但须在 binding 中登记且不影响评测侧；held-out 集划分、训练清单、seed、步数、受评 checkpoint 均冻结，不可换"
variables:
  manipulated: ["是否加载冻结的 LoRA adapter（checkpoint-500，微调段）；基线段无操纵变量，只做测量"]
  measured: ["A+C 类错误件数（主指标：全部 50 张按操作化规则分类，并集计件；A=多画不存在的边/结构，C=长方体画成楔形；规则见 error-classes.md 文首，两谱系 AI 独立分类 + 第三谱系终裁）", "可渲染率（eval_render.py，分母恒为 50）", "全 50 记 0 线条 F1（512px，容差 2px，不可渲染记 0，两臂同分母）"]
sample_size: 50   # held-out 零件数（基线先行方案已定）
sample_size_rationale: "固定 50 件的试点验收（pilot acceptance），不是统计功效设计：50 覆盖简单轮廓、带孔、曲线、密集边线四类且推理费用可控。成功阈值「不足基线一半」是工程验收依据（肉眼可见的错误件数显著减少），不声称统计显著。初版 7/50 来自低 F1 筛选子集，2026-12-04 全 50 重标修正为 13/50（新增 6 张 A 全部在 F1≥0.8 组），分母与分类规则均已冻结。"
stopping_rule: "不适用：数据集固定、单次注册运行、一次性 held-out 宣判，没有可停的收集过程；不得因中间结果追加训练或更换 checkpoint"
blinding: "A+C 件数为 AI 视觉分类（如实登记，非机器自动指标）：两臂叠图统一 cairosvg 渲染、匿名编号、混合乱序、隐去臂别与 F1；分类规则、渲染脚本、两谱系评分模型版本与提示词、计算脚本（scripts/h002_tally.py）随本文件冻结，**全部材料的版本与内容哈希登记于 research/h002-pilot-5k/freeze-manifest.json**；不一致件 第三谱系终裁——终裁只看该件叠图与双方理由，不看臂别/F1/旧标签，**若认出旧图须声明并回避、改交第三谱系 AI 复核**；重点复核件（00138560）两臂同条件覆盖、匿名图上不做任何特殊标记；锁定对象为匿名逐件标签（非分臂计数），匿名映射由 Claude 生成并封存（runs/，解盲前不打开），件数经 tally 计算锁定后才解盲。可渲染率与 F1 为机器指标，无人工评分。基线初标者（Claude）对初版 12 张低分图有先前接触（已声明），故基线不直接沿用初标数字，以同轮盲标 N_blind 为准"
models: "eval_render.py（可渲染率 + 线条 F1 512px/2px，全 50 记 0 口径，原始浮点比较）；A+C 操作化分类规则（error-classes.md 文首 + 同轮盲标）；scripts/h002_tally.py（逐件标签→N_blind/L 件数→三档结论，随本文件冻结）；LoRA r=16，lr 1e-4，bs 1 × grad_accum 8，max_steps=500，seed=42（configs/lora_h002_finetune.yaml）"
inference_criteria: "判定顺序固定：① 完整性——两臂各 50 唯一 ID（tally 对冻结 heldout 权威清单校验）、逐件状态符合「生成产物状态表」；不符或中断无法恢复 → uncertain；② 守卫（**LoRA 臂**）——可渲染率 <0.980 或 LoRA 臂全 50 记 0 F1 < 冻结基线 eval_report.json 的原始浮点值（0.8565 仅为四位显示值）→ failure；③ N_blind <4 → uncertain（病图过少），**仅当 N_blind ≥4 才进入件数分档**；④ 件数——N_blind=同轮盲标 base 件数，L=LoRA 件数 **+ 基线 A/C 件中 LoRA 臂不可渲染（E）的件数（配对保守规则）**：L ≤ ⌈N_blind/2⌉−1 → success（N_blind=13 时 ≤6）；L ≥ N_blind → failure；其余 → uncertain。F1 提升幅度不作门槛；全图平均像素误差只作次要指标"
exclusions: "训练集与 held-out 集不重叠（1,000 张抽样时已程序验证 pilot∩heldout=0）；A+C 分类覆盖全部 50 个 held-out 零件（不允许任何 F1/分数预筛选）；B/D/F 类不计入主指标（如实记录，仅探索）；**E 不进 A+C 分类，但进入可渲染率守卫，且基线 A/C 件遇 LoRA 臂 E 时计入 L（配对保守计数）**"
missing_data: "逐件产物的状态唯一由「生成产物状态表」（正文权威表）判定；输入缺失（held-out/训练数据读不到）→ 报错停止，记 uncertain；评分产物丢失 → 可用同一 checkpoint 的同一份生成输出 --score-only 重跑评分，不算改参；基础设施中断 → --resume 续同一注册运行，最终未完成记 uncertain"
exploratory: ["逐样本相似度分布（看提升是普遍还是少数样本驱动，不进结论）", "错配对照（--mismatch）：图像因果性检查，不进结论", "B/D/E/F 类件数变化与逐件退化（只记录，不进结论。对立解释「修好 A+C 搞坏别的」只能部分检验：双守卫跌破 → failure；但双守卫通过**不证明**整体净收益为正——平均值允许逐件退化被抵消，结论只声称「通过两项守卫且 A+C 件数达标」。E 的逐件成因仅作探索；渲染失败按已登记规则进入双守卫与配对计数）"]
verdict_rules:
  success: "前置：完整性通过、N_blind ≥4。可渲染率 ≥0.980、全 50 记 0 F1 ≥ 冻结基线原始浮点值，且 L ≤ ⌈N_blind/2⌉−1（不足同轮盲标 base 件数一半；N_blind=13 时 ≤6/50）。L 含配对保守计数（基线 A/C 件 LoRA 臂不可渲染仍计入）。"
  failure: "任一触发：可渲染率 <0.980；全 50 记 0 F1 < 冻结基线原始浮点值（**守卫优先于一切件数规则——守卫破且 N_blind<4 时也判 failure**，交集以此为准）；或 N_blind≥4 时 L ≥ N_blind（未减少或增加）。"
  uncertain: "评测未完成（中断/产物缺失且无法恢复，含逐件状态不可辨、E 与 renderable 交叉校验不符）；或守卫全过但 N_blind <4（病图过少）；或守卫全过且 N_blind≥4 但 L 在 ⌈N_blind/2⌉ 到 N_blind−1 之间（N_blind=13 时即 7–12/50）。其余一切不落进上两档的情形。"
limitations:
  - "本地预注册只有版本留痕，无可信时间戳（git amend/rebase 可重写历史）；真冻结靠 push 到受保护远端或 GPG 签名 tag，本次未做"
  - "同一 50 张既用于发现 A+C（选靶）又用于复测（宣判）：结论降级为固定 50 张上的修复可行性（试点验收），不做统计确认、不外推；独立确认集留待 h003"
  - "基线重标（ac-labels.json）按首版规则产生；10° 角度容差、一对一匹配与等距裁决、C 测宽取整等量化细则于重标后经评审追加（已在 error-classes.md 时间线中如实登记）——历史基线为已完成探索，标签仅作参考，宣判以复测同轮盲标（严格按 prompts/h002_rules.md 最终规则）为准"
  - "校准真值与评分材料**物理分离**依赖操作流程（truth.json 由 Sato 保管、不进评分目录）；本环境无强制访问控制，如实登记"
  - "盲评隔离是**程序性**的（隔离工作区 + 只读 + 加密映射），本环境无服务端沙箱强制；叠图生成者在加密前接触过映射，这一点已登记，不能声称技术性盲法"
  - "评分模型的可复现性：模型别名与提示词已冻结；温度/top-p/seed 等调用参数由各端点默认值决定、不可冻结，故保留每次评审的原始响应于 review/ 目录（codex: *.md；opencode: *.md + .raw），并登记调用时间戳——复核者以原始响应为准"
  - "A+C 为 AI 视觉分类：规则已操作化并冻结、复测双谱系独立分类 + 第三谱系终裁；基线重标者对初版 12 张有先前接触（已声明），边界件 00138560 重点复核；本机 QuickLook 与官方 cairosvg 渲染存在像素级差异，分类只依据结构差异"
  - "CAD-VGDrawing 只有几何、无文字与尺寸标注，结论只适用于无标注单视图几何重建，不外推到真实机加工图纸"
  - "成本：$7–9 仅为固定 500 步训练的估算；生成费用按满 50 张基线的实测耗时另估（49 张约 12 分钟，另有 1 张跑飞占 22 分钟）"
  - "B 类坐标漂移、D 类粗填充、E 类生成跑飞、F 类漏画不在本次微调目标内；微调是否顺带改善它们只记录，不进结论"
  - "双守卫只是下限约束：全批平均 F1 允许逐件退化被其他件改善抵消，B/D/E/F 变化不设限——success 不构成「整体净收益为正」的证明"
  - "件数下降不证明逐件几何修复：基线 A/C 件在 LoRA 臂转为 F（漏画）等情形单列记录（探索性），结论仅为「A/C 标记件数下降且通过两项守卫」"
---

# 预注册正文

## 判据怎么来的

基线先行方案（issue #6 采纳）：先测原版基线，再决定训不训。基线段为已完成探索：2026-12-02 满 50 张（可渲染率 0.980），初版只分类 12 张低 F1 图得 A+C 7/50；2026-12-04 第一轮双谱系评审（gpt-6.2-sol + step-5-preview，均 FAIL）指出筛选偏差、三档重叠、F1 分母不一致、训练未锁死等问题后，按操作化规则全 50 重标，基线修正为 **A+C 13/50**（A 10 + C 3，新增 6 张 A 全部来自 F1≥0.8 组）。成功阈值随之公式化：**不足基线一半 → ≤6/50**（Sato 2026-12-04 拍板），而非沿用旧数字 ≤3。F1 守卫改用全 50 记 0 口径（基线 0.8565），消除两臂可渲染子集不同的不可比性。判定顺序固定为 完整性 → 守卫 → 件数，消除三档重叠。训练侧全部锁死（清单/哈希/seed/步数/唯一 checkpoint/单次运行），复测不再用 F1 筛选、双谱系盲标 + 第三谱系终裁。修正案三进一步把比较基准锁定为**同轮盲标的 base 件数 N_blind**（两臂同渲染器、同规则、同裁决流程，消除初标与复测的评分流程漂移），A/C 判定边界量化（10px 平行位移分界、远近宽比 ≥1.2 含边界），并冻结评分模型版本、提示词与 tally 计算脚本。

## 设计变更记录

- 2026-12-01：初稿，单臂对照“pilot 5k LoRA vs 基线”，500 步；sample_size、inference_criteria、verdict_rules 三处未填，不可冻结。
- 2026-12-02：改为两段式基线先行（外部评审采纳，issue #6）；F1 +5 个点改为参考值；成本分开列轮数、步数、推理费用。
- 2026-12-02（修正案一）：基线段完成，目标错误类固定为 A+C，基线 7/50（低 F1 筛选口径）；成功阈值 ≤3/50；假设里的错误清单由基线前猜测改为实测 A+C 类。
- 2026-12-04（修正案二，第一轮双谱系评审后）：Sato 填 `foreknowledge.human=7`（已亲看基线叠图与分类）。评审 gpt-6.2-sol（P0=6 P1=4 P2=1）与 step-5-preview（P0=4 P1=5 P2=1）均 FAIL，逐条处置：① 筛选偏差 → 操作化规则全 50 重标，基线 7→13/50，阈值公式化为不足一半（≤6）；② 三档重叠 → 判定顺序 完整性→守卫→件数；③ F1 分母 → 全 50 记 0 口径（基线 0.8565）；④ 训练未锁死 → 1,000 张清单+哈希、500 步、seed 42、唯一 checkpoint-500、单次注册运行（Sato 拍板），train_lora.py 修 max_steps 从 config 读取（原硬编码 -1）；⑤ human 自相矛盾 → 本条记录本人填写事实与看图范围；⑥ 回溯性范围 → 基线段登记为已完成探索，宣判对象仅微调段；⑦ 盲法 → 复测匿名乱序、双谱系独立分类 + 第三谱系终裁；⑧ 同集选靶+确认 → 结论降级为 50 张试点验收（Sato 拍板），独立确认集留 h003；⑨ B/D/E 与对立解释矛盾 → 对立解释「修好 A+C 搞坏别的」仅由双守卫裁决，B/D/E/F 仅探索记录；⑩ 缺失/中断细分 → missing_data 四类情形；⑪ 20-ID 偏离 → error-classes.md 留痕，全 50 分类取代；⑫ baseline-report 过期表述 → 文首加注为 5 张探路报告、末条闭环。
- 2026-12-04（修正案三，第二轮评审后）：gpt-6.2-sol（P0=2 P1=2 P2=2）仍 FAIL，step-5-preview 端点 ERROR（Model unavailable，工具故障非质量结论，重试）。处置：① A/C 边界量化——A 与位移分界（平行且 ≤10px 为位移，否则新结构）、C 测宽位置与 ≥1.2 含边界（error-classes.md 规则 3/4）；② **两臂同口径**——复测 base+LoRA 统一 cairosvg 渲染、同轮混盲双谱系分类，比较基准改为同轮盲标 N_blind，历史 13 仅参考，N_blind<4 记 uncertain；③ 分析流程冻结——评分模型版本与提示词、解盲时点（tally 锁数后）、终裁可见材料（仅该件叠图+双方理由）、新增 scripts/h002_tally.py；④ 对立解释 5 限缩——双守卫通过不证明整体净收益，结论只声称通过守卫+件数达标；⑤ 不可渲染件主指标规则（记 E、不进 A+C、可渲染率守卫惩罚）；⑥ 评测侧冻结清单——heldout.jsonl sha256、基座 revision b6398465…、代码以冻结 commit 为准、F1 原始浮点比较。
- 2026-12-04（修正案四，第三轮评审后）：gpt-6.2-sol（P0=3 P1=2 P2=2 P3=1）仍 FAIL。处置：① A 类补角度容差（≤10° 为平行）与多候选匹配规则（最近平行候选），C 宽比改为较宽端÷较窄端；F1 阈值明确为冻结基线 eval_report 原始浮点值（0.8565 仅显示）；② success/failure 件数分支补 N_blind≥4 前置，判定表与 tally 实现一致；③ 结论更名「A/C 标记件数下降且通过两项守卫」，不证明逐件几何修复，A→F 转化单列探索记录；④ 配对保守规则——基线 A/C 件 LoRA 臂不可渲染仍计入 L（tally 已实现并自测）；⑤ 盲法补终裁回避（认出旧图声明并回避、第三谱系复核）、重点复核两臂同条件且匿名图无标记、匿名映射封存、锁定对象为匿名逐件标签、freeze-manifest.json 登记全部材料版本与哈希；⑥ 逐件完成状态校验（generation.json 有无区分生成失败 vs 产物丢失，tally 校验两臂 50 唯一 ID）；⑦ E 表述改为「逐件成因仅探索，渲染失败按规则进入双守卫与配对计数」。谱系 B 两轮 ERROR（step-5-preview Model unavailable），第四轮起换 Sato 指定的 step-5 正式版（magpie/stepfun-cn/step-5）。
- 2026-12-04（修正案五，第四轮评审后）：A（P0=3 P1=1 P2=2 P3=1）、B（P0=0 P1=5 P2=1 P3=1，判据数学外壳认可闭合）。处置：① A/C 测量补曲线切线/法向、断笔独立段、局部重合以不重合段为准、GT 边一对一匹配禁止复用、C 端点取整与窄端为 0 直接 C；② **权威判定表**（正文新段）定死守卫破且 N_blind<4 的交集 → failure，failure 的 N 前置仅保留在件数分支；③ 完整性校验升级为对冻结 heldout.jsonl 权威 ID 清单（tally 新参数，哈希绑定 manifest），不再只查两臂相等；④ 解盲时序 7 步写清操作者与可见材料（先锁匿名标签 → 再开映射跑 tally → 锁数后才解盲）；⑤ 评分异常处置（拒答/格式无效重试 2 次 → borderline；第三谱系指定 opencode/deepseek/deepseek-v4-pro，仍失败整轮 uncertain）；⑥ 生成失败 vs SVG 丢失以 generation.json 终态字段区分；⑦ manifest 补满 50 基线 eval_report 哈希（tally 对 BASE_EVAL 哈希绑定）、分类提示词 prompts/h002_classify.md、盲标脚本 h002_make_blind_overlays.py（cairosvg 两臂混盲、映射封存）、第三谱系、环境以 modal image+冻结 commit 为准；⑧ 代码真 bug 修复——trainer.train(resume_from_checkpoint=args.resume)（原 --resume 未接入）、configs/lora_h002_finetune.yaml 钉 base_model_revision、modal/app.py train 输出目录改读 config（/data/runs/h002-finetune）并加单次尝试门禁（已有最终 checkpoint 且非 resume 拒跑）；⑨ 「显著下降」改「低于同轮盲标基线件数的一半」。tally 自测扩展至 E↔renderable 交叉校验与 BASE_EVAL 哈希绑定，全过。
- 2026-12-04（修正案六，第五轮评审后）：A（P0=1 P1=1 P2=2）、B（P0=0 P1=7 P2=4 P3=2）。处置：① A 类补匹配顺序与等距裁决（gen 笔画长度降序、GT 边一对一、角度差→中点靠近→borderline），C 测宽取整固定（见 rules 3/4；`prompts/h002_rules.md` 为纯净最终规则）；② 终裁路径统一（不一致/borderline → Sato；认图回避 → 第三谱系；第三谱系仍失败 → 整轮 uncertain），删除 manifest 中"两谱系均无法完成由第三谱系兜底"的歧义表述；③ `eval_render.py` 写 gen_status/svg_written 终态并进入 report 行；tally 对 LoRA 臂强制终态完整、adapter_sha256/base revision/data 哈希与冻结值绑定（区分生成失败与产物丢失）；④ 单次尝试门禁——train 首次启动写 `.registered_attempt.json`（早期失败不得从零重开，只能 --resume）；evaluate 每臂一次生成尝试（评分可 --score-only 重算，探索需 allow_rerun=True）；⑤ 锁标→开映射流程落地 `scripts/h002_stitch_labels.py`（输出 locked:true + 源/映射哈希），tally 拒绝未锁标签；⑥ 评分材料纯净版 `prompts/h002_rules.md`（无旧标签/F1/结论），classify 提示词改引该文件；manifest 补 `requirements.txt` 哈希、评分参数不可冻结的声明与原始响应留存约定；⑦ 基线规则时间线如实更正（error-classes.md 首段）——量化细则于重标后追加，初标未按最终细则复核，历史仅为探索，宣判以同轮盲标为准；⑧ P3：prereg_id 加注沿用历史 ID；exclusions 的 E 表述改为"不进 A+C、进守卫与配对计数"；⑨ 自测迁入 `scripts/test_h002_tally.py`（覆盖 N<4、守卫×N<4、终态缺失、非法标签、ID/哈希绑定），随 manifest 冻结。
- 2026-12-04（修正案七，第六轮评审后）：A（P0=1 P1=3 P2=2 P3=1）、B（P0=1 P1=5 P2=3 P3=2）。处置：① **E 链路端到端打通**（B P0：E 件无叠图导致 stitch/tally 必然崩溃）——`h002_make_blind_overlays.py` 输出 `e_parts.json` 侧车；`h002_stitch_labels.py` 机械补 E 标签并拒绝未决 borderline 与未锁定哈希的标签；新增 `scripts/test_h002_pipeline.py` 端到端测试（E 侧车→stitch 50/50→tally success），通过；② A/C 测量残余裁量消解——曲线折线化取样（≤5px）、方向取 ±5px 弦、距离取最小近接距离、C 选对/并列/残缺/分叉规则、borderline 总则（prompts/h002_rules.md 3/4/5）；③ **BASE_RETEST_EVAL 绑定**——tally 改为 6 输入（base 标签、lora 标签、lora report、base 复测 report、heldout、manifest），N_blind 标签绑定同轮 base 复测产物，守卫阈值取自 manifest 绑定的历史报告；④ **受评 adapter 身份链**——train_lora 写 binding.json（adapter 哈希/checkpoint-500/seed/基座/config 哈希），eval_render 强制校验并写入报告，tally 要求 checkpoint-500 且哈希一致；⑤ 评分参数冻结校验（eval_size/tol/ink_threshold/max_new_tokens 与常量一致）；⑥ 评分重试规则固定（首个有效响应；至多 2 次；用尽 → borderline）；第三谱系返回 borderline → 整轮 uncertain；⑦ **生成产物状态表**（正文权威表，含 svg_present 字段）替代三处口径，tally 实现"写出后丢失 → 完整性失败"；⑧ 单次尝试标记写后立即 volume.commit，防抢占丢标记；⑨ 新增 `h002_verify_freeze.py`（注册运行前校验工作区与 manifest 一致）并由 modal train/evaluate 调用；⑩ 冻结前检查单：历史 F1 在冻结评分环境同口径复算并写入 manifest、自测/管线测试、机验、冻结 commit、推送。
- 2026-12-04（修正案八，第七轮评审后）：A（P0=2 P1=1 P2=2）、B（P0=2 P1=4 P2=3 P3=1）。处置：① A 类补**重合预匹配**（≤2px 重合的 gen 笔画先 1:1 占用 GT 边）与交叉拆段规则，C 评分须记录两端间距像素值（rules 3/4；error-classes 同步）；② 状态口径冲突消除——「生成产物状态表」为唯一权威，删除"有明确终态无 SVG 即 E"的旧句（与"写出后丢失 → uncertain"矛盾）；③ **tally 完整性失败不再崩溃**：收集违规并输出 `{"verdict":"uncertain","reason":"completeness"}`（exit 3），实现权威表第 1 行；④ **渲染失败 E 走通盲标管线**：`h002_make_blind_overlays.py` 对 mask 失败 try/except → 写入 e_parts（reason=parse/render failure），stitch 机械补 E；⑤ 盲评隔离写死（全新会话、原始响应逐份留存）、新增 `scripts/h002_merge_classifiers.py`（不一致→borderline、源/合并哈希 meta）、Sato 无法终裁时 24h 时限 → 整轮 uncertain；⑥ 逐件证据链：`cases_index.json`（case→叠图 sha256）公开、stitch 记录其哈希、最终证据包清单化；⑦ 单次尝试标记改为按 adapter 内容哈希命名（不同 adapter 不会互相挡）；eval binding 增加训练数据哈希并在 tally 校验；⑧ `h002_verify_freeze.py` 校验 HEAD == freeze_commit；⑨ 评分模型不可变快照不可得的限制如实登记（以原始响应为唯一复核依据）；⑩ 摘要门槛显示值改为"原始浮点（0.8565 为显示）"。
- 2026-12-04（修正案九，第八轮评审后）：A（P0=2 P1=2 P2=1 P3=1）、B（P0=1 P1=6 P2=3）。处置：① **仪器能力诚实降级 + 校准闸**——明确阈值为栅格图上的视觉判读约定（非机器测量），结论只声称标记件数；新增 case-001…010 双谱系一致率 ≥80% 校准闸，不达标整轮 uncertain（回应 B P0）；② A 类重合预匹配补覆盖阈值（≥80% GT 边长才占位，部分重合按交点拆段，预匹配优先于 A/B）；③ **冻结校验语义修正**——C（prereg commit）/R（receipt+填好的 manifest commit），校验 C 为 HEAD 祖先而非相等；Modal 无 .git 时退化为字段+哈希校验（回应 A P0-2/B P2-2）；④ 训练/评测数据路径补 `/data` Volume 回退（原相对路径在 Modal 读不到冻结数据，B P1-2）；⑤ resume 必须存在注册尝试标记且路径在注册运行目录内，训练结束强制 checkpoint-500 存在（B P1-3）；⑥ 两臂固定同一 GPU（L4）与 dtype，报告记录 device_name/model_dtype，tally 校验一致；base 对照臂加守卫（渲染率 ≥0.980、F1 ≥ 历史−0.005，B P1-5）；⑦ 盲评会话工作区隔离（cwd=盲图目录，无仓库/映射/标签可读，A P1-1）；⑧ 锁标链校验进 tally：两臂 locked_cases/cases_index 哈希一致、可选 --cases-index 文件哈希核验（B P1-6）；⑨ tally 强制每行 svg_present、畸形报告输出 uncertain 记录；⑩ 逐件证据链：封存 mapping 含每件 gen_svg_sha256（A P2-1）；⑪ error-classes 旧第 9 条标为历史口径（A P3-1）；⑫ 评分模型不可变快照不可得维持如实登记（B P2-3）。
- 2026-12-04（修正案十，第九轮评审后）：A（P0=3 P1=2 P2=2）、B（P0=3 P1=5 P2=4 P3=3）。处置：① **校准闸进入权威判定表与 tally**——表新增第 0 行：校准未通过 → uncertain 且**注册终局锁定**；tally 新增 calibration.json 参数（h002_calibrate.py 产出，A/C 存在性一致率 ≥0.8 且有效件=10）；选件改为脚本分层抽取（3 A/C + 2 none、两臂、seed 42，正类覆盖构造保证）；② **改规重开路径封死**——校准失败不得用同批图像/产物再次争取放行，修订须新 prereg_id + 新校准件 + 重新冻结；③ **注册尝试身份链**——modal 生成 attempt_id，train 写入 binding、eval 写入 report，tally 要求两臂 registered=true 且 attempt_id 存在、binding 与 report 一致；探索性（allow_rerun）产物无 registered 身份，tally 拒收；④ A 类候选边补沿线投影重叠 ≥20% 条件；⑤ 映射**技术密封**——Sato 口令（口令本身不落仓库，由 Sato 保管）加密，密文哈希公开，评分期间无人持口令，锁标后解密；⑥ 逐件证据链补盲评 PNG 原件（或重建产物+环境）与端点返回模型标识归档；⑦ 训练 save_steps=100 供 resume，唯一受评仍为 checkpoint-500；评测"续跑"定义为同一 attempt_id 下复用/续生成，评分可 --score-only 重算；⑧ 状态组合严格白名单校验（非法组合 → uncertain）。
- 2026-12-04（修正案十一，第十轮评审后）：A（P0=1 P1=3 P2=2 P3=1）、B（P0=4 P1=3 P2=4 P3=2）。处置：① **训练 attempt 与评测 attempt 解耦**——report 增 `training_attempt_id`（读自 binding），tally 校验它与 binding 一致，不再要求两个 attempt 相等（原实现使合法注册运行必然失败）；② **Dataset 使用解析后的 data_path**（原用相对路径，Modal 上必失败）；③ **校准闸增加正类召回**（≥4/6，两侧都标出 A/C 才算命中；E 记未命中）且有效件 ≥8，防止"两边都标 none"骗过；④ **treatment 配置身份闭环**——modal 仅接受冻结 config 文件名，tally 校验 binding 的 config_sha256/seed=42/step=500/base revision；⑤ 校准时序统一为"锁标后用同一份合并标签计算"，消除两套执行顺序；⑥ mapping 哈希两臂互核、cases_index 参数改为必需；⑦ save_steps 双值矛盾修正（100 仅供续跑，500 唯一受评）；⑧ 盲法隔离如实登记为程序性而非技术强制（无服务端沙箱）；⑨ 终局锁定写入 tally 输出（registration_terminal）并随裁决归档；⑩ 摘要与 tally 输入数（7 项+index）同步。
- 2026-12-04（修正案十二，第十一轮评审后）：A（P0=3 P1=2 P2=2 P3=1）、B（P0=3 P1=1 P2=5 P3=1）。处置：① **校准重新设计**——阳性必须与干预无关：只用 base 臂历史产物，6 个已知 A/C + 4 个 none；唯一通过式 有效件=10 且 灵敏度≥4/6 且 特异度≥3/4；删除"一致率/≥8 有效件"旧口径（消除三套公式）；② **校准用两份独立原始响应**（不读合并标签），终裁标签只用于主计数；③ **锁标链文件可核验**——新增 `h002_export_run_manifest.py`，tally 校验 cases/mapping/cases_index 哈希与 locked 标签记录一致；④ **唯一注册尝试身份**——运行清单列出 train/eval attempt_id，tally 要求两臂与 binding 的 attempt 均在清单且 registered；探索性产物无清单身份即拒收；⑤ 冻结与密封顺序修正（先 C/R 冻结推送，再运行、再密封）；⑥ 续跑点与设备：从同一 attempt 最近完整 checkpoint 续跑（save_steps=100），训练换 A100 须在 binding 记录，评测固定 L4；⑦ 校准证据链（选件清单、两谱系原始响应、calibration.json、run_manifest）入最终证据包；⑧ 盲法隔离维持程序性并如实登记（无服务端沙箱）。
- 2026-12-04（修正案十三，第十二轮评审后）：A（P0=2 P1=3 P2=2）、B（P0=2 P1=2 P2=4 P3=1）。处置：① **校准真值重建**——弃用历史标签（旧规则产物、未经最终细则复核），改为**合成校准集**：3 A（加独立对角线）+3 C（矩形收窄成梯形）+4 none（gen=GT），程序构造、真值与干预无关，`h002_make_calibration_set.py` 生成（含 cairosvg 三联图），truth 由 Sato 持有；② **校准先于完整性**——tally 第 0 行前置执行，校准失败/缺失即终局 uncertain，完整性失败不得重开注册；③ **运行清单绑定校准与报告哈希**——export 记录 calibration/lora_eval/base_eval 哈希，tally 逐项核对；④ 校准件匿名索引与 truth 分离，评分者不可见真值；⑤ A/C 规则优先级消歧（C 宽比 ≥1.2 优先于"抖动不构成"；A 部分重合拆段后剩余无候选即 A）；⑥ `--score-only` 恢复用 `--from-report` 继承设备/attempt 身份（不再因设备字段为空被判 uncertain）；⑦ 设备强制 L4 与 bf16；⑧ 文档口径同步（manifest 校准阈值、hypothesis 输入数、脚本 docstring）。
- 2026-12-04（修正案十四，第十三轮评审后）：A（P0=3 P1=2 P2=3）、B（P0=5 P1=6 P2=5 P3=2）。处置：① 校准节标题与正文统一（唯一输入=独立原始响应+truth.json），删除"锁定的合并标签"旧口径；② **tally 不再信任自报 passed**——从原始 A/B 响应与 truth.json 重算灵敏度/特异度；并校验锁定标签 == merge(rawA,rawB)（非 E 件），标签可追溯至原始响应；③ **合成 C 校准件修正**为不平行长边（远端宽 60 vs 近端 40，比 1.5），符合自身规则；④ **校准→运行清单→tally 顺序固定**（清单可绑定 calibration 哈希）；⑤ **冻结检查单去环**：先 C/R 提交推送 → 启动运行 → 评分前密封映射；⑥ 探索性评测标记 registered=false，export 按标记写入，tally 只认 registered=true 的 attempt；⑦ 运行清单哈希绑定 calibration/两臂报告。
- 2026-12-04（修正案十五，第十四轮评审后）：A（P0=2 P1=2 P2=3 P3=1）、B（P0=0 P1=2 P2=3 P3=1）。处置：① **终裁记录纳入裁决**——`adjudications.json`（case_id/tags/adjudicator=third-lineage/note）；tally 对 raw 分歧件要求第三谱系终裁且锁定标签等于终裁记录，杜绝"合法终裁与合并校验互斥"；② **锁标承诺**——`h002_commit_labels.py` 在解密映射前写出两臂标签/cases/index 哈希承诺，tally 校验承诺与标签文件、运行清单一致；③ **Sato 退出逐件终裁**，只持有口令与签署，避免锁标前接触臂别；④ 合成校准补 2 个边界负例（8px 位移、宽比 1.15 轻微收窄，应为 B），特异度分母改为 4 个非 A/C 件；⑤ 冻结检查单顺序重排为 提交→推送→运行→评分前密封，消除循环。
- 2026-12-04（修正案十六，第十五轮评审后）：A（P0=2 P1=2 P2=2）、B（P0=0 P1=3 P2=3 P3=2）。处置：① **A 类占用规则消歧**——只有覆盖 ≥80% GT 边长的笔画才占用；不足 80% 拆段仅用于逐段 A/B 判定、不占位；② **承诺时序闭合**——解密前承诺匿名合并标签 + cases_index + 映射密文哈希；解密后由 cases+mapping 机械分臂，tally 校验分臂结果与 locked 标签一致；③ **终裁职责全局统一**——正文、frontmatter、manifest、error-classes 一律"第三谱系终裁，Sato 不参与逐件裁决"；④ 校准新增**两谱系一致率 ≥8/10** 条件（与灵敏度/特异度/有效件并列）；⑤ base 对照臂容差改为**零**（不低于冻结基线原始值，0.005 无依据）；⑥ 运行清单绑定 commitment 哈希。
- 2026-12-04（修正案十七，第十六轮评审后，按轮次预算规则收尾）：A（P0=2 P1=2 P2=2）、B（P0=0 P1=6 P2=3 P3=3）。处置：① 校准三处口径统一（判定表/校准节/manifest 均含一致率 ≥8/10）；② **首次冻结清单绑定**——`freeze_receipt_commit`(R)+`first_manifest_sha256`，`h002_verify_freeze.py` 校验 R 的 manifest 摘要与当前一致，运行时以 `H002_MANIFEST_SHA` 传入；③ 校准近阈值负例几何修正（46/40=1.15，应为 B）并复核 A/C 例；④ **commitment 强制**且校验映射密文哈希；run_manifest 绑定 raw A/B、truth、密文、commitment；⑤ `N_blind` 合理性守卫 |N−13|>3 → uncertain；⑥ 重试上限固定（每 case 每谱系 ≤3 次调用）；⑦ 全文清除 Sato 逐件终裁残留；⑧ 其余 P2/P3 按 `research/h002-pilot-5k/review/waivers-20261204.md` 逐条登记，Sato 签署放行。

## 判定表与解盲时序（唯一权威，hypothesis 与 tally 脚本以此为准）

判定表（严格按序，首个命中即定）：

| 序 | 条件 | 判决 |
|---|---|---|
| 0 | 校准闸未通过（`scripts/h002_calibrate.py`：10 个**合成**校准件中 有效件 <10，或灵敏度 <4/6，或特异度 <3/4，或两谱系一致率 <8/10——唯一公式；校准在代码中先于完整性检查，失败即终局） | **uncertain 且注册终局锁定**（改规则须新开注册，见校准节） |
| 1 | 两臂 ID ≠ 冻结 heldout 50 清单；逐件状态不符「生成产物状态表」；E↔renderable 不符；manifest 哈希不符；中断无法恢复 | uncertain |
| 2 | LoRA 臂可渲染率 <0.980 或全 50 记 0 F1 < 冻结基线原始浮点值 | **failure（无论 N_blind，交集在此定死）** |
| 2b | **base 对照臂**可渲染率 <0.980 或全 50 记 0 F1 < 冻结基线原始浮点（零容差） | failure（对照退化，N_blind 不可信） |
| 3 | N_blind <4 | uncertain |
| 4 | L ≤ ⌈N_blind/2⌉−1 | success |
| 5 | L ≥ N_blind | failure |
| 6 | 其余 | uncertain |

### 生成产物状态表（唯一权威；eval_render 写入、tally 校验）

| generation.json | gen_status | svg_written | SVG 文件在场 | 状态与处置 |
|---|---|---|---|---|
| 无 | — | — | — | **产物丢失/未执行 → 整轮 uncertain（完整性失败）** |
| 有 | 缺失 | 缺失 | — | **旧格式/状态不可辨 → 整轮 uncertain** |
| 有 | empty | false | 无 | 已执行但生成失败 → 该件记 E |
| 有 | ok | true | 有 | 已执行；SVG 可渲染 → 正常参与评分 |
| 有 | ok | true | 有 | 已执行；SVG 解析/渲染失败 → 该件记 E |
| 有 | ok | true | **无** | **写出后丢失 → 整轮 uncertain（完整性失败，不得记 E）** |

E 件不进 A+C，但进入可渲染率守卫；基线 A/C 件在 LoRA 臂为 E 时计入 L（配对保守规则）。

### 仪器可靠性校准闸（锁标后计算；唯一输入=两份独立原始响应 + truth.json）

- 校准集由 `scripts/h002_make_calibration_set.py` **程序构造**（与历史标签、本次运行产物都无关）：3 个 A 正例（矩形上加一条独立对角线）、3 个 C 正例（矩形改成远端收窄的梯形，宽比约 1.5）、**2 个边界负例（整体位移 8px；宽比约 1.15 的轻微收窄——按规则均应为 B，不得标 A/C）**、2 个 none（gen 与 GT 完全相同）；用与主实验相同的 cairosvg 管线渲染三联图，case 编号匿名。- `truth.json`（case→真值）由 Sato 持有、评分者不可见；`cases_index.json`（case→叠图哈希）公开。
- 计分（`scripts/h002_calibrate.py`，输入两份**独立原始响应**与 truth.json）：正类灵敏度 = 6 个 A/C 件中**两谱系都标出 A/C** 的件数/6；特异度 = 4 个非 A/C 件（2 边界负例 + 2 none）中**两谱系都不标 A/C** 的件数/4；有效件 = 两谱系输出均有效且非 E/borderline 的件数。
- **唯一通过式**：有效件 = 10 **且** 灵敏度 ≥4/6 **且** 特异度 ≥3/4 **且** 两谱系 A/C 存在性一致 ≥8/10（tally 先于一切完整性检查执行；失败 → 终局 uncertain）。
- 两谱系各独立分类；**A/C 存在性一致率 = 一致件数 / 10**。
- 上述四条即通过条件（无第二套口径）：有效件=10、灵敏度≥4/6、特异度≥3/4、一致率≥8/10。**未通过** → 本轮注册**终局为 uncertain（永久记录，不得用同批图像/产物再次争取放行）**；修订仪器须新开 prereg_id 的新注册，重新选择校准件（不得复用本次 10 件），并重新冻结。校准在锁标后由 `h002_calibrate.py` 以两份独立原始响应计算（不另行重标、不因校准结果改标签）；主计数用合并终裁标签。
- 声明：10px/10°/1.2 等阈值是 **512px 栅格图上的视觉判读约定，不是机器测量**；结论仅声称「A/C 标记件数」，不声称客观几何错误率。可靠性由双谱系一致率 + 校准闸证明，而非由数值阈值假装自动判定。

解盲时序（操作者与可见材料逐步登记）：

1. Claude 用 `h002_make_blind_overlays.py` 生成匿名混盲叠图；mapping 立即用 Sato 口令加密（见检查单第 5 条），密文哈希公开，任何人（含 Claude）评分期间不持有口令。
2. 谱系 A（codex/gpt-6.2-sol）与谱系 B（opencode/step-5）各按 `prompts/h002_classify.md` + 冻结规则独立分类，仅见匿名叠图。**隔离**：分类会话在仅含盲图目录的隔离工作区运行（cwd=盲图目录，无可读的仓库/映射/标签/报告；codex exec -s read-only -C 盲图目录；opencode run --standalone --archived），两谱系互不可见，逐份原始响应留存并登记哈希。**重试规则固定**：首个有效响应即采用；无效/缺失则重试，**每个 case 每条谱系总计至多 3 次调用（首调 + 2 次重试）**；用尽仍无效 → 该件 borderline。不得因偏好提前停止或增加重试。
2.5 用 `scripts/h002_merge_classifiers.py` 合并两份输出：一致即采用；不一致或任一方 borderline → 该件 borderline，源文件与合并文件哈希记入 meta。
3. 不一致件与 borderline 件交**第三谱系**（opencode/deepseek/deepseek-v4-pro，同提示词）终裁：仅见该件匿名叠图与双方理由；逐件写入 `adjudications.json`（case_id、tags、adjudicator="third-lineage"、note）。**Sato 不参与逐件终裁**（只持有解密口令与签署结论），避免锁标前接触臂别。第三谱系无法完成或返回 borderline → 该件保持 borderline → 整轮 uncertain（不做兜底裁决）。
4. **锁定匿名逐件标签**（此时只有 case-id + 标签，无臂别）；运行 `h002_commit_labels.py` 写出解盲前**标签承诺** `commitment.json`（匿名合并标签 cases、cases_index、**映射密文**的哈希），在解密映射之前完成；解密后用承诺中的匿名标签与映射机械分臂，tally 校验分臂结果；同时锁定 `cases_index.json` 哈希（逐件证据链的公开半边）。
5. Sato 解密映射；Claude 依次运行 `h002_calibrate.py`（校准闸，读独立 A/B 原始响应与 truth.json）→ `h002_export_run_manifest.py`（运行清单：attempt 记录 + cases/mapping/index/calibration/两臂报告/commitment 哈希）→ `h002_tally.py`（8 项输入：两臂 locked 标签、两臂 eval_report、heldout、manifest、calibration.json、run_manifest.json；校准未过即 uncertain）。
6. 锁数（N_blind、L、verdict）并写结论；此时才允许公开逐件臂别归属。
7. 探索性分析（逐件分布、A→F 转化、B/D/E/F 变化）只在 verdict 锁定之后进行。
8. **最终证据包**（随结论归档）：盲评 PNG 原件（或可重建它们的原始产物+环境）、cases_index.json（含 PNG 与密文哈希）、两份 locked 标签（含 cases_index_sha256）、两臂 eval_report（含 gen_status/svg_present/adapter 身份/attempt_id）、adapter binding（含 attempt_id）、解密后的 mapping、原始评分响应（含端点返回的模型标识，若有）与终裁记录、manifest——可从一个匿名 case 追溯到送评图、同臂评分报告与锁定标签。

生成失败与 SVG 丢失的区分**唯一以「生成产物状态表」为准**（`gen_status`/`svg_written`/`svg_present` 组合）：状态无法辨明或缺 `svg_present` → 整轮 uncertain；写出后丢失 → 整轮 uncertain，不得记 E。

## 冻结前检查单（全部完成才允许冻结；顺序固定）

1. **历史 F1 同口径复算**：在冻结评分环境（Modal CPU 容器，cairosvg 官方管线）用 Volume 上满 50 张基线生成产物 `runs/h002-baseline/base-for6faoe/gen` 执行 `eval_render.py --adapter base --score-only`，复算全 50 记 0 原始浮点值；必须与冻结报告 `runs/h002-baseline-full50/eval_report.json` 的原始值**完全一致**，否则停止冻结并排查仪器差异。结果（复算值 + 命令 + 时间）写入 `freeze-manifest.json` 的 `baseline_eval.recomputed`。
2. **自测与管线测试**：`python3 scripts/test_h002_tally.py` 与 `python3 scripts/test_h002_pipeline.py` 全过（含 E 链路、边界拒绝）。
3. **机验**：`check_prereg.py check` 通过（格式闸）。
4. **冻结 commit C**：`prereg.md` 单独一个 commit。
5. **receipt commit R 与冻结 tag**：`check_prereg.py receipt` 出 receipt（Sato 签名），与已填 `freeze_commit=C` 的 manifest 一起提交为 R；在 R 上打 annotated tag `h002-freeze`，message 写 `manifest-sha256: <R 中 manifest 文件哈希>` 并推送该 tag。`h002_verify_freeze.py` 校验：C 与 tag 均为 HEAD 祖先、tag message 中的 manifest 哈希 == 当前 manifest 哈希、工作区文件哈希与 manifest 一致。Modal 镜像无 `.git` 时，启动命令经 `H002_MANIFEST_SHA` 传入同一哈希并校验。
6. **推送**：C 与 R push 到远端（本地 git 不提供不可抵赖性，见 limitations）。
7. **启动注册运行**：推送通过后才启动；运行生成盲图后进入第 8 条。
8. **映射密封（评分前）**：mapping 用 Sato 的口令加密（`openssl enc -aes-256-cbc -pbkdf2`），密文哈希记入 cases_index 元数据并公开；评分期间无人解密，锁标并写出 commitment 后才由 Sato 解密。

## 已知局限

- 本地 git 只提供版本留痕，**不提供不可抵赖性**（amend / rebase / 删 ref 都能重写历史）。
- 其余局限见 frontmatter `limitations`。
