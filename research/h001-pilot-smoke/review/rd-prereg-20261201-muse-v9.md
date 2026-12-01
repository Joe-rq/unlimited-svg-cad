VERDICT: PASS
COUNTS: P0=0 P1=0 P2=0 P3=3

# h001 预注册 · 确认评审（v9，Muse lineage）

范围：只验第八轮的三处修复（v8 的三个 P0）+ 找新 P0。v7 接受的残余风险（P1-1 至 P1-5、P2-1、P2-2、P3-1、Muse v7 P2/P3）不在本次范围，不重复判。

## 已闭合的三个 P0

**P0-2a（loss SMOKE_FAIL 识别 + train 后 commit）——已修对。** 门现在只认两条 loss 文本（`SMOKE_FAIL: loss did not decrease` 与 `SMOKE_FAIL: only N/M steps`），我对照 train_lora.py 逐条核过：loss 分支在 524/527 行打印这两条；数据未就绪在 297/306/417/422 行打印的是 `data file missing` / `dataset is empty` / `dataset has N samples, need 8` / `--smoke-steps and --smoke-samples must be >= 1`，四条都不含 loss 文本、不匹配正则——裸 SMOKE_FAIL 误拦数据未就绪的坑已避开。`volume.commit()` 在 train 结束后立即执行（app.py 242 行附近），smoke.log 在 verify/check 前已持久化，抢占后门仍可见。夹具四条（loss 两条 → block、数据 SMOKE_FAIL → allow、loss + check 契约命中 → block）全部通过。

**P0-2b（check 契约命中覆盖终行基础设施分类）——已修对。** check 的 contract/error 拦截现在要求 `train_ok`（SMOKE_PASS + VERIFY_PASS），与 prereg「check.sh 的两行只在 train 与 verify 均通过时定档」一致。终行 CUDA OOM + 中途 TypeError + check TypeError 命中的夹具现为 allow；train+verify 通过 + check 契约命中的既有夹具仍为 block；train+verify 通过 + check infra（429）仍为 allow；train+verify 通过 + check error 仍为 block。四种组合各得其所，无一错位。

**P0-3a（未枚举异常默认放行）——已修对。** 九类 code_exc 枚举已删，终行 Traceback 默认 fail-closed：除基础设施白名单与 SystemExit: 0/2 外一律 block。TimeoutError 已进白名单，且与 prereg 的基础设施定义逐字一致。夹具：IndexError / NameError / ZeroDivisionError → block；TimeoutError → allow；SystemExit: 0/2 → allow；截断 Traceback（无异常行）→ block。43/43 夹具通过（31 门用例 + 12 prereg 文本检查），无回归。

prereg 与门逐字一致：failure 档已改为 fail-closed 默认 + SMOKE_FAIL 区分说明 + TimeoutError 白名单；宣判映射新增 loss SMOKE_FAIL 行；check 退出码与 stopping_rule 未动。`check_prereg.py check` 通过。

## 新 P0：无

我按攻击清单逐项过了一遍第八轮改动：SMOKE_FAIL 文本的顺序（loss 检查在 train_ok 之前，loss 与终行异常在真实日志里互斥——loss 打印在训练循环结束后，异常终行时到不了那行）、train_ok 的定义（SMOKE_PASS + VERIFY_PASS，缺一不可）、commit 失败时的行为（commit 抛错则 forward_smoke 中断，attempt 目录已存在且计入上限，门见空目录按 infra 放行——与抢占同一处理，不产生新漏洞）、fail-closed 默认与 verify 失败的先后（VERIFY_FAIL 检查在终行原因之前，数据未就绪仍经 verify 拦住——这是第七轮既有的 fail-closed 行为，不是第八轮引入的）。均未发现改变档位、停止规则、核心契约或冻结身份可信度的新问题。

## P3（不阻塞，均已接受为残余）

- **P3-1** 两条 loss SMOKE_FAIL 检查是未锚定的子串匹配（无 `^`）。train_lora.py 只在 loss 分支打印这两个字符串，真实日志上与锚定等价，无行为影响；锚定只是让意图更明确。
- **P3-2（第八轮前已存在）** 非 Traceback 崩溃（如 segfault、信号杀死）没有终行异常可供门分类，按 infra 放行。prereg 的代码缺陷档未明确覆盖非 Python 崩溃。门自始只读 Traceback 块，非第八轮改动。
- **P3-3（第八轮前已存在）** 数据未就绪经 VERIFY_FAIL 拦住重试（fail-closed）。prereg 未明说数据未就绪是否可重试（stopping_rule 的重试清单不含它）。第七轮 ANY-VERIFY_FAIL 规则的既有行为，非第八轮改动。

## 结论

三个 P0 全部修对且有夹具覆盖，无新 P0。按约定的停手线（v9 确认无新 P0 即可冻结），本 lineage 认为可以冻结。冻结程序按 prereg 的 limitations：prereg.md 单独 commit → 推 GitHub main → receipt 再 commit 推送。

---
VERDICT: PASS
COUNTS: P0=0 P1=0 P2=0 P3=3
SUMMARY: 三个门 P0 全部修对且夹具覆盖，无新 P0，可以冻结。
