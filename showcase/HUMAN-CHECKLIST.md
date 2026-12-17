# 人工复核清单（Sato 亲自做，待完成）

> 按 2026-12-17 决策：作品层面的人工验证由 Sato 亲自完成；完成后把结果填进
> `showcase/human_review_record.md`（或直接告诉我结果），我更新状态并提交。
> 预计 15–20 分钟。免费工具任意选：矢量编辑器可用 Inkscape（免费）或在线 SVG 编辑器；
> CAD 可用 LibreCAD / FreeCAD / QCAD 社区版。

## A. 矢量编辑器：打开下载的原始 SVG 并选中路径

三个文件任选其一（建议都试第一个）：

1. `showcase/cases/real-v0-buildplate/generated.svg`（真实 Voron 图纸的模型生成 SVG）
2. `showcase/cases/synthetic-known-plate/generated.svg`（自制合成测试板）
3. 或者启动原型（`.venv/bin/python scripts/h007_app.py`），点示例「真实图：Voron 0.2 热床板（中等）」→ 点「下载 SVG」，用下载得到的文件

检查项：
- [ ] 能正常打开、图形显示正确
- [ ] 可以点选/框选到路径（path）对象
- [ ] 文件里**没有**检查标记（红圈/问题框/`data-issue` 等字样；可搜索确认）

## B. CAD 软件：打开 DXF、选中并编辑实体

文件：
1. `runs/h008/dxf_samples/known_plate.dxf`（**已校准**：100 px = 50 mm，`$INSUNITS=4 mm`）
2. `showcase/cases/real-v0-buildplate/dxf.dxf`（**未校准**：512 px 归一化，`$INSUNITS=0`，不是毫米）
3. （可选）`showcase/cases/synthetic-known-plate/dxf.dxf`（同 known_plate，校准 0.5 mm/px）

检查项：
- [ ] 能正常打开文件、图形显示正确
- [ ] `known_plate.dxf`：外框应为 **100 × 60 mm**、嵌套变换线长 **50 mm**、孔半径 **10 mm**、标注文字 `Ø20`
- [ ] 能选中一个实体并做一次编辑（移动/改端点/删除后撤销即可）
- [ ] `real-v0-buildplate/dxf.dxf` 显示为无单位坐标（512 归一化，不该按毫米解读）

## C. #26 结构抽查 6 件（逐件记真缺陷 / 误报 / 漏报）

抽样：`runs/h008/structure_replay.json` → `manual_review.sample`（`random.Random(42)`）：

| # | 集 | 名称 | 文件位置 |
|---|---|---|---|
| 1 | ood20 | v0-deck-panel | `_tmp/20261209-issue18/ood/svg/v0-deck-panel.svg`（输入图同目录 `ood/png/`） |
| 2 | confirm36 | 00008453_FrontTopRight | `_tmp/20261206-confirm36/confirm36.jsonl` 中该行 `target`（输入图 `images/00008453_FrontTopRight.png`） |
| 3 | confirm36 | 00003117_FrontTopRight | 同上（输入图 `research/h007-prototype/samples/failure_input.png` 同图） |
| 4 | ood20 | v0-tophat-panels | `_tmp/20261209-issue18/ood/svg/v0-tophat-panels.svg` |
| 5 | confirm36 | 00020856_FrontTopRight | `confirm36.jsonl` 中该行 `target` |
| 6 | confirm36 | 00020351_FrontTopRight | `confirm36.jsonl` 中该行 `target` |

每件的检测结果在该行的 `issues` 与 `summary`（`runs/h008/structure_replay.json` 的 `real_drawings.confirm36_gt.rows[]` / `ood20_gt.rows[]`）。
也可以在原型里上传对应图片并点示例（仅内置样例），或把 SVG 用浏览器/矢量编辑器打开对照：
- 对照报告里的 `issues[].position`（512 归一化坐标）与 `measure`，判断是**真缺陷**还是**误报**
- 是否有明显未被报告的缺陷（**漏报**，记下来）
- `ood20` 的 6 件里 OOD 报告只保留前 10 条样例；全量可用 `scripts/eval_structure.py --svg-dir _tmp/20261209-issue18/ood/svg --out ...` 生成

> 提示：这 6 件里 #26 检测器在 confirm36 GT 上共 30 条 warning（多为重复线/接缝）+ 91 条 info（几何闭合无 Z），OOD 上噪点较多；抽查目标就是如实记录真/误报比例。
