# Unlimited-SVG 工程图矢量化工作台

机械工程图进去，可编辑的 SVG / DXF 出来。基于百度 **`baidu/Unlimited-SVG`**（MIT）的机械 CAD 工程图矢量化工作台：

**上传工程图 → 自适应选优推理 → 叠加核对、定位结构问题 → 下载 SVG / DXF。**

当前这条能力来自推理时选优，加上结构检查和导出。普通 LoRA 与 RFT 都未过质量门槛，见文末。

**在线演示（魔搭创空间，公开）**：<https://www.modelscope.cn/studios/joeqrq/usvg-cad-workbench>

打开后点左侧「示例案例」即可。公开版播放**固定样例**（仓内已有的真实模型输出），只用 Voron GPL-3.0 图纸和自制合成测试板。本地运行见下方「快速开始」。

<p align="center">
  <img src="showcase/screenshots/compare-real-v0-buildplate.png" alt="原图与生成 SVG 并排：Voron 0.2 热床板" width="920">
</p>

同一张公开案例 `real-v0-buildplate`（Voron 0.2 热床板）。左是原图，右是 h006 OOD、vLLM 贪心已经落在仓里的 `generated.svg`，白底栅格并按墨迹裁边，只为方便阅读。案例库记线条 F1 **0.888**、文字 token recall **1.00**、结构问题 **21** 条（重复 4 / 断点 4 / 错接 13）、DXF 回读最大偏差 **0.0075 px**。尺寸文字还在，延伸线与箭头和原图有可见差别。更复杂的公开图 `real-trident-buildplate-250` F1 **0.931**（52 条文字）；较难案例 `real-v0-mid-panel` F1 **0.705** 留在案例库里。来源与 GPL-3.0 见 [`showcase/LICENSES.md`](showcase/LICENSES.md)。

<p align="center">
  <a href="https://www.modelscope.cn/studios/joeqrq/usvg-cad-workbench">
    <img src="showcase/screenshots/studio-live-v0-buildplate.png" alt="魔搭创空间实机：同一张热床板，生成 SVG 上标出结构问题" width="920">
  </a>
</p>

魔搭创空间实机截图，仍是这张热床板。红圈是结构检查标出的问题，点击可定位；可以下载原始 SVG，并在检查后导出 DXF。点图打开演示。

> **作品入口**：[`showcase/README.md`](showcase/README.md) ｜ **技术报告**：[`papers/usvg-tech-report/report.md`](papers/usvg-tech-report/report.md)

## 能做什么

1. **自适应 Best-of-N 推理服务**（#25）：首批 4 个候选，最高 selector ≥0.90 提前停止，
   否则补采 4 个；无有效候选才贪心兜底。模块 `scripts/infer_service.py` + Modal 热服务
   `modal/h007_infer.py` + HF 兼容入口/离线回放/21 项测试。
   - h004 冻结证据：confirm36 F1 **0.9969**、严重退化 **0/36**、早停降本 **97.2%**
   - 魔搭免费 A10 复测（HF 兼容入口，confirm36）：36/36 可渲染、平均 F1 **0.9729**、
     严重退化 0、端到端 P50/P95 **41.7 / 120.2 s**（`runs/h007/bench_confirm_modelscope.json`）
2. **结构检查**（#26）：`scripts/eval_structure.py` 检出重复线、轮廓缺口、端点错接/断点、
   圆弧失真，逐条给出元素索引/位置/测量值/阈值；扰动回放中 19/34 行渲染 F1=1.0 仍被检出
   重复画线（F1 盲区实证）。
3. **可编辑导出**（#29）：`scripts/svg_to_dxf.py` 把 SVG 转为 DXF 线框（映射表 + 单位未校准
   提示 + 参考长度 mm 校准）；`scripts/verify_dxf_export.py` 独立 ezdxf 回读比对（最大偏差
   ≤0.043 px）。
4. **转换原型**（#28）：`scripts/h007_app.py` + `web/h007/`，本地/云端可运行；支持 PNG/JPG/PDF
   多页选页、示例案例一键载入、原图与生成 SVG 同步缩放平移/透明度、结构问题点击定位、
   安全预览、原始 SVG 与 DXF 下载（未通过时显示风险并保留 SVG）。

案例库与截图：[`showcase/`](showcase/README.md)（6 个案例，含真实模型输出、结构报告、
DXF 与回读报告）。公开演示只使用可公开素材（Voron GPL-3.0 图纸 + 自制合成测试板），
许可见 [`showcase/LICENSES.md`](showcase/LICENSES.md)。

## 快速开始

```bash
# 原型（依赖见 requirements-web.txt；固定样例演示模式，CPU 即可）
uv pip install --python .venv/bin/python -r requirements-web.txt
.venv/bin/python scripts/h007_app.py          # http://127.0.0.1:8000
# 接真实 vLLM 服务（OpenAI 兼容端点）
USVG_INFER_MODE=vllm USVG_VLLM_URL=http://127.0.0.1:10000/v1 .venv/bin/python scripts/h007_app.py

# 回归与验收（全部 $0 CPU）
.venv/bin/python scripts/test_eval_structure.py     # 35 tests
.venv/bin/python scripts/test_svg_to_dxf.py         # 20 tests
.venv/bin/python scripts/test_infer_service.py      # 21 tests
.venv/bin/python scripts/test_h007_app.py           # 23 tests
.venv/bin/python scripts/h008_dxf_acceptance.py
.venv/bin/python scripts/h007_prototype_acceptance.py
.venv/bin/python scripts/h007_policy_replay.py
.venv/bin/python scripts/showcase_build_cases.py
.venv/bin/python scripts/showcase_check_ledger.py
```

## 研究路线与失败经验

| 假设 | 结论 | 要点 |
|---|---|---|
| h001 训练管线冒烟 | supported | loss 3.7585→2.0992（10 步单调）；实测 4.95 s/sample（比预估贵 10 倍） |
| h002 普通 LoRA 微调 | failure | 可渲染率 0.98→0.94、F1 0.8565→0.7161，守卫跌破 |
| h003 结构诊断 / 修复上界 | 收尾 | 后处理价值有限；A2 测量工具暂停存档（#13） |
| h004 自适应 Best-of-N 早停 | **supported** | F1 0.99691、严重退化 0/36、成本比 0.028（降本 97.2%）——当前主线 |
| h006 矢量评估 + 真实图 OOD | 评估准备 | F1 看不见重复线；20 张真实图 20/20 可渲染、F1 0.8848、文字 100% 保留 |
| h005 RFT 自蒸馏 | **quality_failure** | F1 0.855→0.857（Gate 0.910）、可渲染 33/36、严重退化 5/36；后置审计发现源级去重未执行（18/687），已登记 |
| h009 DraftForge 单视图基线 | **uncertain** | L1 n=100：line F1 0.863329、尺寸数字召回 0.97561（n=82）、可渲染 0.99；A 落在 0.85 与 0.916 之间。冻结判决仍是不确定（[`exp003`](docs/experiments/exp003-dimensioned-baseline/README.md)）；尺寸—几何一致性见 [`exp004`](docs/experiments/exp004-dimension-metrics/README.md) |

> 详细文档在 `research/hNNN-*/`（预注册、结论、评审、偏差记录）；状态见 `state/board.md`
> 与 `log/status.md`；数字与证据账本见 `papers/usvg-tech-report/ledger.json`。

## 目录

```
showcase/            作品包：案例库、截图、许可声明、人工复核清单
papers/usvg-tech-report/  配套技术报告 + 数字账本 ledger.json
scripts/             推理服务、结构检查、DXF 导出/回读、原型、评估与测试
web/h007/            原型静态前端
modal/               Modal 训练/评测/推理服务脚本（h004 vLLM、h007 热服务等）
configs/             LoRA 配置
research/            h001–h008 研究记录
runs/                可追溯证据（Gate 报告、验收、回放、bench、DXF 样例）
docs/                数据集、成本、开发文档
state/  log/         跨会话状态板、演化记录、当前状态
```

## 许可与来源

- 底模 `baidu/Unlimited-SVG`：MIT（仅调用，不随本仓分发权重）。
- 本项目代码/文档：MIT（见 [`LICENSE`](LICENSE)）。
- **CAD-VGDrawing / Drawing2CAD**：仓库 MIT，数据继承 DeepCAD，许可未明确；相关样本仅仓内使用，
  不进入公开演示（`registry/licenses.md`、`docs/DATASET.md`）。
- **Voron 真实图纸**（h006 OOD / showcase 公开案例）：GPL-3.0，逐件来源与许可见
  [`showcase/LICENSES.md`](showcase/LICENSES.md)。
- 训练数据与 `_tmp/` 不入库；大文件不入库（规则见 `CLAUDE.md`）。

## 已知限制

- 训练路线两次失败，当前能力来自推理时选优与工程化，不是自训模型。
- 人工复核清单（CAD 软件/矢量编辑器/#26 抽查）待 Sato 执行：`showcase/HUMAN-CHECKLIST.md`。
- vLLM 部署路径的固定测试集计时受 Modal spend limit 阻挡未测（现有魔搭计时为 HF 兼容入口口径）。
- DXF 为线框（不映射填充/线宽/渐变；clip/mask/filter/pattern/虚线不应用）；默认单位未校准
  （512 归一化，不是毫米），物理尺寸需 `--reference-px/--reference-mm` 校准。
