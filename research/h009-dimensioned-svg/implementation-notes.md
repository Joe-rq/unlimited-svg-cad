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
- **h007 的 `input_mask` 口径与非方形图不兼容**：pad 色是灰 (127)，阈值 `< 200` 会把灰边全算成墨。#32 的 line F1 不用这条口径（比的是生成 SVG 与目标 SVG 的渲染），#34 再统一（#34 已提供共用 `eval_mask.png_to_mask` / `svg_png_line_f1`；旧灰 pad 路径 `deploy_bestofn.input_mask` / `h007_app` / `infer_service` 等已冻结，未迁移，新调用方一律用新口径）。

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

## #33 尺寸级指标（2026-12-20）

### Deviations（#33）

| # | 偏离 | 原文 / 原计划 | 实际 | 为什么 | 谁定的 |
|---|---|---|---|---|---|
| D21 | 冻结方式与评审预算（#33） | CLAUDE.md §七：prereg 过闸并冻结 | 同 #32 轻量冻结（定义写入 exp004 README + 脚本/单测，单独 commit；双谱系评审 ≤2 轮，只修 P0/P1） | 尺寸级指标是尺子开发 + 描述性读数，三态宣判在 #35 | Sato，2026-12-20 拍板 |
| D22 | note 层与视图目标 | issue #33 要求按 note 等类型分层 | note 层在本子集 N/A：4 条 `meta.annotations.kind="note"` 画在页级 `<g id="notes">`，不在任何 `<g id="view-…">`；冻结单视图目标 SVG 中 `data-kind="note"` 为 0。`items.jsonl` 的 `n_annotations` 按 meta 视图归属多计这 4 条；不改冻结子集，文档登记 | 冻结视图目标是 `h009_make_subset` 裁出的视图组；note 在视图外 | AI 调研发现（如实登记） |
| D23 | 指标口径默认集 | issue #33 只列字段与「在容差内」 | 位置容差 max(2×字号, 8 canvas px)；长度/直径/半径/圆角/倒角容差 max(2%×值, 1 canvas px)；角度 max(2%, 0.5°)；一致性 N/A = 3 条无数字 token 文本 + 1 条跨折断线；label 单列、note N/A；文字位置估计 0.58 em / 0.35 em；数值匹配 `max(1e-6, 1e-4×|value|)`（`VALUE_MATCH_ABS/REL` 写入 FROZEN_RULES） | 容差由真值实测误差与 1024 栅格量化（≤0.5 canvas px）推导 | Sato，2026-12-20 按默认冻结 |
| D24 | 双谱系评审 harness（#33） | `.claude/dev-launch.review.md` 旧模板写 `magpie/stepfun-cn/step-5` | codex 用 `gpt-6.2-sol`；opencode 的 `magpie/stepfun-cn/step-5` 报 HTTP 400（无 active step plan subscription）、`magpie/step/step-5` 报 403（API Key disabled）；按用户 2026-12-20 指定的 `stepfun-step-plan/step-5`（Step 5 · StepFun Step Plan (China)）可用并用于正式评审；本地 `.claude/dev-launch.review.md` 模板已同步更新 | 保持两个不同谱系（GPT 系 + StepFun 系），不降级为单评审 | 用户 2026-12-20 指定 |
| D25 | 非盲 | — | 开发尺子期间 AI 已看过 DraftForge 测试分片统计与 #32 基线输出（确认几何抽取可行、调试确定性规则）；冻结后口径不再改，正式读数由冻结脚本一次重跑 | 与 #32 相同；规则阈值由容差推导/真值误差决定，未按模型读数调 | AI 登记 |
| D26 | linear/aligned 一致性改量零件几何（评审第 1 轮 P0） | 初版只量延伸线/尺寸线跨距（尺寸家具），零件轮廓缺失或移走仍可通过 | 改为从延伸线脚/箭头端点沿垂直方向 ≤6 mm 射线找被评零件几何特征（排除 g[data-kind]、家具 class/组、frame/title/border）；第 2 轮进一步只接受平行/共线边界、线段端点、圆/弧切点、中心线交点，拒绝横穿无关轮廓边和同一边两交点；fallback 只取平行边界/切点；K3-b 改为整视图平移 2%；exp002 K4 同步改量零件几何 + 用 JSON p1 校验最终实测圆 | Step5 第 1 轮 P0-2 + 第 2 轮 P0-2：家具自洽不能作为「数值—几何一致性」冻结；按 issue #33 验收口径选择修复测量而非改名 | AI 按评审 P0 + issue 验收口径落地 |
| D27 | 简化绘制可见性、CSS 子集与独立性约束 | SVG 渲染语义；issue #33 未指定 CSS 解析 | 几何/文本共用简化绘制模型：display:none/opacity≤0 屏蔽子树；visibility/fill/stroke/fill-opacity/stroke-opacity 继承可覆盖；inline style > `<style>` 的 `.class` 规则 > 属性；按图元类型判已绘（line 必须 stroke；零面积开放路径不能仅凭 fill）；`<use>` 实例带计算样式进 shadow tree；非相似变换下圆/弧/曲线及折线采样点不进圆候选；无 viewBox 取 width/height（缺省 300×150） | 第 1、2 轮评审 P0/P1 的确定性最小实现；CSS 其它选择器、`<use>` 文本、非相似变换限制登记 README | AI 登记 |
| D28 | exp002 SVG fixtures 打包与 K4 入口 | fixtures 目录入库可复跑 | `.gitignore` 忽略 `*.svg`，SVG 不强行入库；10 件 SVG 内容与 SHA-256 打包为 `fixtures/exp002_synth_svgs.json`；`mode_exp002` 默认读入库 JSON fixtures + bundle，缺 `.svg` 自动从 bundle 取并校验哈希；行哈希按原始字节 | 遵守「不 stage gitignored 文件」，同时保证干净 checkout 可复跑 K4（`git archive` 实测 73/73） | AI 登记 |
| D29 | 数值角色绑定与精确 Decimal（评审第 2 轮 P1） | 声明值按数字下标读取；float 数值比较 | 数字 token 用 Decimal 精确比较；声明值按前缀角色（Ø/R/SØ/SR 同角色）在被评行定位，缺失/歧义 `no_value`；label 与 dimension 共享被评文本所有权；基线绑定硬编码 exp003 scores/zip 哈希并校验 manifest 同源 | 第 2 轮 codex/Step5 P1/P2：防跨字段取错数、高精度小数合并、旧指标拼接 | AI 按评审修正 |

### 过程中的事实（#33）

- 参考集合里 390 条尺寸标注（L1+L2）+ 59 条 label；4 条 note 不在视图目标；3 条图上无数字 token 的半径文本与 1 条跨折断线（`shaft-801751-d0__front` 的 `d_length`，折断画法）按冻结口径 N/A（`ruler_selftest.json` 的 `consistency_na_ids`）。
- 冻结后正式读数（L1/L2）：尺寸命中率 291/293 = 0.993174 / 96/97 = 0.989691；数值—几何一致性 189/290 = 0.651724 / 56/96 = 0.583333（状态 pass 189/56、fail_geom 70/27、no_geom 29/12、no_text 2/1、na 3/1）；line F1（#32）0.863329 / 0.907642；宽松数字召回 0.97561 / 0.997356；整串精确 0.978947 / 0.996101。文字几乎全对，但约三到四成标注的数值与所画零件几何对不上（L1 linear 92/149、diameter 68/95、radius 19/32、angle 1/3）。
- 尺子自检：真值 393/393 命中、label 59/59、可评一致性 389/389 全过（4 条 N/A）；5 类扰动方向全符合预期（scale_change 386 条逐标注 detections，angle 6/6 不变）；盲区两例（F1 1.0/命中 0/一致性 0；F1 0.342468/命中 1.0/一致性 1.0 整视图平移 2%）；exp002 合成图 73/73（linear 60 / diameter 13，默认 fixtures+bundle，干净 archive 实跑通过）。
- 双谱系评审：第 1 轮 gpt-6.2-sol（3 P0 / 7 P1 / 3 P2）+ stepfun-step-plan/step-5（3 P0 / 11 P1 / 3 P2），修复提交 3cb6cb4；第 2 轮 gpt-6.2-sol（3 P0 / 5 P1 / 1 P2）+ stepfun-step-plan/step-5（3 P0 / 5 P1 / 4 P2），合并去重后全部 P0/P1/P2 在 a4e49ca 修复；按开工前 ≤2 轮预算未送第 3 轮，登记为冻结收据限制。响应：`research/h009-dimensioned-svg/review/issue33-round1-response.md`、`issue33-round2-response.md`。
- 评审第 2 轮后补充的实现事实：绘制语义加入 CSS `.class` 规则解析、fill-opacity/stroke-opacity、按图元类型已绘判定、`<use>` 样式继承；linear 中心线交点允许；所有 kind 改用 `part_geom`；diameter 同心族限制到所选半径 ±max(2%r,0.5mm)，多行复合标注同心匹配声明直径；scale_change 386 条逐标注 detections；exp002 p1 校验最终实测圆；`VALUE_MATCH_ABS=1e-6` 写入 FROZEN_RULES；基线一致性随更严格几何测量从第 1 轮前的 234/74 降到 189/56（更贴合「数值—几何一致性」）。
- 冻结：`043de0d`（定义/脚本/单测/清单/bundle）；收据 `docs/experiments/exp004-dimension-metrics/freeze-receipt.json`；正式产物 `ruler_selftest.json` / `scores.json` / `exp002_check.json`。单测 83 项全过；#32 既有测试 13+26+35+32+68 项全过。

## #34 工具定标（2026-12-20）

### Deviations（#34）

| # | 偏离 | 原文 / 原计划 | 实际 | 为什么 | 谁定的 |
|---|---|---|---|---|---|
| D30 | 层映射默认集 | issue #34 只列三种模式（几何层 / 标注层 / 全图）与两种分层写法 | 有效层四类 + unclassified：geometry = exp002 `outline/hidden/geometry`、DraftForge `visible/hidden/thread/thread-hidden`；annotation = exp002 `dimension/arrowheads/text`、DraftForge `dims` 子树（`dim/ext/leader/arrow/text`）+ `data-kind` 组 + `notes` + `cutting-plane(-end)` + `proj-symbol`；sheet = `frame` / `sheet-*` / `paper` / `caption` / `title*` / `border`；construction = `centerline` / `center` / `hatch` / `break(-fill)`；未识别叶元素不混入非全图模式，只在 `layer` 元数据计数 | exp002 的 `results_validate.json` geometry_only 恰为 `outline`+`hidden`（加 `centerline` 为 85 条 > 70）；`hatch` 计入几何层会把剖面线噪点带入轮廓检查（整页 `disc-0` 26→54）；无分层 SVG 在层模式下显式 `not_evaluable` 而非静默按全图评 | AI 自选默认（triage §5，显式声明） |
| D31 | PNG → 掩码实现 | issue #34：提供与 cairosvg 留边规则同构的「PNG → 掩码」函数 | `png_to_mask` 把 PNG 嵌进 `viewBox="0 0 W H"` 的 SVG 再交给冻结的 `eval_render.svg_to_mask`（同一 cairosvg 缩放/留边/栅格化路径）；`letterbox_placement` 给出规则的纯算术；纯 PIL 版本原型在 DraftForge 子集两对因细线抗锯齿淡出掉到 0.9187/0.9406（cairosvg 路径 0.9637/0.9866，子集 123/123 ≥ 0.95），弃用 | 与 SVG 侧真正同构，且同图对 line F1 全部 ≥ 0.95（exp002 fixtures 10/10 ≥ 0.9898、DraftForge 子集 123/123 ≥ 0.9595）；运行时依赖 cairosvg/cairo 与 `eval_render` 相同 | AI 自选默认 |
| D32 | 文档位置与冻结方式 | CLAUDE.md §七：验证开跑前 prereg 过闸；#33 同流程 | 工具定标不做假设检验、无 prereg / freeze receipt；产出落 `docs/experiments/exp005-layer-eval/README.md`（三模式定义/适用范围/盲区/回归/F1/SHA 核对），`docs/experiments/README.md` 加索引行 | issue #34 验收条本身就是判据（不涉及三态宣判）；纯 CPU、$0 | AI 自选默认 |
| D33 | 双谱系评审预算（#34） | 全局规则 ≤3 轮、项目默认 ≤5 轮；#32/#33 沿用 ≤2 轮 | 开工前定 ≤2 轮（codex `gpt-6.2-sol` + opencode `stepfun-step-plan/step-5`），每轮只修 P0/P1（P2/P3 登记），退出条件：零新 P0/P1 或满 2 轮 | 与 #32/#33 同一惯例，工具小改不过度加轮 | AI 自选默认（triage §6 N5） |

### 过程中的事实（#34）

- exp002 十张合成图（入库 fixtures，逐张 SHA-256 校验）：全图 234 条、几何层 **70** 条、标注层 15 条；10/10 逐件 `n_issues` 与 `by_type` 与 `results_validate.json` 的 `structure_full` / `structure_geometry_only` 全等。几何层 70 是验收上限；只含 `outline`+`hidden`，加 `centerline` 是 85 条。
- DraftForge v2.0 测试分片（本地 7 族 715 行）`<style>` 类名全集：`paper, sheet-thick/thin/symbol/text, caption, view, visible, hidden, center, thread, thread-hidden, hatch, break, break-fill, cutting-plane, cutting-plane-end, dims, dim, ext, arrow, leader, text, proj-symbol`；`<g class="view">`、`<g id="drawing">` 中性；`dims` 内 `<g id="d_…" data-kind>` 与页级 `<g id="notes">` 都是标注。
- DraftForge 冻结子集 123 target SVG 层读数（本地 `data/`，不入库）：全图 1514 / 几何层 987 / 标注层 63；几何层 123/123 可评，标注层 117/123 可评（6 件 `dims` 空组 → `no_visible_geometry`）；未识别叶元素 0。整页抽查 8 张（`_tmp` 本地）层分离同向（例：`plate-1` 全图 104 → 几何 0 / 标注 100；`disc-0` 213 → 26 / 4）。
- 同图 SVG/PNG 对 line F1（512 / 2.0 / 200）：exp002 fixtures 现场渲 1000×707 PNG 10/10 ≥ 0.9898（中位 0.9944）；exp002 本地 shipped PNG 5 对 0.9922–0.9995；DraftForge 冻结子集 123 对 123/123 ≥ 0.95（最小 0.9595，中位 1.0）；disc 整页 10 行最小 0.9607、中位 0.9844；exp002 real 1 对（PyMuPDF SVG vs PDF PNG）0.9078 为源渲染差异（同一对 cairo 嵌图路径同值）。非等比拉伸反例：`boss_plate` 拉伸 0.3245 vs 留边 0.9976（复现 exp002「0.39 → 0.974」）。
- cairosvg 留边规则源码（`.venv/.../cairosvg/surface.py:183-272`、`helpers.py:100-154`）：`output_width=output_height=512` 时 `preserve_ratio` 以 `min(scale_x, scale_y)` 等比 + `xMidYMid` 居中；SVG 侧与 PNG 侧共用此路径。
- 冻结文件未改（SHA 见 `docs/experiments/exp005-layer-eval/README.md` §7）：`eval_structure.py` `d6fe16…`（未改）、`eval_render.py` `739460…`（= h005 manifest）、`eval_vector_metrics.py` `076c9e…`（= h005 manifest）、`h009_dim_metrics.py` `12ccdc…` / `fixtures/exp002_synth_svgs.json` `aa789e…` / `hypothesis.md` `2ddbaa…`（= exp004 receipt）。
- 测试：既有 68（test_vector_metrics）+ 35（test_eval_structure）+ 20（test_svg_to_dxf）全过；新增 `test_eval_structure_layers.py` 40 项、`test_eval_mask.py` 23 项全过（cairosvg 测试需 `DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib`）。
- pr-ready 三视角（sibling / concurrency / boundary，`review/prready-34-response.md`）：P1×2、P2×12、P3×21 全部处置——补 `<symbol>/<marker>/<clipPath>` 等定义容器保留（`KEEP_TAGS` 对齐 `DEF_CONTAINER_TAGS`）、掩码前置条件（viewBox/绝对尺寸、PNG 短边、内容在 viewBox 内）写入文档+反例单测、外命名空间忽略、`data-kind` 限非空 `<g>` 且优先级写清、`ink_threshold∈[1,255]`/`tol` 校验、ET 全局命名空间表隔离、`MAX_LAYER_DEPTH=400` 深嵌套兜底、`MAX_SIZE=4096`/`MAX_PIXELS=25M`、原子写与 CLI `--eval-size`/`--out` 摘要。pr-ready 后单测 29 + 18。
- 双谱系第 1 轮（codex gpt-6.2-sol + opencode stepfun-step-plan/step-5，`review/issue34-round1-response.md`）：P0×3 / P1×3 / P2×8（含重叠）全修——`_process` 改按绘制图元自身层取舍并合并被丢子节点 tail、本地命名空间序列化替代全局 ET 表、`<use>` 引用目标复制进 `<defs>`、`width/height` 视口与 viewBox 宽高比不同构时显式 `ValueError`、深度契约统一（含 full 与 KEEP 子树）、`tol ∈ [0, 0.05×size]`、畸形 SVG API 包装 `ValueError`；单测 35 + 21。
- 双谱系第 2 轮（`review/issue34-round2-response.md`，预算用满）：codex + StepFun 共报 P0×0 / P1×4 / P2×8 / P3×1（含重叠），全修——视口尺寸按 CSS 绝对单位+指数记法换算像素后比较宽高比；引用闭包按原始文档确定性补全（复制子树、唯一 `__usvgref_N` 重映射、引用与副本内引用一并重写，祖先/后代共享副本，修部分保留目标漏线、重复 id、PYTHONHASHSEED 抖动）；深度检查前置到源树（含 tspan/外命名空间/`select_layer("full")`）；`png_to_mask` 不再校验无关 tol；`xmlns=""` 无命名空间元素在序列化中保持无命名空间（SVG 元素改 `svg:` 前缀）；README §3.2 引用说明同步。单测 40 + 23；干净 archive 复跑全过。

## #35 训练探针（2026-12-20）

### Deviations（#35）

| # | 偏离 | 原文 / 原计划 | 实际 | 为什么 | 谁定的 |
|---|---|---|---|---|---|
| D34 | 评审预算 | triage N5：双谱系评审 ≤2 轮，只修 P0/P1 | 第 1、2 轮后仍有 P0/P1（第 2 轮抓到报告行索引 P0 等），Sato 2026-12-20 批准做第 3 轮窄复审（只核对第 2 轮修复）；第 3 轮后剩余 2 条 P2 登记不改（不做第 4 轮） | 全局硬上限 3 轮；第 3 轮找到的空字段/收据校验 P1 全修；2 条 P2 涉及已冻结在运行中包上的 `h009_probe_infer.py`（attempts 落盘时机、单件预算耗尽中止整臂） | Sato 2026-12-20 |
| D35 | 长度冒烟 bundle 与最终脚本的差异 | — | 冒烟 bundle 打包时的 `h009_probe_common.py` 缺后来加的通用 `verify_bundle_files()`（冒烟路径不调用它）；其余 8 个脚本 SHA 与 HEAD 相同；**不重跑冒烟**（重跑=新读数） | 冒烟已给出 3072/4096 读数与 8192 OOM，规则已选 4096；差异不影响冒烟路径 | AI 登记（prereg limitations + freeze manifest 收据绑定） |
| D36 | base 复测 v2 取代首跑 | — | 首跑（包 `bc2d779e…`，旧 `h009_probe_infer.py`）120/120 ok 且与 #32 输出逐字节一致；第 2 轮评审指出旧入口缺 attempts 上限与入口/SHA 绑定，用最终版入口重建 `base-retest-v2` 包（zip `efe71381…`）在同一实例重跑 → 120/120 ok、wall 2,111.4 s、sidecar 全部 attempts=1、env `entry_sha256=a5c013ee…`/`bundle_manifest_sha256=35119b9d…`；正式复测臂用 v2，旧运行留档 `_tmp/20261220-issue35/modelscope/base-retest/` | 让正式复测的入口脚本身份可被报告端逐项核对 | AI 登记 |
| D37 | ModelScope 环境修补 | — | ① `venv-usvg` 无 peft → `pip install peft==0.17.1`（系统 peft 0.20.0 因 transformer_engine 损坏而 import 失败）；② 系统 `apex` 包损坏使 `from transformers import Trainer` 在 `from apex import amp` 处报错 → 在 `venv-usvg/lib/python3.12/site-packages/apex/` 放最小 stub（空 `__init__.py` + 空 `amp.py`）遮蔽系统包；不改冻结脚本、不改 bundle | 冻结的 `h009_train_probe.py` 不能改字节；bf16 训练不启用 apex | AI 登记（记录于 exp006 README 复跑记录） |
| D38 | 推理入口 2 条 P2 未修 | — | ① attempts 在单次尝试结束时才落盘（崩溃重启可多跑一次）；② 已用满预算的件若 SVG 损坏会中止当次运行而非跳过该件。报告端仍强制 attempts ∈ 1..2；base-retest-v2 侧车全部 attempts=1（无重试）；LoRA/Voron 运行计划不重试 | `h009_probe_infer.py` 字节已冻结在运行中的 base-retest-v2 包上（env `entry_sha256` 绑定），轮内不改 | StepFun 第 2/3 轮提出，AI 登记，Sato 在 receipt 放行裁决 |
| D39 | LoRA 评测被切成三段续跑 | prereg：「一次性跑完 120 件」 | 魔搭免费实例单次会话上限 4 h：12-20 单次会话（11:07–14:55 UTC）内 lora-eval 跑到 38/120 后在到点前手动关闭；12-21 第一段（02:46–06:47 UTC）续到 112/120，到点自动停止；12-21 第二段（07:08–08:24 UTC，手动关闭）续到 120/120（`finished`）。同一 `--out`、同一命令 / bundle / adapter；`load_done_probe` 跳过已完成件，被截断的在途件无 sidecar、续跑时重跑；探针各臂（base-retest-v2 / lora / voron×2）attempts=1（base 臂为 #32 遗留 sidecar，无 attempts 字段，报告按 1 处理） | 平台单次会话上限；续跑不改变判据与输出集合 | AI 登记 |
| D40 | 12-21 第二段首次启动失败 | — | 2026-12-21 约 06:57 UTC 点「启动」过滑块后平台返回「创建notebook失败：当前 GPU 资源使用人数较多，请稍后重试」；数分钟后（07:08 UTC 前）重试成功（当时账号剩余额度 19h1m） | 免费共享池资源紧张，与账号额度无关 | AI 登记 |
| D41 | 12-21 第一段看门狗读数失真（已纠正） | — | 06:15 UTC 平台弹「单次实例剩余时长不足 30 分钟」模态框挡住页面，看门狗后续读到的是终端旧屏幕；关闭弹窗后确认远端一直推进（06:15 105/120 → 06:48 112/120 到点自动停止），未影响任何产物 | 操作事实 | AI 登记 |
| D42 | pr-ready 自审发现的已冻结脚本 P3（登记不修） | — | ① 无操作续跑（全部已完成时再跑同一 `--out`）会重写 `summary.json`（wall_seconds→0）与 `heartbeat.json`（elapsed 归零）；② `h009_probe_report.py` 写 report、`h009_probe_freeze.py` 写 manifest、`h009_train_probe.py` 写 pid 为非原子 `write_text`；③ `h009_probe_report.py` 未使用 `import numpy as np`。均不影响判决与读数 | 冻结脚本字节不可改；登记备后续版本 | AI 登记（pr-ready #35） |
| D43 | hypothesis.md 不写状态字段 | research/README：状态记在 `hypothesis.md` 文件头的 `status:` 一行 | `hypothesis.md` 的 SHA `2ddbaa…` 已被 exp003 / exp004 freeze-receipt 与 exp005 README §7 记录为冻结哈希（#32 轮先例「未改：hypothesis.md」）；本次首稿改 `status: open→inconclusive` 会令三处冻结记录失配（pr-ready 边界自审 P1）→ 已回退，`hypothesis.md` 保持原字节（SHA `2ddbaa39…`）；状态 inconclusive 只记在 `research/README.md` 状态表、`log/status.md` 与 `conclusion.md` | 保持冻结收据哈希一致 | AI 登记（pr-ready #35） |

### 过程中的事实（#35）

- 长度冒烟（魔搭免费 A10 24GB，`length_smoke.json`）：3072 ok（12.682 / 14.760 GiB，2.093 s）· 4096 ok（14.476 / 17.234 GiB，2.557 s）· 8192 OOM（要 3.94 GiB、总 22.30 GiB、序列 8,169）；按冻结规则选 **4096**（budget 3,035）。
- train 子集（`train-subset.json`）：候选 2,500 图 / 5,505 视图 / 合格 4,489（全量 37 train × 20 test part_id 扫描：16,625 vs 1,851，交集 0）；select 1,000 视图（20 族，tokens 中位 2,066、最大 3,035；标注 4,392 条；items SHA `0722b672…`、train.jsonl SHA `6605ce53…`）；两次独立重派生逐字节一致；pass-2 全套字段（身份/统计/input+target SHA）一致。
- 冻结链：prereg `e962990`（SHA `a2eba0cc…`，human=6 由 Sato 答复、ai=7）→ Sato 签 receipt `87b41e0` → freeze manifest `a32dba3`（`scripts/h009_probe_freeze.py` fail-closed：clean tree、prereg commit 只含 prereg 且内容一致、check_prereg 通过、receipt 与 6 份评审内容写入 commit、三档冒烟、config 默认值、实体 zip 内部清单校验）。
- 双谱系评审三轮：第 1 轮（GPT 6 P0/6 P1；StepFun 3 P0/8 P1）→ 第 2 轮（GPT 1 P0/6 P1；StepFun 0 P0/4 P1）→ 第 3 轮窄复审（GPT 0 新 P0/P1、3 P2；StepFun 0 新 P0、2 新 P1、1 P2）；全部 P0/P1 修复；响应在 `review/issue35-round{1,2,3}-response.md`。
- base-retest-v2：120/120 `ok`，SVG 120/120 与 #32 冻结输出逐字节一致；冻结 `h009_score.py` 读数与 exp003 逐位一致（L1 0.863329 / B 0.97561；L2 0.907642 / 0.997356）。
- 训练 preflight：首次在 `from transformers import Trainer` 失败（系统 apex 坏）→ D37 stub 后 2 步预检成功（`train_runtime 38.7 s`、2 步 loss 2.0708、adapter 落盘；preflight 不作注册评测）。
- 全量训练（2026-12-20）：125/125 步、elapsed 2,303.4 s、loss 20 步窗口均值 1.7617 → 0.6439（125 条全部有限）、length min 1654 / median 3127 / max 4096、0 超长；adapter_sha256 `3b57d83a16f5a335…`、attempt `a5c36331…`、summary `finished`、`integrity.training_failures` 为空（`training_checks` 通过）。
- LoRA 评测（2026-12-20 → 12-21 三段续跑，D39）：120/120 跑完，**84 ok / 36 empty**（L1 70 ok / 30 empty；L2 14 ok / 6 empty；empty 件生成到 12,288 token 上限未闭合，单件 464–489 s）；attempts 全 1（未 `--retry-failed`，D38 已登记计划不重试）；env entry `a5c013ee…`、bundle manifest `571c9517…`、adapter `3b57d83a…`。
- Voron 两臂（12-21 第二段）：base 20/20 ok（857.1 s）；lora 16 ok / 4 empty（2,623.4 s）（heartbeat `elapsed_s` 含加载；`summary.wall_seconds` 835.4 / 2,603.7）；bundle manifest `20920541…` / `75458991…`，adapter 空 / `3b57d83a…`。
- 报告（`h009_probe_report.py` → `docs/experiments/exp006-training-probe/report.json`，SHA `b9a7d234…`，2026-12-21T08:25:02Z）：`verdict = uncertain`、`verdict_reasons = ["integrity check failed"]`；完整性失败项仅两条「有效件数不足」（L1 {base 100, base_retest 100, lora 70}；L2 {20, 20, 14}）；其余 chain / training / env / bundle / cross-check 全过、base 复测一致率 1.0；守卫 renderable 49 < 99、severe 80、主指标未过（L1 line F1 均值差 −0.664683、一致性 Δ −0.589655）。
- 结论：`research/h009-dimensioned-svg/conclusion.md`（三态「无法判定」；不叠加 DPO / 第二轮 RFT）。评分：冻结 `h009_score.py` 与 `h009_dim_metrics.py --baseline-scores ""` → `_tmp/20261220-issue35/probe-results/lora-{scores,dim}.json`。末次关机后魔搭额度 17h45m。
- 开 PR 前 pr-ready 自审（3 个并行子代理：sibling / 并发资源 / 边界，留痕 `.claude/notes/pr-ready/{sibling,concurrency,boundary}-35.md`、`pr-description-35.md`）：报告中的数字与 report.json 全对、冻结链 46/46 完好；已修结论「70 件有效输出上」的分母表述、`三臂 attempts 全 1` 措辞（base 臂为 #32 遗留无 attempts 字段）、empty 时长范围、token 中位口径、会话时间线（实际三段实例会话而非四次）、`research/README.md` 状态表、手册 10h→4h、`log/status.md` 旧 PR 状态等；边界自审 P1「改 `hypothesis.md` 会破 exp003/exp004 收据与 exp005 §7 记录的 `2ddbaa…` 哈希」→ 已回退并登记 D43；冻结脚本的 3 条 P3 登记为 D42 不修。
