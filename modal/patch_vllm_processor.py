"""Patch vLLM's DeepSeek-OCR image processor to Unlimited-SVG's 2048/no-crop.

Official instructions (model README) set BASE_SIZE=2048, IMAGE_SIZE=2048,
CROP_MODE=False in vllm/transformers_utils/processors/deepseek_ocr.py.
Runs inside the Modal image at build time.
"""
import re
import sysconfig
from pathlib import Path

path = Path(sysconfig.get_path("purelib")) / (
    "vllm/transformers_utils/processors/deepseek_ocr.py")
source = path.read_text()
for name, value in {"BASE_SIZE": 2048, "IMAGE_SIZE": 2048,
                    "CROP_MODE": False}.items():
    source, count = re.subn(rf"^{name} = .+$", f"{name} = {value}",
                            source, flags=re.M)
    if count != 1:
        raise RuntimeError(f"cannot configure {name}: {count} matches")
temporary = path.with_suffix(".py.tmp")
temporary.write_text(source)
temporary.replace(path)
print(f"patched {path}")
