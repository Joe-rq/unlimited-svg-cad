# 魔搭创空间发布记录（ModelScope Studio）

- Studio：`joeqrq/usvg-cad-workbench`（display：Unlimited-SVG 工程图矢量化工作台）
- 公开地址：<https://www.modelscope.cn/studios/joeqrq/usvg-cad-workbench>
- 类型：Docker（FastAPI，端口 7860，`0.0.0.0`），硬件 `platform/2v-cpu-8g-mem`（免费 CPU）
- 可见性：public
- 代码：`_tmp/20261217-showcase-studio/`（由 `scripts/showcase_make_studio_project.py` 生成），
  只含公开样例（Voron GPL-3.0 4 张 + 自制合成测试板）；不含 CAD-VGDrawing 内部样例与失败桩。
- 部署记录：2026-12-17 首次构建成功但部署失败（health check 300s 失败，因 uvicorn 只绑定
  `127.0.0.1`）；Dockerfile 增加 `HOST=0.0.0.0` 后重新推送并部署成功，状态 Running，
  公开页面示例转换、SVG 预览下载、DXF 检查均可用。附件 `screenshots/studio-live-v0-buildplate.png`。
- 依赖：`requirements.txt`（fastapi / uvicorn / python-multipart / pymupdf / numpy / pillow / ezdxf）。

## 如何更新

1. 重新生成项目：`.venv/bin/python scripts/showcase_make_studio_project.py`
   （会重建 `_tmp/20261217-showcase-studio/`；如已有 Studio git 仓库则按需同步改动文件）。
2. 在 Studio 项目目录 `git add/commit`，用带 token 的 remote 推到 `master`：
   `https://oauth2:$MODELSCOPE_API_KEY@www.modelscope.cn/studios/joeqrq/usvg-cad-workbench.git`
   （推送后把 remote 改回不带 token 的 URL；本仓库不保存 token）。
3. 触发部署：`POST https://modelscope.cn/openapi/v1/studios/joeqrq/usvg-cad-workbench/deploy`
   （Header：`Authorization: Bearer $MODELSCOPE_API_KEY`），再用
   `GET .../studios/joeqrq/usvg-cad-workbench` 轮询 `status`，`logs/build` 查看构建日志、
   `logs/run` 查看运行日志，直到 `Running`。

## 注意

- 公开版只使用可公开素材（许可见 `LICENSES.md`）；更新时保持 `USVG_H007_PUBLIC_ONLY=1`。
- 演示为固定样例（真实模型输出 h004/h006），不是实时推理；真实推理需 24GB GPU 服务。
- Token 不写入仓库、不写入部署记录；临时 Token 用后建议在
  <https://modelscope.cn/my/myaccesstoken> 撤销/轮换。
