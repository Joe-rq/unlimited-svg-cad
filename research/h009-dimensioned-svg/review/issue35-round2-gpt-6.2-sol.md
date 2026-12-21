**第 2 轮结论：#35 暂不可冻结或开跑。** 在 `h009-training-probe` 的 `54ca9ae` 上复现了一个 P0：即使评分行齐全，报告也会在有效输出计数处崩溃，最终只能写出 `uncertain`。训练 ZIP 的缺件已修复。全程未修改仓库文件。

## P0

- **报告正常路径无法完成。** `rows` 和 `rows_l2` 的外层键是臂名，`rows_iid()` 却用 `item_id` 查外层。实测传入 `{"base": {"x": {...}}}` 时返回 `None`，有效集比较先得到空集，计数时执行 `x in None` 又触发 `TypeError`，落入兜底报告。修复时应按臂取评分行计算集合，并用 `valid_ids[arm]` 按层计数。补一条完整三臂输入经 `build_report()` 得出实质判决的回归测试。 [h009_probe_report.py:855](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_probe_report.py:855) · [h009_probe_report.py:902](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_probe_report.py:902) · [h009_probe_report.py:1089](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_probe_report.py:1089)

## P1

- **冻结链仍可漏验，训练收据可被替换。** 报告只遍历 manifest 现有的脚本和评测条目，未要求必需键齐全，也未核对实际使用的 prereg receipt、训练 bundle receipt 或冒烟读数是否与 manifest 登记的 SHA 一致。例如同一配置和训练行重打包后，另一份 bundle 的收据与 binding 相互匹配即可通过相关检查。训练检查也信任 `n_logged_steps=125` 和 `finite=true`，现有正例夹具只有一条 loss 仍通过。应强制 manifest 必需项，逐一核对实际输入，并验证 125 条有限的逐步日志及 summary 的 adapter 摘要。 [h009_probe_report.py:418](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_probe_report.py:418) · [h009_probe_report.py:510](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_probe_report.py:510) · [h009_probe_report.py:540](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_probe_report.py:540)
- **冻结顺序互相冲突，冻结器仍可接受缺失的证据。** prereg 写先生成 manifest、后签 receipt，脚本要求已存在 receipt 且工作树干净。评审去重按原始路径字符串，同一评审用 `path` 和 `./path` 可算两份。训练收据仅校验部分字段，冒烟收据的 ZIP SHA 仅校验格式，实际 ZIP 缺失也能通过。应统一为签收并提交后生成 manifest，核对签收所列的两份不同谱系评审，并校验实际 ZIP、内部清单和执行脚本。 [prereg.md:75](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h009-dimensioned-svg/prereg.md:75) · [h009_probe_freeze.py:164](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_probe_freeze.py:164) · [h009_probe_freeze.py:202](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_probe_freeze.py:202) · [h009_probe_freeze.py:227](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_probe_freeze.py:227) · [h009_probe_freeze.py:271](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_probe_freeze.py:271)
- **推理重试上限和实际执行版本仍未锁定。** 已用满两次的 `ok` 件若 SVG 损坏，复用检查返回 `None`，主循环仍推理并写 `attempts=3`。此外，实查操作手册引用的 base 复测 ZIP 仍带旧版入口，没有这轮重试修复。报告只对复测和 LoRA 校验两个依赖的 SHA，未校验入口，且跳过了实际具备这两个 SHA 的 #32 base。应在生成前持久化并检查尝试次数，要求有效指纹并绑定执行入口与依赖。已有旧包读数如果用于正式复测，应明确登记并审核这一偏差。 [h009_probe_infer.py:69](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_probe_infer.py:69) · [h009_probe_infer.py:265](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_probe_infer.py:265) · [h009_probe_report.py:624](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_probe_report.py:624) · [MODELSCOPE-PROBE.md:31](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h009-dimensioned-svg/MODELSCOPE-PROBE.md:31)
- **复测一致率仍可计入无效输出。** 两件复测 SVG 若字节与 base 相同但没有 sidecar，当前哈希比较仍会计为匹配。修掉 P0 后，这种情况可报 `120/120`，而按有效集应为 `118/120`，低于 0.99。应从 `valid_ids["base_retest"]` 逐件核对，分母固定 120。 [h009_probe_report.py:378](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_probe_report.py:378)
- **三态兜底仍有漏口。** L2 标注键不匹配会抛 `SystemExit`，局部只捕获 `Exception`，于是整份报告被替换为 `uncertain`。评分层摘要或 Voron 历史摘要若含 Python JSON 解析接受的 `NaN`，最终严格序列化又发生在兜底块外，可能完全没有报告。应局部收敛诊断错误，并将序列化校验放进兜底范围。 [h009_probe_report.py:307](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_probe_report.py:307) · [h009_probe_report.py:974](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_probe_report.py:974) · [h009_probe_report.py:1135](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_probe_report.py:1135)
- **Voron 仍可把错臂输出当成正常读数。** 把 base 输出目录同时传给两臂，SVG 与各自 sidecar 哈希匹配便会参与两组均值，adapter 检查失败只作为附带布尔值。分母也来自目录 PNG 数量，少一张会照样生成名为 `mean_all20` 的 19 件均值。应以冻结的 20 个 `part_id` 为分母，逐件核对输入 SHA、指纹和 sidecar，臂身份不匹配时仅输出诊断错误。 [h009_probe_report.py:708](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_probe_report.py:708) · [h009_probe_report.py:1004](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_probe_report.py:1004)

## P2

- **候选摘要只绑定 test 去重计数。** 换用另一份同为 1,851 个 `part_id` 的 test manifest，且冲突只落在未抽中的训练件上，`select` 仍会沿用旧的全量隔离结论。应记录并核对 test manifest SHA 和候选摘要 SHA。当前磁盘数据已独立重扫，无交集。 [h009_make_train_subset.py:285](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_make_train_subset.py:285) · [h009_make_train_subset.py:342](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_make_train_subset.py:342)

## P3

无。

## 第 1 轮逐项状态

| # | 状态 | 复核证据 |
|---|---|---|
| 1 | **CLOSED** | 实际训练 ZIP 含 `eval_render.py`，内部清单逐文件哈希一致。 |
| 2 | **NOT CLOSED** | 普通 2 步 preflight 和无 adapter 的路径已被拒绝。冻结收据及 loss 明细仍漏验。 |
| 3 | **NOT CLOSED** | 空表、缺行与错层已有检查。正常三臂路径在有效集与计数处中断，指纹缺失仍可退化为 `None == None`。 |
| 4 | **CLOSED** | 原始 microbatch loss 在反向前检查，失败分支先于 adapter 写入。已移除 `--resume` 和 plateau 早停，seed 在模型与 LoRA 初始化前设置。 |
| 5 | **CLOSED** | 用整数总差判定，`2,999,999 / 100` micro 的边界测试通过，显示舍入不会放宽判据。 |
| 6 | **NOT CLOSED** | 缺文件有三态兜底。L2 `SystemExit` 和最终序列化仍可阻断正常报告。 |
| 7 | **NOT CLOSED** | `empty` 已纳入重试，失败清理旧 SVG，adapter 路径及清单约束已加。仍可执行第 3 次，实际入口版本未绑定。 |
| 8 | **CLOSED** | 规定的候选字段已校验，pass-2 比对已扩展，排序键已改正。重扫 37 个 train 分片和 20 个 test 分片，分别为 16,625 和 1,851 个唯一 ID，交集 0。跨 test manifest 复用风险列于 P2。 |
| 9 | **NOT CLOSED** | 不存在的 commit、零字节评审、缺失或重复的 smoke 读数已拒绝。仍可重复引用同一评审，bundle 收据未完整验实，冻结顺序冲突。 |
| 10 | **NOT CLOSED** | 已补 pdftotext 列。固定 20 件分母和输入、sidecar、env、adapter 的绑定仍未闭合。 |

指定冻结路径的 `git diff origin/main...HEAD` 为空，7 个指定产物均在磁盘。训练与冒烟 ZIP 都与收据 SHA 一致，内部清单逐文件通过。训练 ZIP 的脚本与 HEAD 一致，冒烟 ZIP 仅有已登记的 `h009_probe_common.py` 差异。

子集测试 **11/11** 通过。管线测试 **15/27**、取数测试 **4/9** 通过，其余因只读沙箱无法创建临时夹具而停，提权重试被工具拒绝。预注册检查只报预期的 `foreknowledge.human` 待填问题。未执行 GPU 训练。
