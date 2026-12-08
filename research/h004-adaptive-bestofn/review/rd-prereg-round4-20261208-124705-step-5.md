我先按“协议 → Gate/冻结链 → harness/smoke 证据 → 前轮闭合情况”的顺序读；只读检查与本地验证，不写文件。先完成取证，再按 P0–P3 给可执行结论。
已读完评审对象与前两轮意见。现在用只读内存夹具核验几个关键判决分支，重点看“停采条件是否真的被执行”和“无 tau/畸形证据是否会被错误终判”。
FAIL（P0=4，P1=7，P2=3，P3=0）

## P0

1. **原生 vLLM 行与 Gate 的槽位字段不兼容，正式质量/成本臂必然被拒。**  
   位置：`modal/h004_vllm_cost.py:271-277`；`scripts/h004_gate.py:262-265`。  
   问题：写入端 choices 只有 `sample`（0..7、99），Gate 却读取 `choice.index`。用现有 `v2_pilot_base_rows.jsonl` 第一行调用 `vllm_trace`，稳定得到三次 `choice index set []`。  
   影响：即使正式臂完全正确，质量与成本也会判 `uncertain`。  
   修复：统一契约——写入端增加真实 `index`，或 Gate 按请求的 `start_index` 校验 `sample`；增加一条使用真实 writer 输出的回归测试。

2. **未知 part + 空输入哈希可绕过冻结清单。**  
   位置：`scripts/h004_gate.py:204-221,473-490,509-530`。  
   问题：`check_common_row` 对不在 manifest 的 part 得到期望哈希 `None`；若行里 `input_sha256` 缺失或为 `null`，比较仍通过。后续只检查 24/36 行数量，不检查精确 part 集合。内存夹具中 `part="not-in-manifest", input_sha256=None` 零问题通过。  
   影响：标定、质量、成本都可使用任意 24/36 个 ID，而非冻结图集。  
   修复：先强制 `part in spec["parts"]` 且哈希为非空字符串，再对行集合与 manifest part 集合做精确相等校验。

3. **Gate 没有验证早停决定，4/8 候选策略可被伪造。**  
   位置：`scripts/h004_gate.py:244-287`；`modal/h004_vllm_cost.py:324-339`。  
   问题：Gate 仅用自报 `stopped_at_4` 决定期望槽位，从不从首批 selector 与 tau 重算停采；也不校验请求顺序、seed、temperature。夹具中“首批最高 0.99、实际生成 8 个”和“首批最高 0.83、tau=0.90、实际只生成 4 个”均零问题通过。  
   影响：质量臂可用 8 候选冒充早停，成本臂可在不应早停时只记 4 候选，直接改变两项主判决。  
   修复：强制校验 `n=4@42 → 可选 n=4@47 → 可选/必要 n=1@42`，从首批重算 `stopped_at_4`，并验证赢家、severe、fallback 与计时。

4. **标定终态未绑定复算结果，可把 `uncertain` 洗成 `success`。**  
   位置：`scripts/h004_gate.py:439-471`。  
   问题：manifest 与 calibration 同为 `verdict="uncertain"`、但带 `tau=0.90` 时，只要 rows 复算出 calibrated，后续可一路 `success`；内存夹具已复现。另一方向，manifest 为 `failure_no_tau` 时，代码在检查 `cal_issues` 和 recomputed verdict 前直接返回 `failure`。  
   影响：不确定或冲突的标定证据没有唯一三档判决。  
   修复：进入下游前强制三处 verdict 均为 `calibrated`；`failure_no_tau` 只有在三处一致且复算无完整性问题时才返回 `failure`，否则 `uncertain`。

## P1

5. **calibration 文件哈希未校验，report 与 rows 只做结构投影。**  
   位置：`scripts/h004_gate.py:403-420,455-465`；`scripts/h004_freeze_manifest.py:146-157`。  
   问题：manifest 写了 `calibration.sha256`，Gate 从不读取；report 仅比对 part ID 与候选数量，不比对 `base_f1`、输入哈希、revision、逐候选 selector/F1/exists，也不比对 calibration 的 `report_sha256`、chosen_metrics 和 table。  
   影响：冻结后修改 calibration 表，或让 report 与 rows 数值分叉，仍可能通过。  
   修复：校验 calibration 文件哈希及其 `report_sha256`；逐件逐候选完整投影比对，并复算比对 chosen_metrics/table。

6. **畸形或缺失证据仍会让 Gate 崩溃，而不是输出 `uncertain`。**  
   位置：`scripts/h004_gate.py:98-126,162-201,294-319,396`。  
   问题：manifest 缺键、smoke JSON 损坏、候选 `selector=null` 分别会触发 KeyError、JSONDecodeError、TypeError；`vllm_trace` 在记录非法值后仍执行 `max()` 和 `float()`。  
   影响：机械终判器在坏证据前没有三档输出。  
   修复：先做 schema 校验再算术；所有文件读取、JSON 解析、字段访问和哈希统一进入安全加载器。

7. **冻结链仍不能证明 pilot 发生于 prereg commit 之后，也不验证 receipt/manifest 已提交。**  
   位置：`scripts/h004_freeze_manifest.py:117-126`；`scripts/h004_gate.py:129-159`；`modal/h004_vllm_cost.py:403-407`。  
   问题：rows 不记录 `prereg_commit` 或运行 nonce；Gate 只验证 prereg blob 和祖先关系，不验证 receipt/manifest 所在提交，也不验证 receipt commit 是 prereg commit 的后代。  
   影响：代码定稿后、prereg 提交前的 pilot 可被改名复用；未提交的 receipt/manifest 也可直接放行。  
   修复：rows 绑定完整 prereg SHA 与唯一 run nonce；Gate 校验 receipt commit 包含 manifest/receipt 且 descend 自 prereg commit；commit 参数强制完整 40 位 SHA。

8. **smoke 准入仍信任 `judgement.pass`/`valid`，且未绑定产出代码。**  
   位置：`scripts/h004_gate.py:162-201`；`modal/h004_vllm_smoke.py:163-167,301-308`。  
   问题：Gate 不复算 selector 有限性、阈值、`two_n4_seconds`、seed、各请求应有 n 值或 `error`；smoke JSON 也没有 code hash。夹具中 n=8、seed=-999、selector=null、error 非空但 `judgement.pass=true` 的 on 记录仍被接受。  
   影响：错误仪器证据可授权正式 Gate，旧代码产生的 smoke 也可绑定新脚本哈希。  
   修复：从原始 choices 重算全部准入条件，记录并校验 smoke code hash、输入图哈希与实际运行配置。

9. **HF 成本轨迹仍可伪造。**  
   位置：`scripts/h004_gate.py:327-347`。  
   问题：`hf_trace` 只要求 8 个候选对象和有限秒数；8 个仅含 `seconds` 的重复对象即可通过，不验证 sample 0..7、has_svg、n_target、generations、fallback 或 base 身份。  
   影响：HF 基线分母可被伪造，直接操纵 40% 成本门槛。  
   修复：校验完整 `1 base + sample 0..7` 结构、候选唯一性、可渲染标记、行级策略字段，并从原生计时重算。

10. **预算上限仍是可选自报，`complete` 也不能硬保证未超时。**  
    位置：`scripts/h004_gate.py:388,543-545`；`modal/h004_vllm_cost.py:296-300,439-443`。  
    问题：`--spend-usd` 默认 `None`，无跨臂累计账本；vLLM 只在图间检查时限，最后一张跨过时限后仍可写 `complete=true`。  
    影响：超预算运行仍可获得 `success`，未完成状态可能被行数洗白。  
    修复：引入强制累计支出与 `budget_exhausted` 状态；时限改为请求级硬截止，并在 summary 中区分 completed/timeout/budget_exhausted。

11. **实际部署配置与 processor patch 未绑定到运行行。**  
    位置：`scripts/h004_gate.py:46-49,216-221`；`modal/h004_vllm_cost.py:188-193,403-407`。  
    问题：Gate 只校验 revision 与 code hash；rows 中的 `prefix_caching_enabled`、`max_num_seqs`、GPU 均未校验。VLLM code hash 还不含 `modal/patch_vllm_processor.py`。  
    影响：不同缓存/批配置或旧 processor patch 的运行可共享同一 code hash 并通过。  
    修复：把 patch 哈希纳入 code hash，并校验 prefix caching、max_num_seqs、GPU、镜像/补丁身份。

## P2

12. **pilot summary 只验哈希，不验完整性。**  
    位置：`scripts/h004_gate.py:408-416,429-471`。  
    问题：`complete`、`n_parts`、`mean_gpu_seconds` 均未与 pilot rows 重算值交叉核对。  
    影响：summary 自报未完成或均值错误时仍可能完成标定。  
    修复：像质量/成本 summary 一样交叉核对 pilot summary 的 complete、part 数和请求计时均值。

13. **签署人与 `foreknowledge.human` 占位符未做机械检查。**  
    位置：`scripts/h004_gate.py:129-133`；`scripts/h004_freeze_manifest.py:117-126`。  
    问题：任何非空 `signed_off_by` 都通过；生成器和 Gate 都不拒绝 `foreknowledge.human: ⬜ 待定`。  
    影响：项目规定的 Sato 填值/签名纪律只能靠人工流程，不能防误操作。  
    修复：生成 manifest 前解析 frontmatter，拒绝空/占位 human；Gate 校验签署人身份符合预注册约定。

14. **`missing_data` 的“超过 2 件”与全件完整性规则冲突。**  
    位置：`research/h004-adaptive-bestofn/prereg.md:24`；`scripts/h004_gate.py:485,528`。  
    问题：正文暗示 1–2 件问题可能不触发 uncertain，但 Gate 对 24/36 全件强制完整。  
    影响：缺 1–2 件时的预期判决存在两种解释。  
    修复：删除“超过 2 件”阈值，或明确全件缺失一律 uncertain，并同步 Gate。

## P3

无。
