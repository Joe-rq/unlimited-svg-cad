我先只读核对 `54ca9ae..dc6e036` 的实际代码与两轮评审，再运行获准的只读测试；不复扫无关模块，也不改仓库。
指定 diff 与工作区状态已核对：`prereg.md` 目前是未跟踪文件，评审结论按你提供的更新稿；另有 round-3 评审文件，我不会读取，避免交叉污染。接下来重点核查“校验存在但值可为空/缺失”的绕过路径。
四组指定检查已跑完：子集 11/11、取数 9/9、管线 29/29 通过；预注册检查仅因 `foreknowledge.human=⬜ 待定` 按预期拒绝。现在做两个最小只读探针，确认缺失字段是否会被误判为通过。
## 结论

**不能按“Round-2 P0/P1 全部关闭”放行。** 旧 P1 尚有 2 个独立缺口未闭环；本轮修复另引入 **2 个新 P1**。无新 P0。

## Round-2 逐项状态

| 项目 | 状态 | 证据 |
|---|---|---|
| GPT P0-1 报告正常路径崩溃 | **CLOSED** | `h009_probe_report.py:196-205,993-994,1038-1041` 已按臂合并/计数；三臂 `build_report()` 回归测试通过。 |
| GPT P1-1 冻结链/训练收据 | **NOT CLOSED** | 报告绑定已补，但 `h009_probe_freeze.py:352-397` 仍未校验 train receipt 的 `items_sha256`；`scripts_sha256 or {}` 可为空，空映射会完全关闭脚本对 HEAD 的校验。 |
| GPT P1-2 冻结顺序/评审去重/实包 ZIP | **CLOSED** | `prereg.md:75` 顺序统一；`h009_probe_freeze.py:250-282` 按解析路径+内容去重、拒空白并绑定 receipt 评审；`:366-397` 验实体 ZIP/内部清单。 |
| GPT P1-3 重试上限/入口版本/旧包 | **CLOSED** | `h009_probe_infer.py:271-282` 推理前拒绝 `attempts>=2`；`:245-247` 写入口身份；`h009_probe_report.py:738-747` 校验。v2 ZIP entry SHA `a5c013ee…` 等于 HEAD，旧包为 `de06b509…`。远端 42/120 未本地验证。 |
| GPT P1-4 复测一致率计入无效输出 | **CLOSED** | `h009_probe_report.py:394-417,1046-1047` 仅计 `valid_retest`，分母固定 120。 |
| GPT P1-5 三态兜底漏口 | **CLOSED** | `h009_probe_report.py:1117,1197` 捕获 `SystemExit`；`:1297-1307` 严格序列化失败改写为最小 `uncertain`。 |
| GPT P1-6 Voron 臂身份 | **CLOSED** | `h009_probe_report.py:1140-1198` 固定 20 件、PNG 集合、目录异质、env/adapter/digest；`:848-860` 验 sidecar；`:865-871` 按件降级 pdftotext。 |
| GPT P2-1 test manifest SHA | **CLOSED** | `h009_make_train_subset.py:295,353-369` 已写入并校验。 |
| StepFun P1-1 冻结链/收据 | **NOT CLOSED** | 同 GPT P1-1；当前实物哈希正确，但校验器仍接受缺 `items_sha256`/空 `scripts_sha256`。 |
| StepFun P1-2 原始训练证据 | **CLOSED** | `h009_probe_report.py:625-669` 校验 125 条有限 loss、步骤 1..125、长度次序/上限、summary adapter SHA。 |
| StepFun P1-3 指纹/推理代码身份 | **NOT CLOSED** | 指纹绕过已修；但 `deploy_bestofn/infer_service` 仍可双方缺失而通过，见新 P1-2。 |
| StepFun P1-4 Voron sidecar/env/分母 | **CLOSED** | 同 GPT P1-6；`:1163-1170` 另要求非空快照字典及合法指纹。 |
| StepFun P2-1 全量隔离证据入链 | **CLOSED** | `h009_make_train_subset.py:508-514`；freeze `:332-343,465`；report `:526-539`。 |
| StepFun P2-2 重试计数持久化 | **NOT CLOSED（接受登记限制）** | `h009_probe_infer.py:275-279` 损坏 sidecar 仍重置为 0，`:304` 仍在推理后写计数；`>=2` 前置拒绝已实现。接受 response 的登记处置。 |
| StepFun P2-3 pdftotext 单件降级 | **CLOSED** | `h009_probe_report.py:865-871,887-889`。 |
| StepFun P2-4 评审去重/空白/检查器 | **CLOSED** | `h009_probe_freeze.py:172-180,250-282`。 |
| StepFun P2-5 dim 全字段交叉核对 | **CLOSED** | `h009_probe_report.py:83-85,271-274` 与 `dm.ROW_SUMMARY_KEYS` 的 11 项一致。 |
| StepFun P3-1 测试清理 | **CLOSED** | 重复导入已删；恒真分支已删，见 `test_h009_probe_pipeline.py:27,426-433`。 |

## 新发现

### P0
无。

### P1

1. **空 `model_snapshot` 可绕过冻结快照绑定。**  
   `scripts/h009_probe_report.py:420-463,542,704-712`：必需键只检查“存在”；`model_snapshot: {}` 实测使 `frozen_chain_checks()` 返回零失败，并令 `manifest_model_digest=None`，随后跳过与 freeze manifest 的快照比较。  
   **失败场景：** 训练与三臂推理一致使用错误快照，仍可与 binding 互相匹配而通过完整性。  
   **修复：** 要求 `model_snapshot.model_files_sha256` 为非空合法摘要字典；缺失时直接失败，不允许跳过比较。

2. **推理代码 SHA 双方缺失仍判通过。**  
   `scripts/h009_probe_report.py:431-434,730-737`：必需评测脚本未包含 `deploy_bestofn.py`/`infer_service.py`；两边 `.get()` 都是 `None` 时，三臂 `*_code_shas` 全为 `True`，已最小复现。  
   **失败场景：** manifest 与 env 同时缺这两个字段，实际推理代码版本完全未绑定。  
   **修复：** 将两脚本加入必需集合，并要求 manifest/env 中均为合法 64-hex 且相等。

### P2

- **执行手册仍指向被取代的旧 base-retest 包。**  
  `research/h009-dimensioned-svg/MODELSCOPE-PROBE.md:31-32,159-164` 仍写旧 ZIP `bc2d779e…`；v2 实收为 `efe71381…`。  
  **失败场景：** 按手册操作会运行旧入口，产出缺 `entry_sha256` 的 env，最终报告只能 `uncertain`。  
  **修复：** 更新路径、SHA、输出目录，并明确旧运行已被 v2 取代。

### P3

- `scripts/h009_make_train_subset.py:353-355,367-369` 重复执行同一 test-manifest SHA 检查；保留一处即可。

## 验证

子集 **11/11**、取数 **9/9**、管线 **29/29** 通过；预注册检查仅因 `foreknowledge.human=⬜ 待定` 预期拒绝。未修改任何已跟踪文件。
