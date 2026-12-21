# 当前状态

最近更新：2026-12-21（#35 训练探针完成：exp006 长度冒烟选 4096、125 步 LoRA、三臂 + Voron 评测 → 判「无法判定」（完整性失败）；结论 `research/h009-dimensioned-svg/conclusion.md`。此前：#39 顶层 README 改为外部读者首页并补研究表 h009 uncertain 一行；#34 工具定标完成（PR #38 合并 `b2c7ca4`））

只放当前状态：每轮工作结束覆盖更新，不追加历史，全文不超过 200 行。历史看 git log，工程接续看 `state/board.md`。

## 假设

- `research/h001-pilot-smoke` — **supported**（2026-12-02，c43b100）。冻结 d507706 + receipt 6716876（Sato 签名）；s001 注册重跑 SMOKE_PASS（loss 3.7585→2.0992，10 步严格单调、全有限）、VERIFY_PASS 7/7，L4 466 秒 $0.162。成本实测 4.95 s/sample，是预估的 10 倍；20k ~$34、全量 ~$270 超预算。
- `research/h002-pilot-5k` — **failure，已收口**（2026-12-05）。基线段：50 张 held-out 可渲染率 0.980，线条 F1（可渲染子集）均值 0.8739、全 50 记 0 为 0.8564653866435797，错误五类锁定 A+C=7/50。微调段：prereg 冻结 cb7a6ca，receipt a19ebd7，tag `h002-freeze`；500 步 LoRA 后守卫跌破——可渲染率 0.940 < 0.980、全 50 记 0 F1 0.7161 < 0.8565 → 按判定表第 2 行判 failure。base 复测与基线逐位一致。A+C 盲标经 Sato 决定不补。结论见 `conclusion.md`，P2/P3 豁免见 `review/waivers-20261204.md`。
- `research/h003-structural` — **B 终止，以 A+D 收尾**（2026-12-06，Sato 决定）。
  - A：矢量 A/C 仪器与 h002 标签一致 41/49 = 83.7%（后查实该数字是并集一致率，掩盖了 C 召回 0/3）。
  - D：零训练修复上界——10 个 A 件仅 2 件可安全剪；C 件 3/3 可吸附，但同一操作误触 6 个非目标件，后处理价值有限。
  - B：pairwise 负例训练经 3 轮双谱系评审仍 FAIL（剩余 P0：uncertain 三档矛盾、tally 两套 SVG 路径、产物绑定不足、仪器对 SVG 写法敏感）；不冻结、不训练，仅花冒烟 $0.3。重启条件见 `hypothesis.md` 终止记录。
  - A2：表示无关矢量仪器 WIP 已存档（71c7260）——C 召回 3/3（旧仪器 0/3），但并集一致率仅 28/49 = 57%，B 局部漂移与 C 长边错配仍有假阳。重启时先建合成开发集（A/C/B/D/E/F + 表示变换），49 张只做最终验收。

- `research/h004-adaptive-bestofn` — **supported**（2026-12-08）。冻结 prereg commit `03e3108` + Sato receipt；tau=0.90；confirm 36 件 F1 **0.99691**、严重退化 **0/36**；vLLM early **4.598s/图** vs HF 串行 **164.213s/图**，降 **97.2%**；机械终判 `h004_gate.py` = **success**。边界：非盲、组合部署归因（批采样为主）、prefix caching 未证实、可信运行者、验证对象是 vLLM early harness 非生产命令。
- `research/h005-distill` — **quality_failure，已按现有证据收口**（2026-12-16）。1,000 件来源 / 8,000 候选 / 687 正样本，85-step RFT；confirm36：base F1 0.854830 → RFT 0.857324，RFT 可渲染 33/36、严重退化 5/36，renderable/F1/严重退化三项硬 Gate 均失败。胜/负/平 21/8/7、精确符号检验 p=0.01206，但平均仅 +0.002494、bootstrap CI 跨 0。base-retest 24/36 且已完成件一致；Modal spend limit 阻止剩余 12 件，Sato 决定不追加预算。**后置审计更正（#22）**：prereg 源级双重去重未执行，687 条中 18 条来自应排除源（19 行→应剩 981），数据完整性记未通过/uncertain；审计 `runs/h005/dedup_audit_1000.json`、修订 669 行另存 `runs/h005/train_rft_1000_dedup.jsonl`，未重跑。结论为质量失败，机械完整性限制与离线证据见 `conclusion.md`、`runs/h005/eval_closeout_1000.json`。
- `research/h009-dimensioned-svg` — **inconclusive（无法判定）**（2026-12-21，训练探针 #35 / exp006）。冻结 prereg `e962990` + Sato receipt `87b41e0` + freeze manifest `a32dba3`。长度冒烟 3072/4096 ok、8192 OOM → max_seq_len=4096；1,000 视图 125 步 LoRA（adapter `3b57d83a…`）；三臂评测：base 复测 120/120 与 #32 逐字节一致；LoRA 120/120 跑完 = 84 ok / 36 empty（L1 70 ok、L2 14 ok）→ L1 有效 70<90、L2 14<18 → 完整性失败 → 判 **无法判定**（不是「证伪」）。描述性：L1 line F1 0.863329→0.198647（差 −0.664683，胜/负/平 5/92/3，p=1.0）、一致性 0.651724→0.062069（Δ −0.589655）、可渲染 49<99、严重退化 80；Voron 20 张：base 20/20 ok F1 0.8448，LoRA 16/20 ok F1 0.4428。报告 `docs/experiments/exp006-training-probe/report.json`（`uncertain`），结论 `conclusion.md`；不叠加 DPO / 第二轮 RFT。`hypothesis.md` 保持冻结字节（SHA `2ddbaa…`，D43），状态记在本表与 `research/README.md`。
## 研究记录

- **exp006 · 训练探针（#35，2026-12-21 已完成）**：见上条「假设」h009；文档 `docs/experiments/exp006-training-probe/README.md`；报告 `report.json`；结论 `research/h009-dimensioned-svg/conclusion.md`；偏离 D34–D43 在 `implementation-notes.md`。
- **exp005 · 工具定标（#34，2026-12-20 已完成）**：`scripts/eval_structure_layers.py`（未改 `eval_structure.py`，外包一层：几何/标注/全图，认 `<g id>` 与 `<style>` 类名，本地命名空间序列化，`<use>` 目标按原始文档复制重映射）+ `scripts/eval_mask.py`（`png_to_mask` 与 cairosvg 留边同路径、`letterbox_placement`、`svg_png_line_f1`）；测试 40+23 与既有 68+35+20 全过；exp002 10 件逐件一致（全图 234 / 几何层 70 / 标注层 15）；同图 SVG/PNG 对 F1 exp002 fixtures 10/10 ≥0.9898、DraftForge 冻结子集 123/123 ≥0.9595（本地）；冻结文件零改动；pr-ready 三视角 + 双谱系 2 轮留痕 `research/h009-dimensioned-svg/review/`。
- **exp004 · 尺寸级指标（#33，2026-12-20 已完成）**：独立确定性尺子 `scripts/h009_dim_metrics.py`（83 单测）+ `docs/experiments/exp004-dimension-metrics/`（冻结 commit `043de0d`）。K1 真值 393/393 命中、label 59/59、可评一致性 389/389（4 N/A）；K2 5 扰动全过；K3 两构例（F1 1.0/0/0 与 0.342468/1.0/1.0）；K4 exp002 73/73。基线（#32 冻结输出，120/120 哈希绑定）：L1 命中 291/293=0.993174、一致性 189/290=0.651724；L2 96/97=0.989691、56/96=0.583333；与 exp003 line F1 0.863329 / 0.907642、宽松召回 0.97561 / 0.997356 并列。双谱系评审 2 轮 P0/P1/P2 清零，预算用满未送第 3 轮（登记限制）；冻结收据与产物见 exp004 目录。
- **exp003 · h009 基线（#32，2026-12-20 已完成）**：DraftForge v2.0 测试分片 20 族 2,218 张；单视图子集冒烟 3 / 预算内 100（17 族）/ 预算外 20，两遍派生逐字节一致。真实图一臂已出数（$0）：对 h006 真值逐件复现 0.8848，带文字真值 F1 0.8798、整串精确召回 0.8323。尺子灵敏度：真值漏画全部尺寸 line F1 仍 0.861。DraftForge 一臂（2026-12-20，魔搭 A10）：L1 line F1 **0.863329**、尺寸数字召回 **0.97561**（n=82）、可渲染 0.99；L2 F1 0.9076、召回 0.9974；按冻结规则判 **uncertain**（B≥0.97 但 A<0.916）。判据与偏离：`docs/experiments/exp003-dimensioned-baseline/README.md`、`research/h009-dimensioned-svg/`。
- **research 003 + exp002（2026-12-19，$0，已拍板）**：原设想「自建含文字/尺寸标注的工程图数据集与管线」——调研推翻了它的前提。HF `dattasid/draftforge-cad-engineering-drawings` v2.0（2026-12-14，CC BY 4.0）已给出 22,171 张带尺寸的完整图纸，每行带 SVG / PNG / CadQuery / 结构化标注；主会话一手核了真实数据。exp002 另答了两件事：纯 pip 栈（cadquery + OCP）无头出带尺寸分层 SVG 可行；现行训练配置下 SVG 目标预算 2,011 tokens，DraftForge 整页 3/715、单视图 38.5% 装得下。取舍卡：`docs/research/003_dimensioned-drawing-dataset/decision.md`。
- exp001 探索性冒烟（2026-12-01）：SMOKE_PASS，loss 3.7585→2.0953；结论 `docs/experiments/exp001-forward-smoke/README.md`。
- s001 注册冒烟（2026-12-01 23:55）：success，见 h001。
- h002 基线：probe3（5 张，F1 0.9252）→ full50（50 张，数字见 h002）；probe1/2 因 Volume 路径问题失败，教训见 `baseline-report.md`。
- h002 微调：attempt `20055d77…`，500 步 / 4h21m / L4；评测结果 `runs/h002-finetune/eval-summary.md`。
- h004 自适应早停：正式 pilot vLLM `n4+n4+base`；confirm 质量与 pilot 成本 Gate；verdict 与证据在 `runs/h004-bestofn/h004-gate/final/`；4 轮双谱系评审与响应在 `research/h004-adaptive-bestofn/review/`。
- h005 RFT：训练产物在 Volume `runs/h005-rft-1000/`；base/RFT/base-retest 原始行在 `runs/h005-eval-1000/` 与 `_tmp/20261216-h005-eval/`；离线收口报告 `runs/h005/eval_closeout_1000.json` 由 `scripts/h005_closeout.py` 确定性复算（两次 SHA 一致）。
- h006 评估侧准备（2026-12-09，$0 CPU）：`scripts/eval_vector_metrics.py`（结构感知的节点冗余/重合线段/SVG→DXF 完整性）+ 252 行扰动实验（dup 头部组期望 67.1% vs 随机 49.4%；**F1/selector 盲区实证**；argmax 顺序红利实证 36/36 vs 0/36）+ 20 件 Voron GPL-3.0 OOD 图纸数据准备（commit pin + sha256 校验，20/20 validated）；5 轮 codex/GPT 评审 + Kimi 第二谱系独立复核（发现 2 P0 已修，dup 修正为 67.1%/88.7%），带登记限制放行（`review-limitations.md`）；见 `research/h006-vector-eval/`。
- h003：A 仪器 `scripts/h003_vector_ac.py`；D 上界 `runs/h003/repair_bound.json`；B 冒烟曲线与 3 轮评审留痕在 `research/h003-structural/review/`；A2 WIP `scripts/h003_vector_ac2.py`。

## 论文

- `papers/` 尚无账本与报告。h001/h002 均已结论，「先有结论再写报告」的门禁已满足；开写前先建 `papers/<slug>/ledger.json`，报告数字只准来自账本。

## 作品与在线演示（2026-12-17）

- 作品包：`showcase/README.md`（6 案例 + 许可 + 人工复核清单 + 截图）；技术报告：`papers/usvg-tech-report/report.md`（账本 76 条）。首页对照图：`showcase/screenshots/compare-real-v0-buildplate.png`（`real-v0-buildplate` 原图与 h006 生成 SVG 的白底裁边，不是新推理）。
- 魔搭创空间公开演示：<https://www.modelscope.cn/studios/joeqrq/usvg-cad-workbench>（公开，固定样例，Voron GPL-3.0 + 合成测试板；人工复核清单待 Sato）。

## 阻塞与下一步

- **#35 训练探针：已完成**（2026-12-21，分支 `h009-training-probe` PR #40 已合并 `e7c3fd3`；issue #35 已评论并关闭）：exp006 已出 `report.json`（`uncertain`，完整性失败：L1 有效 70<90、L2 14<18）；结论 `research/h009-dimensioned-svg/conclusion.md`；不叠加 DPO / 第二轮 RFT，要再试别的配方须另立假设重写 prereg。三段实例会话用完即止（12-20 与 12-21 第二段显式关闭；12-21 第一段到点自动停止），末次关闭后免费额度剩余 17h45m。
- **#34 工具定标：已完成并合并**（2026-12-20，PR #38 合并 `b2c7ca4`，issue #34 已评论并关闭）：exp005 分层入口 + 掩码口径；exp002 回归 234/70/15 逐件一致；同图 SVG/PNG 对 F1 全 ≥0.95；既有 68+35+20 + 新增 40+23 全过；冻结文件零改动。
- **#33 尺寸级指标：已完成并合并**（2026-12-20，PR #37 合并 `820c98a`，issue #33 已评论并关闭）：exp004 冻结 + K1–K4 全过；基线 L1 一致性 0.651724、L2 0.583333（命中 0.993174 / 0.989691），与 #32 line F1 / 召回并列。
- **#32 h009 基线：已完成并合并**（2026-12-20，PR #36 合并 `53b4787`，issue #32 已评论并关闭）：魔搭免费 24GB GPU 全量 120/120 `ok`，读数见 exp003 结论；**按冻结规则判 uncertain** → #33 读数已补齐，可合读 A/B/#33 再定方向；#34（工具定标）与 #35（训练探针）已完成。
- **已拍板（2026-12-19，Sato，6/6 全选 A）**：转向 DraftForge，先跑有界基线（#32），读数决定「图 → 矢量」基准立不立项；训练探针做、排在基线之后（#35）；只取测试分片；方向文件已改（`.42cog/intent.md` 6 处、`brief.md` 5 处；项目名 / meta / cog / 技术报告仍是旧口径。顶层 README 首页已按工作台改给外部读者，研究表补了 h009 一行）；不走 Onshape（#27 扩量暂缓）；认可更正记录。详见 `docs/research/003_dimensioned-drawing-dataset/decision.md`。基线出数前不取训练分片、不开训练。
- **当前无在跑实验**。Modal workspace 已达 spend limit；h005 剩余 12 件 base-retest 不再补跑；#25 固定测试集计时已用魔搭免费 GPU（HF 兼容入口）完成（36/36 可渲染、mean F1 0.972918、severe 0、e2e P50/P95 41.73/120.17 s，`runs/h007/bench_confirm_modelscope.json`），vLLM 部署路径计时仍待额度恢复。h004 的 supported 结论不受 h005 失败影响；h005 精确账单未取回，不在这里估报成本。
- **#29 DXF 导出（2026-12-17，未提交）**：`scripts/svg_to_dxf.py` + `scripts/verify_dxf_export.py` + 20 项测试 + `runs/h008/dxf_acceptance.json`/`dxf_samples`；h007 接入 `POST /api/result/{cid}/dxf` 与界面按钮（未通过显示风险并保留 SVG）。#29 保持 OPEN 待 CAD 软件人工抽查；#25 魔搭补测包已打包待 Sato 起实例。
- **产品线 P0 已收口（2026-12-17）**：#26 结构评估（`scripts/eval_structure.py` + 35 测试 + 扰动回放）、#28 原型（`scripts/h007_app.py`、`web/h007/` + 20 测试 + 验收 + 界面回归）、#29 DXF（`scripts/svg_to_dxf.py` + 回读验证 + 20 测试 + 样例）、#25 推理服务（封装+离线回放+魔搭 HF 口径计时 36/36、F1 0.972918、severe 0）均已关闭；人工抽检与 vLLM 路径计时登记为限制。
- **h005 已收口，不扩 3k–5k、不叠 DPO、不重复同类 RFT。** 若未来重启，须另立假设，优先解决不可渲染与严重退化长尾，并预注册随机自产对照、独立评估集和尾部风险守卫。h002/h003 的历史路线决策见 git log 与各自 conclusion；当前工程接续以 `state/board.md` 为准。
- 预算：20k ~$34、全量 ~$270 超 $30/月，未拍板。Web 原型依赖 `requirements-web.txt` 已用 uv 装入 `.venv`（fastapi/uvicorn/pymupdf/openai/httpx 等）。
- GitHub issues：**#25 #26 #28 #29 已关闭**（#25 按 HF 兼容入口口径完成，vLLM 计时作已知限制；#26/#28/#29 按 Sato 决策接受自动验证证据关闭，人工抽检未执行登记为限制）；**#32 #33 #34 #35 已关闭**（PR #36 `53b4787` / PR #37 `820c98a` 合并 / PR #38 `b2c7ca4` 合并 / #35 已评论并关闭、PR #40 已合并 `e7c3fd3`）、**#31 OPEN**（路线图汇总）、**#27 OPEN**（已改题：用现有 20 张核验尺寸文字与几何对应，扩量暂缓）、**#13 OPEN**（h003-A2 暂停钩子）；#21 #22 #23 #24 #30 已评论并关闭（h005 收尾）；#17 CLOSED（h005 quality_failure 收口）；#16 CLOSED（h004 完成）。
