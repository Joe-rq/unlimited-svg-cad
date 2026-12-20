# h009 · 实施记录

> 记偏离、记决策、记没验证的东西。按时间追加，不重排。

## Deviations（偏离 issue / 原计划的地方）

| # | 偏离 | 原文 / 原计划 | 实际 | 为什么 | 谁定的 |
|---|---|---|---|---|---|
| D1 | 冻结方式 | CLAUDE.md §七：任何验证开跑前 prereg 过闸并冻结 | 轻量冻结：跑前规则写进 exp003 README，单独 commit；双谱系评审 ≤2 轮，只审脚本与跑前文档 | 基线是描述性测量，被判决的是底模；三态宣判的假设在 #35 | Sato，2026-12-19 |
| D2 | 抽样范围 | #32 验收条 3：预算内、约 100 个视图 | 两层：L1 预算内 100 + L2 预算外 20（只作描述与耗时 / 截断读数，不进决策规则） | 预算内只占 38.5% 且族分布偏斜；只量预算内会把截断、跑飞排除在「离得多远」之外 | Sato，2026-12-19 |
| D3 | 裁图框 | #32 验收条 2：按 `meta.views` 裁出单视图 PNG | 视图组全部绘制内容的光栅包围盒 + 12 px；目标 SVG 的 viewBox 与之同框 | `meta.views[].box` 是几何包围盒，90.1% 的尺寸标注在框外；cairosvg 不按 viewBox 裁切，框外的标注会画进留白区，真值自己都拿不到满分（0.89–0.99） | AI 调研后修正，冻结前由 Sato 过目 |
| D4 | 脚本位置 | #32 验收条 6：结果落 `docs/experiments/exp003-*/` | 脚本与测试进 `scripts/h009_*.py`；实验记录与汇总 JSON 进 exp003 | #35 要在「同一子集上用同一套指标」复评，需要可 import 的模块与单测 | AI |
| D5 | 真实图一臂 | #32 验收条 4：base 在 20 张真实图上的读数 | 复用 h006 的 20 件 vLLM 贪心输出重评分，不重新推理（$0）；对 `pdftocairo` 真值逐件复现 0.884839 | 模型输出仍在本地；两臂后端不同（vLLM / HF 串行）登记为限制，不跨臂比较 | AI |
| D6 | 单件时限 | h007 bench 用 120 s | 900 s（防卡死，不是质量上限；上限仍由 12,288 tokens 定） | 预算内视图单件预计 ~100 s，120 s 会把长输出截断成「失败」 | AI |
| D7 | 决策规则的完整性守卫 | Sato 定的是两条读数阈值 | 加一条：L1 有效件数 < 计划规模的 90% → 不确定 | 样本不足时两条均值不可靠 | AI，冻结前由 Sato 过目 |
| D8 | 冒烟调整白名单（已由 D15 取代） | 无 | 冒烟 3 件（不入评）只可用于两件事：单件耗时中位 > 150 s 时把 L1 缩到 60、L2 缩到 12；≥ 2 件不可渲染则停。不得依据冒烟件的质量读数改口径 | 冻结先于冒烟，又要给耗时估计留出口；白名单把「冻结后能改什么」限死 | AI，冻结前由 Sato 过目 |
| D9 | 真实图一臂的「几何层」读数 | 同时对两种真值报告 | 只报 PyMuPDF 真值的几何层（双方剔除 `<text>`） | `pdftocairo` 真值的文字是字形轮廓（`<use>`），剔 `<text>` 剔不掉，两边口径不同构 | AI |
| D10 | 在途工作的 pr-ready | 每次推送前过 pr-ready | 12-19 的在途文档（research 003、exp002、方向文件）免 pr-ready 提交 | 上一会话已由 Sato 逐条过卡；本次提交前通读 diff 并做密钥 / 隐私 / canary 扫描 | Sato，2026-12-19 |
| D11 | 主读数 B 的参考集合 | 拍板时的表述是「数字召回（h006 宽松口径）」，未指明参考取哪些文字 | 只取**尺寸组**里的文字（`d_…` / `dN` / `dN_…` / 参考尺寸 `r_…`），标题与剖切符号不算；对全部文字的召回降为诊断 | 主读数要量的是尺寸；口径写成机器可执行的集合，不依赖「标题里恰好没有独立数字」这一偶然事实 | AI，冻结前由 Sato 过目 |
| D12 | 主读数 B 的样本量守卫 | 无 | L1 带数字尺寸 token 的件数（`dim_numeric_recall` 有定义）< 计划规模的 60% → 不确定：计划 100 → 60 件（实测 82 件），缩到 60 → 36 件（前 60 件实测 50 件） | B 只在带数字尺寸 token 的视图上有定义（h006 的 numeric token 要求整串匹配 `^\d+(\.\d+)?$`，`Ø18` 这类不算），均值不能建立在太少的件上；门槛按计划规模走，缩规模时仍成立 | AI，冻结前由 Sato 过目 |
| D13 | 缩规模时的计分池 | 白名单写「L1 缩到 60、L2 缩到 12；评分 `--l1-plan 60`」 | 评分新增 `--l2-plan`；`--l1-plan` / `--l2-plan` 直接把计分池截到冻结顺序的前 N 件（`plan_items`），未跑的件不计 0、不算缺失；守卫门槛按计划规模算（`min_scored` / `min_dim`，整数向上取整） | pr-ready 边界评审 P1：不截取计分池时，没跑的 40 件按 0 计入主均值，完美输出也必判「差得远」；`MIN_DIM_N=60` 与前 60 件只有 50 件带数字读数矛盾 | AI，冻结前修正 |
| D15 | 冒烟规则与 S5 / K4 统一 | 草稿：K4「折算后全量预计超过 9 h → 缩；仍超过 → 停」与白名单「折算值中位 > 150 s → 缩」并存；S5「L1 ≥ 90、L2 ≥ 18」在缩规模下不可达；K2 把「不可渲染」写成 `status` 不是 `ok`；K1 的中位门槛未自动执行 | 统一为一条：吞吐 r = Σ tokens ÷ Σ generation_seconds，T_full=(1,488×100+3,094.5×20)÷r，T_red=(1,488×60+3,094.5×12)÷r；T_full>9 h 且 T_red≤9 h → 缩规模（L1 60 / L2 12），T_red>9 h → 停；S5 改为计划件数的 90%（全量 90/18，缩规模 54/11）；K2 改为冒烟 3 件按正式评分同一条渲染路径判 `renderable`；K1 中位 ≥ 0.98 写进派生 `self_check` 自动断言 | 双谱系评审第 1 轮（codex）P0：两套阈值矛盾、缩规模后 S5 不可达、K2 判据用错了字段、K1 没有自动执行 | AI，冻结前修正 |
| D16 | 评分绑定冻结子集 | `--l1-plan` / `--l2-plan` 只做范围检查 | 评分前校验 `items.jsonl` SHA-256 = 冻结值（`FROZEN_ITEMS_SHA256`）、逐件裁图与目标哈希、计划只允许 `(100, 20)` 或 `(60, 12)`；sidecar 的 `svg_sha256` 与 `status` 参与判定；不可渲染的输出对 B 等全部召回记 0 | 双谱系评审第 1 轮 P0：评分可消费错版子集 / 残留 SVG；XML 合法但不可渲染的输出仍拿文字命中分 | AI，冻结前修正 |
| D17 | 推理续跑绑定环境且必须本地快照 | 续跑只核输入哈希；`ok` 缺 `svg_sha256` 也接受；模型加载允许回退默认分支 | 每个 sidecar 带静态配置指纹（bundle manifest 哈希、revision、model-dir、时限、GREEDY）；`env.json` 指纹或模型快照逐文件摘要不同即拒绝运行；`ok` 必须带匹配的 `svg_sha256`；模型必须是 `local-snapshot`；bundle 校验先于 import 且校验文件全集（拒多余文件、符号链接、字节码）；`--bundle` 目录必须就是 import 来源 | 双谱系评审第 1 轮 P0：续跑可混用不同模型/配置、校验目录与导入目录可不同 | AI，冻结前修正 |
| D18 | 超时与计时口径 | 单件时限 900 s；`timeout` 按 `elapsed >= 0.98×timeout_s` 重算 | `timeout` 只由 `BackendTimeout` 置真（冻结 `HFBackend` 在 882 s 抛）；`prepare_seconds` 与 `generation_seconds` 分开计时 | 双谱系评审第 1 轮 P1：超时标志与计时范围混用 | AI，冻结前修正 |
| D20 | 第 2 轮评审修正 | sidecar 缺失按缺失仍可评分；`env.json` 缺失时旧件仍复用；计划未绑定推理 limits；运行时未进指纹；快照检查在加载后；字节码/入口身份缺检；K1 在写文件后执行且表述含 smoke；prepare 失败无 `--retry-failed` 会自动重跑 | 评分强制要求 sidecar（合法、输入哈希符、status ok、svg 哈希符）且读 `env.json.limits` 绑定计划；推理侧 `env.json` 缺失/指纹或摘要不符即拒、保留首份 env、指纹含 limits 与运行时、加载前先解析本地快照、校验四个模块文件路径与入口路径、显式拒字节码、error 无计时记录不自动重跑；派生先自检与负例再写任何产物（K1 覆盖 L1/L2）；手册补快照检查、缺计数停跑与优先级 | 双谱系评审第 2 轮（codex）P0×2 / P1×5 与 P2/P3（deepseek-v4-pro 判全部闭环） | AI，冻结前修正 |
| D19 | 取数复用 seed 改为复制；抽不足即失败；K1 中位断言；`h009_score` 真实图臂校验 PyMuPDF 全覆盖 | — | seed 不再硬链接（避免共享损坏）；派生抽不足计划件数改 `SystemExit`；`self_check` 断言每层真值对真值中位 ≥ 0.98；`score_real` 要求每个 part 都有 PyMuPDF 真值 | 双谱系评审第 1 轮 P1 / pr-ready 遗留 | AI，冻结前修正 |
| D14 | 准入规则从三条减回两条 | 冻结前草稿的规则 3「视图内容没有被纸边裁掉」 | 删除：该条件由构造恒成立（裁图框取自纸内光栅化结果的包围盒），`clipped_by_page` 在 5,160 个视图里从未触发；纸边之外的内容两侧都看不到 | pr-ready 边界评审 P2：不可达规则是假护栏 | AI，冻结前修正 |

## 过程中的事实（不是偏离，但下回会用到）

- **cairosvg 不按 viewBox 裁切根 `<svg>`**：视口小于内容且画幅带留白时，视口外内容会画进留白区；正方形小视口则溢出到画布外被截掉。已固化为回归测试。
- **PNG 与 viewBox 的像素比例在 x / y 两轴可差到 0.33%**（PNG 是整数像素）：换算用每轴各自的比例，不用单一 k。
- **训练 token 预算 2,011 的算法**：collator 把 `"<image> SVG:"` 按 `<image>` 切开，只有 ` SVG:` 走文本编码；真实 tokenizer 下 ` SVG:` 是 **2** 个 token（`[125430, 28]`），整串编码是 3 个 token、会得 2,010。
- **line F1 管不了尺寸（尺子灵敏度，25 件）**：真值漏画全部尺寸 F1 仍 **0.861**；数字全改错 F1 **0.995**。
  尺寸数字召回对这两种扰动读 0.000 / 0.052，整串精确读 0.000 / 0.005。F1 < 0.85 在这 25 件对照里只说明线稿整体比
  「漏画全部尺寸的真值」还差约 0.011 以上，不能解释为纯几何退化。
- **尺寸组的命名有三种**：`d_<参数>`（主流）、`d<N>`（纯数字、无后缀，如 `d3`）、`dN_<参数>`，另有参考尺寸 `r_<参数>`
  （括号尺寸）。只匹配 `d_` 会漏掉约四分之一的尺寸文字。全集 123 件里，带数字的文字节点全部位于尺寸组内。
- **一处被自己推翻的解释**：自检一度显示「删光尺寸后数字召回仍有 0.32」，我先写成「标题里的 `SCALE 1:2`
  稀释了召回」。看实物后不成立——h006 的分词把 `1:2` 当一个 token、不算数字；真实原因是上面的命名漏匹配。
  教训与 `ruler-checks-first` 同类：读数反常的原因也要拿实物核对，不能只给一个说得通的故事。
- **真实图一臂的严格口径**：h006 的「数字召回 0.986」是宽松子串；逐件复现后换成「整串精确命中」是 **0.832**（458 个参考文字片段）。
- **h007 的 `input_mask` 口径与非方形图不兼容**：pad 色是灰 (127)，阈值 `< 200` 会把灰边全算成墨。#32 的 line F1 不用这条口径（比的是生成 SVG 与目标 SVG 的渲染），#34 再统一。

## 未验证

- 魔搭免费 GPU 的剩余额度与免费池（12-17 记 31 h）。
- 评审 harness（codex / opencode）本次会话的可用性。
- 单件 GPU 耗时（估计 60–150 s / 件，冒烟后校准）。

## GPU 执行记录（2026-12-20，魔搭免费 24GB GPU）

- 实例：魔搭 Notebook 免费 24GB GPU（NVIDIA A10；torch 2.13.0+cu130 / transformers 4.46.3 / modelscope 1.40.1 / Python 3.12.13）；模型加载只认本地快照 `/mnt/workspace/.cache/modelscope/models/baidu--Unlimited-SVG/snapshots/master`（`model_source=local-snapshot`，18 文件 SHA-256 在 `env.json`）。
- 浏览器操作（ego-browser）：在「我的Notebook」页启动 24GB GPU 行（两次滑块验证交 Sato 完成；第一次误落到 CPU 行，已关闭再启 GPU）；进入 Code IDE → 终端 → 右键资源管理器 `上传…` 传 bundle zip → `sha256sum` 对 `bundle.json`（一致）→ 解压到干净 `bundle/` → `python -B` 运行。
- 冒烟 3 件：`status=ok` 3/3（545/396/395 tokens；17.9/11.2/11.1 s）；本地 `h009_score.py --layers smoke` → `renderable=1.0`（K2 通过）；r=33.2 tokens/s → T_full=1.76 h ≤ 9 h → 全量计划（L1 100 / L2 20；未触发缩规模）。
- 全量：`nohup python -B bundle/h009_modelscope_infer.py --bundle bundle --out /mnt/workspace/usvg-h009/out --layers L1,L2 > run.log 2>&1 &`（PID 7174，`out/pid` 写入）；heartbeat 持续更新；120/120 `ok`、empty/timeout/error 0、hit_token_limit 0；wall 2,108.3 s（≈35.1 min）；模型加载 69.7 s、摘要 6.4 s；L1 生成 p50 16.8 s / p95 25.9 s，L2 p50 20.7 s / p95 32.5 s。
- 取回：终端 `zip -qr usvg-h009-results.zip out/gen out/rows.jsonl out/env.json out/summary.json out/heartbeat.json`（204,794 B）→ IDE 资源管理器右键 `下载…` → 本地 `_tmp/20261219-issue32/modelscope/usvg-h009-results.zip`。
- 本地评分：`h009_score.py --subset data/draftforge-subset --gen-dir <unzip>/out/gen --layers L1,L2 --out docs/experiments/exp003-dimensioned-baseline/scores.json` → **verdict `uncertain`**（A 0.863329 / B 0.97561）。`missing_reasons` 为空；`inference_env.limits {"L1":0,"L2":0}` 与计划 (100,20) 相符。
- 操作偏差：无（未改判据、未改冻结文件、未触发白名单缩规模/停跑）。CPU 实例被误启动一次，已关闭；GPU 实例在结果取回后关闭。
