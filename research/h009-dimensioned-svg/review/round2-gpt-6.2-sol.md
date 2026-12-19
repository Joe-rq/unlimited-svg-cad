**终审结论：`a5394a5` 不可冻结，也不可启动 GPU 冒烟。** 正式评分仍可把错输入的 SVG 判为有效，我用冻结 L1 子集复现了「不确定」变成「差得近」。续跑也缺少把旧结果绑定到原模型快照的必要校验。上轮 12 项中，7 项闭环，5 项部分闭环或未闭环。

## P0 · 冻结阻断

| 问题 | 证据 | 建议 |
|---|---|---|
| **上轮 P0-5 未闭环：评分仍接受错输入、孤立或缺哈希的 SVG。** | `load_diag()` 遇到缺失、损坏或输入哈希不符的 sidecar 返回 `{}`。主循环只在 sidecar 非空时检查状态，只在哈希字段有值时检查哈希。我用只读模拟给冻结 L1 的 100 件提供错输入 sidecar 和同名 SVG，正式入口仍得到 `scored=100`、`A=B=1.0`，判「差得近」。把这些输出按缺失处理后，判「不确定」。冻结清单、裁图与目标的逐件哈希、打包端核验均已补齐。[sidecar 读取](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_score.py:544) · [正式评分入口](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_score.py:631) · [打包校验](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_make_modelscope_bundle.py:54) | 正式评分和 K2 都只接纳输入身份、运行身份、`status=ok` 和原始 SVG 字节哈希全部匹配的结果。其他件按缺失计分并记录原因。 |
| **上轮 P0-6 未闭环：缺失 `env.json` 时，旧件可被归到新模型快照。** | 静态指纹覆盖路径和请求参数，sidecar 没有快照身份。已有部分结果而 `env.json` 缺失时，代码先接受旧件，再加载当前快照。快照比对只在旧 `env.json` 存在时执行，随后新环境被写入同一目录。全部命中时，还可直接写出 `env=null` 的 `finished` 汇总。正常保留 `env.json` 的续跑已能拒绝摘要变化，`ok` 缺 SVG 哈希也已被拒绝。[静态指纹](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_modelscope_infer.py:286) · [续跑分支](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_modelscope_infer.py:304) · [快照比对](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_modelscope_infer.py:350) · [sidecar 落盘](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_modelscope_infer.py:388) | 每件绑定含模型摘要的运行身份。有旧件却缺有效环境凭据时停止。全完成时的汇总恢复也要核对历史记录的运行身份。 |

## P1 · 判据与执行路径

| 问题 | 证据 | 建议 |
|---|---|---|
| **上轮 P0-5 的计划校验只闭合了取值范围，实际计划仍可在评分时换掉。** | 推理接受任意非负 `--limit-*`，计划未持久化为评分必须核对的凭据。同一批只有前 60/12 件的结果，评分接受全量默认值，也接受显式缩量值。即使前 60 件全对，全量口径会因 `60 < 90` 判「不确定」，缩量口径可判「差得近」。[推理参数](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_modelscope_infer.py:253) · [评分计划](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_score.py:624) · [L1 守卫](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_score.py:289) | 在看正式结果前记录冒烟派单及获准计划。推理和正式评分共用该计划，并拒绝冲突值。单层评分仍可按这份计划取对应层。 |
| **上轮 P0-6 的本地快照限制只在加载之后执行。** | 冷缓存时，复用的 h007 loader 仍会尝试 pinned 和默认分支，h009 要等加载函数返回才拒绝。显式 `--model-dir` 只凭 `config.json` 就进入 `local-snapshot` 分支，无法证明它是指定的 ModelScope 快照。手册新环境步骤也没有准备该快照的命令。[h007 loader](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h007_modelscope_bench.py:50) · [h009 来源检查](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_modelscope_infer.py:342) · [手册环境步骤](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h009-dimensioned-svg/MODELSCOPE-INFER.md:36) | h009 在加载前解析并核验指定快照，缺失时直接触发 K3。手册给出快照准备与核对步骤。 |
| **新回归：同一快照续跑时可混入不同运行时。** | GPU、Python、PyTorch、Transformers 等只写入环境记录，不参与续跑比对。换实例或依赖后，旧件可继续复用，`env.json` 则被最后一次运行覆盖。这样无法从落盘记录确定哪些件在哪套运行时生成。[指纹字段](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_modelscope_infer.py:286) · [环境记录与覆盖](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_modelscope_infer.py:350) | 把影响生成的运行时身份纳入续跑比对，保留首次运行环境。 |
| **上轮 P0-7 部分闭环：六个必需文件、额外文件和符号链接均有检查，字节码与入口身份仍有缺口。** | `verify_bundle()` 没有独立禁止 `.pyc` 或 `__pycache__`，现有测试只覆盖未列进 manifest 的缓存。导入检查比较父目录，未核对每个模块的预期文件，也未核对当前执行的入口是否就是已验副本。当前 ZIP 的五份脚本均与仓库一致。[包校验](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_modelscope_infer.py:82) · [入口与导入检查](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_modelscope_infer.py:270) · [现有测试](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/test_h009_modelscope_infer.py:205) | 独立拒绝字节码与缓存目录，核对入口及四个依赖的预期文件路径。 |
| **上轮 P0-4 部分闭环：S5 算术已统一，K1 范围和 K4 手册仍有分歧。** | S5 的 `90/18`、`54/11` 均正确。README 写 K1 检查「每层」，实现只查 L1/L2，且在写出清单后才检查。K4 手册漏了 README 的缺计数停跑分支，还留有独立的 8 h 额度门槛。例如剩余 7.5 h、预计全量 7 h 时，两处给出不同指令。[K1 实现](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_make_subset.py:303) · [自检执行顺序](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_make_subset.py:537) · [README 判据](/Users/qrq/AI/code/02-work/unlimited-svg-cad/docs/experiments/exp003-dimensioned-baseline/README.md:167) · [手册额度](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h009-dimensioned-svg/MODELSCOPE-INFER.md:17) · [手册派单](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h009-dimensioned-svg/MODELSCOPE-INFER.md:63) | 明确 K1 是否覆盖 smoke，并在发布产物前执行。把 K2、无效或零吞吐、K4 和剩余额度写成一套有优先级的派单规则。 |

## P2 · 记录与诊断

- **准备阶段失败会在未加 `--retry-failed` 时自动重试。** `prepare()` 异常记录 `generation_seconds=None`，但 `load_done()` 先要求该字段为数字，随后才判断 `retry_failed`。建议按状态校验计时字段，并明确失败重试策略。 [诊断生成](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_modelscope_infer.py:156) · [续跑校验](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_modelscope_infer.py:195)
- **抽不足会退出，但复用旧目录时会先删 PNG/SVG，再留下旧清单。** 当前冻结名单已抽满 `3/100/20`。建议在临时目录完成派生和自检，成功后再发布。 [清理顺序](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_make_subset.py:417) · [抽不足退出](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_make_subset.py:485)

## P3 · 文案

- 实施记录仍写数字全错的 F1 为 `0.996`，并把 `<0.85` 解释成几何退化。README 已更新为 `0.995`，并把解释限于这 25 件对照。建议同步这段历史说明，并把 D8 标明由 D15 取代。 [实施记录](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h009-dimensioned-svg/implementation-notes.md:34) · [README 对照表](/Users/qrq/AI/code/02-work/unlimited-svg-cad/docs/experiments/exp003-dimensioned-baseline/README.md:108)

## 上轮已闭环的 7 项

| 项目 | 闭环证据 |
|---|---|
| **P0-1 包目录冲突** | ZIP、日志和输出已移到 `bundle/` 外，两条推理命令均加 `-B`。现有 ZIP 与回执相符。 [解压](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h009-dimensioned-svg/MODELSCOPE-INFER.md:24) · [冒烟](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h009-dimensioned-svg/MODELSCOPE-INFER.md:50) · [正式运行](/Users/qrq/AI/code/02-work/unlimited-svg-cad/research/h009-dimensioned-svg/MODELSCOPE-INFER.md:74) |
| **P0-2 不可渲染召回** | 六项有定义的召回全部归零，无参考的仍为 `None`。XML 合法但不可渲染的回归测试通过。 [评分](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_score.py:171) · [测试](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/test_h009_score.py:117) |
| **P0-3 K2 判定字段** | K2 已改读正式评分的 `renderable`，使用同一个 `eval_render.score_one()` 路径。输入结果的可信性仍受上述 P0-5 阻断。 [K2](/Users/qrq/AI/code/02-work/unlimited-svg-cad/docs/experiments/exp003-dimensioned-baseline/README.md:176) · [渲染入口](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_score.py:143) |
| **P1-1 PID 锁竞争** | 改为持有非阻塞排他 `flock`，退出时关闭文件描述符，锁文件保留。 [加锁](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_modelscope_infer.py:214) · [释放](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_modelscope_infer.py:411) |
| **P1-2 超时与计时** | `prepare` 和 `generate` 分开计时，只有 `BackendTimeout` 置超时，相关假后端测试通过。 [实现](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_modelscope_infer.py:146) |
| **P1-3 confirm36 口径** | README 写清共享的生成请求、失败处理差异、120 s 与快照证据，并把 `0.9357` 归到 `rows[].base_f1`。 [参照说明](/Users/qrq/AI/code/02-work/unlimited-svg-cad/docs/experiments/exp003-dimensioned-baseline/README.md:129) |
| **P1-4 抽样配额与 P1-5 判决精度、P1-6 PyMuPDF 覆盖** | **P1-4** 抽不足已硬失败，规则明确重复 `part_id` 跳过后不补额。**P1-5** 冻结文档明确用报告里的六位均值判档，与实现一致。**P1-6** 缺 PyMuPDF 真值即退出，两套覆盖计数均为 20。 [抽样规则](/Users/qrq/AI/code/02-work/unlimited-svg-cad/docs/experiments/exp003-dimensioned-baseline/README.md:55) · [判决精度](/Users/qrq/AI/code/02-work/unlimited-svg-cad/docs/experiments/exp003-dimensioned-baseline/README.md:198) · [PyMuPDF 覆盖](/Users/qrq/AI/code/02-work/unlimited-svg-cad/scripts/h009_score.py:488) |

上表合计 **8 项闭环、4 项部分闭环或未闭环**。

**只读核验范围**：六份冻结依赖脚本、`subset.json`、`ruler_selftest.json` 和取数清单在指定 diff 中未改。现有 `items.jsonl`、`candidates.jsonl` 的哈希与冻结值一致，123 件裁图和目标逐件哈希全部匹配。ZIP 的 129 个清单文件全部匹配，五份脚本与仓库一致，包内未发现目标 SVG 或 canary 字段。我独立运行了 15 项无需写盘的测试，全部通过。102 项全量测试是上轮记录，本轮未重跑；未执行远端整链路或启动 GPU，仓库未改动。
