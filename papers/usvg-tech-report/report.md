# Unlimited-SVG 工程图矢量化工作台 · 技术报告

> 配套技术报告（B）｜ 主作品：工程图矢量化工作台（A，见 `showcase/README.md`）
> 日期：2026-12-17 ｜ 证据账本：`papers/usvg-tech-report/ledger.json`（76 条，SHA-256 `6d69a4dd37dd…`）
> 文中每个数字后的 `[L:<id>]` 指向账本条目；账本条目记录数值、来源文件与文件 SHA-256。

## 摘要

本项目目标是在 $30/月预算内把百度 Unlimited-SVG（MIT）用于机械 CAD 工程图：输入栅格工程图，
输出结构准确、可编辑的 SVG。我们先后验证了训练管线、两次 LoRA 微调路线、推理时自适应选优、
矢量结构评估、DXF 导出与本地原型。**结论是训练路线在现有数据下不可用，而“推理时选优 + 结构
检查 + 可编辑导出”的产品路线可用**：h004 自适应 Best-of-N 在 36 张确认图上得到 F1
**0.9969135396933021**、严重退化 **0/36**，早停方案把成本比压到 **0.027999**（降本
**0.972001**）[L:h004.quality_mean_f1, L:h004.quality_severe, L:h004.cost_ratio,
L:h004.cost_saving]；在免费 GPU 上用 HF 兼容入口复现固定测试集，36/36 可渲染、平均 F1
**0.972918**、严重退化 0 [L:h007.bench.mean_f1_selected, L:h007.bench.severe_degradation]。
同时，我们量化了渲染 F1 的两个盲区（重复线、近阈值扰动）并交付了可定位的结构检查与可回读的
DXF 导出。

## 1. 问题与背景

- 底模 `baidu/Unlimited-SVG`：3.3B MoE（每 token 激活 0.5B）、DeepSeek-OCR DeepEncoder，
  MIT 许可；任务为图像→SVG。本项目聚焦单视图（等轴测 FrontTopRight）机械工程图。
- 数据瓶颈：主训练集 CAD-VGDrawing 只有几何（LineTo/CubicBézier），没有文字与尺寸标注；
  DeepCAD 数据许可未明确（`registry/licenses.md`）。
- 成本与显存：文档记录推理需 12GB+ 显存；实测可用档为 24GB（Modal L4 / 魔搭 A10），T4 16GB
  训练预期 OOM、不推荐。

## 2. 系统总览（作品工作台）

```
输入工程图 (PNG/JPG/PDF)
   │
   ▼
原型界面 (FastAPI + 静态前端, web/h007)
   │ 上传/选页/示例案例
   ▼
#25 推理服务 (scripts/infer_service.py; Modal 热服务 modal/h007_infer.py)
   │ 首批 4 候选 → 最高 selector ≥ 0.90 停 → 否则补 4 → 贪心 base 懒兜底
   ▼
结构检查 (#26 scripts/eval_structure.py)
   │ 重复线 / 轮廓闭合 / 端点连接 / 圆与圆弧；逐条给出元素、位置、测量值、阈值
   ▼
可编辑导出 (#29 scripts/svg_to_dxf.py + verify_dxf_export.py)
   │ DXF 线框（映射表 + 单位提示/校准 + 独立 ezdxf 回读）
   ▼
下载 原始 SVG / DXF（检查标记只在界面叠加层，不写入文件）
```

## 3. 评估体系与 F1 盲区

- 主指标：渲染后 512px/2px/ink 200 的线条 F1；不可渲染记 0；严重退化定义为相对 base 下降 >0.10。
- **F1 看不见重复画线**：扰动实验（36 张 GT × 7 种扰动，252 行）显示 `add_lines` / `split_dup`
  的 F1 仍为满分，但重合线段指标能区分：在 selector 头部组中，按 `dup_seg_len_ratio` 选优的
  期望健康率 **0.6713** vs 随机 **0.4944**，但期望 GT F1 并不高于随机（0.998917 vs 0.999149），
  说明它是“结构健康过滤器”而非 F1 优化器。
- **顺序红利**：同一选择器按正向/反向候选顺序取 argmax，健康数 **36/36** vs **0/36**。
- h006 OOD 真实图纸（20 张 Voron，GPL-3.0）盲测：可渲染率 **1.0**、线条 F1 **0.8848**、
  含文字图纸比例 **1.0**、token recall **0.9226**、数字 recall **0.9863**。

## 4. 推理时自适应选优（h004）

冻结策略（`scripts/infer_service.py` 复用）：首批 4（seed 42，T=0.7）→ 最高 selector ≥
**0.9** 即停，否则补采 4（seed 47）→ 无有效候选才懒调贪心 base；平局取最小 sample id。

- 质量：confirm36 平均 F1 **0.9969135396933021**、严重退化 **0**；首批早停比例 **1.0**、
  平均生成数 **5.0**（4 候选 + 1 次贪心参照，参照不计入选优）。
- 成本：pilot 24 上早停均值 **4.597829798875 s/图**；对照 HF 串行成本比 **0.027999**、
  降本 **0.972001**。
- 离线回放（`scripts/h007_policy_replay.py`）用冻结逐行 choices 复算：confirm 36/36 与
  pilot 24/24 的选择/停止/回退字段完全一致（`runs/h007/policy_replay.json`）。

## 5. 训练路线复盘（为什么失败）

| 假设 | 做法 | 结果 |
|---|---|---|
| h001 | 10 步注册冒烟（L4） | **supported**：loss 3.7585→2.0992，10 步严格单调 [L:h001.loss_first, L:h001.loss_last]；466 s、$0.162 [L:h001.gpu_seconds, L:h001.cost_usd]；实测 4.95 s/sample [L:h001.sec_per_sample]（比预估贵 10 倍） |
| h002 | 1,000 张 / 500 步 LoRA（r=16） | **failure**：base 可渲染率 0.98 / F1 0.8564653866435797（可渲染子集 0.8739442720852855）→ LoRA 0.94 / 0.716147646081049（可渲染子集 0.7618591979585627）[L:h002.base.renderable_rate, L:h002.base.f1_all, L:h002.base.f1_renderable, L:h002.lora.renderable_rate, L:h002.lora.f1_all, L:h002.lora.f1_renderable] |
| h005 | RFT 自蒸馏：自产高分样本 687 条，85-step LoRA | **quality_failure**：base F1 0.8548300591272322 → RFT 0.8573235889971866（配对均值 +0.0024935298699544977）[L:h005.base_f1_mean, L:h005.rft_f1_mean, L:h005.paired_diff_mean]；RFT 可渲染率 0.9166666666666666（base 0.9722222222222222）[L:h005.rft_renderable_rate, L:h005.base_renderable_rate]、严重退化 **5/36** [L:h005.severe_degradation]；胜/负/平 21/8/7 [L:h005.wins, L:h005.losses, L:h005.ties]，符号检验 p 0.01205977238714695 [L:h005.sign_p]，但 bootstrap 95% CI 跨 0 [L:h005.bootstrap_ci95]；三项硬 Gate 失败 [L:h005.quality_failures] |

**h005 后置审计**：纠正跑实际未执行 prereg 要求的源级双重去重（应排除 19 行、保留 981
[L:h005.dedup_excluded, L:h005.dedup_kept]）；训练正样本中 **18** 条来自应排除源
[L:h005.dedup_train_rows_in_excluded]。结论已更正：数据完整性协议未通过/uncertain，
quality_failure 不变。

## 6. 结构检查（#26）与 DXF 导出（#29）

- 结构检查器 `scripts/eval_structure.py`：只读复用冻结解析器，定义重复线段、轮廓闭合（近闭合
  缺口 / 几何闭合无 Z / 有意开口）、端点连接（共线断点、端点短接）、圆/圆弧（Kasa 拟合 +
  弦差、圆各向异性）；逐条输出元素索引/位置/测量值/阈值与不可评估原因。
- 回放 h006 扰动集（`runs/h008/structure_replay.json`）：clean 新增重复问题 0
  [L:h008.replay.clean_new_dup]；`add_lines` 有效扰动中检出重复问题 **19/36** 且其中
  **19** 行渲染 F1=1.0 [L:h008.replay.add_lines_new_dup, L:h008.replay.add_lines_f1_1]；
  `split_dup` **34/36**，其中 **34** 行 F1=1.0 [L:h008.replay.split_dup_new_dup,
  L:h008.replay.split_dup_f1_1]；与冻结 dup 列逐行最大差 **0.0**
  [L:h008.replay.dup_ratio_max_diff]。
- DXF 导出：SVG→DXF R2010 线框（线段/多段线/圆/椭圆/弧/曲线/文字）；坐标 512 归一化帧
  y 翻转，默认 unitless（`$INSUNITS=0`），可用参考长度校准到 mm（`$INSUNITS=4`）；
  `scripts/verify_dxf_export.py` 独立用 ezdxf 重开 + audit + 采样回 512 帧比对。
  回读最大偏差：known_plate（校准）**0.042631 px**、geometry **0.0 px**、real_text
  **0.004263 px** [L:h008.dxf.known_plate.max_dxf_to_svg, L:h008.dxf.geometry.max_dxf_to_svg,
  L:h008.dxf.real_text.max_dxf_to_svg]，三件回读均通过
  [L:h008.dxf.known_plate.verify_passed, L:h008.dxf.geometry.verify_passed,
  L:h008.dxf.real_text.verify_passed]。

## 7. 工程落地：推理服务与转换原型

- #25 推理服务：`scripts/infer_service.py` 冻结策略 + `usvg-infer-v1` 契约（输入哈希、候选分数、
  选择依据、回退原因、版本、分阶段耗时），VLLM/HF 后端、批量与失败重试；`modal/h007_infer.py`
  热服务。21 项单测通过；h004 冻结行离线回放 36/36 + 24/24。
- 魔搭免费 GPU（A10，HF 兼容入口）固定测试集 confirm36 计时（`runs/h007/bench_confirm_modelscope.json`）：
  n=**36**、成功 **36**、可渲染率 **1.0**、平均 F1 **0.972918**、严重退化 **0**
  [L:h007.bench.n, L:h007.bench.n_ok, L:h007.bench.renderable_rate,
  L:h007.bench.mean_f1_selected, L:h007.bench.severe_degradation]；冷启动（本地快照加载）
  **13.61 s** [L:h007.bench.cold_start_seconds]；端到端 P50/P95 **41.7304 / 120.1702 s**
  [L:h007.bench.total_s.p50, L:h007.bench.total_s.p95]（预处理 P50/P95 0.1626/0.1683 s
  [L:h007.bench.preprocess_s.p50, L:h007.bench.preprocess_s.p95]；生成 41.4375/119.8664 s
  [L:h007.bench.generate_s.p50, L:h007.bench.generate_s.p95]；评分 0.1254/0.3106 s
  [L:h007.bench.scoring_s.p50, L:h007.bench.scoring_s.p95]）。
  边界：这是 HF 兼容入口顺序采样，不是 vLLM 部署路径；魔搭只有 master 快照，未锁定 HF revision。
- 转换原型（#28）：PNG/JPG/PDF 上传与多页选页、示例案例一键载入、原图与生成 SVG 同步缩放
  平移/透明度、结构问题标记点击定位、安全预览（白名单净化 + CSP）、原始 SVG 下载、DXF 检查与
  下载（未通过显示风险并保留 SVG）。自动验收：geometry 样例发现 **3** 条结构问题
  [L:h007.proto.geometry_structure]，real_text 样例 **36** 条
  [L:h007.proto.real_text_structure]，real_text DXF 回读通过
  [L:h007.proto.dxf_verified]；ego-browser 3 步界面回归通过（`runs/h007/ui_regression.json`）。

## 8. 局限与失败经验

- **两次训练失败不是“再调参”能解决**：h002 与 h005 都说明瓶颈在数据/监督与评估，而非算力；
  h005 还暴露了“事后才发现去重没执行”的协议执行风险。
- **评估要能看结构**：渲染 F1 对重复线/亚像素扰动不敏感，必须配合矢量结构指标与回放实验。
- **人工复核**：按 Sato 决策，#26/#28/#29 接受自动证据关闭；CAD 软件/矢量编辑器人工抽查与
  #26 抽查 6 件未执行，清单与记录模板见 `showcase/HUMAN-CHECKLIST.md`、
  `showcase/human_review_record.md`。
- **部署口径**：Modal spend limit 下 vLLM 部署路径的固定测试集计时未测；HF 兼容入口吞吐
  远慢于 vLLM。模型在魔搭未锁 revision。
- **许可**：CAD-VGDrawing/DeepCAD 数据许可未明确，本作品公开版只使用 GPL-3.0 的 Voron 图纸与
  自制合成测试板；Voron 素材需保留来源与许可声明（见 `showcase/LICENSES.md`）。

## 9. 复现

```bash
# 结构检查 / DXF 导出 / 回读
.venv/bin/python scripts/test_eval_structure.py
.venv/bin/python scripts/test_svg_to_dxf.py
.venv/bin/python scripts/h008_dxf_acceptance.py
.venv/bin/python scripts/showcase_build_cases.py
# 原型（demo 固定样例；USVG_INFER_MODE=vllm 接 OpenAI 兼容 vLLM 端点）
.venv/bin/python scripts/h007_app.py      # http://127.0.0.1:8000
# 推理策略离线回放 / 账本
.venv/bin/python scripts/h007_policy_replay.py
.venv/bin/python scripts/showcase_build_ledger.py
```

## 10. 附件

- 证据账本：`papers/usvg-tech-report/ledger.json`
- 案例库：`showcase/cases/index.json`、`showcase/LICENSES.md`
- 人工复核：`showcase/HUMAN-CHECKLIST.md`、`showcase/human_review_record.md`
- 详细文档：`research/h004-adaptive-bestofn/`、`research/h005-distill/`、
  `research/h006-vector-eval/`、`research/h007-infer-service/`、`research/h007-prototype/`、
  `research/h008-structure-eval/`、`research/h008-dxf-export/`
