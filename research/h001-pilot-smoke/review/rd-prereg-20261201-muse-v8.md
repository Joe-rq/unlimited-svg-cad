# h001 预注册 v8 确认评审（Muse 谱系）

日期：2026-12-01
评审对象：第七轮最小修复（只修 v7 的四个 P0）后的 prereg.md、modal/app.py（重试门）、scripts/verify_gate.py
评审范围：**确认评审，不是全量对抗**。按 Sato 2026-12-01 21:22 批准的收敛方案（反思报告 §5），本轮只确认：① 四个 P0 是否修对、修全；② 是否引入新的 P0。prereg「残余风险清单」里的 v7 P1/P2/P3 已接受，不再重提。

## VERDICT: PASS

## COUNTS: P0=0 P1=0 P2=0 P3=1

## 四个 P0 的确认

### P0-1 三档重叠 — 已修对

- success 档现为「……check.sh 绿，且哈希核对一致（config/model/data/code 均与冻结值相符）」；宣判映射 success 行现为「绿，且哈希核对一致 | success」。
- uncertain 档的哈希行（「绿，但哈希核对不一致」）保留。两档以哈希条件互斥：全绿且哈希一致 → success；全绿且哈希不一致 → uncertain。无重叠。
- 夹具证实：scripts/verify_gate.py 的 8 项 prereg 文本检查全过（含 success 档与映射行均含「哈希核对一致」）。

### P0-2 停止规则未被入口强制 — 已修对

- 任意 VERIFY_FAIL 均拦重试（不再只拦 1/3/4/5）：夹具证实 [1]、[2]、[6]、[2,6] 均 block。
- RuntimeError：形状错误 block，CUDA OOM 放行（fail-closed）。夹具证实。
- FileNotFoundError 按缺失路径分流：data/ 下放行（数据未就绪），代码/模型路径 block（打包缺陷）。夹具证实。
- check.sh 首次进入重试门：train+verify 过但 check 未过时，PASSED 判定要求 check_state == "passed"；契约类命中 block，基础设施类放行，检查器自身出错（exit 2）block。夹具证实四种状态。
- 发现一个本轮顺带修掉的同类缺口（v7 未提，但属 P0-2 的「停止规则未被入口强制」）：旧门只看 train+verify，check.sh 触发基础设施类模式时也会被误判为 PASSED 而拦住本可重试的 infra 尝试。现已修（见上），夹具覆盖。
- 「不通过：」含「通过：」子串的陷阱：门用锚定正则先判 fail 行后判 pass 行；夹具的 infra/contract 用例均用「不通过：」文本且分类正确，陷阱已排除。
- Traceback 命中不直接定契约类：门有意不用 "Traceback" 作 contract marker，改由 smoke.log 的终行异常定类（check.sh 的 Traceback 块过滤只排除了 SystemExit: 0 与四种基础设施异常，Killed/FileNotFoundError 结尾的块仍会命中）。夹具证实 Traceback-only + ValueError → block、Traceback-only + CUDA OOM → allow。

### P0-3 失败分类不可执行 — 已修对

- 「零星」「等」已从 failure 档删除（夹具证实「零星」在全文中为零）；分类改为有限枚举（代码缺陷 9 类 + 基础设施 7 类），定性只看终行异常，日志中途 token 一律不参与。
- FileNotFoundError 按路径分流与门一致（data/ → infra，代码/模型 → failure）。
- 磁盘满模式已入两类清单（failure 档的基础设施枚举 + uncertain 档 + 宣判映射基础设施类）；check.sh exit 2 已有映射行（uncertain，须人工检查）。

### P0-4 冻结身份不可信 — 已按披露方案处理

- limitations 首条改为冻结程序：prereg.md 单独 commit → 推送到 GitHub main（push 记录即时间证据）→ receipt 再 commit 推送；冻结后改判据即新版本。
- 明确写出「本次冻结不是对结果盲见的强预注册，而是冻结后的重跑规则」「不能倒填时间线」。不追求不可抵赖，只求 commit + push 记录 + 签名 receipt 三重留痕。诚实，且与反思报告 §5 第 4 项一致。

## P3（不阻塞冻结）

- **P3-1 design 句措辞含糊**：design 句「config 哈希与模型 revision 记在报告的 code_sha256/model_revision 里」可被读作 config 哈希在 code_sha256 内；实际 train_lora.py:497 把 config 另记为独立的 config_sha256 字段，limitations  bullet 表述精确。纯措辞，不改任何 verdict。按收敛方案记入残余风险，不阻塞冻结。

## 夹具

- scripts/verify_gate.py：27/27 通过（19 个门用例 + 8 项 prereg 文本检查）。门夹具直接 exec modal/app.py 里标记块的原文，不是复写逻辑。
- check_prereg.py check：exit 0。
- py_compile：modal/app.py、scripts/verify_gate.py 通过。

## 结论

四个 P0 均已修对、修全，无新 P0。本谱系确认：可按收敛方案冻结（待 step-5 v8 同样确认无新 P0 后执行 issue #2）。
