# h008 DXF 导出（issue #29）

> 承接 #18 / #26，接入 #28 下载入口。纯 CPU（ezdxf 1.4.5，已装 .venv）；首期导出为线框 DXF R2010。
> h006/h005 冻结的 `eval_vector_metrics.py` 未改动，只读复用其解析/文本 helpers。

## 产物

| 文件 | 内容 |
|---|---|
| `scripts/svg_to_dxf.py` | 导出器：`export_svg_to_dxf(svg_text, out_path=None, reference_px=None, reference_mm=None)` + CLI；产出映射表、单位、容差、降级/风险、门禁报告 |
| `scripts/verify_dxf_export.py` | **独立回读验证器**：ezdxf 重新打开 DXF、audit、按 1° 采样实体回 512 帧，与冻结解析器给出的源 SVG 几何比对；输出偏差/长度比/包围盒/文本数/容差与逐实体清单 |
| `scripts/test_svg_to_dxf.py` | 20 项自动测试（已知真值 + 篡改检测） |
| `scripts/h008_dxf_acceptance.py` | 导出样例与回读验收 → `runs/h008/dxf_acceptance.json`、`runs/h008/dxf_samples/*.dxf` + `*.verify.json` |
| `research/h008-dxf-export/samples/known_plate.svg` | 已知尺寸测试板（嵌套变换/闭合轮廓/孔/弧方向/标注/虚线+隐藏几何） |

复现：

```bash
.venv/bin/python scripts/test_svg_to_dxf.py
.venv/bin/python scripts/h008_dxf_acceptance.py
# 单独导出/校准/回读
.venv/bin/python scripts/svg_to_dxf.py --svg in.svg --out out.dxf \
    --reference-px 100 --reference-mm 50 --report out.export.json
.venv/bin/python scripts/verify_dxf_export.py --svg in.svg --dxf out.dxf \
    --reference-px 100 --reference-mm 50 --out out.verify.json
```

## 映射表（完整表也写入每份导出报告的 `mapping_table`）

| SVG | DXF 实体 | 说明 |
|---|---|---|
| `<line>` | `LINE` | 累计变换后的端点 |
| `<polyline>` / `<polygon>` / `<rect>` | `LWPOLYLINE` | polygon/rect `closed=True`；rect 4 顶点 |
| `<path>` 纯直线子路径 | `LINE`（单段）/ `LWPOLYLINE` | `Z` → closed |
| `<circle>` | `CIRCLE`（相似变换）/ `ELLIPSE`（非均匀/斜切） | SVD 求变换后椭圆轴；circle→ellipse 记降级 |
| `<ellipse>` | `ELLIPSE` / `CIRCLE` | 奇异值相等时退化为 CIRCLE |
| `<path>` 弧 `A/a` | `ARC`（相似变换）/ `LWPOLYLINE`（降级） | 圆/圆弧按中心参数化；非相似变换按弦差容限多段线 |
| 曲线 `C/Q/S/T` | `LWPOLYLINE` | 按 0.5 px 弦差预算平坦化 |
| `<text>` | `TEXT` | 插入点随变换；height×scale；rotation 由变换后 x 轴（DXF y-up）换算；`text-anchor` 按 0.6em/字符近似；tspan 位置忽略 |
| `<use>`/`<symbol>` | 展开实体 | 与冻结 `eval_vector_metrics` 展开规则一致 |
| 隐藏/零涂装/白底 | 跳过 | display:none、visibility hidden、fill=none+stroke=none、白底无描边 |
| `<image>`/`<foreignObject>` | 不导出（**阻断**） | gate 失败，UI 显示具体风险并保留 SVG |
| clipPath/mask/filter/marker/pattern/dasharray | 不应用（警告） | 几何按未裁剪导出 |
| fill / stroke-width / 渐变 | 不映射 | DXF 为线框，不写填充/线宽/渐变 |

## 坐标与单位

- 坐标帧与 #26 相同：512px 归一化（`eval_vector_metrics` 帧，原点左上、y 向下，内容在 512×512 画布内居中）。
- DXF 坐标：**原点 = 512 画布左下角，y 向上**；`dxf = (svg_x * s, (512 - svg_y) * s)`。
- **默认未校准**：`s=1`，`$INSUNITS=0`（unitless），报告/界面明确提示“512px 归一化，非毫米”。**防止把像素直接当毫米**。
- **参考长度校准**：`--reference-px PX --reference-mm MM`（量取源图已知长度）→ `s=MM/PX`，`$INSUNITS=4`（mm）。CLI 与函数均支持；界面暂只导出未校准坐标（提示用户用脚本校准）。
- 图层：`USVG_GEOMETRY` / `USVG_TEXT`。

## 约定误差容限（写入导出/回读报告）

| 项 | 容限 |
|---|---|
| 实体坐标/半径/包围盒（精确实体） | 0.01 px |
| 曲线/弧平坦化弦差预算（导出） | 0.5 px |
| 回读采样最大点偏差（含曲线预算+舍入） | 0.51 px |
| 回读总采样长度比 | ±2% |
| 文本实体数 | 与源可见 `<text>` 严格相等（0 容差） |
| 审计 | ezdxf `audit()` 0 错误；无未知实体类型；$INSUNITS 符合校准口径 |

## 验收（`runs/h008/dxf_acceptance.json`，SHA `c79474d5814b…`，均可复算）

| 样例 | 校准 | 实体 | 风险/降级 | 回读 |
|---|---|---|---|---|
| `known_plate` | 100px = 50mm（0.5 mm/px, INSUNITS=4） | LWPOLYLINE 1、CIRCLE 1、ARC 1、LINE 2（虚线线不映射仍保留几何）、TEXT 1；隐藏线跳过 | dash_not_mapped | 通过；max 偏差 0.043 px，bbox 0，长度比 1.00008 |
| `geometry` | 未校准（INSUNITS=0） | LWPOLYLINE 5 | unit_uncalibrated、curve_to_polyline | 通过；max 0.0 px，长度比 1.0 |
| `real_text` | 未校准 | LWPOLYLINE 19、LINE 56、CIRCLE 8、TEXT 52 | unit_uncalibrated、dash/marker/pattern_not_mapped、curve_to_polyline | 通过；max 0.0043 px，文本数一致，长度比 1.000008 |

自动测试 20 项全过：嵌套变换坐标、闭合轮廓与孔、polyline/polygon/rect、圆/椭圆/各向异性圆、弧方向与 large-arc、非相似变换弧降级、曲线弦差 ≤0.5 px 解析验证、文字变换/rotation/anchor/tspan、use 展开、隐藏/零涂装/白底跳过、参考长度校准 mm 单位、`<image>` 阻断 gate、clip/dash 警告、空几何阻断、验证器容差报告、篡改 DXF 被拒、删除实体被拒。

## 接入 h007 原型（#28）

- 后端：`POST /api/result/{cid}/dxf` 导出到转换目录并跑独立回读；返回 `{status: ok|blocked, risks[], units, entity_counts, verification, download_url}`；`GET /api/result/{cid}/download.dxf` 仅在 `status=ok` 时提供下载（否则 409/404）。
- 前端：转换成功且存在 SVG 时出现“检查并导出 DXF”按钮；检查通过显示实体数/单位未校准提示/风险列表与“下载 DXF”；未通过显示阻断原因且**保留 SVG 下载**；推理失败无 SVG 时导出返回 409 `no_svg`（已在 `runs/h007/prototype_acceptance.json` 记录）。
- 样例：`geometry` 通过（LWPOLYLINE×5）；`real_text` 通过（LINE×56、LWPOLYLINE×19、CIRCLE×8、TEXT×52），风险已列明；`failure` 无 SVG → 409。

## 限制与风险（首期）

- 线框导出：填充/线宽/虚线与渐变不映射；clipPath/mask/filter/marker/pattern 不应用（仅警告）；若依赖裁剪外观，需在 CAD 中另行处理。
- 曲线/非相似弧按 0.5 px 弦差平坦化，非圆弧精确实体（降级列表逐项记录）。
- 文本只映射位置/高度/旋转/内容；字体、对齐（0.6em 近似）、文本宽度与 `<tspan>` 位置不精确。
- 未做自动校准 UI（界面导出为未校准 512px 坐标）；需物理尺寸时用 CLI/函数带参考长度。
- **人工抽检（未执行，登记为限制）**：原计划的 CAD 软件（AutoCAD/LibreCAD/QCAD）打开 `runs/h008/dxf_samples/*.dxf` 选中/编辑实体未执行；2026-12-17 Sato 决定接受自动验证证据关闭 #29。自动化部分（ezdxf 重开 + audit + 几何回读：known_plate 校准 0.5 mm/px 外框 100×60 mm/线长 50 mm/孔 r=10 mm，最大偏差 0.043 px；geometry 0.0 px；real_text 0.0043 px）已全部通过；未校准样例不得当毫米使用。
