---
prereg_id: 20261208-adaptive-bestofn
hypothesis: "在 confirm 36 张 fresh 单视图机械工程图上，以 vLLM 0.33.0 实现的自适应早停 Best-of-N（同一张图先发一个 n=4 采样请求；若 4 个候选的输入图一致性 selector 最大值 >= tau 则停止并选该候选；否则再发一个 n=4 请求补到 8 个；贪心 base 仅在候选全部不可用时懒生成；tau 由 pilot 24 用同一 vLLM 实现按本文件规则标定后冻结）能达到 selection 线条 F1 均值 >= 0.960、严重退化（selected 比同实现贪心 base 低 >0.10）0/36；且组合部署（vLLM 早停）相对当前 HF 串行 N=8 部署（1 次贪心 base 加 8 次采样）在 pilot 24 上的平均单图 GPU-seconds 下降 >= 40%。"
foreknowledge:
  human: 7
  ai: 7
  cutoff: ""
  note: "未用时间切分。AI 已读过历史 pilot 24 与 confirm 36 的候选报告（含每候选 selector 与 F1）、历史多 tau 早停模拟、部署脚本与官方 vLLM README；规则设计与 tau 网格受过这些前见影响。tau 的数值选择只使用本次 vLLM pilot 新采样数据；confirm 集本身在历史 Best-of-N 评估中已被看过结果，本次 Gate 为新采样但不是盲集。"
design: "数据：pilot 24 来自 _tmp/20261206-bestofn/fresh24.jsonl（sha256 bbf725bbe71f8b6728fc981bac6d14a88dea771fea2294cfa606fcf4b05d0984，part 列表 sha256 72d6859c1589694ed0db702284cdae4965d4e83309399e0d7a5253952ac13e4e）；confirm 36 来自 _tmp/20261206-confirm36/confirm36.jsonl（sha256 163e8064ae4bede31d514b41eddaf2f1945eb981741ec3b39525dcb27dcd97f8，part 列表 sha256 7867382e796b6d5c48be4b311aa744749b3ff439a41ad9d7bf1da7634999c6ca）。GT 为目标 SVG 在 512px 的渲染掩码，F1 用 eval_render.line_f1（INK=200、TOL=2.0）。部署实现：vLLM 0.33.0、torch 2.14.0、nvidia-cudnn-cu13 9.24.0.43，HF revision b639846504cd82058351bd2db65da17c4a848b6c，官方 deepseek_ocr 处理器 patch 为 BASE_SIZE=IMAGE_SIZE=2048、CROP_MODE=False，服务端 --max-num-seqs 8、--max-model-len 32768、--gpu-memory-utilization 0.8、prefix caching 开启、VLLM_USE_FLASHINFER_SAMPLER=0。标定数据：在 pilot 24 上跑 vLLM base 模式，每图先发 n=4 请求（seed 42，槽位 0..3），再发 n=4 请求（seed 47，槽位 4..7），最后发 1 次贪心 base 仅用于 base_f1 与严重退化参照；候选池与正式 early 策略完全同序；记录每候选 selector、F1 与请求墙钟。用 scripts/h004_early_stop.py calibrate 按规则选最低 tau，规则为：(a) pilot 24 件均值 F1 >= 同报告 N=8 selection 均值减 0.005；(b) 严重退化 0/24；(c) 停 4 比例 >= 0.50；网格 0.900 到 0.990 步长 0.005。pilot 报告必须恰好 24 个唯一 part、每 part 恰好 8 个唯一槽位 0..7、所有 selector 与 F1 有限；任何结构问题判 uncertain；无 tau 满足判 failure。本轮验证的对象是 vLLM early harness 策略，不是生产部署命令；生产部署封装另立 follow-up。质量 Gate：在 confirm 36 上用 vLLM early 模式（tau 冻结值），先完成选图（n=4，必要时补 n=4），再发 1 次贪心请求作为严重退化参照（时间单列，不影响选图缓存状态）；候选渲染后与 GT 算 F1；均值 >= 0.960 且严重退化 0/36。成本 Gate：pilot 24 上，基线为当前 HF 串行 N=8 部署（torch 2.6 与 transformers 4.46.3、同 revision、同 2048 pad 输入、1 次 base 加 8 次采样），处理臂为 vLLM early（tau 冻结值，n=4 到按需 n=4，base 仅懒兜底）；两臂同一批 24 图、同一 revision、同一 selector；GPU 秒口径为单卡模型生成调用墙钟之和（HF 用 run_one 的未舍入 seconds，vLLM 用每次请求的客户端墙钟），不含预处理、selector 渲染、容器启动与模型加载；下降 = 1 减 处理臂均值除以基线均值，要求 >= 0.40。后端不同（基线为当前部署，处理臂为新部署），结论明确为组合部署降本，不把 40% 全部归因于早停。归因分析（探索性、待测）：同后端 vLLM N=8 与 vLLM early 的差值；在冻结的同后端对照完成前不作主要归因声明。仪器准入：vLLM smoke 的 on 与 off 结果哈希绑定进 manifest，Gate 要求两者 judgement.pass；若 smoke 不通过则本预注册作废重写。冻结顺序：Sato 先填 foreknowledge.human；格式闸通过后本文件单独 commit；在 commit 之后重跑 pilot vLLM base 作为正式标定（此前的 v2 标定只作预冻结探索，不进入 manifest），按规则得到 tau；生成 freeze-manifest.json（绑定 prereg commit、脚本、JSONL、输入图、revision、tau、calibration、pilot rows 与 report、smoke 结果与命令）；Sato 签 receipt（绑定 prereg 哈希、commit 与 manifest 哈希）；之后才跑质量与成本 Gate。Gate 强制校验 receipt、commit、manifest 哈希与全部输入证据。"
instrument:
  needs: "Modal L4（单卡 24GB）；Modal Volume 模型缓存；vLLM 0.33.0 镜像（官方 patch）；pilot 24 与 confirm 36 的输入 PNG（Volume）与 JSONL 目标 SVG；scripts/h004_early_stop.py、scripts/h004_cost_bench.py、scripts/h004_gate.py、modal/h004_cost.py、modal/h004_vllm_cost.py。"
  have: "vLLM smoke 已通过：n=4 批请求 6.2 到 6.8 秒、补采 n=4 4.1 到 4.5 秒、n=8 5.4 到 6.5 秒、换图 n=4 2.0 秒，全部 4 或 8 个输出可渲染且 selector 1.0；HF 串行 N=8 单图 2026-12-07 实测约 166 秒（1 base 加 8 采样）。缺口：vLLM 未报告 cached_tokens，prefix caching 的额外收益无法用缓存字段证明；vLLM processor patch 只核对常量，未做像素级与 token 级等价校验。"
  swappable: "换得了——L4 若 OOM 可换 A100-40GB（同代码路径、费用更高），但属换仪器，两臂必须整套同平台重测；也可退到 ModelScope 免费 GPU，但 GPU 秒基线不可跨平台拼接。"
variables:
  manipulated: ["早停阈值 tau（pilot vLLM 新数据标定并冻结后唯一值）", "每图实际生成的候选数（4 或 8）", "部署后端（成本 Gate 的基线 HF 串行与处理臂 vLLM）"]
  measured: ["confirm 36 的 selection line_f1 均值", "confirm 36 严重退化件数", "pilot 24 两臂平均单图 GPU-seconds 与下降比例", "每图生成候选数与停 4 比例", "选中候选 selector", "运行完整性（parts 数、输入哈希、revision、脚本哈希）"]
sample_size: "24（pilot 标定与成本）加 36（confirm 质量）"
sample_size_rationale: "沿用已冻结的 pilot 24 与 confirm 36；Gate 是固定部署判据，不做功效计算。pilot 24 用于标定 tau 与成本两臂，confirm 36 只做一次质量 Gate。"
stopping_rule: "无新采样过程。标定一次；质量 Gate 一次；成本两臂各一次；单图每策略只跑一次，不重复调参。各臂 summary 必须记录 complete 与预期 parts 数。Modal 总花费上限 3 美元，预算分配约为：HF 串行基线 pilot 24 约 0.9 美元，vLLM 标定与成本臂约 0.1 美元，confirm 质量臂约 0.1 美元，smoke 约 0.1 美元，总计约 1.2 美元。每臂 wrapper 设 max_minutes 并在 summary 记录 complete；达到上限、超时或摘要标记不完整即停，未完成部分按 verdict_rules.uncertain 记，不叙述为 success。"
blinding: "非盲：AI 已看过历史 confirm 结果与多 tau 模拟（见 foreknowledge）。本次质量 Gate 是 confirm 36 上的新采样，但 confirm 集本身已见；tau 的数值选择只使用 pilot 24 的 vLLM 新数据，confirm 只执行一次冻结 tau，不输出其他 tau 的 Gate 结果。"
models: "质量与早停臂：baidu/Unlimited-SVG，HF revision b639846504cd82058351bd2db65da17c4a848b6c，vLLM 0.33.0 加 torch 2.14.0，官方 deepseek_ocr 处理器 patch，prefix caching 开启，max-num-seqs 8。成本基线：同一 revision，HF transformers 4.46.3 加 torch 2.6.0 的串行路径（当前部署）。两臂不混同模型快照。"
inference_criteria: "质量 Gate：confirm 36 的 vLLM early selection line_f1 均值 >= 0.960 且严重退化 0/36。成本 Gate：pilot 24 上 vLLM early 平均单卡 GPU-seconds <= HF 串行 N=8 基线的 0.60 倍。标定 Gate：pilot vLLM 报告按冻结规则产出唯一 tau。完整性 Gate：freeze-manifest 中的脚本、JSONL、parts 列表、输入图、revision、tau 与运行结果逐项一致；Gate 从逐行 rows 重算均值、严重退化与两臂成本，并与 summary 交叉核对，不一致判 uncertain。单次判决，不做其他 tau 的事后选优，不做多重比较。"
exclusions: "不适用：pilot 24 与 confirm 36 全件保留；缺图或候选缺失按 missing_data 规则计入完整性，不静默跳过。"
missing_data: "任一臂的 parts 少于冻结清单、或同一 part 的输入图 sha256 与 manifest 不符、或候选槽位不唯一、或 selector 与 F1 非有限，计入完整性问题；任何完整性缺失判 uncertain。单件基础设施中断允许按固定粒度重试一次；仍失败判 uncertain。已完成的逐图行保留，缺失部分不进入均值。"
exploratory: "历史 confirm 36 的离线早停重放（仅作探索，不进入 Gate）；vLLM N=8 与 vLLM early 的归因差值；HF 串行 early 与 HF N=8 的差值（若预算允许）；vLLM prefix caching 开关的请求耗时对比（smoke 已做）；混合温度消融本轮不做。"
verdict_rules:
  success: "完整性校验全部通过（manifest、receipt、数据文件、输入图、逐行身份、smoke），标定复算产出唯一 tau 且与 manifest 一致，confirm 36 质量 Gate 通过（selection line_f1 均值 >= 0.960 且严重退化 0/36），且 pilot 24 成本 Gate 通过（vLLM early 平均单图 GPU-seconds 相对 HF 串行 N=8 基线下降 >= 40%）。"
  failure: "标定复算或 calibration 文件为 failure_no_tau；或质量数据完整且明确不达标（均值 < 0.960 或严重退化 >= 1/36）；或质量通过后成本数据完整且明确不达标（下降 < 40%）。质量失败优先于成本未完成，判 failure。"
  uncertain: "判决按冻结与标定、质量、成本的阶段顺序执行：无 tau 或质量数据完整且明确失败时直接判 failure，不要求下游产物存在；标定复算与 manifest 冲突、必要证据缺失或畸形、运行未完成、超时或预算耗尽判 uncertain。其余一切未落入 success 或 failure 的情形一律判 uncertain。"
limitations:
  - "本地 git 只提供版本留痕，不提供不可抵赖性（amend、rebase、删 ref 都能重写历史）。"
  - "威胁模型：运行者与数据生产者可信。Gate 校验结构、哈希与可复算性，防错误、缺件与事后改判据，不构成防恶意篡改的安全边界。运行凭证与 nonce、逐件 target SVG 哈希、跨臂实时预算账本、smoke code hash、请求取消确认未实现，登记为限制。"

  - "非盲：AI 已看过历史 confirm 结果与多 tau 模拟（foreknowledge.ai=7）；confirm 集本身在历史评估中已被看过，本次 Gate 是新采样但不是盲集，结论是验证性复算而非独立确认。"
  - "质量与早停臂用 vLLM 批处理，成本基线用当前 HF 串行部署；40% 降本结论是组合部署效应，不全部归因于早停。同后端归因差值只作探索性报告。"
  - "vLLM 未报告 cached_tokens；on/off 两次请求耗时差异小，prefix caching 的额外收益未获证实；降本来源待同后端对照，当前不作主要归因。"
  - "HF 的 90 秒是解码步软截止，不能中断长 prefill；vLLM 用请求级 120 秒超时；两臂超时语义不同，超时按策略成本与完整性规则处理。"
  - "质量与成本使用不同图集（confirm 36 与 pilot 24），这是 Gate 设计；结论不外推到其他视图或真实机加工图纸。"
  - "vLLM 的 processor patch 只核对常量，未做像素级与 token 级等价校验；单图 selector 1.0 只能间接说明输入可用。"
  - "成本计时为单次运行，受容器启动、模型加载与 GPU 共享影响；两臂同平台同批图对比，但仍不做统计检验。"
  - "0/36 严重退化只约束这 36 件的观测，零事件的单侧 95% 精确上界约 8%。"
  - "Modal 花费上限 3 美元；超出即停，未完成部分按 uncertain 记。"
---

# 预注册正文

## 判据怎么来的

判据来自 issue #16 的 Gate：confirm 集 `line_f1 >= 0.960`、严重退化 0/36、平均单图 GPU-seconds 下降 >= 40%。

2026-12-08 第 1 轮双谱系评审（GPT 系与 StepFun 系）均 FAIL，核心问题是：原方案的质量 Gate 使用历史 confirm 36 的离线候选（ModelScope master、输入直接 resize、未 pin revision），而部署实现是 HF/vLLM、输入 pad、固定 revision；两者不同源，不能推出同一部署策略同时保质与降本。Sato 当日拍板改为「部署一致新采样」：质量与早停臂在 vLLM 实测，成本基线用当前 HF 串行部署实测，结论明确为组合部署降本。

因此本版把历史 confirm 离线重放降为探索项，不再作为 Gate。质量 Gate 在 confirm 36 上重新采样一次（tau 由 pilot 新数据冻结），成本 Gate 在 pilot 24 上以 HF 串行 N=8 为基线、vLLM early 为处理臂。两臂同一批图、同一 revision、同一 selector 和输入预处理；后端差异是部署替换的真实差异，报告中单列归因。

vLLM 的可行性已由 2026-12-08 smoke 证实：单图 n=4 约 6 到 7 秒、补采 n=4 约 4 秒、n=8 约 5 到 7 秒，全部输出可渲染，selector 达到 1.0；换图请求也正常。官方服务端默认关闭 prefix caching 和限制 max-num-seqs=1，本次按任务 2 的要求显式开启 max-num-seqs=8 并启用 prefix caching；flashinfer 采样内核 JIT 在 Modal 镜像中失败，已用 VLLM_USE_FLASHINFER_SAMPLER=0 回退到默认采样器。cached_tokens 未由该版本服务端报告，缓存收益只能从请求耗时侧观察，且在 smoke 中差异不显著。

## 第 2 轮修订（2026-12-08）

- P0-1（标定序列与正式策略不一致）：pilot 标定改为每图两个独立 n=4 请求（seed 42 槽位 0..3，seed 47 槽位 4..7）加 1 次贪心 base，候选池与正式 early 完全同序；pre-4 切片不再使用。
- P0-2/P0-5（Gate 静默接受不一致证据）：`h004_gate.py` 从逐行 rows 重算均值、严重退化与两臂成本，拒绝重复 part、非有限值、缺槽和 tau/revision 不符，并与 summary 交叉核对。
- P0-3（tau 未绑定源报告）：freeze-manifest 保存源报告路径与哈希；Gate 从 frozen pilot rows 用冻结规则复算 tau，与 calibration 文件和 manifest 比对。
- P0-4（冻结顺序与 receipt）：改为 Sato 先填 human → 格式闸 → prereg 单独 commit → pilot 标定 → manifest（含 prereg commit、smoke 结果）→ Sato 签 receipt → Gate；Gate 强制校验 receipt、commit 祖先与 manifest 哈希。
- P0-6（无 tau 分支）：manifest 允许封存 failure_no_tau；Gate 在完整性校验后先判 failure。
- P1（vLLM 请求/计时/预算/smoke）：逐批校验 choice.index 全集；关闭 SDK 自动重试并固定一次重试；fallback base 只计一次；smoke on/off 逐请求判据并绑定哈希；预算分配与 complete 标记写入 prereg 与 summary。

## 第 3 轮修订（2026-12-08）

- 验证对象收缩：本轮只验证 vLLM early harness 策略；`deploy_bestofn.py --early-stop` 的 HF 入口不作为 Gate 实现，生产部署封装另立 follow-up，不声称生产命令已验证。
- 冻结顺序：Sato 填 human → 格式闸 → prereg 单独 commit → commit 后重跑 pilot 正式标定（v2 登记为预冻结探索）→ calibration → manifest（绑定 commit、pilot rows/report/summary、smoke）→ receipt → Gate。
- Gate：按阶段读取与判决；无 tau 或质量完整失败优先判 failure；完整性缺失判 uncertain；从原生请求轨迹重算 selected、severe、gpu_seconds，并校验 pilot 的 4@42、4@47、1@42 结构与 code/revision 哈希。
- 归因：删除“降本主要来自批采样”，改为待同后端对照。

## 修订记录（第 1 轮评审）

- P0-1（质量与部署不同源）：质量 Gate 改为 confirm 36 上 vLLM 新采样，历史重放降为探索。
- P0-2（vLLM 候选序列不等价）：早停策略改定义为 vLLM 请求级 n=4 批次，候选按返回 index 标识，不再声称与 HF 的 seed 43 到 50 逐候选对应。
- P0-3（成本混入后端效应）：成本 Gate 明确为组合部署降本；同后端归因差值单列探索。
- P0-4（tau 未唯一冻结）：标定报告哈希与 tau 写入 freeze-manifest，calibrate 强制校验报告哈希。
- P0-5（三档不互斥）：新增 scripts/h004_gate.py 作为机械终判器，按完整性、标定、质量、成本的固定顺序输出三档。
- P1（冻结链、超时、缺件、预算、base 兜底、审计证据）：分别由 freeze-manifest、完整性规则、预算上限、deploy_bestofn 的 base 可渲染校验、report 的 provenance 处理；P2/P3 登记于 review/response-20261208.md。

## 已知局限

- 本地 git 不提供不可抵赖性。
- 非盲：AI 已看过历史 confirm 结果与多 tau 模拟；confirm 集本身已见。
- 质量/早停用 vLLM，成本基线用当前 HF 串行部署；结论是组合部署降本。
- vLLM 的 prefix caching 额外收益未获证实，降本来源待同后端对照，当前不作主要归因。
- 两臂超时语义不同；单次运行；0/36 的置信上界约 8%。
- vLLM processor patch 未做像素级等价校验。
- 威胁模型为可信运行者；Gate 只做结构、哈希与复算校验，不防恶意篡改。
- 预算上限 3 美元。
