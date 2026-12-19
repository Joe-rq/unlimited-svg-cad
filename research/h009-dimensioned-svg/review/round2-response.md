# 双谱系评审 · 第 2 轮响应（终审轮，2026-12-19，TAG=32）

评审对象：`db17b11..a5394a5`（第 1 轮修复）+ 上轮问题是否闭环；输入 `_tmp/20261219-issue32/review/round2-input.md`。
两条谱系：codex / `gpt-6.2-sol` → `round2-gpt-6.2-sol.md`；opencode / `deepseek/deepseek-v4-pro` → `round2-deepseek-v4-pro.md`。

## 汇总

| 谱系 | P0 | P1 | P2 | P3 | 总评 |
|---|---|---|---|---|---|
| gpt-6.2-sol | 2 | 5 | 2 | 1 | 不可冻结（上轮 12 项 8 闭 4 部分 / 未闭） |
| deepseek-v4-pro | 0 | 0 | 1 | 5 | 可冻结、可开跑 GPU（上轮 12 项全闭） |

**本轮处置**：codex 的 P0 2 + P1 5 全部修复；两边 P2 / P3 能顺手修的也修了。**轮次预算（开工前定 ≤2 轮）到第 2 轮已用尽；本轮修复未再送第 3 轮双谱系复审**，改以可执行验证为主（见下），超预算处置交 Sato 定（见末节）。

## 第 2 轮 P0（全部已修）

| # | 发现 | 修复 | 验证 |
|---|---|---|---|
| P0-1（上轮 P0-5 残余） | 评分对缺失 / 损坏 / 错输入的 sidecar 返回 `{}` 后仍接受同名 SVG；模拟 100 件错输入 sidecar 仍得 A=B=1.0 判 `near` | 评分强制要求 sidecar 合法：`load_diag` 为空 / `status != ok` / `.svg` 缺失为空 / `svg_sha256` 不符 → 该件按缺失计（0），原因计入报告的 `missing_reasons` | 模拟：前 60 件完美输出 + 合法 sidecar → `near`；去掉 sidecar 同名输出 → 全部 `no_valid_sidecar`，`scored=0` → `uncertain` |
| P0-2（上轮 P0-6 残余） | 已有 sidecar 而 `env.json` 缺失时，旧件被接受、随后加载当前快照并写新 env；全命中时还会写出 `env=null` 的 finished 汇总 | 有旧结果（`gen/*.json` 或 `summary.json`）而 `env.json` 缺失 → `SystemExit`（须换 `--out`）；全部已完成分支要求 `existing_env` 非空；已有 `env.json` 保留首次记录不覆盖；快照摘要仍逐文件比对 | 代码路径 + `ResumeTests`；`env.json` 缺失拒绝分支无自动测试（需真实 main），由代码审查 + 模拟覆盖 |

## 第 2 轮 P1（全部已修）

| # | 发现 | 修复 | 验证 |
|---|---|---|---|
| P1-1 | 计划只在评分时取值范围检查，可在评分时换成任意允许值（推理侧 `--limit-*` 未持久化） | 推理把 `limits`（`--limit-l1` / `--limit-l2`）写进 `env.json` 并纳入配置指纹；评分必须读 `--gen-dir` 父目录的 `env.json`，计划必须等于 `plan_from_limits(limits)`；`check_plans` 只放行全量 (100,20) 或缩规模 (60,12)（单层评分允许按层取值） | 模拟：`env.json limits (60,12)` + 默认计划 → `plan (100, 20) differs from the inference run's limits`；`--l1-plan 60 --l2-plan 12` → `near`；`PlanFromEnvLimitsTests` |
| P1-2 | 本地快照检查在加载之后（冷缓存时 h007 loader 会先尝试 pinned / 默认分支）；手册没有快照准备步骤 | `local_snapshot()` 在任何 loader 之前解析 `--model-dir` 或标准魔搭缓存路径，没有就 `SystemExit`（K3），不会去下载；加载只传这个已存在的路径 | 代码路径；手册 §2/§3 加 `ls .../snapshots/master/config.json` 检查与「不在就停」 |
| P1-3 | 同一快照续跑可混入不同运行时（GPU / python / torch / transformers / modelscope） | 指纹加入 `runtime`（python、torch、transformers、modelscope、GPU 名）与 `limits`；`env.json` 保留首次记录 | 代码路径 |
| P1-4 | `verify_bundle` 未独立拒字节码；导入只比父目录，不比预期文件；未查入口脚本本身；manifest 缺失抛裸异常 | 显式拒 `.pyc` / `__pycache__`；逐模块核对 `__file__` 等于 `bundle/<file>`；核对入口 `__file__` 等于 `bundle/h009_modelscope_infer.py`；manifest 缺失 / 不可读干净 `SystemExit` | `BundleTests`（字节码、符号链接、必需文件、多余文件） |
| P1-5 | K1 实现只查 L1/L2、且在写文件之后；手册 K4 缺无效吞吐分支、有独立的 8 h 额度门槛 | README K1 写明「L1、L2 每层（smoke 不入评）」并在自检里自动断言；派生改为**先在内存里完成 self_check + negative guard，通过后才写任何产物**；手册补「缺计数 / 非正吞吐 → 停」与派单优先级 K3→K2→K4，额度改为「与 T_full/T_red 比较」 | `test_k1_median_threshold_is_enforced`；派生复跑 `items.jsonl` `f620834a` / `candidates.jsonl` `cd234ff3` / 123 图零差异 |

## P2 / P3

| # | 谱系 | 发现 | 处置 |
|---|---|---|---|
| P2-1 | gpt / deepseek | `prepare()` 失败记 `status=error` 且 `generation_seconds=None`，但 `load_done` 要求数字 → 不加 `--retry-failed` 也会重跑 | 已修：`status=error` 允许无计时；`ok` / `empty` / `timeout` 仍必须有数字。`test_prepare_failure_error_record_is_resumed_unless_retry_failed` |
| P2-2 | gpt | 抽不足退出前已删旧 PNG / SVG、留旧清单 | 已修：改到全部自检与负例通过后才清理并写出 |
| P3-1 | gpt | 实施记录仍写 0.996 / 旧解释；D8 未标被取代 | 已修（0.995、限定 25 件对照、D8 标「已由 D15 取代」） |
| P3-1 / P3-2 / P3-3 / P3-4 / P3-5 | deepseek | 常量测试不钉整串；manifest 缺失裸异常；env 缺失跳过摘要比对；`subset.json` 缺失裸异常；「有生成结果」是否含 empty | 全部已修：整串断言、干净 `SystemExit`、env 缺失守卫、bundle 守卫、README 写明「有生成结果 = 通过 sidecar 校验的 status=ok 输出（empty/timeout/error 算缺失）」 |

## 退出条件与预算

- 第 1 轮：codex 报 P0×7 / P1×5；第 2 轮：codex 报 P0×2 / P1×5（上轮 12 项 8 闭 4 部分 / 未闭），deepseek 报 0 / 0（上轮 12 项全闭）。两条谱系对收敛未一致。
- 第 2 轮 P0/P1 已全部修复并附可执行验证（106 项测试、缩规模端到端模拟、派生两遍逐字节一致、bundle 实包校验）。
- **按 CLAUDE.md「评审轮次失控」规则 6，开工前定的 ≤2 轮预算已到；未再开第 3 轮双谱系复审，由 Sato 定：带登记限制放行（第 2 轮修复仅自检 + 可执行验证）/ 特批第 3 轮复审 / 缩减范围 / 终止。**
