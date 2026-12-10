# h006 Phase 2：真实工程图 OOD 数据准备

> 2026-12-09 ｜ 预算冻结中的 $0 准备 ｜ 生成与盲评待预算解冻
> 清单（**入库**）：`research/h006-vector-eval/ood-manifest.json`——只含 repo/commit/URL/sha256/许可/状态，
> 不含本地路径；本地提取产物在 `_tmp/20261209-issue18/ood/`（gitignored），按 commit+sha256 可重取。
> 提取脚本：`scripts/h006_ood_prepare.py` ｜ 下载清单：`_tmp/20261209-issue18/download_ood.sh`

## 1. 数据源与许可

| 项 | 值 |
|---|---|
| 来源 | VoronDesign 开源 3D 打印机项目（Voron-2 / Voron-0 / Voron-Trident） |
| 许可 | **GPL-3.0**（三个仓库一致，研究/评估用途无冲突；商用发布前另核） |
| 版本锚 | **commit SHA 已 pin**（Voron-2 `7b32e40`、Voron-0 `a0d5d1b`、Trident `7fcb325`），清单逐件记录 |
| 图纸形态 | CAD（DWG）经 "Microsoft Print To PDF" 导出的单页 PDF——**矢量几何 + 可提取文字层** |
| 件数 | **20 件，全部 validated**（sha256 与 pin 清单逐一比对；未知文件名/SHA 不符一律 rejected） |
| 每件锚点 | `source_url`（GitHub blob at commit）+ `pdf_sha256` |

已验证的特征（目检 2 件 + 文字层启发式全检）：
- 尺寸标注：红色/黑色尺寸线 + 数字（text_digits 9–94/件），`TYP/THRU/PLCS` 等工程标注
- 文字：标题栏（PROJECT/DRAWING TITLE/SCALE/FILE NO/REV）、GENERAL NOTES、材料说明
- 中心线/虚线：点划中心线、剖面线（渲染为独立 path 段，pdftocairo 不保留 dasharray 属性）
- 图框：构建板图纸含外框 + 标题栏；面板图为局部图纸（部分无框）
- 多视图：另有前视/侧视/剖视（SECTION A-A）同图

## 2. 提取管线（本地已验证）

```
PDF ──pdftocairo -svg──────────▶ GT SVG（矢量几何；文字转曲为 glyph path + <use>）
    ──pdftocairo -png -r 300───▶ 输入 PNG（模型输入口径）
    ──pdftotext────────────────▶ 文字层 TXT（参考文本，含尺寸数字/注释/标题栏）
```

实测（v2-buildplate-350）：SVG 991 path（geom 793 + defs glyph 198）、726 `<use>`、文字层 795 字符、
`Ø3.4 THRU` / `M3x0.5 - 6H` / `A-A(1.2)` 全部可提取。

**注意**：pdftocairo 的 SVG 里 `<text>` 元素为 0（文字已转曲）——「文字可编辑性」的参考只能来自
`pdftotext` 文字层，不能从 GT SVG 拿。

## 3. 文字可编辑性评估口径（本期定义，执行待解冻）

参考集 = `pdftotext` 输出（按空白切分 token，保留出现顺序；`Ø→n/q` 等映射噪声在匹配前做归一，
归一规则随报告登记）。生成侧 = 生成 SVG 中**可见**的 `<text>` 元素内容（空 `<text>`、
`display:none`、`visibility:hidden` 一律排除）。

| 指标 | 定义 |
|---|---|
| `text_present_rate` | 生成 SVG 含 ≥1 个非空可见 `<text>` 的件数 / 20 |
| `text_token_recall` | **唯一 token 覆盖率**：参考 token 集合（去重）中被生成 `<text>` 内容覆盖的比例 |
| `numeric_recall` | 参考数字 token（如 `355.0`、`3.4`）中被覆盖的比例（唯一 token 口径） |
| `text_in_path_only` | 生成 SVG 无可见 `<text>`、但渲染图在参考文字位置存在相近墨迹的件数（文字被转曲 ≠ 文字缺失；执行时需渲染比对） |

口径限制：
- 唯一 token 口径会低估「同一尺寸标注出现多次」的缺失；报告同时附参考中的重复 token 列表供人工抽查。
- pdftotext 对特殊字符有映射噪声（`Ø`→`n`/`q`），匹配前必须归一化并登记规则。
- `text_in_path_only` 是渲染级判据，需要生成侧图像；本期只定义，不执行。

## 4. 盲测执行计划（预算解冻后，不在本期）

1. 20 件 PNG → 模型生成（vLLM early 约 5s/件，L4 合计 <$0.1；或按部署路径 N=8）。
2. 几何：生成 SVG 渲染 512px vs GT SVG 渲染 512px，`line_f1`（同 eval_render 参数）。
3. 文字：按 §3 口径对生成 `<text>` 与 `pdftotext` 参考比对。
4. 逐件报告 + 限制（许可、GPL-3.0 边界、非盲因素：Voron 图纸在网上公开，模型训练集是否含同源图未知——
   这类风险在 CAD 领域无法完全排除，登记为限制）。

## 5. 局限

- 20 件全部来自 Voron 一个生态（面板/构建板），形态集中；不是「通用机械工程图」的随机样本。
- PDF 是「打印到 PDF」产物，不是 CAD 直接导出；矢量保真度以渲染一致为准。
- GT SVG 的文字是轮廓路径——几何 F1 的 GT 含文字轮廓，生成侧若省略文字会拉低 F1（这本身是合理信号）。
- 训练集泄漏无法排除（Voron 图纸公开；CAD-VGDrawing 是否含同源几何未知）。盲评结论需注明。
