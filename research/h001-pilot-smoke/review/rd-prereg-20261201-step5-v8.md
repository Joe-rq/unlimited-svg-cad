<!-- 恢复说明：本次 codex 以 --sandbox read-only 运行，apply_patch 写文件被沙箱拒绝，故本文件由 codex 打印到 stdout 的完整评审逐字恢复，评审正文未改动。恢复者：Muse，2026-12-01。 -->

VERDICT: FAIL  
COUNTS: P0=3 P1=0 P2=0 P3=0  

只读沙箱拒绝了 `apply_patch`，因此 `~/reflect-h001/rd-prereg-20261201-step5-v8.md` 未能创建。以下为完整评审内容。

---

# h001 预注册 · 确认评审（step-5 谱系，v8）

## 范围与方法

- 本轮只确认 v7 的四个 P0 是否修对、修全，并检查第七轮修复是否引入新的 P0；未重提 `prereg.md` 残余风险清单中的已接受项。
- 已读取 `attack-list.md`、`prereg.md`、`hypothesis.md`、`standard.md`、`negatives.md`、`modal/app.py`、`scripts/verify_gate.py`、step-5 v7 与 Muse v7 评审；未读取任何 v8 Muse 评审。
- 在内存文件系统中执行 `modal/app.py` 的同一重试门块：既有 27/27 夹具通过（将 `scripts/verify_gate.py:21` 的 PREREG 路径规范到当前工作区）；新增三个边界测试均失败，见下。

## 四个 P0 核对

1. **P0-1 三档重叠：已闭合。** `prereg.md:27` 的 success 与 `prereg.md:69` 的映射 success 行都要求“哈希核对一致”；`prereg.md:29` 与 `prereg.md:68` 保留哈希不一致的 uncertain。两档互斥。
2. **P0-2 停止规则未被入口强制：未完全闭合。** 任意 `VERIFY_FAIL`、`RuntimeError` 非 OOM、`FileNotFoundError` 路径分流及 check 通过/失败锚定顺序等主体修复有效；但仍存在 P0-2a、P0-2b 两个会改变停止规则的路径。
3. **P0-3 失败分类不可执行：未完全闭合。** 有限枚举、终行异常、磁盘满与 check exit 2 映射已有改善；但未枚举的 Python 异常会默认落流为可重试，见 P0-3a。
4. **P0-4 冻结身份不可信：已闭合。** `prereg.md:31` 给出可执行的“prereg 单独 commit → GitHub main push → receipt 再 commit push”程序，并如实披露探索性 PASS 已见、不能倒填时间线、不是强盲预注册；披露诚实。

## Findings

### P0-2a — `SMOKE_FAIL` 后下游产物缺失仍可重试

- **编号**：P0-2a（v7 P0-2 未修全）
- **级别**：P0
- **位置**：`modal/app.py:133`、`modal/app.py:211`、`modal/app.py:233`；`prereg.md:19`
- **问题**：重试门只识别 `SMOKE_PASS + VERIFY_PASS + check 通过` 的整体 PASS，没有直接识别 `SMOKE_FAIL`。若训练已以 loss 非有限或末步不下降打印 `SMOKE_FAIL`，但在 verify/check 写日志前被抢占，`check_state` 保持 `missing`，日志又没有 Python Traceback，门会放行下一次 attempt。并且 train 结束后直到 check 后才执行 `volume.commit()`，抢占时 `smoke.log` 可能不可见。这违反 `prereg.md:19` 的“loss 不降不重试”。同一门块实测：`SMOKE_FAIL + 无 verify/check 产物 → allow`，应为 `block`。
- **建议**：train 结束后立即 `volume.commit()` 并持久化退出码；在允许“无产物/被抢占”重试前，用锚定正则检查上一尝试 `smoke.log` 的 `^SMOKE_FAIL\b`，命中即 exit 2；增加“SMOKE_FAIL 且 check.log 缺失”的夹具。

### P0-2b — check 契约命中可覆盖终行基础设施分类

- **编号**：P0-2b（第七轮新引入）
- **级别**：P0
- **位置**：`modal/app.py:125`、`modal/app.py:133`；`prereg.md:28`、`prereg.md:76`
- **问题**：门在读取终行异常前就无条件执行 `check_state == "contract"` 拦截。若上一尝试最终因 CUDA OOM 中断，但日志中途有一条独立的 `TypeError` token 使 check.sh 报契约模式，门会判 `block`；而 `prereg.md:76` 明确规定 check 两行只在 train 与 verify 均通过时定档，终行 OOM 应属基础设施 uncertain 并允许重试。同一门块实测：`终行 CUDA OOM + 中途独立 TypeError + check TypeError 命中 → block`，按预注册应为 `allow`。
- **建议**：先确定 train/verify 状态；只有 train 与 verify 均通过时，才用 check 的契约命中拦截重试。train 已失败时按终行异常分类，避免中途 token 覆盖基础设施定性；增加对应夹具。

### P0-3a — 未枚举的 Python 异常默认放行重试

- **编号**：P0-3a（v7 P0-3 未修全 / 第七轮枚举引入的默认放行）
- **级别**：P0
- **位置**：`modal/app.py:152`、`modal/app.py:170`；`prereg.md:19`、`prereg.md:28`、`prereg.md:29`
- **问题**：`code_exc` 只匹配九类代码缺陷；出现 `IndexError`、`NameError`、`ZeroDivisionError` 等未枚举 Python 异常时，门没有拦截分支，默认放行。按 `verdict_rules`，这些情况落入 uncertain 的“其余一切”，但它们不是 `stopping_rule` 允许重试的基础设施原因，因此仍不应开下一次 attempt。同一门块实测：`终行 IndexError → allow`，应为 `block`。这说明有限枚举没有闭合，且门把“非基础设施 uncertain”误当成可重试。
- **建议**：对任何 Python Traceback 默认 fail-closed，只有终行明确命中基础设施允许清单时才放行；或补全枚举并确保所有未枚举异常都拦截。增加 `IndexError`、`NameError`、`ZeroDivisionError` 等夹具。

## 结论

P0-1、P0-4 已修对；P0-2、P0-3 仍有上述三个 P0。已接受的 P1/P2/P3 残余风险未计入本轮 findings。

VERDICT: FAIL  
COUNTS: P0=3 P1=0 P2=0 P3=0  
SUMMARY: 三档互斥与冻结程序已修对，但重试门仍有三处会改变停止规则的 P0 缺口。
