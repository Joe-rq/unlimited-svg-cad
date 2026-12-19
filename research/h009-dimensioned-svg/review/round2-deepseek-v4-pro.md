评审完成。以下只读复审了 `db17b11..a5394a5` 的 diff 与第 1 轮 P0/P1 的闭环证据，未改任何文件。

---

# 双谱系评审 · 第 2 轮（终审）· h009 基线（#32）

## 总评

**可冻结、可开跑 GPU。** 第 1 轮 gpt-6.2-sol 的 7 项 P0 + 5 项 P1 全部真实闭环（逐条有 file:line 证据，见下）；本轮 diff 未引入新的 P0/P1。以下 P2/P3 均为登记项，不改变判决、不破坏可复现性，也不影响冻结。

## 一、第 1 轮 P0/P1 闭环核对（已逐条验证）

| 项 | 闭环证据 | 结论 |
|---|---|---|
| P0-2 不可渲染仍给文字命中分 | `h009_score.py:171-177` 在 `renderable=False` 时对 6 个召回键有定义者一律置 0.0；`test_h009_score.py:118` 覆盖 XML 合法 + 坏 viewBox | ✅ 闭 |
| P0-5 评分可消费错版子集/错输入/残留 SVG/任意计划 | `h009_score.py:67` `FROZEN_ITEMS_SHA256`；`:135-140` `check_item_hashes` 逐件核裁图/目标哈希；`:249-258` `check_plans` 只放行 (100,20)/(60,12)；`:641-645` sidecar `svg_sha256`/`status` 参与判定；`h009_make_modelscope_bundle.py:54-58` 打包前核冻结清单哈希 | ✅ 闭 |
| P0-6 续跑混用模型/配置、`ok` 缺 `svg_sha256`、允许回退 | `h009_modelscope_infer.py:287-292` 静态配置指纹；`:306-315` env.json 指纹不符即退；`:345-347` 强制 `local-snapshot`；`:206-209` `ok` 必须带匹配 `svg_sha256` | ✅ 闭 |
| P0-7 校验目录≠import 来源、必需清单只有 items.jsonl、放行 pycache | `:271-279` 先 verify 再 `sys.path.insert` 并断言三个模块 `__file__` 都在校验目录；`:51-52` `REQUIRED` 6 文件；`:103-114` 拒多余文件/符号链接/字节码 | ✅ 闭 |
| P1-1 PID 锁并发窗口 | `:214-231` `fcntl.flock(LOCK_EX|LOCK_NB)` 持有到进程结束；`test_h009_modelscope_infer.py` LockTests 覆盖同进程拒/子进程死可接管 | ✅ 闭 |
| P1-2 超时与计时混用 | `:163-175` `prepare_seconds`/`generation_seconds` 分开；`timeout` 仅 `BackendTimeout` 置真（`:169-171`）；旧 `0.98×` 外部重算已删 | ✅ 闭 |
| P1-4 抽不足只告警 | `h009_make_subset.py:488-491` 抽不足改 `SystemExit` | ✅ 闭 |
| P1-6 PyMuPDF 静默跳过缺件 | `h009_score.py:488-490` `score_real` 缺 PyMuPDF 真值即 `SystemExit` | ✅ 闭 |
| P0-4 K1 未自动执行 | `h009_make_subset.py:324-325` `self_check` 每层 GT-vs-GT 中位 ≥0.98 自动断言（`GT_MEDIAN_MIN=0.98`，`:67`） | ✅ 闭 |
| P0-1 / P0-3 / P1-3 / P1-5 | 均为文档口径修正（手册重写、K2 改走正式渲染路径、confirm36 参照表述、决策精度） | ✅ 闭（见材料，非代码） |

第 1 轮 deepseek 系的 3×P2 + 6×P3 已按规则登记，未引入回退。

## 二、本轮新发现（P2/P3，登记项）

**P2-1** `h009_modelscope_infer.py:201-203` + `:164`/`:174` — prepare 失败的错误记录会被每次续跑无条件重跑，违反手册 §7「timeout/error 加 `--retry-failed` 才会重跑」。
- 证据：`load_done` 对 `generation_seconds` 做 `isinstance(sec,(int,float))` 校验，`None` 直接 `return None`；而 `infer_one` 在 `prepare()` 抛非超时异常时 `t_gen` 保持 `None`、`generation_seconds` 为 `None`；`test_h009_modelscope_infer.py:99-108` 钉死了该行为（`assertIsNone(out["generation_seconds"])`）。
- 影响：不改判决、不混环境（指纹仍匹配，重跑产出同一次失败）；只是坏图/坏 prepare 的件每次续跑都会重试一次，浪费少量 GPU。图像在推理前已按 `input_sha256` 校验，故实际少见。
- 建议：对 `status="error"` 且 `generation_seconds is None` 的记录写哨兵值（如 `0.0`），或把 `generation_seconds` 的强制校验限定到 `status=="ok"`。

**P3-1** `test_h009_score.py:146-150` — `test_frozen_constants_are_the_documented_ones` 只断言哈希长度 64 与 plan 成员，不核对 `FROZEN_ITEMS_SHA256 == "f620834a…"` 文档值。常量今天是对的（与 README 一致），但该测试守不住未来手滑。建议直接断言整串相等。

**P3-2** `h009_modelscope_infer.py:86` — `verify_bundle` 先 `read_text("manifest.json")` 再校验，manifest.json 缺失时抛裸 `FileNotFoundError` 回溯而非干净的 `SystemExit`。建议先 `is_file()` 守卫。

**P3-3** `h009_modelscope_infer.py:306-315` + `:352-354` — `env.json` 被手动删除、但 `gen/*.json` sidecar 仍在时，`existing_env=None` 会跳过 `model_files_sha256` 比对，换一个模型快照（配置指纹相同）续跑会混结果。守卫的有效前提是 env.json 与 sidecar 同生命周期；手动删 env.json 属契约外操作。建议：sidecar 已存在而 env.json 缺失时报错要求换 `--out`。

**P3-4** `h009_make_modelscope_bundle.py:55-58` — 从 `subset.json["files"]["items_sha256"]` 取值无 KeyError 守卫，subset.json 缺失/旧结构时抛裸回溯。建议显式捕获并 `SystemExit`。

**P3-5（口径澄清，非 bug）** `h009_score.py:212` `missing_outputs = not svg_present` + `h009_modelscope_infer.py:392-394`（仅 `svg` 非空才写文件）— `status="empty"` 的结果无 SVG 文件，被计入 `missing_outputs`，即 90% 守卫把「空输出」当作「无生成结果」。若底模对多件返回空，会被判「不确定」而非「差得远」（两者读数本应都是 0）。守卫方向保守、不会误判 near/far，但建议在 README 明确「有生成结果」是否含 empty。

## 三、退出条件与结论

按项目规则（评审预算 ≤2 轮）本即最后一轮。触发条件为「本轮无新 P0/P1」：第 1 轮 P0/P1 全部闭环，本轮 diff 仅登记 1×P2 + 4×P3，均不改变判决、不破坏可复现性、无冻结文件被改、无数据泄漏（`display_path`/`_display_path` 已把汇总里的本地绝对路径相对化）。**结论：冻结，开跑 GPU。**
