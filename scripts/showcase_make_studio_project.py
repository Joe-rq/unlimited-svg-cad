#!/usr/bin/env python3
"""Assemble the ModelScope Studio (Docker) project for the public workbench.

Public-only: includes Voron GPL-3.0 cases + synthetic plate samples only;
internal CAD-VGDrawing samples are excluded. Output in
_tmp/20261217-showcase-studio/ (gitignored; pushed to ModelScope Studio repo).
"""
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "_tmp/20261217-showcase-studio"
SAMPLES = ROOT / "research/h007-prototype/samples"

SCRIPTS = ["h007_app.py", "infer_service.py", "eval_structure.py",
           "svg_to_dxf.py", "verify_dxf_export.py", "eval_vector_metrics.py",
           "h003_vector_ac2.py"]

REQUIREMENTS = """fastapi==0.168.1
uvicorn==0.58.0
python-multipart==0.0.34
pymupdf==2.2
numpy==2.2.6
pillow==13.0.0
ezdxf==1.4.5
"""

DOCKERFILE = """FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY scripts/ scripts/
COPY web/ web/
COPY research/h007-prototype/samples/ research/h007-prototype/samples/
ENV PORT=7860 \\
    USVG_INFER_MODE=demo \\
    USVG_H007_PUBLIC_ONLY=1 \\
    USVG_H007_RUNTIME=/tmp/h007-runtime \\
    PYTHONUNBUFFERED=1
EXPOSE 7860
CMD ["python", "scripts/h007_app.py"]
"""

README = """# 工程图矢量化工作台 · 在线演示（ModelScope Studio）

基于百度 Unlimited-SVG（MIT）的机械工程图矢量化工作台演示版：
上传工程图 → 自适应选优推理（演示版为固定样例）→ 叠加核对与结构问题定位 →
下载可编辑 SVG / DXF。

点击左侧“示例案例”即可体验：
- 真实图：Voron 0.2 前门板（简单）/ 热床板（中等）/ 中板（较难）/ Voron Trident 250 热床板（复杂）
- 自建合成测试板（演示结构检查 + DXF 导出）

说明：
- 演示为固定样例（非实时推理）；真实推理需 24GB GPU 运行 #25 推理服务。
- DXF 为线框，默认单位未校准（512 归一化，不是毫米）。
- 公开版素材：Voron 真实图纸（GPL-3.0，来源/许可见 LICENSES.md）+ 本项目自制合成测试板。
- 项目代码 MIT（见 LICENSE）。
"""


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "scripts").mkdir(parents=True)
    (OUT / "web/h007").mkdir(parents=True)
    (OUT / "research/h007-prototype/samples").mkdir(parents=True)
    for name in SCRIPTS:
        shutil.copyfile(ROOT / "scripts" / name, OUT / "scripts" / name)
    for p in (ROOT / "web/h007").iterdir():
        if p.is_file():
            shutil.copyfile(p, OUT / "web/h007" / p.name)
    manifest = json.loads((SAMPLES / "manifest.json").read_text())
    public = [s for s in manifest["samples"] if s.get("public")]
    keep = {}
    for s in public:
        keep[s["input"]] = True
        if s.get("svg"):
            keep[s["svg"]] = True
    for name in keep:
        shutil.copyfile(SAMPLES / name,
                        OUT / "research/h007-prototype/samples" / name)
    pub_manifest = {"schema": manifest.get("schema"),
                    "note": "公开演示样例（仅可公开素材）",
                    "samples": public}
    (OUT / "research/h007-prototype/samples/manifest.json").write_text(
        json.dumps(pub_manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    (OUT / "requirements.txt").write_text(REQUIREMENTS, encoding="utf-8")
    (OUT / "Dockerfile").write_text(DOCKERFILE, encoding="utf-8")
    (OUT / "README.md").write_text(README, encoding="utf-8")
    shutil.copyfile(ROOT / "LICENSE", OUT / "LICENSE")
    shutil.copyfile(ROOT / "showcase/LICENSES.md", OUT / "LICENSES.md")
    print(json.dumps({"out": str(OUT.relative_to(ROOT)),
                      "public_samples": [s["id"] for s in public],
                      "files": sorted(str(p.relative_to(OUT))
                                      for p in OUT.rglob("*")
                                      if p.is_file())},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
