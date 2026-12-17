# 人工复核记录（待 Sato 填写）

> 状态：`pending_human`（2026-12-17 决策：由 Sato 亲自执行；完成后把本文件状态改为 `done` 并填写下表）

## 环境

- 日期：
- 矢量编辑器（工具 + 版本）：
- CAD 软件（工具 + 版本）：

## A. 矢量编辑器验证

| 文件 | 打开正常 | 可选中路径 | 无检查标记 | 备注 |
|---|---|---|---|---|
| `real-v0-buildplate/generated.svg` | ☐ | ☐ | ☐ | |
| `synthetic-known-plate/generated.svg` | ☐ | ☐ | ☐ | |
| 原型下载的 SVG（可选） | ☐ | ☐ | ☐ | |

## B. CAD 软件验证

| 文件 | 打开正常 | 尺寸/实体核对 | 可选中并编辑 | 备注 |
|---|---|---|---|---|
| `runs/h008/dxf_samples/known_plate.dxf`（校准 mm） | ☐ | 外框 100×60 / 线 50 / 孔 r10 / Ø20 ☐ | ☐ | |
| `showcase/cases/real-v0-buildplate/dxf.dxf`（未校准） | ☐ | 无单位坐标 ☐ | ☐ | |
| `showcase/cases/synthetic-known-plate/dxf.dxf`（可选） | ☐ | ☐ | ☐ | |

## C. #26 结构抽查 6 件

| 件 | 报告问题数/类型 | 真缺陷 | 误报 | 漏报 | 备注 |
|---|---|---|---|---|---|
| v0-deck-panel | | | | | |
| 00008453_FrontTopRight | | | | | |
| 00003117_FrontTopRight | | | | | |
| v0-tophat-panels | | | | | |
| 00020856_FrontTopRight | | | | | |
| 00020351_FrontTopRight | | | | | |

汇总：真缺陷 ___ 条；误报 ___ 条；漏报 ___ 条。
