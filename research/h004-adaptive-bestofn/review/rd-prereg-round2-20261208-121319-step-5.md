FAIL（P0=6，P1=6，P2=2，P3=0）

## P0

1. **标定使用的候选序列不是正式早停序列**
   - 位置：`research/h004-adaptive-bestofn/prereg.md:9`；`scripts/h004_early_stop.py:94-113,132-140,161-213`；`modal/h004_vllm_cost.py:289-313`；`runs/h004-bestofn/h004-gate/vllm_smoke_on.json:16-39,90-113`；`vllm_smoke_off.json:17-37,81-104`
   - 问题：标定把 base 模式单次 `n=8` 请求的前 4 个候选当作早停首 batch；正式 early 则是独立 `n=4, seed=42`，未停才发 `n=4, seed=47`。smoke 已实测同 seed 下 `n=4` 与 `n=8` 前 4 个输出不同：on 最大 selector 差 `0.02384`，off 为 `0.00465`。
   - 影响：`tau=0.90`、停 4 比例、标定 F1 和严重退化率都不是正式 early 策略的估计；confirm 质量与 pilot 成本验证的是另一条候选序列。
   - 修复：pilot 24 每图按正式顺序实际生成 `n=4(seed42) → n=4(seed47)`，保留 request boundary；`calibrate` 只在这组 4+4 候选上模拟各 tau。N=8 参照可另跑，但不能冒充 early 首 batch。之后重新标定并冻结。

2. **机械 Gate 可静默接受不一致或非法证据**
   - 位置：`scripts/h004_gate.py:41-48,63-81,84-118,164-197`
   - 问题：`load_rows` 同 part 直接覆盖；early 行 `tau=null` 不报错；质量行只查 `is None`，`NaN` 可通过；不校验候选槽位、候选数、selector/F1 有限性与范围；均值、severe、成本比全部信任 summary，未从 rows 重算。
   - 影响：summary 与 rows 冲突、重复行、缺 tau、缺候选或非有限值都可能得到 `success`，也可能把应记 `uncertain` 的数据误记 `failure`。
   - 修复：拒绝重复 part；early 行 tau 必填且严格等于冻结值；校验每行 schema、有限值、候选槽位与请求结构；从 rows 重算 F1、severe、两臂均值与 ratio，再与 summary 逐项比对；任何不一致进入 `uncertain`。

3. **tau 没有真正绑定到标定规则和源报告**
   - 位置：`scripts/h004_freeze_manifest.py:90-114`；`scripts/h004_gate.py:133-146`；`runs/h004-bestofn/h004-gate/pilot_base_report.json:1-1299`
   - 问题：manifest 生成器只检查 calibration 中 `verdict=="calibrated"`、tau 真值、`report_sha256` 非空，接受手工构造的任意 tau；不保存源报告路径，不重算源报告哈希，不验证 tau 在网格内、确为最低通过点、`n_parts_used` 正确。Gate 甚至不读取 calibration 内容，只检查 calibration 文件本身哈希。实际 `pilot_base_report.json` 只有 `parts`，没有当前脚本会写的 `provenance`。
   - 影响：现有 `report_sha256` 与源文件哈希一致，但仍不能证明该报告由冻结脚本、冻结数据与冻结 revision 产生；任意 tau 可被包装成“已标定”。
   - 修复：manifest 保存源报告路径与哈希；生成前重跑 `calibrate` 并逐项核对 tau、表格、分母、排除件和 provenance；Gate 重新加载 calibration 与源报告，验证 dataset/revision/脚本哈希及最低通过 tau。

4. **冻结顺序会破坏 prereg 哈希，且 Gate 不要求 receipt**
   - 位置：`research/h004-adaptive-bestofn/prereg.md:5,9`；`scripts/h004_freeze_manifest.py:97-140`；`scripts/h004_gate.py:121-130`
   - 问题：正文要求“prereg 单独 commit 后，Sato 再填 `foreknowledge.human` 并签 receipt”。但当前格式闸正因 human 待定而不可冻结；若 commit 后填写，prereg 内容改变，manifest 中的 `prereg_sha256` 立即失效。Gate 没有 receipt 参数或校验，可在无 receipt 时输出 `success`。manifest 还缺 freeze commit、manifest 自身哈希、完整命令和镜像摘要，且 `prereg_id` 被错误写成 policy 名。
   - 影响：无法证明最终 Gate 使用的是 Sato 批准的同一份 prereg，也无法证明运行发生在冻结授权之后。
   - 修复：Sato 先填 human → 格式闸通过 → prereg 单独 commit → 生成 manifest → receipt 同时绑定 prereg_sha 与 manifest_sha → Gate 强制验 receipt、commit、manifest 哈希和命令；修正 `prereg_id` 来源。

5. **manifest 中的数据哈希没有进入 Gate 校验**
   - 位置：`scripts/h004_freeze_manifest.py:55-77,105-106`；`scripts/h004_gate.py:51-60,63-74`
   - 问题：manifest 保存了 JSONL、parts、输入图哈希，但 `check_manifest` 只校验 prereg、hypothesis、scripts；`check_rows` 只比较行里自报的 `input_sha256`。JSONL 中的目标 SVG 是否仍为冻结版本完全不校验。
   - 影响：同一 part、同一输入图但 GT/JSONL 被替换时，confirm F1 可改变而 Gate 仍通过。
   - 修复：Gate 重算两份 JSONL、parts 列表和全部输入图哈希，与 manifest 逐项比较；rows 的输入哈希只能作为附加证据，不能替代文件重哈希。

6. **“无 tau”分支与预注册三档规则相反**
   - 位置：`research/h004-adaptive-bestofn/prereg.md:28`；`scripts/h004_gate.py:140-143,189-197`；`scripts/h004_freeze_manifest.py:92-93`
   - 问题：prereg 明确规定无 tau 满足判 `failure`；Gate 却把 calibration 非 `calibrated` 加入完整性问题，最终输出 `uncertain`，manifest 生成器又直接拒绝该情况。
   - 影响：机械终判器无法产出预注册的 `failure_no_tau`，同一合法实验结局会被记错档。
   - 修复：允许 `tau=null/verdict=failure_no_tau` 进入标定判决；Gate 在完整性校验后先判该分支为 `failure`，并加入无 tau、质量失败且成本未完、缺件三类测试。

## P1

1. **vLLM 请求返回、重试与超时没有约束有效候选池**
   - 位置：`modal/h004_vllm_cost.py:217-267,302-325,356-377`
   - 问题：`ask` 用枚举顺序重标 sample，不检查返回数是否等于 `n`、index 是否唯一完整；任何异常都整请求重试一次，不记录失败原因或尝试次数；客户端超时后没有取消或等待服务端释放的语义。
   - 影响：首 batch 少于 4 个仍可能停，补采后可能不是 8 个唯一槽位；超时重试可能改变调度、候选输出和实际 GPU 占用，而成本只计客户端等待。
   - 修复：严格校验每批返回数与 sample 集合；记录每次 attempt、异常类型、finish reason；定义服务端取消/等待语义；重试必须保持候选身份和成本账本一致。

2. **resume 可混入旧策略行，summary 却记录当前环境**
   - 位置：`scripts/h004_cost_bench.py:270-298`；`modal/h004_vllm_cost.py:208-215,378-381`
   - 问题：resume 只按 part 去重，不复核旧行的 tau、revision、脚本哈希、输入哈希或 attempt；summary 的 env 来自本次参数，即使全部行都是旧记录。
   - 影响：旧 revision、旧 tau 或旧脚本生成的行可被当前 summary“洗白”，成本与质量均值随之改变。
   - 修复：结果目录按 manifest/tau/revision/脚本哈希隔离；resume 前逐行验证身份，不匹配即拒绝复用；summary 从实际 rows 汇总环境。

3. **vLLM lazy base 的成本会被重复计入**
   - 位置：`modal/h004_vllm_cost.py:344-351`
   - 问题：early fallback 时，base 请求先进入第一个 `sum`，随后 `if mode == "base" or fallback` 又加一次所有 `n=1` 请求。
   - 影响：发生 fallback 的图处理臂 GPU-seconds 被高估，可能把本应达标的成本 Gate 误判为 `failure`。
   - 修复：候选请求与 base 请求分开累计；base 仅在 `mode=="base"` 或实际 fallback 时计入一次，`eval-base` 参照永不计入处理臂成本。

4. **$3 预算上限仍不可执行**
   - 位置：`research/h004-adaptive-bestofn/prereg.md:19,40`；`modal/h004_cost.py:47-52,78-86`；`modal/h004_vllm_cost.py:161-165,274-277`；`scripts/h004_freeze_manifest.py:140`
   - 问题：只有各函数 `max_minutes`，没有累计 spend、启动前预留或到预算线硬停；manifest 的 `budget.cap` 没有被任何运行器或 Gate 读取。
   - 影响：smoke、启动、重试和四臂运行可超过 $3；超时后还可能被记录为完成或不完整状态不一致。
   - 修复：编排层维护累计预算账本，按剩余预算预留最坏账单；超限即停并写 `budget_exhausted`；Gate 要求完整预算与完成状态才进入 success/failure。

5. **smoke 没有进入冻结链，且机械判据弱于声明**
   - 位置：`modal/h004_vllm_smoke.py:269-291`；`runs/h004-bestofn/h004-gate/vllm_smoke_off.json:1-127`；`scripts/h004_freeze_manifest.py:21-31`；`scripts/h004_gate.py`
   - 问题：manifest 只绑定 smoke 脚本，不绑定 on/off 结果；Gate 不检查 smoke。当前 judgement 把多个 n=4 请求的 valid 数相加，不要求每个请求达到声明数量；off 结果文件也没有 `judgement` 字段。
   - 影响：后端可在未通过声明仪器闸的情况下进入正式 Gate；“全部输出可渲染”不是当前机械规则强制的内容。
   - 修复：绑定 on/off/cross 结果哈希；逐请求检查 expected n、有限 selector、可渲染数与异常；要求 smoke 两个模式均 pass 后才能运行 vLLM Gate。

6. **calibrate 的输入校验仍可放行结构性坏数据**
   - 位置：`scripts/h004_early_stop.py:59-91,132-140,161-190`
   - 问题：空 `candidates` 不报问题；重复 part ID 不报问题；不要求恰好 8 个唯一槽位；F1/selector 只查有限，不查合理范围。当前 pilot 报告恰好 24×8 完整，但校验器本身不能证明这一点。
   - 影响：缺候选、重复权重或哨兵值可改变 N=8 baseline、停 4 比例、severe 计数和最终 tau。
   - 修复：校验预期 part 清单、part 唯一、候选集合恰为 `0..7`、base 状态、有限且合理范围的 F1/selector；坏件按冻结规则计数或排除。

## P2

1. **vLLM revision 记录的是参数，不是实际服务端 revision**
   - 位置：`modal/h004_vllm_cost.py:61-74,163-165,378-381`；`scripts/h004_gate.py:98-103`
   - 问题：`SERVER_CMD` 固定使用模块常量 `HF_REVISION`，bench 的 `revision` 参数只写入 summary/rows。若二者不同，记录会声称一个 revision，实际服务的是另一个。
   - 影响：当前常量相同时不改变判决，但后续改参会产生错误 provenance。
   - 修复：服务端命令使用同一个已校验 revision 变量，并记录服务端返回的模型标识或快照哈希。

2. **verdict 未绑定实际证据文件哈希**
   - 位置：`scripts/h004_gate.py:172,199-212`
   - 问题：结果只记录 summary/manifest 路径，不记录 rows、summary、calibration、源报告和 manifest 的 SHA-256；calibration 检查也只是占位的 `["tau present"]`。
   - 影响：无法从 verdict 反查当时实际使用了哪一套字节级证据，复核时可能替换文件而仍复用旧结论。
   - 修复：verdict 记录全部输入文件哈希，并输出真实 calibration 校验项、重算指标和行数。
