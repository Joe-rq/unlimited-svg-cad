# 双谱系评审 · 第 1 轮响应（2026-12-19，TAG=32）

评审对象：`h009-baseline` 分支 `db17b11`（相对 `main`）。输入：`_tmp/20261219-issue32/review/round1-input.md`（判据 README、implementation-notes、pr-ready 响应、JSON 摘要、scripts diff）。
两条谱系：codex / `gpt-6.2-sol`（GPT 系）→ `round1-gpt-6.2-sol.md`；opencode / `deepseek/deepseek-v4-pro`（DeepSeek 系）→ `round1-deepseek-v4-pro.md`。
（原配的 `magpie/stepfun-cn/step-5` 撞额度 402、`magpie/zhipu/glm-5.4` 撞周限额，按降级链换 opencode 内非 OpenAI 系模型，仍为两谱系。）

## 汇总

| 谱系 | P0 | P1 | P2 | P3 | 总评 |
|---|---|---|---|---|---|
| gpt-6.2-sol | 7 | 5 | 3 | 1 | 不可冻结，先修 P0 并用假后端走通手册 |
| deepseek-v4-pro | 0 | 0 | 3 | 6 | 可冻结、可开跑 GPU |

**本轮处置**：P0 7 + P1 5 全部修复（见下）；P2 / P3 按项目规则登记（能改变判决或可复现性的已在 P0/P1/P2 中修掉的除外），不修改。

## P0（全部已修）

| # | 谱系 | 发现 | 修复 | 验证 |
|---|---|---|---|---|
| P0-1 | gpt | 手册命令会被自己的包校验拦住：zip、`out/`、`run.log` 都在解压目录（`bundle/`）里，`verify_bundle` 判为多余文件 | 手册改为：zip 放 `/mnt/workspace/usvg-h009/`，解压到 `bundle/`，日志 / 输出在 `bundle/` 之外；所有命令加 `python -B`（不写 `__pycache__`）；先 `sha256sum` 对 `bundle.json.zip_sha256` | 手册步骤 3–6 重写；`verify_bundle` 测试覆盖多余文件 / 字节码 / 符号链接 |
| P0-2 | gpt | 评分对不可渲染输出仍给文字命中分（README 写「不可渲染记 0」） | `score_item`：`renderable=False` 时，`dim_token_recall` / `dim_numeric_recall` / `dim_exact_recall` / `token_recall` / `numeric_recall` / `exact_text_recall` 有定义者一律记 0.0 | `test_xml_valid_but_unrenderable_output_gets_zero_recall`（XML 合法 + 坏 viewBox → renderable=False、全部召回 0） |
| P0-3 | gpt | K2 用生成 `status` 代替「不可渲染」 | K2 改为：冒烟 3 件按正式评分同一条渲染路径 `h009_score.py --layers smoke` 判 `renderable=false`；手册步骤 4 改为取回冒烟结果由 AI 本地判 | README K2 + 手册 §4 |
| P0-4 | gpt | 缩规模 / 停跑 / S5 规则互相矛盾：150 s 与 9 h 两套门槛；缩规模后 S5 永远达不到 90/18；K1 的 0.98 中位门槛未自动执行 | 统一为一条派单规则（吞吐 r、T_full、T_red；T_full>9 h 且 T_red≤9 h → 缩规模，T_red>9 h → 停）；S5 改为计划件数的 90%（全量 90/18，缩规模 54/11）；K1 中位 ≥ 0.98 写进派生 `self_check` 自动断言（不过则脚本退出） | README K1/K2/K4/S5/白名单重写；`h009_make_subset.py` self_check 断言；`self_check` 用真实两遍产物复核（中位 0.9999 / 1.000） |
| P0-5 | gpt | 评分可消费错版子集 / 错输入 / 残留 SVG；计划可任意前缀；打包未核冻结清单 | `FROZEN_ITEMS_SHA256` 常量校验 `items.jsonl` 哈希；`check_item_hashes` 逐件核裁图 / 目标哈希；计划只允许 `(100, 20)` 或 `(60, 12)`；sidecar 的 `svg_sha256` / `status` 参与判定（不符按缺失）；打包脚本对 `subset.json` 的 `files.items_sha256` 核 `items.jsonl` | 新测试 `ItemHashTests`、`test_frozen_constants_are_the_documented_ones`；真实包重打前过同一校验 |
| P0-6 | gpt | 续跑可混用不同模型 / 配置；`ok` 缺 `svg_sha256` 也接受；模型加载允许回退默认分支（与「本地快照」冻结口径冲突） | 每个 sidecar 带静态配置指纹（bundle manifest 哈希、revision、model-dir、时限、GREEDY 参数）；`env.json` 指纹或模型快照逐文件摘要不同即 `SystemExit`（须换 `--out`）；`ok` 必须带匹配的 `svg_sha256`；`model_source != local-snapshot` 拒绝运行 | `ResumeTests`（指纹不符 / 缺字段 / 缺 svg_sha256 均不信任）；`env` 现有比对 |
| P0-7 | gpt | 校验目录与 import 来源可不同；必需清单只有 `items.jsonl`；放行 `__pycache__` | 顶层不插 `HERE` 到 `sys.path`；`main` 先 `verify_bundle` 再 `sys.path.insert(0, bundle.resolve())`，import 后断言 `infer_service` / `deploy_bestofn` / `h007_modelscope_bench` 的 `__file__` 都在校验目录；`REQUIRED` = 5 个脚本 + `items.jsonl`；拒绝符号链接、字节码文件与未列入 manifest 的文件 | `BundleTests` 新增符号链接、多余文件、字节码、缺必需文件用例 |

## P1（全部已修）

| # | 谱系 | 发现 | 修复 |
|---|---|---|---|
| P1-1 | gpt | PID 文件锁有并发窗口 | 改用 `fcntl.flock(LOCK_EX|LOCK_NB)` 持有到进程结束（内核在进程死时自动释放）；`out/run.lock` 留文件不删；测试：同进程第二把锁被拒、子进程退出后可被接管 |
| P1-2 | gpt | 超时诊断与 `generation_seconds` 混用计时范围 | `prepare_seconds` 与 `generation_seconds` 分开计时；`timeout` 只由 `BackendTimeout` 置真（不在外部重算 0.98×）；`hit_token_limit` 注明与 `run_one.hit_limit` 同判据、不单独证明截断 |
| P1-3 | gpt | confirm36 与 h009 的「同一条调用」表述过强（h007 走 `greedy_reference()` 带重试与 selector 过滤、120 s 时限、master 快照无哈希） | README 推理口径 / 参照系与 hypothesis 改为按可证范围表述：共享 GREEDY 生成请求，不共享失败处理与身份证据；0.9357 = `rows[].base_f1` 聚合（非 `mean_f1_selected`） |
| P1-4 | gpt | 分族配额按候选视图数算，跳过已用 part 不补额；抽不足只告警 | 派生抽不足计划件数改 `SystemExit`（不产出子集）；README 写清配额、余数、并列、层序、`part_id` 去重键（冻结 draw 三层均抽满） |
| P1-5 | gpt | 判决用提前舍入的读数（阈值附近可能变档） | README 决策规则写明：A、B 就是报告里的 6 位小数均值（逐件 line_f1 6 位、召回 h006 的 4 位），阈值比较直接对这些报告值做、不再提高精度 |
| P1-6 | gpt | 真实图臂的 PyMuPDF 侧可静默跳过缺件 | `score_real` 要求每个 part 都有 PyMuPDF 真值 SVG，否则 `SystemExit`；summary 加 `n_pymupdf_readings` / `n_cairo_readings` |

## P2 / P3（登记，不改）

| # | 谱系 | 发现 | 处置 |
|---|---|---|---|
| P2-1 | gpt | 准入定义（外来墨）与产物路径需写实；绝对 `--manifest` 进公开汇总 | 外来墨公式已写进 README；`display_path()` 把汇总里的 manifest 路径相对化 |
| P2-2 | gpt | 复跑命令未声明渲染依赖 / 字体；默认 `data/draftforge-subset/candidates.jsonl` 仍是旧版 | README 复跑补依赖段；`data/draftforge-subset/candidates.jsonl` 已与 `fix-run1/out` 同步（data/ 不入库） |
| P2-3 | gpt | seed 硬链接会让损坏传播 | 已改复制（本已修，见上） |
| P2-1 | deepseek | `decide()` 无可渲染率守卫（大批不可渲染 → 按 0 判 far） | 登记：规则明文 `unrenderable = 0`，大批不可渲染属极端环境问题，由 K2（冒烟）与诊断报告的可渲染率兜底；不改判决规则 |
| P2-2 | deepseek | README 未写 882 s（0.98×）超时 | 已在推理口径写明 |
| P2-3 | deepseek | —（同上） | — |
| P3-1 | gpt | 自检表 0.996 应为 0.995；F1<0.85 的解释过强 | 已改（0.995 + 限定为这 25 件对照、非纯几何退化） |
| P3-1..6 | deepseek | A10 措辞、0.9357 来源、`min_dim` 语义、派生统计不可由入库产物复算、`load_done` 字段校验、`part_id` 去重键 | A10 / 0.9357 / min_dim / 派生统计说明已写进 README / hypothesis；`load_done` 已补字段校验（status、generation_seconds、svg_sha256）；去重键已写清 |

## 第 1 轮修复后的复验

- 四个测试套件：fetch 13 · make_subset 25 · score 34 · infer 30 = **102 项全过**。
- `h009_score.py --selftest` 与提交版逐字节一致；`--real` 重生成（summary 新增 `n_pymupdf_readings` / `n_cairo_readings`）。
- 两遍全量派生：`items.jsonl` `f620834a…` 不变；`candidates.jsonl` `cd234ff3…` 不变；新 K1 中位断言通过。
- bundle 重打：`bundle.json` 更新；真实包 `verify_bundle` 通过（129 文件，`python -B`）。
