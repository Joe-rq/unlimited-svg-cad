# 许可与来源声明（showcase）

> 本文件说明作品包与公开魔搭创空间中出现的素材来源与许可；公开版只包含
> **可公开素材**（Voron GPL-3.0 图纸 / 本项目自制合成测试板 / 本项目代码）。

## 总表

| 材料 | 许可 | 来源 | 公开范围 |
|---|---|---|---|
| Unlimited-SVG 底模与推理代码 `baidu/Unlimited-SVG` | MIT | ModelScope `baidu/Unlimited-SVG`（登记见 `registry/licenses.md`） | 公开（经 API/本地部署调用，不随本仓分发权重） |
| 本项目代码/文档/自制素材 | MIT（见根目录 `LICENSE`） | 本项目 | 公开 |
| 自制合成测试板 `synthetic-known-plate`（输入 PNG 与参考 SVG） | 本项目 MIT | `scripts/showcase_build_cases.py` 自制 | 公开 |
| Voron 真实工程图（GPL-3.0） | **GPL-3.0**（需保留来源、许可与署名） | 见下方逐件来源 | 公开（随附本声明） |
| CAD-VGDrawing / DeepCAD 图纸（`geometry-00001014`、`geometry_00003117` 等 confirm36 素材） | **数据许可未明确**（继承 DeepCAD；`registry/licenses.md` 已记“商用前复核”） | CAD-VGDrawing / Drawing2CAD | **仅仓内演示/报告，不进入公开创空间** |

## Voron 图纸逐件来源（GPL-3.0）

- `real-v0-front-door`：`VoronDesign/Voron-0`，ref `Voron0.2r1`，commit
  `a0d5d1bc91d1b3bc0af6109384d8704f2bf97d10`，
  `Drawings/Front_Door_v0.2.PDF`，
  <https://github.com/VoronDesign/Voron-0/blob/a0d5d1bc91d1b3bc0af6109384d8704f2bf97d10/Drawings/Front_Door_v0.2.PDF>，
  PDF SHA-256 `bf1134bacfae8655bad4520cf858acddb3b976d2fd1fb6be3b8dac729138f691`
- `real-v0-buildplate`：`VoronDesign/Voron-0`，ref `Voron0.2r1`，commit
  `a0d5d1bc91d1b3bc0af6109384d8704f2bf97d10`，
  `Drawings/Buildplate_v0.2.PDF`，
  <https://github.com/VoronDesign/Voron-0/blob/a0d5d1bc91d1b3bc0af6109384d8704f2bf97d10/Drawings/Buildplate_v0.2.PDF>，
  PDF SHA-256 `a4260f6065f95cf05e01dc78b7447a1866d98696b86703f6837818eeaa14cd41`
- `real-trident-buildplate-250`：`VoronDesign/Voron-Trident`，ref `main`，commit
  `7fcb3257a3063225934d9608f82037aa6587d844`，
  `Drawings_DXFs/Build_Plate/VRN-BP-VT-250-R0_-_VORON_Trident_Build_Plate_250mm.pdf`，
  <https://github.com/VoronDesign/Voron-Trident/blob/7fcb3257a3063225934d9608f82037aa6587d844/Drawings_DXFs/Build_Plate/VRN-BP-VT-250-R0_-_VORON_Trident_Build_Plate_250mm.pdf>，
  PDF SHA-256 `0bb2a759d9fbf382d2c212c1e4beb652d4fec9f79d078636151f0e4715219b86`
- `real-v0-mid-panel`：`VoronDesign/Voron-0`，ref `Voron0.2r1`，commit
  `a0d5d1bc91d1b3bc0af6109384d8704f2bf97d10`，
  `Drawings/Mid_Panel_v0.2.PDF`，
  <https://github.com/VoronDesign/Voron-0/blob/a0d5d1bc91d1b3bc0af6109384d8704f2bf97d10/Drawings/Mid_Panel_v0.2.PDF>，
  PDF SHA-256 `8af8dc713e24ddc0da867ce453a52998b4b2e29fcf8776d84971f02119394ceb`

这些图纸按 GPL-3.0 发布；原始 PDF 与许可证可在上述仓库获取。案例中的
`input.png` 为对应 PDF 的栅格化页图、`generated.svg` 为模型输出；随附本声明保留来源与许可信息。
若再分发这些案例文件，请保留本声明与原始来源链接。

## 模型输出说明

`generated.svg` 为真实模型输出（h004 部署 smoke N=8 / h006 OOD vLLM 贪心），
并非人工重绘；`synthetic-known-plate/generated.svg` 是自制参考矢量，明确标注“非模型推理”。
