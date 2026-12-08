计划：  
1. 读取评审对象、前两轮意见/响应及项目约束 → verify: 文件与当前 Git 状态对齐。  
2. 逐项追踪标定、质量臂、成本、冻结链和判决路径 → verify: 以代码与运行产物交叉核对。  
3. 只报告可定位、可复现且影响判决的问题 → verify: 每条给出修复方式，不修改文件。
检测到评审期间 `scripts/h004_gate.py` 被外部改动（当前哈希已与 manifest 不同）。我会以最新工作区为准重新读取，并在结论中区分“代码缺陷”与“尚未冻结/哈希未同步”。
FAIL（P0=6，P1=5，P2=4，P3=0）

## P0

1. **正确的 4 候选早停会被质量 Gate 判为 `uncertain`**  
   位置：`scripts/h004_gate.py:183-192`；`modal/h004_vllm_cost.py:317-332`  
   问题：`need_f1=True` 无条件要求候选槽位恰为 `0..7`，但 early 策略停在首轮时只生成 `0..3`。当前 pilot 在 `tau=0.90` 下停 4 比例为 100%，confirm 正常早停会触发该问题。  
   影响：符合预注册的正确质量数据无法得到 `success`。  
   修复：按实际请求序列验证槽位：一个 `n=4` 请求对应 `0..3`，两个请求对应 `0..7`；同时复核停采决定与 base 评估请求。

2. **`calibration.verdict="uncertain"` 仍可输出 `success`**  
   位置：`scripts/h004_gate.py:276-299`；`scripts/h004_freeze_manifest.py:98-111`  
   问题：Gate 只比较 tau，不比较 calibration/manifest 的 verdict、`n_parts_used`、calibration 文件哈希或源报告哈希；manifest 生成器还允许封存 `uncertain`。内存构造完整 Gate，manifest 与 calibration 均为 `uncertain`、tau 为 `0.90`，仍输出 `success`。  
   影响：不确定或损坏的标定证据可被洗成成功。  
   修复：要求重算、calibration 文件、manifest 三处 verdict 均为 `calibrated`；校验两份文件哈希、分母及完整标定表；`failure_no_tau` 作为终态直接失败。

3. **tau 复算没有绑定冻结的 pilot 证据，旧 `n=8` 切片和任意 part 均可通过**  
   位置：`scripts/h004_gate.py:260-299`；`scripts/h004_early_stop.py:93-107,227-253`  
   问题：pilot base rows 从未经过 `check_rows`；重复行问题只记录、不参与判决；`rows_to_parts` 抹平请求边界，不校验 part 清单、输入哈希、revision、mode、seed 42/47 请求结构。单请求 `n=8` 的槽 `0..7` 与任意 24 个 part ID 仍可复算出 `tau=0.90`。  
   影响：tau 可来自错误数据、错误 revision 或旧的非正式候选序列。  
   修复：manifest 绑定 pilot rows/summary 哈希；严格校验精确 part 集、输入哈希、revision、两个 `n=4` 请求及 greedy base；将 rows 重建报告与冻结源报告逐项比对。

4. **Gate 仍信任逐行标量，可静默接受伪造的质量与成本**  
   位置：`scripts/h004_gate.py:157-195,301-329`  
   问题：`selected_f1`、`base_f1`、`gpu_seconds` 未与 candidates/requests 重算绑定。内存测试中，候选 F1 全为 `0.1` 但 `selected_f1=0.99`、请求耗时 `100s` 但 `gpu_seconds=0`，`check_rows` 均无问题，完整 Gate 可输出 `success`。  
   影响：逐行证据被篡改或生成错误时仍可成功。  
   修复：从 candidates 重算 argmax、selected F1、severe；从 requests 重算 vLLM 成本，从 HF candidates/base 原始耗时重算基线成本，并验证 fallback/eval-base 记账。

5. **文档化生产入口仍是 HF，不是被 Gate 验证的 vLLM 策略**  
   位置：`scripts/deploy_bestofn.py:183-218,274-301`；`modal/h004_vllm_cost.py`  
   问题：`deploy_bestofn.py --early-stop` 仍走 HF 串行 `run_one`、seed 43 起逐候选生成；vLLM 只存在于 bench 脚本，没有共享的 vLLM 部署入口。第 2 轮 P0-5 未闭合。  
   影响：Gate 验证的是基准 harness，不是用户实际运行的部署命令，部署结论不成立。  
   修复：部署、质量、成本共用同一个 vLLM 早停入口；否则必须收缩假设，不能声称部署策略已验证。

6. **质量失败或已有 `failure_no_tau` 时，缺失的下游文件会覆盖为 `uncertain`**  
   位置：`scripts/h004_gate.py:244-269,332-349`；`research/h004-adaptive-bestofn/prereg.md:28`  
   问题：缺失成本文件/summary 会先写入 `global_issues`，而 global 优先级最高。内存测试中，质量完整且明显失败（mean `0.2`、severe `36`），成本文件缺失，结果为 `uncertain` 而非预注册规定的 `failure`。无 tau 分支同样受下游缺件影响。  
   影响：明确阴性结果被误记不确定，尤其“质量失败后为省钱不跑成本”会直接触发。  
   修复：按阶段加载和判决；标定无 tau 或质量完整失败时直接终判，不要求成本产物存在。

## P1

1. **冻结链仍允许空 commit，且无法证明 pilot 发生于 prereg 冻结之后**  
   位置：`scripts/h004_freeze_manifest.py:93,125`；`scripts/h004_gate.py:111-133`；`prereg.md:9`  
   问题：`--prereg-commit` 可省略，当前 manifest 为 `null`；Gate 只检查 receipt commit 是 HEAD 祖先，不验证该 commit 中的 prereg 哈希。当前 pilot 已产出而 prereg 尚未提交，已不满足文本声明的“prereg commit → pilot”顺序。  
   影响：receipt 可绑定一个未真正锚定 prereg 内容的 manifest，标定也可能先于冻结。  
   修复：强制非空 commit，并用 `git show <commit>:prereg.md` 校验哈希；在 commit 后重跑 pilot，或如实改成预冻结探索并重新做确认性标定。

2. **缺件或损坏证据会使 Gate 崩溃，而不是输出 `uncertain`**  
   位置：`scripts/h004_gate.py:82-108,136-154,283,353-368`  
   问题：manifest 文件哈希、smoke JSON、calibration JSON 和最终 evidence 哈希存在未捕获的读取；缺 calibration/report 或结果文件会抛异常，无法写出 verdict。  
   影响：缺件没有唯一三档判决。  
   修复：所有证据读取/哈希统一进入安全加载器，累积完整性问题并保证最终写出 `uncertain`。

3. **成本完整性与 `$3` 预算上限仍不可执行**  
   位置：`scripts/h004_cost_bench.py:324-347`；`scripts/h004_gate.py:328-331`；`scripts/h004_freeze_manifest.py:165`  
   问题：HF summary 没有 `complete`；Gate 对 vLLM summary 只在字段存在时检查，缺字段也放行；`budget.cap` 没有任何 runner 或 Gate 读取，也没有累计支出或 `budget_exhausted` 状态。  
   影响：未完成或超预算运行仍可能成功，预算耗尽无法唯一判决。  
   修复：所有臂统一 `complete/budget_exhausted` schema；编排层维护累计预算并硬停；Gate 将其纳入三档规则。

4. **resume/attempt 隔离未强制，旧行可被新 summary 洗白**  
   位置：`modal/h004_vllm_cost.py:183-220,284-288`；`modal/h004_cost.py:57-65`；`scripts/h004_cost_bench.py:270-298`  
   问题：attempt 是自由字符串且默认 `final/a1` 会复用；resume 只按 part 跳过，不验证 manifest、脚本哈希或 attempt。行中没有脚本哈希，Gate 也无法识别同 tau/revision 的旧代码产物。  
   影响：旧策略行可与新环境 summary 拼接后通过。  
   修复：attempt 路径绑定 manifest/script hash；resume 前逐行验证完整运行身份；不一致拒绝复用。

5. **请求重试仍有歧义，Gate 不检查 `first_error`**  
   位置：`modal/h004_vllm_cost.py:222-282`  
   问题：任意异常都整请求重试一次；客户端超时后首个请求可能仍在服务端执行，没有取消或 request id 语义。`first_error` 虽记录，但 Gate 完全不检查。  
   影响：实际候选池和成本可能来自两次调度，却仍按冻结的一次请求语义判定。  
   修复：仅重试明确未执行的失败；使用 request id/取消确认；歧义件记 uncertain，并由 Gate 拒绝未批准重试。

## P2

1. **vLLM base 模式的 `gpu_seconds` 不含 greedy base**  
   位置：`modal/h004_vllm_cost.py:363-369`  
   问题：`n=1` 请求只在 `fallback=True` 时计入；base 模式通常 `fallback=False`，因此 `1 base + 8 samples` 只统计 8 个候选。当前 `mean 8.98s` 不是完整 base 模式成本。  
   影响：vLLM N=8 与 early 的探索性归因被低估。  
   修复：改为 `mode=="base" or fallback` 时计入 base，且只计一次。

2. **smoke 仍允许缺换图请求，Gate 也只信任 `judgement.pass`**  
   位置：`modal/h004_vllm_smoke.py:227-257,269-299`；`scripts/h004_gate.py:136-154`  
   问题：cross 请求只在文件存在时检查；缺 cross 仍可 pass。Gate 不复核 smoke 的 revision、mode、逐请求槽位或 valid 数。  
   影响：错误 revision 或不完整 smoke 可授权正式 Gate。  
   修复：强制 cross 请求存在；Gate 从 smoke rows 重算判据并核对 revision/prefix mode。

3. **质量阈值判决仍使用 summary，而不是已重算的 `q_mean`**  
   位置：`scripts/h004_gate.py:304-311,342-345,374-379`  
   问题：`q_mean` 已计算，但判决和 `recomputed` 输出仍取 `q_summary`；`1e-6` 交叉容差可在 `0.960` 边界翻转结果。  
   影响：边界样本依赖 summary 舍入。  
   修复：判决和输出统一使用 `q_mean/q_severe`。

4. **“降本主要来自批采样”超出当前证据**  
   位置：`prereg.md:34,78`  
   问题：尚无同后端 vLLM N=8 vs early 的正式结果；smoke 的两 n4 与 n8 耗时不构成归因证据。  
   影响：结论把组合部署效应过早归因于批采样。  
   修复：改为“待归因分析”，在冻结的同后端对照完成前不作主要归因声明。
