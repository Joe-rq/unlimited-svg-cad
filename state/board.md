# Unlimited-SVG CAD LoRA 训练 · 状态板（给 AI · 跨会话唯一接续点）

> 开工先读 `CLAUDE.md` + **`.42cog/` 四份**（`intent` · `real` · `cog` · `meta`）+ 本文件 + `state/memory/MEMORY.md`。
> **非轮规则：每轮有效工作必更新本文件**（倒序追加，新的在上，带日期与 commit hash）。
> 每完成一个可命名的逻辑单元存一次；破坏性操作之前也存一次。这是给你自己留的后路，不是给别人看的历史。

> ## 2026-12-21 · #35 h009 训练探针（exp006）：冒烟选 4096 → 125 步 LoRA → 三臂 + Voron 评测 → 判「无法判定」（完整性失败）（分支 `h009-training-probe`，待推送开 PR → Sato 合并）
> 冻结：prereg `e962990`（Sato human=6）→ receipt `87b41e0`（Sato 签）→ freeze manifest `a32dba3`；双谱系评审 3 轮（第 3 轮窄复审经 Sato 批准；P0/P1 全修，剩 2 条 P2 登记 D38；响应 `review/issue35-round{1,2,3}-response.md`）。**数据**：DraftForge train 分片 37 parquet / 19,953 行（`draftforge-train-manifest.json`）；全量 part_id 隔离扫描 16,625 vs 1,851 交集 0；候选 2,500 图 → 5,505 视图 / 4,489 合格 → select 1,000 视图（20 族；tokens 中位 2,066 / 最大 3,035；items `0722b672…`、train.jsonl `6605ce53…`；两次重派生逐字节一致）。**长度冒烟**（魔搭免费 A10 24GB）：3072 ok（12.682/14.760 GiB，2.093 s）· 4096 ok（14.476/17.234 GiB，2.557 s）· 8192 OOM → 选 **4096**（budget 3,035）。**训练**：125/125 步（2,303.4 s），loss 20 步窗口均值 1.7617→0.6439 全有限、0 超长，adapter `3b57d83a…`、attempt `a5c36331…`。**评测**：base 复测 v2 120/120 与 #32 逐字节一致（一致率 1.0）；LoRA 120/120 跑完（84 ok / 36 empty，36 件 12,288 token 上限未闭合；attempts 全 1）；Voron：base 20/20 ok，LoRA 16 ok / 4 empty。**报告** `docs/experiments/exp006-training-probe/report.json`（SHA `b9a7d234…`）：`verdict=uncertain`，`verdict_reasons=["integrity check failed"]`——L1 有效 70<90、L2 有效 14<18（其余完整性全过：冻结链/训练/env/bundle/复算）；描述性：L1 line F1 0.863329→0.198647（差 −0.664683，胜/负/平 5/92/3，p=1.0），一致性 0.651724→0.062069（Δ −0.589655），可渲染 49<99，严重退化 80；L2 F1 0.9076→0.1460；Voron LoRA F1 0.8448→0.4428。**结论** `research/h009-dimensioned-svg/conclusion.md`：三态「无法判定」；不叠加 DPO / 第二轮 RFT。偏离 D39–D43（LoRA 评测被 4 h 会话上限切三段续跑；12-21 第二段首次启动资源紧张；看门狗被到点预警弹窗遮挡；pr-ready 自审发现 3 条冻结脚本 P3 登记不修）。三段实例会话用完即止（12-20 与 12-21 第二段手动关闭；12-21 第一段到点自动停止）；末次额度 17h45m。PR #40 已由 Sato 合并（`e7c3fd3`）；issue #35 已先评论再关闭。

> ## 2026-12-20 · 顶层 README：外部读者首页（工作台定位、魔搭演示、真实对照图）
> 首页改成先讲清「机械工程图 → 可编辑 SVG/DXF 工作台」，魔搭演示 <https://www.modelscope.cn/studios/joeqrq/usvg-cad-workbench> 放到标题下，并写明公开版是固定样例、不是任意上传的实时推理。新增 `showcase/screenshots/compare-real-v0-buildplate.png`：`real-v0-buildplate` 的 `input.png` 与 h006 `generated.svg` 白底裁边并排（不是新推理）。文案沿用案例库已发表口径（F1 0.888、token recall 1.00、结构 21 条、DXF 0.0075 px），并保留较难案例 F1 0.705。研究表原有各行未改数字，末行补上 h009 冻结判决 uncertain（L1 F1 0.863329、尺寸数字召回 0.97561）。实机截图仍用已有的 `studio-live-v0-buildplate.png`。

> ## 2026-12-20 · #34 工具定标（exp005）：结构检查分层入口 + 非方形掩码口径（PR #38 已合并 `b2c7ca4`，分支 `h009-tool-calibration`）
> 新增 `scripts/eval_structure_layers.py`（在**未改动的** `eval_structure.py` 外包一层：`select_layer` / `evaluate_svg(svg, mode="full"|"geometry"|"annotation")` / CLI `--mode`；同时认 exp002 `<g id>` 与 DraftForge `<style>` 类名；`layer` 元数据块；未识别/外命名空间不混入；本地命名空间序列化；`<use>` 引用按原始文档复制进非渲染 `<defs>` 并唯一 `__usvgref_N` 重映射）与 `scripts/eval_mask.py`（`png_to_mask` 嵌 PNG 走 `eval_render.svg_to_mask` 同一 cairosvg 路径、`letterbox_placement` 名义框、`svg_png_line_f1`；视口/viewBox 宽高比不同构显式 `ValueError`）。测试新增 40 + 23（既有 68+35+20 全过，干净 `git archive` 复跑通过）。exp002 回归：10/10 逐件 `n_issues`/`by_type` 与 `results_validate.json` 全等（全图 234 / 几何层 70 ≤70 / 标注层 15）；同图 SVG/PNG 对 F1：exp002 fixtures 10/10 ≥0.9898、DraftForge 冻结子集 123/123 ≥0.9595（本地）、拉伸反例 0.3245 vs 留边 0.9976。冻结文件 SHA 零变化（README §7）；文档 `docs/experiments/exp005-layer-eval/README.md` 写三模式适用范围/盲区/掩码前置条件/层映射同义词与优先级。pr-ready 三视角 P1×2 / P2×12 / P3×21 全处置（`review/prready-34-response.md`）；双谱系评审（gpt-6.2-sol + stepfun-step-plan/step-5）2 轮用满，第 1 轮 P0×3/P1×3/P2×8、第 2 轮 P1×4/P2×8（均含重叠）全修（`review/issue34-round{1,2}-response.md`）。issue #34 已先评论再关闭；PR #38 已由 Sato 合并（`b2c7ca4`，2026-12-20）；下一步 #35 训练探针。

> ## 2026-12-20 · #33 h009 尺寸级指标：尺子冻结、基线与 #32 并列读数（PR #37 已合并 `820c98a`，分支 `h009-dim-metrics`）
> 新增独立确定性尺子 `scripts/h009_dim_metrics.py`（83 单测）+ `docs/experiments/exp004-dimension-metrics/`（定义冻结 commit `043de0d`；`ruler_selftest.json` / `scores.json` / `exp002_check.json` / `baseline-outputs.json` / `freeze-receipt.json` / `fixtures/exp002_synth*`）。K1 真值：393/393 命中、label 59/59、可评一致性 389/389（4 N/A）；K2 5 扰动全过（scale_change 386 条逐标注 detections，angle 6/6 保持）；K3 两构例（F1 1.0/命中 0/一致性 0；F1 0.342468/命中 1.0/一致性 1.0）；K4 exp002 73/73（默认入库 fixtures+bundle，干净 `git archive` 实跑通过）。基线 L1：命中 291/293=0.993174，一致性 189/290=0.651724（pass 189 / fail_geom 70 / no_geom 29 / no_text 2 / na 3），label 54/55；L2：96/97=0.989691，56/96=0.583333（pass 56 / fail_geom 27 / no_geom 12 / no_text 1 / na 1），label 4/4；与 exp003 line F1 0.863329 / 0.907642、宽松召回 0.97561 / 0.997356 并列。双谱系评审 2 轮（gpt-6.2-sol + stepfun-step-plan/step-5）P0/P1/P2 清零；预算用满未送第 3 轮，登记为 receipt 限制。基线一致性较第 1 轮前 234/74 下降，因全部 kind 改从零件几何取候选、linear 拒绝横穿无关边/同边两交点、绘制语义按图元类型判定（更贴合「数值—几何一致性」）。issue #33 已先评论再关闭；PR #37 已由 Sato 合并（`820c98a`，2026-12-20）；下一步：合读 #32/#33 定方向（#34/#35）。

> ## 2026-12-20 上午 · #32 h009 基线读数完成：**uncertain（按冻结规则）**；GPU 实例已关（分支 `h009-baseline` 提交并推 PR #36）
> 魔搭免费 24GB GPU（A10）执行（ego-browser 操作、Sato 过两次滑块验证；手册 `research/h009-dimensioned-svg/MODELSCOPE-INFER.md` §9）：上传 zip SHA 对 `bundle.json` 一致 → 冒烟 3/3 `ok`、本地 `h009_score.py --layers smoke` 判 `renderable=1.0`（K2 过）、r=33.2 tokens/s → T_full=1.76 h ≤ 9 h → **全量计划**（L1 100 / L2 20；未缩规模）；全量 120/120 `ok`、empty/timeout/error 0、hit_token_limit 0、wall 2,108.3 s（35.1 min）；结果 zip 取回本地评分。**主读数（L1，n=100）**：A · line F1 全样本均值 **0.863329**（可渲染 0.87205，中位 0.9106，p10 0.6915，最低 0；1/100 不可渲染 `locknut-1400281-d0__front` XML 标签不匹配）；B · 尺寸数字召回（n=82）**0.97561**；整串精确 0.9789；可渲染率 0.99。L2（n=20）：F1 0.9076，B 0.9974（n=18），可渲染 1.0。守卫过（100/100≥90，82≥60）。**判档：B ≥0.97 但 A <0.916 → 不确定**（不满足 far：A 0.8633 ≥0.85 且 B 0.9756 ≥0.90；不满足 near：A 0.8633 <0.916）→ 按冻结规则「等 #33 尺寸级读数补齐再定方向」。预测对照：F1/可渲染率/召回都在预测区间内，精确整串 0.9789 远高于预测 0.55–0.85，L2 可渲染 1.00 > L1 0.99 与预测方向相反。已落：`scores.json`、exp003 README 结论与复跑记录、implementation-notes GPU 执行记录、手册 §9；issue #32 评论并关闭；PR #36 已更新。下一步：合并 PR（Sato）；#33 尺寸级指标（P0）—— 等它补齐后合读 A/B 再判基准是否立项或挪向 #33；#34 / #35 按序。未改：hypothesis.md（保持冻结收据哈希）。

> ## 2026-12-19 深夜 · #32 h009 基线：评审两轮 + pr-ready 完成，带登记限制放行，判据已冻结（分支 `h009-baseline`，待推送开 PR → GPU）
> 评审链：simplify 四角度清理（`12ac25e`）→ pr-ready 三视角（sibling / 并发资源 / 边界，P1×3 + P2×22 修完，`db17b11`）→ 双谱系评审第 1 轮（codex gpt-6.2-sol P0×7 / P1×5；deepseek-v4-pro 0/0；step-5 与 glm 额度耗尽，按降级链换 deepseek）→ 修（`a5394a5`）→ 第 2 轮（codex 又报 P0×2 / P1×5、deepseek 全闭）→ 修（`c52c193`）。**评审预算（开工前定 ≤2 轮）用尽；Sato 2026-12-19 裁决「带登记限制放行」**：第 2 轮修复未再送第 3 轮外部复审，登记于收据。冻结：`4d98af5`（只改 exp003 README 加已冻结行）+ 收据 `3b374d4`（判据文件 SHA-256、冻结 commit、评审产物、限制）。测试 106 项全过；两遍派生逐字节一致（items `f620834a` / candidates `cd234ff3`）；缩规模端到端模拟（前 60 件完美 + 合法 sidecar + env.json → near；无 sidecar → uncertain；plan 与 env limits 不符 → 拒绝）；bundle 重打实包校验 129 文件。第 2 轮关键加固：评分强制 sidecar（输入哈希 / status ok / svg_sha256）并绑定 `env.json.limits` 计划；推理指纹含 limits + 运行时（python/torch/transformers/modelscope/GPU），有旧结果缺 `env.json` 即拒，加载前解析本地快照（无则 K3），bundle 拒字节码并核对模块/入口文件身份；派生先自检与负例再写产物。**下一步**：推分支开 PR（合并由 Sato）→ Sato 起魔搭实例跑冒烟（手册 `research/h009-dimensioned-svg/MODELSCOPE-INFER.md`：干净 `bundle/` 目录、`python -B`、zip sha 对 `bundle.json`）→ 冒烟取回本地判 K2/耗时 → 全量。

> ## 2026-12-19 晚 · #32 h009 基线发车：CPU 侧全部就绪，待评审 → 冻结 → GPU（分支 `h009-baseline`，本地提交，未推送）
> 开工前 Sato 逐项拍板 5 条：①轻量冻结（判据写进 `docs/experiments/exp003-dimensioned-baseline/README.md`，单独 commit；不走 prereg + receipt）；②两层抽样（预算内 100 + 预算外 20）；③决策阈值（远：尺寸数字召回 < 0.90 或 F1 < 0.85；近：≥ 0.97 且 F1 ≥ 0.916；其余不确定）；④git 一次授权覆盖全程（12-19 在途工作已提交 `184e468`）；⑤GPU 走魔搭，Sato 起实例。调研点破并修正 issue 两处：**`meta.views[].box` 只是几何包围盒**（90.1% 的尺寸在框外，cairosvg 又不按 viewBox 裁切），按字面裁真值自己只有 0.89–0.99，改为「视图组全部内容的包围盒 + 12 px」后中位 1.000；只抽预算内量不到截断 / 跑飞，故加 L2。**已落**：`scripts/h009_fetch_draftforge.py`（20 族 test 分片 pin commit `c9bd71ea`，2,218 张、252 MB，逐文件 SHA 对 LFS 指针；清单 `research/h009-dimensioned-svg/draftforge-test-manifest.json`）· `h009_make_subset.py`（5,160 个视图 → 合格 4,193；冒烟 3 / L1 100（17 族）/ L2 20（20 族）；**两遍全量运行逐字节一致**；错配对照 F1 中位 0.11 对真值 1.00）· `h009_score.py`（主读数 A = line F1、B = 尺寸数字召回；**尺子灵敏度：真值漏画全部尺寸 F1 仍 0.861，数字全错 0.996**）· `h009_modelscope_infer.py` 与打包脚本；回归测试 72 项全过。**真实图一臂 $0 已出数**：复用 h006 输出，对 `pdftocairo` 真值逐件复现 0.8848；PyMuPDF 带文字真值 F1 0.8798、几何层 0.8520、整串精确召回 0.8323。六个被复用的冻结文件哈希未变。预算内的选择偏差有数：预算内合格池平均 2.87 条标注 / 视图（预算外 6.03），吊环螺栓 / 主连杆 / 翼形螺母预算内为 0。过程中自己犯的两次「尺子先错」（LFS 指针解析、负例构造）与一处被推翻的解释都记在 `research/h009-dimensioned-svg/implementation-notes.md`。**下一步**：simplify → pr-ready → 双谱系评审（≤2 轮）→ 冻结 commit → 推送、开 PR → Sato 起魔搭实例跑冒烟与全量（手册 `research/h009-dimensioned-svg/MODELSCOPE-INFER.md`）。

> ## 2026-12-19 · research 003 + exp002：数据集转向调研——预判被推翻，生态位已被 DraftForge 占住（已提交 `184e468`）
> 起因：Sato 提出把主线改为「做含文字/尺寸标注的工程图数据集与管线，后训练降为探针」，走 `aias-meta-research`。新建 `docs/research/003_dimensioned-drawing-dataset/`（must-know 五条命门 · assign 五路派活 · sources 自有/他人登记）与 `docs/experiments/exp002-dimensioned-svg-smoke/`（四脚本 + 四份 results）。**关键发现**：①HF `dattasid/draftforge-cad-engineering-drawings` v2.0（2026-12-14，CC BY 4.0）已占住「矢量 + 文字尺寸 + 结构化标注」——22,171 张带尺寸完整图纸，每行带 SVG / PNG / CadQuery / `meta.annotations`；主会话一手核了 disc 测试 10 行（SVG 对自带 PNG 的 line F1 中位 0.974）；生成管线未发布。②exp002：纯 pip 栈（cadquery 2.8.0 + OCP，未装 FreeCAD）无头出带尺寸分层 SVG 成立（10 件、73 尺寸、单件 ≤ 0.2 s，DXF 回读 10/10）；PyMuPDF 抽 20 张 Voron 真实图得到真 `<text>`（纯几何 F1 中位 0.9999）。③序列长度是硬约束：现行配置下 SVG 目标预算 2,011 tokens；DraftForge 整页中位 7,887（10/10 超）、单视图 3,373（10/20 超）；压缩序列化只省 4–5%。④现有评测工具需重新定标：`eval_structure` 把标注家具报成问题（合成图 234 条里 164 条）。五路只读子代理**全部回报**；主会话抽查 11 处源头，全部属实（DraftForge 真实数据、Voron DXF、Onshape 条款、DraftForge 预印本、官方 Unlimited SVG Bench、CivilCADBench、FreeCAD 接口归属等）。各路要点：路 A 独立结论「合成区段已被占、真实区段仍空」；路 C——FreeCAD 不加载图形界面时出不了带尺寸的整页 SVG（`exportPageAsSvg` 在 Gui 模块），自动布局只有 `makeExtentDim`、学术零公开代码；路 D——Fusion 360 Gallery 仅限非商业研究、ABC 无统一许可（自建路线下主集只能全合成）；路 E——DraftForge 已有预印本（arXiv 2612.23643，2026-12-15），官方 Unlimited SVG Bench（2026-12-16）的 Technical drawings 只有 14 张且靠 LLM 裁判 + LPIPS + PSNR，底模技术报告（arXiv 2612.24780）写明训练已用渲染验证 + 正负反馈 + 强化学习。**12-18 对话里「这个位置是空的」的说法作废。** 跨族补量（七个族测试分片 715 张、1,715 个视图）：整页在预算内 3/715，单视图 38.5%（键 86%、方螺母 74%、板类 25%、吊环螺栓 0%）；21%–41% 的行 SVG 内嵌 base64 等轴测插图（`<image id="iso_inset">`），统计前须剥离。五份文件草稿齐（`decision.md` 待拍板 6 项：主线 / 训练探针 / 取哪些分片 / intent 何时改 / Onshape / 更正记录）；建议主线 A「转向 DraftForge：先跑一次有界基线（约 1–2 h 免费 GPU），读数决定『图 → 矢量』基准立不立项；只做数据集作者多半不做的三块（矢量侧确定性尺寸指标、真实图 OOD、训练可行性与探针）」。放行检查（空会话只读取舍卡）三句答齐；其最强攻击「窗口只有 5 天、最可能先做的是数据集作者」已并入反对依据 7。官方榜 Technical drawings 一类底模 79.01，落后 GPT-6.2-Astra 89.28 与 Gemini-4-Carbon 88.35 约 10 分。**Sato 要求后已建 issue（2026-12-19）**：#32 `[P0] h009 基线｜在 DraftForge 单视图与真实图纸上量底模离得多远`、#33 `[P0] h009 尺寸级指标｜逐条核对尺寸文字、数值、位置及其与几何的一致性`、#34 `[P1] h009 工具定标｜结构检查支持按图层评估，统一非方形图的掩码口径`——均为「规划」，#32 待拍板点 1 通过后发车；h009 编号按顺序取，尚无 `research/h009-*/` 目录。既有 #27（扩到 100 张真实图）与 #31（路线图）未改动。issue 引用的调研与实验文档**尚未提交**。
> **拍板（2026-12-19，Sato 逐条过卡，6/6 全选 A）**：①转向 DraftForge、先跑基线；②训练探针做，排在基线之后；③只取测试分片；④方向文件现在改——逐句前后对照经 Sato「全改」后**已执行**：`intent.md` 6 处、`brief.md` 5 处（脚本 `_tmp/20261219-intent-change/apply_direction_change.py`，每条旧文恰好命中一次才写盘；`git diff` 14 增 18 删）；⑤不走 Onshape——#27 已改题与范围（「用现有 20 张核验尺寸文字与几何对应，扩量暂缓」）；⑥认可更正记录。新增 #35 `[P2] h009 训练探针｜先测训练长度可行性，再做一次小规模微调`（规划，等 #32 读数后发车）。已同步：`state/changelog.md`（里程碑一条）、`registry/decisions.md`（6 行）、`log/status.md`。未改：项目名、`.42cog/meta.md`、`.42cog/cog.md`、顶层 README、技术报告（仍是旧口径）。下一步：发车 #32（先下测试分片、CPU 侧备好评测子集；GPU 那步需要魔搭实例）。新增两条记忆 `state/memory/20261219-ruler-checks-first.md`、`20261219-empty-niche-needs-recency-check.md`。未克隆任何仓。本条所列改动已于同日晚提交（`184e468`）。磁盘：下载物在 `_tmp/20261219-exp002/`（DraftForge 七个测试分片约 73 MB 等），当时剩余约 15 GiB。

> ## 2026-12-18 · research 002：zlab figure-guide / writing-guide 对本项目的参考价值（未提交）
> 两份他人指南（zlab-princeton-internal，均无 LICENSE，public；figure-guide 154 行 + 11 示例图 / writing-guide 359 行 README_CN 全文）浅克隆入 `resources/` 并读完（不入库）；生成 `docs/research/002_figure-writing-guides/`（must-know/sources/assign/gap/decision + README）并登记 `docs/research/README.md`、`docs/plan/README.md`。结论：**定向借鉴、不照单全收**——通用写作/图表条目点状命中 `papers/usvg-tech-report/report.md` 现存缺口（零嵌入图、38 处 ≥4 位小数含 13 处 ≥10 位、LoRA/DXF/HF/MoE/OOD/RFT/P50/P95/vLLM 等缩写与 h004/#25 内部编号未说明、摘要「训练路线不可用」措辞偏强）；已满足项：失败案例/限制节、摘要长度、账本可追溯；论文专用条目（LaTeX/Overleaf/arXiv/会议投稿/传播）不适用。两仓无 LICENSE → 只改写 + 出处，不复制原文。待 Sato 拍板 3 项：①是否落成改写检查表（建议 `specs/style/`）②报告是否做 4 项定点修订（补样例图/精度/缩写/措辞）③报告读者与用途。未改 report/README，未提交。

> ## 2026-12-17 · 作品包落地 + 魔搭创空间发布成功（主仓提交待推，Studio 仓库已推）
> 决策落地：A 为主 B 配套；演示用已有真实模型输出（h004 N=8 00001014 + h006 OOD 4 张 Voron），按 Sato 决定公开版只用可公开素材；魔搭免费 GPU 池无资源后改用已有输出；Token 由 Sato 临时提供（本机 `_tmp/modelscope-token`，用后已删）。新增 `showcase/`（6 案例含结构/DXF/回读证据、`LICENSES.md`、`HUMAN-CHECKLIST.md`、`human_review_record.md`、截图 3 张、`STUDIO-DEPLOY.md`）、`papers/usvg-tech-report/{report.md,ledger.json}`（76 条，59 引用，校验通过）、`scripts/showcase_{build_cases,build_ledger,check_ledger,make_studio_project,make_demo_bundle}.py`；原型新增 `/api/samples` + 示例按钮 + 公开过滤（23 测试通过）；顶层 README 作品化。魔搭创空间 `joeqrq/usvg-cad-workbench` 已创建并部署 **Running**：<https://www.modelscope.cn/studios/joeqrq/usvg-cad-workbench>（公开；Docker/FastAPI 7860，首次 127.0.0.1 健康检查失败→加 HOST=0.0.0.0 修复；公开页面示例转换/叠加标记/SVG 预览已实测，截图 `showcase/screenshots/studio-live-v0-buildplate.png`）。人工复核清单待 Sato 执行。

> ## 2026-12-17 · 收尾：接受自动证据关闭 #26/#28/#29；#25 保持关闭；本轮暂停（未提交）
> Sato 决策：#26/#28/#29 的人工复核项（#26 抽查 6 件、#28 矢量编辑器打开 SVG、#29 CAD 软件抽查）不执行，接受自动验证证据直接关闭，并在各自文档登记为限制；#25 的 vLLM 部署路径计时保持已知限制不再追；下一步优先本轮收尾（#27 继续暂缓、#13 暂停钩子、#31 路线图保持 OPEN）。已评论并关闭 #26/#28/#29；文档同步 `research/h008-structure-eval/README.md`、`research/h007-prototype/README.md`、`research/h008-dxf-export/README.md`。

> ## 2026-12-17 · #25 魔搭免费 GPU 固定测试集计时完成；实例已关闭（未提交）
> 浏览器驱动魔搭 Notebook（免费 24GB GPU / NVIDIA A10）：上传补测包 → 复用 `/mnt/workspace/venv-usvg` 依赖 → v1 遇 snapshot API 超时，v2 改为优先本地 snapshot 离线加载 → 冒烟 1 件通过 → 全量 confirm36 36 件完成（`rows_confirm.jsonl` 断点续跑；2223 秒 ≈37.2 min）。结果 `runs/h007/bench_confirm_modelscope.json`（SHA `d191d2e0a230…`）：**n_ok 36/36、可渲染率 1.0、mean F1 0.972918、严重退化 0/36**；端到端 P50/P95 **41.73/120.17 s**（预处理 0.16/0.17、生成 41.44/119.87、评分 0.13/0.31；冷启动本地快照加载 13.61 s）；33 件首批≥0.90 早停、3 件补采、0 兜底。口径：HF 兼容入口顺序采样（backend hf-compatible，模型 ModelScope master 本地 snapshot，revision_used=null），非 vLLM 部署路径；Modal spend limit 仍挡 vLLM 计时。`scripts/h007_modelscope_bench.py` 本地 snapshot 回退修复与 `research/h007-infer-service/{README,MODELSCOPE-BENCH}.md` 结果已更新；#25 评论并关闭。魔搭实例已关闭（剩余 31h0m）。

> ## 2026-12-17 · #29 DXF 导出验证：导出器 + 独立回读 + 20 测试 + 样例验收；接入 h007（未提交）
> 新增 `scripts/svg_to_dxf.py`（映射表 line/polyline/polygon/rect/circle/ellipse/path arc/curve/text/use；512 帧 y 翻转、默认 unitless、参考长度校准 mm INSUNITS=4；降级/风险/阻断 gate）、`scripts/verify_dxf_export.py`（ezdxf 独立重开+audit+1°采样回 512 帧比对，容差 0.01/0.5/0.51 px、长度 ±2%、文本数 0 容差）、`scripts/test_svg_to_dxf.py` 20 项全过、`scripts/h008_dxf_acceptance.py` → `runs/h008/dxf_acceptance.json`（SHA `c79474d5814b…`）与 `runs/h008/dxf_samples/*.dxf`+`.verify.json`、`research/h008-dxf-export/README.md` + `samples/known_plate.svg`。真实样例通过：geometry（max 0.0 px）、real_text（LINE 56/LWPOLYLINE 19/CIRCLE 8/TEXT 52，max 0.0043 px）、known_plate 校准 0.5 mm/px（外框 100×60 mm、线 50 mm、孔 r10 mm，max 0.043 px）。接入 h007：`POST /api/result/{cid}/dxf` + `download.dxf` + 前端按钮/风险展示/未通过保留 SVG；`runs/h007/prototype_acceptance.json` 已含 dxf_export。#29 保持 OPEN 待人工 CAD 软件复核。

> ## 2026-12-17 · #25 魔搭免费 GPU 补测包就绪；决策已定（未提交）
> Sato 决策：#25 换免费 GPU 补测（魔搭 Notebook）；h005 去重偏差接受现状收口；#28 界面回归由 AI 用 ego-browser 跑（已通过并推送 2646efb）；P1 先做 #29 DXF（#27 暂缓）。新增 `scripts/h007_modelscope_bench.py`、`scripts/h007_make_modelscope_bundle.py`、`research/h007-infer-service/MODELSCOPE-BENCH.md`、`infer_service.HFBackend(preloaded=…)`；上传包 `_tmp/20261217-h007-modelscope/usvg-h007-bench-bundle.zip`（1.9 MB，36 图+confirm36.jsonl+脚本，zip SHA `0ffc4604…`）待 Sato 在魔搭起实例运行（预计 75–110 分钟，断点续跑），结果下回后回填 `runs/h007/bench_confirm_modelscope.json`。

> ## 2026-12-16 · #28 交互修复（基于 e06821c）
> 画布不再抢占标记点击；复合问题定位被点中的标记。统一 hidden 样式，切换文件和重新转换时清理过期控件。固定样例回归步骤见 `research/h007-prototype/README.md`。未改推理策略，矢量编辑器验收仍待做。2026-12-17 用 ego-browser 实测通过 3 步界面回归（PDF 选页/标记点击定位/多标记定位/空白拖拽/失败重试/真实图切换），记录 `runs/h007/ui_regression.json`。

> ## 2026-12-16 · #28 转换原型：FastAPI + 静态前端 + 固定样例验收通过（da855d5，已推送）
> 新增 `scripts/h007_app.py`（上传校验 PNG/JPG/PDF+可操作错误、PDF 选页/预览/方向尺寸、`/api/convert` 接 #25 契约与 #26 结构检查、`preview.svg` 净化预览/`download.svg` 原始无标记下载）、`web/h007/`（原图+生成 SVG 同步缩放平移、透明度、问题标记、点击定位放大、成功/失败/重试状态、发现问题/未发现问题/未检测分开展示）、`scripts/h007_make_demo_samples.py` → `research/h007-prototype/samples/`（几何图、带文字真实图、失败样例 + manifest SHA）、`scripts/h007_prototype_acceptance.py` → `runs/h007/prototype_acceptance.json`、`scripts/test_h007_app.py` 15 项全过、`requirements-web.txt`（uv 装入 .venv）。验收：几何样例 3 duplicate 定位；真实图 36 条（34 warning/2 info）；错误输入 4 类 400；2 页 PDF 选页；失败样例+重试干净失败；下载 SVG 与样例逐字节一致且预览净化。人工复核（浏览器叠加核对、矢量编辑器选路径）`pending_human`；`USVG_INFER_MODE=vllm` 待 Modal 额度。文档 `research/h007-prototype/README.md`；#28 保持 OPEN 待人工复核。

> ## 2026-12-16 · #25 推理服务：核心模块 + 21 项测试 + 离线回放通过；Modal 计时被 spend limit 挡住（60b4e55，已推送）
> 新增 `scripts/infer_service.py`（h004 tau=0.90 策略：首批 4→≥0.90 停→补 4→贪心兜底；`usvg-infer-v1` 结果契约含输入 SHA、候选分数、选择依据、回退原因、版本、分阶段耗时；VLLMBackend/HFBackend；`convert_one`/`run_batch`/`retry_failed`/`greedy_reference`）、`modal/h007_infer.py`（热服务 `InferenceService`：health/convert/convert_batch/bench，同 h004 vLLM SERVER_CMD；bench 产出 P50/P95、可渲染率、F1、severe）、`scripts/h007_policy_replay.py` → `runs/h007/policy_replay.json`（confirm 36/36、pilot 24/24 与 h004 冻结行逐字段一致，SHA `10c5888b93fc…`）、`scripts/test_infer_service.py` 21 项全过、`runs/h007/sample_result_offline.json`、文档 `research/h007-infer-service/README.md`。试跑 `modal run modal/h007_infer.py --image …` 被 `exceeded its spend limit` 拒绝：固定测试集 GPU 计时报告**待额度恢复**（命令已就绪，未用 h004 数字冒充）。h004 冻结证据未改。

> ## 2026-12-16 · #26 结构评估完成（自动部分）：35 项测试 + 扰动回放/真实图报告（babb8bf，已推送）
> 新增 `scripts/eval_structure.py`（逐图 JSON：duplicate_segments / contour_closure / endpoint_connectivity / circle_arc，带元素索引/id、位置、测量值、阈值、不可评估原因；只读复用冻结的 `eval_vector_metrics.py`，未改其哈希）、`scripts/test_eval_structure.py`（35 项全过，覆盖重叠/拆段、邻近平行线、错接、合法开口、不可见几何、圆弧近似、坐标变换、顺序/拆分不变性）、`scripts/h006_structure_replay.py` → `runs/h008/structure_replay.json`（SHA `f5f0f70b418c…`）。回放 252 行：clean 0 新增；add_lines/split_dup 有效扰动 20/20、36/36 检出重复，其中 19/34 行 gt_f1=1.0（F1 盲区复现）；与冻结 dup 列逐行一致（max diff 0.0）；flatten/translate/rotate 的 1 gap+5 arc 为重平坦化效应；clean confirm36 GT 30 warning + 91 info；OOD20 PDF 字形噪点高（8247 warning）登记为限制。人工抽查 6 件 `pending_human`。文档 `research/h008-structure-eval/README.md`；#26 保持 OPEN 待人工抽查。

> ## 2026-12-16 · h005 族收尾审计：#22 发现源级去重未执行；补 21 项离线回归测试（883383c，已推送）
> 按 #22 验收逐条核对发现：prereg 要求的源级双重去重（part id + 原始目标 SHA-256，排除 19 行→981）在 1000 件纠正跑从未执行——候选池仍 1000 件（含 19 个被排除源 152 候选），687 条正样本中 18 条来自被排除源（7 个评估目标几何）。新增 `scripts/h005_dedup_audit.py` → `runs/h005/dedup_audit_1000.json`（19 排除/981 保留有序清单+哈希）与另存 `runs/h005/train_rft_1000_dedup.jsonl`（669 行，不覆盖原产物/不重跑）；更正 `conclusion.md` “去重通过”表述，登记数据完整性协议未通过/uncertain，quality_failure 结论不变。新增 `scripts/test_h005_audit.py` 21 项离线回归（#22 阈值/缺失指标/部分采样/去重、#23 全平局/样本缺失/35-36/单件严重退化/替身源码契约、#30 守卫/证据/binding/冻结链）全过，冻结脚本未改、`h005_closeout.py` SHA 仍 `90a7e5d4…`。下一步：评论并关闭 #21/#22/#23/#24/#30，开 #26。

> ## 2026-12-16 · h005 已按 Sato 决策收口并推送：quality_failure + 机械完整性限制（ce45d61）
> 已写 `research/h005-distill/conclusion.md`，状态为 **quality_failure / closed_with_integrity_limit**：完整 base/RFT 36 件直接判 renderable、F1、严重退化三项质量 Gate 失败；缺 12 件 base-retest 使冻结机械 integrity/verdict 保持 uncertain，不冒充完整注册报告或 supported。`scripts/h005_closeout.py` 先硬校验冻结 manifest/receipt 的脚本/配置/prereg 哈希与 adapter binding，再从 `_tmp/20261216-h005-eval/` 原始行生成 `runs/h005/eval_closeout_1000.json`，两次运行 SHA 均 `90a7e5d4bc52934be370c3cac787d70b8ac4f03718095f440c9f5b9aaf7808da`；报告含冻结链验证、源文件哈希、逐件配对、dup、严重退化、缺失复测清单与人工复核未执行标记。已同步 `hypothesis.md`、`implementation-notes.md`、`log/status.md`、`state/changelog.md`。后续不扩量、不叠 DPO、不重复同类 RFT。收口 commit `ce45d61` 已推送 main；GitHub issue #17 已评论（issuecomment-7769003652）并关闭为 COMPLETED。

> ## 2026-12-16 · h005 base/RFT 全 36 件读数完成，质量 Gate 确定失败；Modal 达 spend limit（未提交）
> 三臂已落盘 96/108：base 36/36、RFT 36/36、base-retest 24/36。base F1（全件记零）**0.8548300591**，RFT **0.8573235890**，配对均值仅 **+0.00249353**；RFT 可渲染 **33/36**、严重退化 **5/36**，故 renderable（需 36/36）、F1（≥0.910）、严重退化（需 0）三项硬 Gate 均确定不过。胜负平 **21/8/7**，单侧精确符号检验 **p=0.01205977**，但 bootstrap 95% CI **[-0.079393, +0.069262]** 跨 0：局部胜负为正，不抵消少数严重退化。前 24 件 base-retest 的 gen SHA/status 与 base 全部一致。原任务停于第 25 件复测；在线断点续跑被 Modal 拒绝：`Workspace ... has exceeded its spend limit`。最终 `eval_report.json` 尚未生成，12 件复测缺失会使机械完整性/verdict 保持 uncertain，但不改变质量判据失败。建议不追加仅用于复测的预算，按现有完整 base/RFT + 24 件复测证据收口；原始行已下载 `_tmp/20261216-h005-eval/`。

> ## 2026-12-16 · h005 训练守卫全过；confirm36 评测进行中，RFT 可渲染 Gate 已注定失败（未提交）
> 纠正训练完成：85 step、train_loss 0.262075；loss 20 步均值 0.263195→0.251970，有限且下降、未停训；首尾 smoke 8/8→8/8；0/687 超长；adapter 162 个 LoRA 键中 routed=0、shared=66，SHA `9edee6eeca726587…`，binding 完整。前两次评测启动分别在顶层 import 与 CLI 字符串 n 阶段失败，未生成 confirm；第三次以 `modal run -m scripts.h005_eval`、省略 `--n` 使用默认整数 36 后正常落盘。当前 base **36/36 完成、35 可渲染、F1 0.85483**；RFT **26/36 完成、24 可渲染、部分均值 0.86073**，00031336 与 00032221 已不可渲染。因主 Gate 要 36/36，可渲染项已确定不过；仍继续剩余 RFT 与 base-retest，保留完整配对读数，不提前宣判/调参。

> ## 2026-12-15 · h005 UTF-8 纠正跑 receipt 已由 Sato 签署，可重跑
> Sato 于 `2026-12-15T11:31:59+08:00` 签署 `prereg-1000-utf8.receipt.json`；独立核验 receipt→manifest→prereg/code 全通过，manifest SHA `53ae54c538d2cb36…`，manifest commit `b78486f5e8e367…`，code commit `8c0c86d7660089…`。上一 0-step 尝试的 smoke_pre 8/8 与 post=null 已下载留痕到 `_tmp/20261215-h005-failed-encoding/h005-rft-1000/`，避免新跑覆盖证据。现在可按原 `/data/runs/h005-rft-1000` 输出路径重跑；正式训练成功后再启动注册评测。

> ## 2026-12-15 · h005 纠正跑 receipt 已由 Sato 签署，冻结链核验通过
> Sato 于 `2026-12-15T11:13:08+08:00` 运行人工签署入口，生成 `research/h005-distill/prereg-1000.receipt.json`。已独立核验 receipt→manifest→prereg/code/config/脚本哈希全部一致：manifest SHA `4fbde5cb1c42f824…`，manifest commit `c549391232e9d991…`，code commit `7a652149abbeff…`。签署器此前已实证拒绝非 Sato 与错误哈希。第一次已签纠正训练（attempt `e28f38624e6d40acb357f48f31873e15`）训练前 smoke **8/8 可渲染**，但随后在 `model_file.read_text()` 遇 Modal 默认 ASCII / 模型源码 UTF-8 字符而退出，正式训练 **0 step**；日志 `_tmp/h005-train-1000.log`。已加回归测试并显式改 UTF-8。因脚本 SHA 改变，原 manifest/receipt 保留，新 `freeze-manifest-1000-utf8.json` 已生成（SHA `53ae54c538d2cb3637fe2bb03a1b8c0ece59152a2ce6282977e12a14648de2f7`，code commit `8c0c86d`），待提交后由 Sato 再签；未绕过冻结链。

> ## 2026-12-15 · h005 纠正跑代码已提交，新 manifest 已生成，待 Sato 重签 receipt
> 本地提交 `69b05d4`（协议修正）+ `7a65214`（prereg 内容锚修正），未推送。新 `research/h005-distill/freeze-manifest-1000.json` 绑定 code commit `7a652149abbeff3fca690032a29122b227f0dbef`、8000 候选 / 1000 件、687 训练行、smoke8/confirm36 输入图哈希、长度预检与输出路径；manifest SHA-256 **`4fbde5cb1c42f824eedfe25d8d1c53bb2b251cb38ba9f2f282445becd9df9b27`**。旧 receipt 的 commit 指针不一致已登记，prereg 内容与判据未改。下一步：提交 manifest → Sato 以该 SHA 重签 receipt → 训练 → 注册评测。未启动新 GPU 训练。

> ## 2026-12-14 · h005 全池数据与纠正代码齐备，待提交并重签 receipt（未提交）
> detached 续采正常完成，独立复算 **8000/8000 唯一候选、1000/1000 件、每件 8 个、0 重复**。全池 calibration：`tau_dup=0.21511091785582265`、6518 个高分候选、dup 拒绝 3258、全候选落选率 40.73%（status=ok）；训练集 **687 正样本 / 687 独立件**，heldout50+confirm36+fresh24 的 part/target SHA 去重均通过，output SHA `a76d44102a6e2009…`。固定 tokenizer 预检：最长 2805、均值 1498.18、**0/687 超过 3072**。4 项协议测试、py_compile、diff --check 均通过。新增 `scripts/h005_freeze_manifest.py`，已实证未提交代码会被冻结闸拒绝。下一步：Sato 授权提交 → 生成 `freeze-manifest-1000.json` → Sato 重签 receipt → 才启动纠正训练与注册评测；目前均未启动。

> ## 2026-12-14 · h005 Sato 决定修正并完整重跑；续采中，新 receipt 待签（未提交）
> 续采第三次因本地到 Modal 的 heartbeat 连续超时停止，断点已持久化为 5731 唯一候选 / 717 件；现以 `--detach` 启动第四次续采，目标 1000 件 / 8000 唯一候选，日志 `_tmp/h005-sample-full4.log`，避免本地断线终止远端。最新查验：detached 任务仍有 1 个远端 task 在跑，已持久化 **6777 唯一候选 / 848 件**，重复键 0，剩余 152 件。训练/评测链正在修正：新增 `h005_common.py` + 4 项协议测试；LoRA 改为完整路径，仅 attention q/k/v/o + shared experts，硬断言 routed=0；补完整长度 loud-fail、逐步 loss 守卫、首尾 fresh24 前 8 件 smoke；评测改为 confirm36 同平台 base/RFT/base-retest、精确符号检验、1e4 bootstrap、严重退化、dup 与人工抽检清单。旧候选池复算：训练 JSONL SHA 与原件一致，tau 不变，dup 落选率按全候选为 40.99%。**旧 freeze-manifest/receipt 绑定旧代码与 2903/232 数据，不覆盖纠正跑**；新训练与注册评测前须生成新 manifest 并由 Sato 再签，AI 不代签。决策与偏差见 `research/h005-distill/implementation-notes.md`。

> ## 2026-12-14 · h005 训练工程完成，但协议偏离已证实，注册评测暂停（基于 e8e0b1b，未提交）
> 第四次运行完成 29/29 step / 1 epoch / 232 samples，`train_runtime=1105.4977s`、`train_loss=0.2738081833411907`；Volume `runs/h005-rft/adapter` 权重、tokenizer、config 与 `binding.json` 均存在，binding `global_step=29`。但冻结协议核对发现两项硬偏离：① adapter safetensors 头实测 4392 个 LoRA 键中 **4224 个属于 `mlp.experts.*` routed experts**，违反 prereg“首轮不挂 routed experts”；后缀 target 配置把 routed 与 shared 一并匹配。② 两次采样均撞 7200s timeout；当前 Volume 已有 5222 候选 / 653 件，而本次 calibration+训练仍基于首次导出的 2903 候选 / 363 件，并非登记的 1000 件完整池。prereg 要求的训练开始/结束各 8 件 smoke 也未执行。结论：本跑只能登记为探索，不可直接用于注册 Gate；confirm 36 评测尚未启动，待 Sato 决定修管线完整重跑 / 探索性评测 / 停止归档。

> ## 2026-12-14 · h005 RFT 首次训练启动失败，修复后重跑中（基于 e8e0b1b，未提交）
> 数据准备已完成：2903 个候选 / 363 件，calibration 得 `tau_dup=0.21897890003310264`（2380 个高分候选中拒绝 1190 个），每件保留一个最高分正样本，最终 `runs/h005/train_rft.jsonl` 232 行，prompt/target 完整。首次 Modal 训练在 **0/29 step** 退出：模型、冻结和 LoRA target 加载成功，但 `TrainingArguments` 漏配 h002 已有的 `remove_unused_columns=False`，Trainer 在 collator 前删除 `prompt`，触发 `KeyError: 'prompt'`。已加 AST 回归复现（修前 FAIL、修后 PASS）并修复；同时将 `output_dir` 从容器临时目录改为持久卷 `/data/runs/h005-rft`，避免 adapter 随容器丢失。第二次训练越过 collator（首批 audit：1057 image tokens、labels 对齐），但首次 backward 失败：`loss` 无 `grad_fn`，日志同时出现 `None of the inputs have requires_grad=True`。根因是又漏了 h002 的非重入 checkpointing 与 `model.enable_input_require_grads()`；已补 `use_reentrant=False` + input grads，回归检查修前 FAIL、修后 PASS。第三次未进入远端容器：Modal 构建期间本流程更新了被打包进镜像的 `state/board.md`，触发 `was modified during build process`；不是训练代码错误，也未产生云端训练步骤。已在启动前完成本轮状态记录，随后原样进行第四次重跑，日志 `_tmp/h005-train-r4.log`；构建期间不再改项目文件。目前尚无有效训练读数，未提交/推送。

> ## 2026-12-10 · h006 第二谱系独立复核：2 个 P0，dup 数字豁免需重裁（基于 3c12036，未提交）
> 报告：`research/h006-vector-eval/review-independent.md`。本机全量重跑：63/63 单测、36 件 GT 与 252 行扰动报告均逐字节一致；h004 冻结 10 脚本 SHA 全匹配，OOD 20 件源 PDF/提取统计通过。**P0-1**：R5 #4 簇级阈值在当前池触发 12 次，按已声明定义隔离修正后 dup 健康率 69.35%→67.13%、91.48%→88.70%，`00038614` 最优类翻成仅选 split_dup，故“核心数字不受影响”不成立。**P0-2**：`fill="none" stroke="none"` 长线进入分母，可把 100px 真重复稀释到 ratio 0.00980，低于仅 2px 真重复的 0.01923，argmin 方向反转；h005 dup 过滤建议暂停。F1/selector 盲区、argmax 顺序敏感性仍成立。另有：F1 下降机制措辞错误、原始 JSON 未入库、20 件 OOD 空 glyph 全计 unmapped、rejected 旧产物留盘等 P1。反例与复算脚本在 `_tmp/20261209-issue18/`；未改被审脚本，待 Sato 裁决。

> ## 2026-12-09 · h006 发车（#18）：矢量指标 + 扰动实验 + OOD 数据准备（$0，未提交）
> 范围：预算冻结下的评估侧准备（Sato 拍板：维持冻结，仅 $0；P2 数据源=开源项目 PDF 图纸）。Phase 1 产物完成，5 轮 codex/GPT 评审（P0 5→4→3→2→3；前四轮全修，第五轮剩余登记）；Sato 裁决带登记限制放行（`review-limitations.md`）：`scripts/eval_vector_metrics.py`（结构感知解析：子路径 M/Z、自适应细分、S/T 族反射、弧长采样；节点冗余/重合线段/SVG→DXF 完整性）+ 68 单测 + 36 件 GT 自检（两次逐位一致）+ 252 行扰动实验（解析期望，无抽签）。结论：**F1/selector 盲区成立**（add/split_dup 的 F1=1.0、selector=1.0，平均重合比例 1.85×/10.4× 基线）；`dup_seg_len_ratio` 头部组期望 **67.1% vs 随机 49.4%（+17.7pp）**、完全并列组 **88.7% vs 59.7%（+29.0pp）**；**但所选候选期望 GT F1 比随机低约 0.02 个百分点（0.998917 vs 0.999149）——结构健康过滤器而非 F1 优化器**；`node_redundancy` 仅 +2.4~3.1pp 不推荐；dxf 指标本池无区分度。**argmax 顺序红利实证：同批数据正向 36/36、反向 0/36。** Phase 2 数据准备完成：20 件 Voron GPL-3.0 PDF（commit pin + 逐件 sha256 + 退出码/PNG/文字层三态校验）全部 validated；入库清单 `research/h006-vector-eval/ood-manifest.json`；生成与盲评待预算解冻。Phase 3 Stage 2 未启动（Gate 未满足）。纪律：`eval_render.py` 冻结链零改动（git diff 实证）。文档：`research/h006-vector-eval/`。第二谱系 Kimi K3.1 Pro 独立复核完成（`review-independent.md`）：独立重跑逐字节一致；发现 2 个新 P0（簇级阈值、不可见几何），已修复并重算——dup 数字修正为 67.1% / 88.7%。待办：issue #18 结果评论、commit/push。

> ## 2026-12-11 · h006 Phase 2 OOD 盲测完成：真实工程图 20/20 可渲染、文字保留 100%
> 执行：`modal/h006_ood_vllm.py`（vLLM 贪心 temp=0、12k tokens，L4 约 $0.1）→ 本地 `scripts/h006_ood_score.py`。读数：可渲染 **20/20**、line_f1 **0.8848**、含可见 `<text>` **20/20（100%）**、token recall **0.9226**、数字 recall **0.9863**。**推翻预登记预期**（原预期文字能力低）——Unlimited-SVG 的「小文字」能力在真实图纸上直接生效。限制：非盲（Voron 公开）、token 匹配为宽松子串口径、未人工核对。结果与协议：`research/h006-vector-eval/ood-results.md`、`ood-eval-plan.md`；证据 `runs/h006/ood_report.json`。对 h005 的含义：文字能力不必预留豁免；真实图域 F1 阈值待定。

> ## 2026-12-10 · h006 合并（PR #19）
> ## 2026-12-08 · h004 Gate success：质量 0.99691、0/36 严重退化、组合降本 97.2%
> 正式冻结：prereg 单独 commit `03e3108`，receipt 由 Sato 签署（manifest sha 绑定）。正式 pilot：vLLM `n4(seed42) → n4(seed47) → greedy base`，tau=0.90（F1 0.9964、0/24 严重退化、停 4 比例 100%）。质量 Gate：confirm 36 件 F1 **0.99691**、严重退化 **0/36**。成本 Gate：vLLM 早停 **4.598s/图** vs HF 串行 **164.213s/图**，比值 **0.028**（降 **97.2%**）。机械终判 `h004_gate.py` = **success**，manifest/receipt/数据/输入图/逐行身份/smoke/标定复算全部通过。结论：`research/h004-adaptive-bestofn/conclusion.md`；证据：`runs/h004-bestofn/h004-gate/final/verdict.json`。边界：非盲、组合部署归因（批采样为主，早停内部收益小）、prefix caching 未证实、可信运行者、验证对象是 vLLM early harness 非生产命令。合计花费约 $1.5，在 $3 内。下一步：生产封装、同后端归因、issue #16 评论与关闭（待 Sato）。

> ## 2026-12-08 · h004 第 4 轮评审 FAIL → Sato 裁决：可信运行者，冻结跑 Gate
> 第 4 轮双谱系（codex 5 P0/6 P1；step-5 4 P0/7 P1）后，致命正确性 bug 已修：vLLM 时限单调时钟、未知 part/空哈希绕过、早停决定从首批 selector 复算、标定三方一致性/文件哈希/report 逐槽、HF 轨迹唯一槽、receipt 签名人与 human 占位。剩余为防恶意伪造级要求（运行凭证/nonce、逐件 GT 哈希、跨臂实时预算账本、smoke code hash）。Sato 裁决接受「可信运行者 + 结构/哈希/复算」威胁模型，写入 prereg limitations，不再加第 5 轮。下一步：Sato 填 `foreknowledge.human` → 格式闸 → prereg 单独 commit → commit 后重跑正式 pilot 标定 → manifest → receipt（绑定 manifest sha）→ Gate。预计 Gate 约 $1.1，累计约 $1.4，上限 $3。交接：`research/h004-adaptive-bestofn/FREEZE-HANDOFF.md`。

> ## 2026-12-08 · h004 第 2 轮评审 FAIL → 标定序列与 Gate 加固（tau=0.90）
> 第 2 轮双谱系（codex 5 P0/5 P1；step-5 6 P0/6 P1）指出：标定用 n=8 切片与正式 n=4+n=4 候选池不同；质量臂先发 base 改变缓存状态；Gate 信任 summary、可静默通过；tau 未绑定源报告；无 tau 分支判错档；冻结顺序会破坏 prereg 哈希。已修：pilot 重跑为每图 n=4(seed42, 0..3) + n=4(seed47, 4..7) + 贪心 base（24 件、mean 8.98s、selection F1 0.9948、0/24 severe），重新标定 **tau=0.90**（F1 0.9920、0/24、停 4 比例 100%）；Gate 改为逐行重算 + 复算 tau + 校验 manifest/receipt/数据文件/输入图/smoke；early 先选图后补评估 base；fallback 只计一次；attempt 目录隔离。smoke final off/on 均逐请求 pass。第 3 轮评审运行中；`FREEZE-HANDOFF.md` 已写；冻结后跑 Gate，预计约 $1.1。

> ## 2026-12-08 · h004 第 1 轮评审 FAIL → 改为部署一致新采样（tau=0.90）
> 双谱系（codex/gpt-6.2-sol 3 P0/8 P1；opencode/step-5 5 P0/7 P1）均 FAIL，核心问题：历史 confirm 候选（ModelScope master、resize 预处理）与部署实现（HF/vLLM、pad、固定 revision）不同源，不能推出同一策略达标。Sato 拍板改为「部署一致新采样」，并允许第 2 轮双谱系评审。vLLM smoke 通过：n=4 约 6.2–6.8s、补采 n=4 约 4.1–4.5s、n=8 约 5.4–6.5s、换图 n=4 约 2.0s，全部可渲染且 selector 1.0（flashinfer 采样内核在 Modal 编译失败，已用 VLLM_USE_FLASHINFER_SAMPLER=0 回退）。vLLM pilot 24 的 N=8 标定数据：mean 8.77s/图、selection F1 0.997、0 severe；冻结规则选出 **tau=0.90**（停 4 比例 100%、F1 0.9964、0/24 严重退化）。历史重放降为探索；Gate 改为 confirm 36 上 vLLM early+base 质量实测 + pilot 24 上 HF 串行 N=8 vs vLLM early 成本实测；机械终判 `scripts/h004_gate.py`；冻结 manifest `h004_freeze_manifest.py`。第 2 轮评审运行中；评审通过后 Sato 填 `foreknowledge.human` + 签 receipt，再跑 Gate。预计总花费约 $1.2（上限 $3）。

> ## 2026-12-08 · h004 开工（#16）：离线标定 tau=0.93；prereg 草稿待签
> Sato 拍板：Modal 解冻 ≤$3；早停改为「先 4→8、base 懒兜底」；vLLM 先正确性 smoke 再定；精简 prereg、先冻后跑。已落：`research/h004-adaptive-bestofn/`（hypothesis + prereg 草稿，`foreknowledge.human` 待 Sato 填）、离线标定/重放脚本 `scripts/h004_early_stop.py`（pilot 规则机械选出 tau=0.93：F1 0.9549、严重退化 0/24、停 4 比例 66.7%、离线降本 40.7%）、成本实测脚本 `scripts/h004_cost_bench.py` + `modal/h004_cost.py`、vLLM smoke `modal/h004_vllm_smoke.py`；`deploy_bestofn.py` 加 `--early-stop/--tau`（默认 N=8 行为不变，py_compile 通过）。vLLM smoke 镜像首次因 Modal `add_local_file` 顺序失败，已修复重跑。confirm 重放与 GPU 成本实测必须在 prereg 冻结 + receipt 之后。

> ## 2026-12-07 · Roadmap 登记：h004/h005/h006（#16/#17/#18；规划，预算冻结）
> 用户 Roadmap 已拆成 issue #16（自适应 Best-of-N 降本 ≥40%）、#17（RFT/DPO 自蒸馏把 N=8 压回 N=1）、#18（矢量评估/真实 CAD OOD）。均为**规划，未开工**；当前预算冻结、部署优先，开工前需 Sato 解冻/拍板。成本口径已修正：N=8 实测 ~166s/图、$0.037（Modal L4 smoke），不是 100s/$0.022。

> ## 2026-12-07 · 部署决策：部署优先；暂不 pin；F1-only；预算冻结（未提交）
> 用户拍板：Best-of-N 作为主线，训练线（h002/h003）收口；部署接口按 master 运行、**暂不 pin revision**（不可复现风险已知，`result.json` 记 revision=null）；A/C 只做 F1 口径，不声称结构准确率；预算冻结，不再主动跑新实验。接口 smoke 已过（N=2/N=8，Modal L4 ~166s/图，约 $0.037）；文档 `DEPLOY-INTERFACE.md`。

> ## 2026-12-07 · N=8 部署接口 smoke 通过（Modal L4）（53a4c4b）
> `scripts/deploy_bestofn.py` + `modal/deploy_smoke.py`。Modal L4 单图 00001014：N=2 全部有效、选中 s0（selector 0.797）；N=8 base 19.6s + 8 候选 146.2s ≈ **165.8s/图**（约 $0.037），选中 s7（selector 0.978），无回退/超时。魔搭免费 GPU 池满启动失败（「当前免费资源池使用人数较多」），非代码问题。smoke 细节：`DEPLOY-INTERFACE.md`；成本区间已更新 `DEPLOY-EVAL.md`。

> ## 2026-12-07 · 部署评估：N=8 默认，N=6 成本备选，N≤4 不推荐（f99e67a）
> 离线 N 扫描（36×8，`confirm_score_report.json`）：N=8 Δ +0.117、0/36 严重退化；N=6 Δ +0.108、0/36（最差 −0.093）；N=4 Δ +0.092、1/36（00001014 −0.166）；N=1/2 分别 4/36、2/36 严重退化。延迟粗估 ~12.4s/候选；N=8 ~100s/图，Modal L4 约 $0.022/图（约 8× base）。推荐：质量优先 N=8；成本敏感 N=6 + 回退/抽检；N≤4 不推荐。部署前需 pin 模型 revision、补精确计时、确定回退阈值。详见 `DEPLOY-EVAL.md`；#15。

> ## 2026-12-07 · 确认集通过：Best-of-N 在 36 张 fresh 图上确认（6be37d4）
> 冻结协议 + receipt 先于输出（3c0867a）。36 张（与 50 heldout / 1,000 训练集 / 24 pilot 去重）；base 0.8499 → oracle 0.9679 / selection 0.9669；Δ +0.1170，配对 bootstrap 95% CI [+0.0763, +0.1625]；捕获 99.1%；严重退化 0/36；base/selection 可渲染 36/36；324/324 采样 ok。四条门槛全过。Best-of-N 作为推理期候选成立；训练仍冻结；A2 不是当前瓶颈。魔搭实例 `dsw-g5xtuwfgekyahg89kg` 已关闭。结果：`CONFIRM-RESULT.md`、`runs/h004-bestofn/confirm_score_report.json`。

> ## 2026-12-06 · 步 0 完成 + 步 1 完成（promising；实例已关）（92d92dd）
> 步 0：B 未过继续门——A/C 缺口 3.526（49%）> B 2.191（31%）；B 全局对齐仅 5/17 件 +0.05（门槛 6/17），平均 +0.031。结论：B 件数最多但伤得轻，A/C 仍是最大损失池；不做 B 后处理主线，按计划走 Best-of-N。fresh 24 已确定性选出（与 50 heldout / 1,000 训练集去重），输入图从 Modal Volume 取回。魔搭免费 24GB 实例已启动，环境装好（torch 2.13 / transformers 4.46.3 / modelscope 1.40.1 / cairosvg 2.9.1），smoke 通过（base 7.6s、两张 5.1s/4.8s，全 ok），全量 24×8 完成。评分：全 24 base 0.8035 → oracle 0.9602 / selection 0.9582（Δ +0.157，捕获 98.7%）；剔除 2 个 base 贪心 90s 超时件（00021526、00038797）后 22 件 base 0.8766 → oracle 0.9600 / selection 0.9578（Δ +0.083，捕获 97.4%）；192/192 采样 ok。门槛 **promising**：候选池有明显 headroom，选择器可部署。下一步：fresh 32–50 确认集；训练仍冻结；A2 仍条件触发（#13）。魔搭 GPU 已关闭（剩余 ~34h）。结果：`research/h003-structural/route-discussion/STEP1-RESULT.md`、`runs/h004-bestofn/score_report.json`。

> ## 2026-12-06 · 多谱系策略讨论：A2 降为条件触发，先测 B 与 Best-of-N（92c682e）
> OpenAI GPT-6.2-sol / StepFun step-5 / Kimi 三家独立 memo + 匿名交叉批评一轮；综合见 `research/h003-structural/route-discussion/SYNTHESIS.md`。共识：A2 是测量工具不是干预，现在不重启；训练全部冻结（删除「全负就训练」）。推荐：步 0 $0 损失核算 + B 上界 → 步 1 ≤$2 fresh 24×N=8 Best-of-N → 步 2 条件 A2（3 天限时）→ 步 3 过门才独立确认 + 至多一次训练。待 Sato 拍板是否开工。

> ## 2026-12-06 · 收口：status 重写 · issue 清理 · 评审产物归位（bee2910）
> issue 对账：#1/#2/#5 已评论并关闭（h001 修复与冻结、pr-ready 批次均已完成）；仅 #13 保留 OPEN（h003-A2 重启钩子，已补状态评论）；#4/#6/#8 已于 12-05 关闭。`log/status.md` 重写为当前状态（此前停留在 12-04，误报 h002 未冻结）。评审产物统一按 h002 惯例：`.brief-*` 与 `*.err` 进 `.gitignore`（h003 第一轮误入库的 3 个文件已移出索引、本地留存），3 轮评审输出 `.md` + `evidence.txt` 全部入库；`_tmp/` 一并忽略。

> ## 2026-12-05 · ModelScope Notebook 可行性调研（未提交）
> 结论：免费 24GB GPU 可用于探索/复跑（单次 ≤10h、空闲 1h 关机、总额 36h、/mnt/workspace 100GB），但替代不了 Modal 的注册实验自动化。`baidu/Unlimited-SVG` 魔搭有官方镜像；数据需本地 prepare 后上传。h002 不换平台，继续 Modal。AMD 192GB/100h 有 ROCm 兼容风险，先 smoke。详见 `_tmp/modelscope-notebook-feasibility.md`。

> ## 2026-12-06 · h003-A2 仪器：设计与 WIP 存档（暂停）
> 两家攻关 memo（gpt-6.2-sol / step-5）+ 综合方案 `research/h003-structural/instrument-design/DESIGN.md`；实现 `scripts/h003_vector_ac2.py`（WIP）：全要素规范化、A 采样管距、C 链式长边对/互斥近平行/端宽比、全局平移对齐。当前：**C 召回 3/3**（旧仪器 0/3），但并集一致率 28/49=57%，剩余为 B 局部漂移与 C 长边对错配的假阳。Sato 决定暂停存档；重启时先建合成开发集（A/C/B/D/E/F + 表示变换），49 张只做最终验收。
> ## 2026-12-06 · h003-B 终止（Sato 决定）；h003 以 A+D 收尾
> B 经 3 轮双谱系评审（预算用尽）仍 FAIL，剩余 P0：uncertain 定义矛盾、tally 两套 SVG 路径、产物绑定不足、矢量仪器对 SVG 写法敏感。Sato 决定**不冻结、不训练**；B 花费仅冒烟 $0.3。原型保留：`scripts/train_pair_lora.py`、`scripts/h003_make_pairs.py`、冒烟曲线、3 轮评审留痕。重启条件见 `research/h003-structural/hypothesis.md` 终止记录（重写矢量仪器并重新走预注册）。
> ## 2026-12-05 · h003-A/D 完成（issue #10/#11）
> A：矢量 A/C 仪器与 h002 标签一致 **41/49 = 83.7%**（门槛 80%），脚本 `scripts/h003_vector_ac.py`。
> D：零训练上界 `runs/h003/repair_bound.json`——10 个 A 件里仅 **2 件**是"少数孤立笔画可剪"；3/3 C 件角度缺陷可吸附；但同一操作会误触 **6 个非目标件**（00379581、00573897、00650767、00674538、00788445、00829088）。结论：后处理只对 C 有有限价值，A 大多不能安全剪除，不值得先做完整修复器。
> ## 2026-12-05 · h003 方案草案（待 Sato 拍板）
> `research/h003-structural/design-proposal.md`：A 矢量级 A/C 仪器（CPU，先做）→ D 推理侧几何修复（CPU）→ B 腐蚀对专项微调（$3–6）。明确不做同类随机 1000 张 LoRA 与全量放大。四个决策点见文末。
> ## 2026-12-05 · h002 微调段评测：守卫跌破，判 failure
> 训练完成（500 步/4h21m/L4，adapter binding 与冻结一致）。两臂注册评测：base 复测与冻结基线**逐位一致**（0.980 / 0.8564653866435797）；LoRA 臂**可渲染率 0.940、全 50 记 0 F1 0.7161**，双双跌破冻结守卫（0.980 / 0.8565，判定表第 2 行守卫优先）→ **failure**。配对：21 件显著变差、7 件变好；LoRA E 件 3（00829088、00650767、00544431）。
> A+C 盲标未执行（守卫已判决；96 图 × 两谱系视觉调用成本），Sato 2026-12-05 决定不补，结论按守卫失败收口。结果与报告：`runs/h002-finetune/eval-summary.md` + 两份 eval_report；conclusion.md 已落，hypothesis 状态 refuted。
> **h002 已收口。** 花费合计约 $6.5–7（训练 4h21m + 评测 ~4h，L4）。下一步建议：另立 h003（改数据表示/专项监督），不再重复同类 LoRA；issue #4/#6/#8 待 Sato 确认后关闭。

> ## 2026-12-05 · h002 冻结完成，注册训练已启动
> receipt 由 Sato 签署（signed_off_by: Sato；prereg_commit cb7a6ca；prereg sha 校验一致）。冻结链：C=`cb7a6ca`（prereg 单独）→ D=`0654049`（Modal manifest_sha 透传）→ R=`a19ebd7`（receipt + manifest）→ annotated tag `h002-freeze`（message: manifest-sha256 `9a77638b…18526`）→ 已推送 origin/main 与 tag。`h002_verify_freeze.py` 本地校验通过（24 文件哈希、C/tag 祖先、tag 摘要一致）。
> 注册训练已启动：`modal run modal/app.py::train --config configs/lora_h002_finetune.yaml --manifest-sha 9a7763…`；attempt_id `20055d77dcee4fbbbfc008903816e092`；1000 张 / 500 步 / save_steps=100 / L4；输出 `/data/runs/h002-finetune`，唯一受评 checkpoint-500。
> 训练完成后：按冻结时序生成 base/lora 两臂盲图 → 校准 + 双谱系盲标 → commitment → RunManifest → tally 宣判。

> ## 2026-12-04 晚 · h002 prereg 冻结准备（17 轮评审后，待 Sato 签 receipt）
> 双谱系评审 16 轮（gpt-6.2-sol + step-5）；最后状态：B 方 P0=0，A 方剩 2 条 P0（公式同步、冻结绑定）已按修正案十七修复；P2/P3 逐条登记 `research/h002-pilot-5k/review/waivers-20261204.md`（Sato 已接受）。**按 CLAUDE.md 新规则停止加轮**（轮次预算 ≤5；超预算由人决定）。
> 冻结检查单第 1 条已完成：Modal CPU `recompute_baseline_f1` 复算全 50 记 0 F1 = 0.8564653866435797，渲染率 0.98，与冻结报告**逐位一致**（报告在 Volume `runs/h002-baseline/recompute/`）。
> 本轮关键修复：校准改合成集（3A+3C+2 边界负例+2 none；唯一公式 有效件=10、灵敏度≥4/6、特异度≥3/4、一致率≥8/10）；E 链路端到端；tally 从原始响应重算校准与标签；attempt/treatment 身份链；运行清单绑定哈希；commitment 强制；冻结锚改为 annotated tag `h002-freeze`（message 带 manifest sha）。
> **待办（只能 Sato）**：签 receipt → commit R（receipt+manifest）→ 打 tag `h002-freeze` 并推送 → 授权后的训练（$7–9）才会启动。AI 不代签。

> ## 2026-12-04 · 状态补齐（未提交）
> 补记 12-01 晚至 12-03 的欠账（以下四条），无代码/研究变更。
> **当前接续点**：h002 微调段 prereg（20261201-pilot-5k）已按 A+C 目标修订，唯一缺口是 `foreknowledge.human`（只能 Sato 填）→ 对抗评审 → 冻结（prereg 单独 commit + receipt 另 commit）→ 跑 500–1000 张 LoRA 微调（固定 500 步约 $7–9，预算内）。成功阈值：A+C ≤3/50，且可渲染率 ≥0.980、线条 F1 ≥0.8739。
> 待拍板：v1.c 20k（~$34）与全量 157k（~$270）超 $30/月预算，等 Sato；issue #8 跟踪冻结，#4/#6 待微调段结果结。
> 另：`research/h002-pilot-5k/baseline-report.md` 末尾"eval_render.py 未提交"一条已过时（已随 78356e7 入库），报告本身未改。

> ## 2026-12-03 · pr-ready batch（52409dd）
> 30 文件 +1486：h001 评审留痕 17 份入库 `research/h001-pilot-smoke/review/`（muse v1–v8、step5 v1–v8、reflection-iterations）；新建 `registry/`（decisions/licenses/sources）、`papers/README.md`、`runs/README.md`、`research/README.md`、`docs/README.md` 与 `docs/changes/fix/001_smoke-verdict-instruments.md`；`brief.md` 补研究口径；CLAUDE.md 接研究记录段（§七）；MODAL_EVAL 按实测成本修订；`log/status.md` 首次入库。issue #5 的推送前评审批，已同步 origin/main。

> ## 2026-12-02 · h002 基线段完成 + prereg 修订为 A+C（a7e27be → 985e64f → 94f71af(PR #7) → 78356e7）
> 转向：5 张探路（probe3，F1 0.9252、5/5 可渲染）显示原版在简单图上已够好，Sato 12-02 定向"先找原版不足再针对性微调"（issue #6 基线先行采纳）。初版报告误写"项目已停"，已更正。
> 满 50 张基线：可渲染率 0.980（49/50），线条 F1（可渲染）均值 0.8739、中位 0.9282，11 张满分；产物 `runs/h002-baseline-full50/`（Volume `runs/h002-baseline/base-for6faoe`）。
> 错误五类（`error-classes.md`）：A 多画边 4、B 坐标漂移 4、C 楔形 3、D 粗填充 1、E 生成跑飞 1；微调目标锁 **A+C=7/50**，B/D/E 只记录不进结论。
> prereg 修订：主指标 A+C ≤3/50，守卫 可渲染率 ≥0.980、F1 ≥0.8739，4–6 判 uncertain；F1 +5pp 降为参考值；微调段 500–1000 张、约 $7–9。`foreknowledge.human` 仍待 Sato。issue #8 开。
> 工程：eval_render.py 实现可渲染率 + 线条 F1（512px/2px）+ ReJev 式 Volume 路径守卫（探路 1/2 失败教训：镜像别放项目文件、输出目录不在 Volume 上直接 loud fail）；part-level split 修复，pilot∩heldout=0；生成绕开 infer 默认 8k 截断，改 30k token 上限。

> ## 2026-12-02 · h001 宣判 supported（c43b100，00:16）
> s001 注册冒烟（单次尝试，2026-12-01 23:55）成功：loss 3.7585→2.0992 十步严格单调、全有限，VERIFY_PASS 7/7、check.sh 过、哈希一致；L4 466 秒 $0.162。记录 `studies/s001-registered-smoke/record.md`，conclusion.md supported，issue #3 关闭。
> **成本实测 4.95 s/sample（预估 0.50 的 10 倍）**：pilot 5k ~$8.55、20k ~$34、全量 ~$270；预算拍板挂起。
> 注：SSH 中途断开、modal exit 码未观测，不影响宣判（依 Volume 产物）。

> ## 2026-12-01 晚 · h001 冻结 + receipt（d507706、6716876）
> prereg 单次尝试冻结（单独 commit），receipt 由 Sato 签名（另 commit）；评审中修正 standard.md 与 prereg.md 三处表述一致。冻结之后跑的即上方 s001。

> ## 🌱 系统开仓（2026-12-01 第一轮）
> `aias-meta-init` 生成六组骨架：① `README.md` `CLAUDE.md` `.42cog/` `specs/` ② `vault/` `notes/` `resources/` ③ `skills/` `scripts/` `plugin.json` ④ `runs/` ⑤ `state/` `docs/` ⑥ `_build/` `_tmp/` `_archive/`（忽略）。
> **收敛方向**（草稿，待人确认）：见 `.42cog/intent.md`——**那句话只有一份，别抄到这里来**。
> **下一步**：确认收敛方向 → `usvg-research` 找依据、排真相源权重 → 回来改这一句。方向第一版粗是正常的，四步是循环。

> ## 2026-12-01 · init 落定（未提交）
> 跑了 `init.sh "Unlimited-SVG CAD LoRA 训练" runs usvg`；intent/real/cog/meta 四份已按本项目事实填成草稿（方向、真难题、不做清单、真相源权重、作品单位 `runs/rNNN-<短名>/`）；`git remote add origin https://github.com/Joe-rq/unlimited-svg-cad.git` 已配；`scripts/check-tools.sh` 专属段已填（modal + py-deps），本机跑下来缺 modal 与 torch 等包——符合预期，训练在 Modal 上跑，不在这台沙箱上装；`.python-version` 锁 3.12。本地 `.git` 刚建，全部文件尚未提交——按 CLAUDE.md 铁律 14，等你确认再提交/推送。
> 冒烟测试（2026-12-01）：只喂 `.42cog/intent.md` 的新会话答齐三句——方向、不做清单、下一步（pilot 5k 10 步冒烟，先验 forward() 能否接 Trainer）。方向写清了，通过。

> ## 2026-12-01 · research 001_github-refs 落定（未提交）
> 找了 6 个方向，5 个仓 clone 进 `resources/`（MolSeek-OCR、Drawing2CAD、star-vector、Finetune-Qwen2.5-VL、Unlimited-SVG），2 个只查未 clone（LLaMA-Factory、ms-swift PR #6238）。结论：MolSeek-OCR 的 LoRA SFT 管线可借模式不可直接套（模型类不同）；star-vector 给了 SVG 评测度量清单；全网没有 Unlimited-SVG 的训练代码。五份文件在 `docs/research/001_github-refs/`，结论已落 `vault/truth/001-github-refs.md`。待拍板三条见 decision.md；待补缺口是 pilot 10 步冒烟（exp001）。
> 放行冒烟测试（2026-12-01）：只喂 decision.md 的新会话答齐三句——选了什么、舍了什么、哪里要拍板。通过。
> 拍板（2026-12-01）：三条全部按建议定——train_lora.py 只借模式自己写；STEP2SVG 第二阶段再说（已记进 sources.md 备查）；搜框架到此为止。research 001 收口。
> proto（2026-12-01）：r001-pilot-smoke 定标完成——standard.md 7 条硬约束、negatives.md 15 闸+5 核对、check.sh 自测通过。关键发现：forward() 契约已从 modeling_unlimitedsvg.py 源码确认（labels 的 CE loss 在 :540-602，图像三件套 :372-515，vision 在 no_grad 下跑），train_lora.py 已按此写好 collator + Trainer + --smoke，modal/app.py 加了 forward_smoke；exp001 待 Sato 跑（需先下载 CAD-VGDrawing 并 modal setup）。
