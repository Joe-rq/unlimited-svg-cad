# h007 转换原型（issue #28）

> 首版目标：导入一张真实工程图 → 调 #25 推理 → 叠加核对与 #26 结构问题定位 → 下载可编辑 SVG。
> 纯本地 CPU 可复现；实时推理接 `infer_service.VLLMBackend`（Modal 额度受限期间以固定样例演示）。

## 文件

| 文件 | 内容 |
|---|---|
| `scripts/h007_app.py` | FastAPI 原型服务：上传校验（PNG/JPG/PDF）、PDF 选页与渲染、转换、安全预览/原始下载、证据记录 |
| `web/h007/{index.html,styles.css,app.js}` | 静态前端：导入、PDF 选页、处理中/成功/失败/重试状态、原图与生成 SVG 同步缩放平移 + 透明度、问题标记与分组（发现问题 / 未发现问题 / 未检测·无法评估分开展示）、点击定位放大、下载 SVG |
| `scripts/h007_make_demo_samples.py` | 构建固定演示样例（复制到 `research/h007-prototype/samples/`） |
| `research/h007-prototype/samples/` | 固定样例：纯几何图（confirm36 00001014 + h004 N=8 部署 smoke SVG）、带尺寸文字真实图（h006 OOD Voron + h006 vLLM 贪心 SVG）、失败样例（固定 failed 结果）；manifest 绑 input SHA-256 |
| `scripts/h007_prototype_acceptance.py` | 可复现验收脚本 → `runs/h007/prototype_acceptance.json` |
| `scripts/test_h007_app.py` | 15 项回归测试 |
| `requirements-web.txt` | 原型依赖（`uv pip install --python .venv/bin/python -r requirements-web.txt`） |

## 运行

```bash
# 安装原型依赖（仅原型；不影响 Modal/训练镜像）
uv pip install --python .venv/bin/python -r requirements-web.txt
# 启动（默认 demo 固定样例模式）
.venv/bin/python scripts/h007_app.py        # http://127.0.0.1:8000
# 接真实 #25 vLLM 服务（OpenAI 兼容端点，需 openai 包）
USVG_INFER_MODE=vllm USVG_VLLM_URL=http://127.0.0.1:10000/v1 .venv/bin/python scripts/h007_app.py
# 回归 / 验收
.venv/bin/python scripts/test_h007_app.py
.venv/bin/python scripts/h007_prototype_acceptance.py
```

环境变量：`USVG_INFER_MODE=demo|vllm`；`USVG_VLLM_URL`；`USVG_H007_RUNTIME`（上传/转换/预览缓存目录，默认 `_tmp/h007-app`）；`PORT`/`HOST`。

## 接口契约（摘要）

- `POST /api/upload`（multipart `file`）→ 元数据：`{file_id, kind: image|pdf, format, byte_size, width, height, orientation, pages:[{page,width_pt,height_pt,rotation_deg,width_px,height_px,orientation}]}`；错误 400 带 `{error_code, message}`（`unsupported_format` / `corrupt_image` / `corrupt_pdf` / `encrypted_pdf` / `empty_file` / `file_too_large`）。
- `GET /api/preview/{file_id}?page=N` → 512×512 归一化预览 PNG（原图/PDF 第 N 页，与推理/结构检查同坐标帧）。
- `POST /api/convert {file_id, page}` → `{conversion_id, inference: usvg-infer-v1(除 svg 文本), structure: usvg-structure-v1, has_svg, original_svg_sha256, download_url, preview_svg_url}`；失败时 `inference.status=failed` 带 `reason/fallback_reason/detail`，`structure=null`。
- `GET /api/result/{cid}/preview.svg` → 净化后的预览 SVG（白名单清洗：去 script/foreignObject/事件属性/外部 href/危险 style；响应头 `Content-Security-Policy: default-src 'none'`、`nosniff`）。
- `GET /api/result/{cid}/download.svg` → **原始** SVG（与推理输出字节一致，不混入任何检查标记），`Content-Disposition: attachment`。
- `GET /api/result/{cid}` → 转换记录（含结构检查 JSON）。

## 验收记录（自动部分，`runs/h007/prototype_acceptance.json`）

- **纯几何图**：`geometry.png` → 上传 2048×2048、预览 512×512；转换成功（选 sample 7 / selector 0.978，固定样例口径）；结构检查可评估，检出 **3 条 duplicate_segments**；下载 SVG 1191 B 与样例逐字节一致、解析出 path 元素、无检查标记；预览 SVG 已净化。
- **带尺寸文字的真实图**：`real_text.png`（5100×3300）→ 转换成功；生成 SVG 含 52 个 `<text>` 和 47 个 `<path>`；结构检查 36 条（warning 34 / info 2：duplicate 7、contour_gap 2、endpoint_gap 6、endpoint_off_segment 19、open_contour_not_closed 2），每条含元素索引/位置/测量值/阈值。
- **错误输入**：`.txt` → `unsupported_format`（提示上传 PNG/JPG/PDF）；损坏 PNG → `corrupt_image`；损坏 PDF → `corrupt_pdf`；空文件 → `empty_file`；2 页合成 PDF → 上传出 2 页元数据（方向/尺寸/旋转），第 2 页预览 512×512，越界页 400 `invalid_page`，demo 模式第 2 页转换明确失败 `inference_not_configured`。
- **推理失败样例**：固定失败样例 → `status=failed, reason=base_fallback_failed, fallback_reason=no_valid_candidate`；无 SVG/无结构检查/无下载；重试仍返回干净失败。
- **安全/UI**：恶意 SVG 样本净化后无 script/foreignObject/on*/javascript:/url()，保留几何；`/`、`/static/app.js`、`/static/styles.css` 均 200，UI 关键节点齐全。
- **未匹配图片**：demo 模式下转为明确失败 `inference_not_configured` 并提示如何接入 vLLM（不静默成功）。

## 界面回归（固定样例，无需 GPU）

用上面的 demo 启动命令打开原型，依次检查：

1. 上传两页 PDF，选页控件可见；切到第 2 页后预览更新。换成 `geometry.png`，选页控件消失。转换成功后只显示下载，不显示重试。
2. 在 100% 缩放时直接按下、松开图中红圈（不能用脚本触发 click 代替），应定位到该圈、放大至 300% 并选中对应列表项。拖动空白处仍可平移，复位后点击列表也可定位。若同一问题有多个圈，点击哪个就定位到哪个。
3. 换成 `failure_input.png` 并转换：旧标记、下载入口均消失，出现重试；重试后仍为干净失败。换成 `real_text.png` 转换成功后重试消失，下载恢复。

## DXF 导出入口（#29 接入）

- 端点：`POST /api/result/{cid}/dxf`（导出 + 独立回读；返回 `status: ok|blocked`、风险、实体数、单位、校验结果、`download_url`）；`GET /api/result/{cid}/download.dxf` 仅在通过时给文件。
- 界面：转换成功后出现“检查并导出 DXF”；通过时显示实体数与“单位未校准（512px 归一化）”提示及风险列表并给下载链接；未通过显示阻断原因并保留 SVG 下载；失败样例无 SVG 时返回 409 `no_svg`。
- 样例验收（`runs/h007/prototype_acceptance.json` 的 `dxf_export`）：geometry 通过（LWPOLYLINE×5）；real_text 通过（LINE 56/LWPOLYLINE 19/CIRCLE 8/TEXT 52）；failure 409 no_svg。详见 `research/h008-dxf-export/README.md`。

## 人工复核（pending_human）

> 2026-12-17 Sato 决定接受自动验证证据关闭 #28；以下人工项未执行，登记为限制（自动化已验证：下载 SVG 与原始字节一致、XML 可解析、path 元素存在、无检查标记；ego-browser 界面回归通过）。

1. 浏览器打开原型，对 geometry / real_text 样例核对：原图与生成结果叠加是否对齐；透明度、同步缩放平移、点击问题定位是否正常。
2. 将下载的原始 SVG 在矢量编辑器（Inkscape / Illustrator 等）打开并选中路径（自动化已验证 XML 可解析、path 元素存在、字节未改）。
3. 结构检查 warning 真/误报复核见 `research/h008-structure-eval/README.md` 待抽查清单。

## 边界

- 推理走 #25 契约；当前 demo 模式使用固定样例（`runs/h007/sample_result_offline.json` 同源证据思路），**非实时模型输出**；接 vLLM 只需设 `USVG_INFER_MODE=vllm`（本次 Modal spend limit 未能实测）。
- 结构检查坐标/标记为 512 归一化空间；生成 SVG 预览经透明叠加，原图缩略为 512×512 留边（灰底），两者同帧。
- 首版不包含批量转换、文字核对、DXF 下载与在线编辑（按路线图留待试用反馈）。
