# pr-ready 响应 · #32 h009 baseline（2026-12-19）

三视角并行审查（sibling / concurrency-resource / boundary）在 `12ac25e` 上跑的。原始报告未入库（`.claude/notes/pr-ready/*-32.md`）；本文件是逐条处置记录。

**汇总**：P0 = 0 · P1 = 3 · P2 = 22 · P3 = 35（三份合计）。
P1 全部修复；P2 修 16、登记 6（说明理由）；P3 修 5、登记其余。

## P1（全部已修）

| # | 发现 | 处置 |
|---|---|---|
| 边界 P1-1 | 冒烟缩规模 `--l1-plan 60` 只改 `min_scored`，计分池仍是全部 100 件，未跑的 40 件按 0 计 → 完美输出也必判「差得远」；`MIN_DIM_N=60` 与前 60 件实际 50 件带数字尺寸矛盾 | 新增 `plan_items()`：评分按 `--l1-plan` / `--l2-plan` 截取冻结顺序前 N 件；守卫门槛改按计划规模：`min_scored = ceil(0.9·plan)`、`min_dim = ceil(0.6·plan)`（整数向上取整）。端到端模拟：前 60 件完美输出 → `near`（修前 `far`）；不传 plan → `uncertain`（60 < 90）。记入 Deviations D13 |
| sibling P1 / 边界 P2-9 | `real_scores.json` 写入本机绝对路径 `/Users/qrq/...` | `_display_path()` 把仓内路径相对化，重生成 `real_scores.json`（唯一差异行）；新增扫描确认新产物无 `/Users/` |
| 并发 P1-1 | 推理 sidecar 非原子写，截断 / 空文件让续跑 `json.loads` 抛错，永久卡死（与手册「重起执行同一条命令即可」矛盾） | `.json` / `.svg` / `heartbeat` / `rows` / `summary` / `env` 全部 tmp + `fsync` + `os.replace`；损坏 / 截断 / 别的输入的 sidecar 视为未完成重跑（`load_done()`）；恢复时核验 `.svg` 存在且 `svg_sha256` 匹配 |

## P2（修复）

| # | 发现 | 处置 |
|---|---|---|
| 并发 P2-1 | 完成判定只看 sidecar，不核 `.svg` | sidecar 增 `svg_sha256`；`load_done()` 对 `status=ok` 必须 `.svg` 存在且哈希一致 |
| 并发 P2-2 / 边界 P2-4 | 全部完成时早退，不补写 `summary.json` / `heartbeat.status=finished` | 早退分支从 `done` 重建并原子写 summary（env 取已有 `env.json`）、写 `finished` 心跳；`rows.jsonl` 同样重建 |
| 并发 P2-3 | `rows.jsonl` 只追加：重试重复行、半行粘连 | 改为每次从 `done` 按 `todo` 顺序原子重写（去重、有序） |
| 并发 P2-4 | 同一 `--out` 无锁 | `acquire_lock()`：`out/run.lock`（O_EXCL 写 pid），活 pid 拒绝启动，死 pid 自动接管；`finally` 释放 |
| 并发 P2-5 / 边界 P2-6 | `infer_one` 读 `deploy_bestofn.GEN["counter"]` 可能读到上一件的计数器；`prepare` 在 try 外、主循环无逐件隔离 | `infer_one` 开头显式清 `GEN["counter"] = None`；`prepare` 进 try；主循环逐件 try/except，失败记 error 记录继续 |
| 并发 P2-6 / 边界 P2-3 | 评分 / 推理对未知 `--layers` 崩溃或静默 0 件 | 两侧都校验层名 ⊆ {smoke, L1, L2} 并非空，未知即 `SystemExit` |
| 并发 P2-7 / 边界 P3-12 | bundle 校验发生在 import 之后；不拒多余文件 / 不安全路径 | 模块顶层只 import 标准库，bundle 模块在 `verify_bundle` 之后才 import；校验拒绝多余文件（忽略 `__pycache__`/`*.pyc`）、绝对路径 / `..`、缺 `items.jsonl` |
| 并发 P2-8 | `model_digest` 只哈希顶层文件 | 改 `rglob("*")`，键为相对路径 |
| 并发 P2-9 / 边界 P3-11 | 已存在但损坏的 shard 不能自愈；seed 复制非原子；重跑改 `fetched_at` | 已有文件校验失败 → 删除重取；seed 复制走 `.part.<pid>` → 校验 → `os.replace`；下载失败清理 `.part`；manifest 内容未变则保留 `fetched_at` 且不重写 |
| 并发 P2-10 / 边界 P2-7 | 评分端不校验 sidecar 输入哈希、类型、NaN；0 字节输出算「有输出」 | `load_diag(gen_dir, item_id, input_sha256)`：校验 dict 形状、输入哈希、数值有限性；空 / 不可解码的 `.svg` 按缺失计；所有报告 `allow_nan=False` |
| 边界 P2-1 | 准入规则 3「没有被纸边裁掉」是构造上永真的死代码（`ink_outside_box` 恒 0） | 删除规则 3、`ink_outside_box` 字段与 `clipped_by_page` 分支；README 准入规则改为两条。记入 Deviations D14 |
| 边界 P2-2 | `meta` 缺键 / null 会让 35 分钟派生直接崩 | `read_meta()` 容错（`drawing` 缺失、`annotations` null、`kind` 缺失、非 dict 条目），单行失败记 `drawing_error` 继续；补 `ReadMetaTests` |
| 边界 P2-3（续）/ P2-4 | 早退不写 summary 见上 | — |
| 边界 P2-5 | 超时口径：文档写 900 s；真实冻结 `HFBackend` 在 0.98×（882 s）抛 `BackendTimeout` 并丢 SVG | 文档改准确（README / 手册）；测试注明 FakeBackend 只钉标志算术；不改冻结文件 |
| 边界 P2-6 | 见上（prepare / counter） | — |
| 边界 P2-8 | 文档数字错：`" SVG:"` 是 2 个 token（非 5）；L1 带数字尺寸 token 的视图是 **82**（非 95）；唯一数字 token 合计 145 / 57（非 283 / 93） | 实测核对后更正 README 与 implementation-notes（95 是带尺寸文字的件数；82 是 `dim_numeric_recall` 有定义的件数）；测试改为钉真实预算 2011 并加 `train_lora` 常量 ast 漂移守卫 |
| sibling P2-2（F2） | 预算常量 3072 / 1057 与 `train_lora` 无联动守卫 | 新增 `test_budget_constants_match_train_lora`（ast 解析 `NUM_IMAGE_TOKENS` 与 `max_seq_len` 默认值） |
| sibling P2-4（F4） | 0.98 超时判据复制自冻结 `deploy_bestofn` 无注释来源 | 在 `infer_one` 注明 `deploy_bestofn.py:216-217`；不改冻结文件 |
| 边界 P3-1 / P3-4 / P3-8 | 空 draw / 负参数 / 空 SVG 文件 | `negative_guard` 空 draw → `SystemExit`；负 `--n-*` / `--max-rows-per-family` → 报错；推理只在 `res["svg"]` 非空时写 `.svg` |
| 边界 P3-10 | 打包信任 `image_file` 路径 | 要求相对路径且在 `images/` 下 |
| sibling P3-F11 | 规则文本写 `numeric_recall`，实际字段是 `dim_numeric_recall` | 规则 / basis 文本统一为 `dim_numeric_recall` |
| sibling P3-F12 / F13 | heartbeat 时间格式不一致；pid 文件两套约定 | heartbeat 改 UTC ISO；手册 `ps -p` 用脚本写的 `out/pid` |
| 边界 P3-2 | `min_scored` 银行家舍入；`--l1-plan` 未校验范围 | 整数向上取整；plan 校验 1..层件数 |

## P2 / P3 登记不改（附理由）

| # | 发现 | 为什么不改 |
|---|---|---|
| sibling P2-3（F3） | `EMBEDDED_IMAGE` 正则与 exp002 旧写法漂移（`<image ` 要求空格） | exp002 是已产出的历史实验记录，改它会让已记录的 21–41% 统计无法对账；DraftForge 实际写法是 `<image id=…` 与新正则一致；h009 测试已覆盖 `<image\n…>` 写法 |
| sibling P2-1（F2 的改动方案） | 从 `train_lora` import `NUM_IMAGE_TOKENS` | `train_lora.py` 顶层拉 torch / transformers，`make_subset` 不应背这个依赖；改用 ast 测试守卫 |
| 边界 P3-3 | `upscale` 先 round(3) 再分箱 | 冻结子集无落在 3 / 6 附近 ±0.01 的样本（分箱 32 / 44 / 24 与 README 一致） |
| 边界 P3-5 | `negative_guard` 对非冻结 draw 脆弱 | 只对冻结种子的 draw 使用；已在测试固定 |
| 边界 P3-6 / P3-7 | viewBox 4 位小数字符串精度；带命名空间的 `<svg:image>` | DraftForge v2.0 实际数据无这两种情况；`target` 检查保留 `<image` 字符串 |
| 边界 P3-9（部分） | `score_real` 空 gen_dir 空真 | 已加「必须覆盖 h006 报告全部 part」校验；其余按 P2-10 一并加固 |
| 边界 P3-10（ZIP mtime） | 打包 ZIP 不可复现哈希 | 未宣称可复现；receipt 记录当次 zip 的 SHA |
| 边界 P3-13 | `load_with_fallback` 静默忽略无效 `--model-dir` | 已在 `main` 前显式检查 `--model-dir` 有 `config.json` |
| 边界 P3-14 | 手册 items 字段、out 丢失语义 | 手册已补 `image_file`、锁与续跑说明；「out 目录丢失后 script 会从头跑」属预期行为（手册提示人工判断） |
| 边界 P3-15 / P3-16 | 非有限 JSON / 不可信 SVG 护栏 | `allow_nan=False` 已加；模型输出来自本机加载的模型，非不可信公网输入 |
| sibling P3 其余（F5–F10、F14–F16）/ 并发 P3（P3-1……P3-6） | 仓库惯例各脚本自带 sha 助手、评估口径 512/2/200 全仓散落、`subset.json` 同名键语义、输出目录原子性等 | 属可选改进或既有仓库惯例；不超出本次 diff 范围 |

## 验收

- 四个测试套件：fetch 13 · make_subset 25 · score 30 · infer 24 = **92 项全过**。
- 冻结文件 6 个 sha256 与 I1 一致。
- 重新派生两遍：`items.jsonl` 与提交版逐字节一致（`f620834a…`），两遍之间 `items.jsonl` / `candidates.jsonl` / 123 裁图 / 123 目标全部一致；`candidates.jsonl` 新哈希 `cd234ff3…`（去掉 `ink_outside_box`）已同步 `subset.json` 与 README。
- 评分自检输出与提交版逐字节一致；真实图一臂唯一变化是 `h006_report` 变相对路径（`runs/h006/ood_report.json`）。
- 端到端缩规模模拟：`--l1-plan 60` + 前 60 件完美输出 → `near`；缺省（100 件）→ `uncertain`；未知层 → 读文件前退出。
- 取数重跑全部 `kept`、manifest 字节不变（`fetched_at` 保留）。
- bundle 重新打包（`bundle.json` 已更新），真实包 `verify_bundle` 129 文件通过。
