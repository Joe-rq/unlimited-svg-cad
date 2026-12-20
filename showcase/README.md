# 工程图矢量化工作台 · 作品说明

> 基于百度 **Unlimited-SVG**（MIT）的机械工程图矢量化工作台：上传工程图 → 自适应选优推理 →
> 叠加核对与结构问题定位 → 下载可编辑 SVG / DXF。
> 配套技术报告：[`papers/usvg-tech-report/report.md`](../papers/usvg-tech-report/report.md)

## 它解决什么问题

机械工程图转 SVG，难点不在“画出线”，而在：**画出来的 SVG 结构对不对、能不能继续编辑**。
普通渲染指标（线条 F1）看不见“重复画线/错接/缺口”这类编辑时会坑人的问题，而微调模型在
现有数据（只有几何、没有尺寸标注）下并不好用。这个工作台走的是另一条路：

1. **不训练模型，推理时选优**：每张图先画 4 个候选，最高分 ≥0.90 就停，否则再画 4 个；全部无效
   才用贪心兜底（h004 冻结策略）。36 张确认图 F1 **0.9969**、严重退化 **0/36**，早停降本 **97.2%**。
2. **结构检查**：除重复线/断点/轮廓缺口/圆弧失真外，给出元素索引、坐标、测量值和阈值，
   能在图上点击定位（弥补 F1 的盲区：回放实验里 19/34 行渲染 F1=1.0 却被检出重复画线）。
3. **可编辑导出**：SVG→DXF 线框（线/多段线/圆/椭圆/弧/文字），带映射表、单位提示与参考长度
   校准；独立 ezdxf 回读验证（最大偏差 ≤0.043 px）。
4. **可用原型**：本地/云端 FastAPI + 静态前端，支持 PNG/JPG/PDF（多页选页）、示例案例一键载入、
   原图与生成 SVG 同步缩放平移与透明度、问题标记点击定位、安全预览与原始下载。

## 在线演示（魔搭创空间）

**<https://www.modelscope.cn/studios/joeqrq/usvg-cad-workbench>**（公开，Docker/FastAPI，免费 CPU 资源）
打开后点左侧“示例案例”即可：真实 Voron 图纸（公开的 GPL-3.0 样例）+ 自制合成测试板。
演示为固定样例（真实模型输出）；截图见 `screenshots/studio-live-v0-buildplate.png`。
部署记录与更新方法见 [`STUDIO-DEPLOY.md`](STUDIO-DEPLOY.md)。

## 立即体验（本地）

```bash
uv pip install --python .venv/bin/python -r requirements-web.txt
.venv/bin/python scripts/h007_app.py        # http://127.0.0.1:8000
```

打开页面后点左侧“示例案例”任意按钮（推荐「真实图：Voron 0.2 热床板（中等）」或
「自建合成测试板」）即可看到：原图叠加生成 SVG、结构问题列表与图上红圈、点击定位放大、
「检查并导出 DXF」以及原始 SVG / DXF 下载。
接真实 vLLM 推理：`USVG_INFER_MODE=vllm USVG_VLLM_URL=http://127.0.0.1:10000/v1 .venv/bin/python scripts/h007_app.py`。

公开演示（魔搭创空间）只使用可公开素材（Voron GPL-3.0 图纸 + 自制合成测试板）；
CAD-VGDrawing 来源的 `geometry-*` 案例仅仓内演示，不进入公开版。

## 案例库（`showcase/cases/`）

每个案例目录含：`input.png`、`generated.svg`（真实模型输出或自制参考）、`structure.json`、
`dxf.dxf`、`dxf_export.json`、`dxf_verify.json`、`case.json`；汇总 `cases/index.json`。

| 案例 | 类别 | 来源 | F1 / 指标 | 结构检查（条） | DXF 实体 | DXF 回读偏差 |
|---|---|---|---|---|---|---|
| `real-v0-front-door` | 真实图（简单）· 公开 | h006 OOD vLLM 贪心 | F1 0.881，2 文字，token recall 0.50 | 0 | LWPOLYLINE 20 / LINE 6 / TEXT 2 | 0.0 px ✅ |
| `real-v0-buildplate` | 真实图（中等）· 公开 | 同上 | F1 0.888，9 文字，recall 1.00 | 21（重复 4/断点 4/错接 13） | LWPOLYLINE 16 / LINE 22 / CIRCLE 6 / TEXT 9 | 0.0075 px ✅ |
| `real-trident-buildplate-250` | 真实图（复杂）· 公开 | 同上 | F1 0.931，52 文字，recall 0.916 | 36（重复 7/断点 6/错接 19/缺口 2/提示 2） | LWPOLYLINE 19 / LINE 56 / CIRCLE 8 / TEXT 52 | 0.0043 px ✅ |
| `real-v0-mid-panel` | 真实图（较难）· 公开 | 同上 | F1 0.705，10 文字，recall 0.846 | 8（重复 5/错接 2/缺口 1） | LWPOLYLINE 18 / LINE 47 / ARC 16 / CIRCLE 2 / TEXT 10 | 0.0146 px ✅ |
| `synthetic-known-plate` | 合成测试板 · 公开 | 本项目自制参考 | 100×60 mm 校准演示 | 0 | LWPOLYLINE 1 / CIRCLE 1 / ARC 1 / LINE 2 / TEXT 1 | 0.0426 px ✅ |
| `geometry-00001014` | 纯几何图 · 仅仓内 | h004 部署 smoke N=8 | selector 0.978 | 3（重复线） | LWPOLYLINE 5 | 0.0 px ✅ |

说明：真实图 F1/文字指标来自 h006 OOD 盲测（`runs/h006/ood_report.json`，vLLM 贪心）；
`real-v0-mid-panel` 特意保留为较难案例（F1 0.705），用于展示真实边界与局限。
来源与许可逐件见 [`LICENSES.md`](LICENSES.md)。

## 验证与证据

| 验证 | 结果 | 证据 |
|---|---|---|
| 结构检查单测 | 35 项通过 | `scripts/test_eval_structure.py` |
| DXF 导出+回读单测 | 20 项通过 | `scripts/test_svg_to_dxf.py` |
| DXF 样例验收 | known_plate（校准 mm）/ geometry / real_text 全通过 | `runs/h008/dxf_acceptance.json`、`runs/h008/dxf_samples/` |
| 原型验收（API/界面/安全/PDF/失败重试） | 全通过 | `runs/h007/prototype_acceptance.json` |
| 浏览器界面回归（ego-browser 3 步） | 通过 | `runs/h007/ui_regression.json` |
| 推理服务离线回放 | h004 冻结行 36/36 + 24/24 一致 | `runs/h007/policy_replay.json` |
| 固定测试集计时（魔搭 A10，HF 兼容入口） | 36/36 可渲染、F1 0.9729、严重退化 0、端到端 P50 41.7 s / P95 120.2 s | `runs/h007/bench_confirm_modelscope.json` |
| 结构检测扰动回放 | add_lines 19/36、split_dup 34/36 检出且 F1=1.0；与冻结指标差 0.0 | `runs/h008/structure_replay.json` |
| 报告数字账本 | 76 条、来源哈希全匹配、报告引用 59 条 | `papers/usvg-tech-report/ledger.json`、`scripts/showcase_check_ledger.py` |

## 已知限制与失败经验（诚实清单）

- **训练没成功**：h002 普通 LoRA 与 h005 RFT 自蒸馏都未过质量 Gate（详见报告第 5 节）；
  现在的能力来自推理时选优，不是自训模型。
- **人工复核待做**：CAD 软件打开 DXF、矢量编辑器打开 SVG、#26 抽查 6 件按 Sato 决策留在
  [`HUMAN-CHECKLIST.md`](HUMAN-CHECKLIST.md)，完成后填 [`human_review_record.md`](human_review_record.md)。
- **vLLM 部署路径计时未测**（Modal spend limit）；现有的固定测试集计时是 HF 兼容入口口径，
  且魔搭模型是 master 快照（未锁 revision）。
- **DXF 是线框**：不映射填充/线宽/渐变；clip/mask/filter/marker/pattern/虚线不应用（仅警告）；
  曲线/非相似弧按 0.5 px 弦差平坦化；文本对齐近似。默认单位未校准（512 归一化，不是毫米）。
- **结构检查在 PDF 字形提取的稠密 OOD 图上噪点较多**；confirm36 GT 上也存在警告（主要重复线/接缝），
  需人工按清单复核。
- **许可**：CAD-VGDrawing/DeepCAD 数据许可未明确（相关案例仅仓内）；公开版只用 Voron GPL-3.0
  图纸与自制合成测试板，见 [`LICENSES.md`](LICENSES.md)。

## 目录

```
showcase/
  README.md                 本文件
  cases/                    6 个案例（输入、生成 SVG、结构报告、DXF、回读报告、case.json）
  screenshots/              原型界面截图；compare-real-v0-buildplate.png 为首页用的原图/生成 SVG 对照（白底裁边，像素来自 real-v0-buildplate）
  LICENSES.md               许可与来源声明
  HUMAN-CHECKLIST.md        人工复核清单（待 Sato）
  human_review_record.md    人工复核记录（待填）
papers/usvg-tech-report/    配套技术报告 + 数字账本
scripts/h007_app.py         原型后端（FastAPI）
web/h007/                   原型前端（静态）
scripts/svg_to_dxf.py       导出器；scripts/verify_dxf_export.py 独立回读验证
scripts/eval_structure.py   结构检查器
scripts/infer_service.py    #25 推理服务核心；modal/h007_infer.py 热服务
research/                   各假设的预注册、结论、评审与详细文档
```
