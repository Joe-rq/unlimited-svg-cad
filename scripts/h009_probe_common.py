#!/usr/bin/env python3
"""h009 (#35): shared helpers for the training probe (length smoke, training, adapter inference).

Kept free of heavy imports at module level so the bundle verifier can import it before torch.
"""
import fcntl
import hashlib
import json
import os
import shutil
import time
from pathlib import Path

MODELING_ANCHOR = "            for image, crop_shape in zip(images, images_spatial_crop):"
MODELING_CLONE = ("            # h009 probe: clone so the in-place masked_scatter_ below\n"
                  "            # targets a non-leaf (inputs_embeds is a grad leaf).\n"
                  "            inputs_embeds = inputs_embeds.clone()\n")


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_bundle_files(bundle: Path) -> dict:
    """Generic bundle check (same rules as h009_modelscope_infer.verify_bundle minus its #32
    REQUIRED file list): every file must be listed in manifest.json with a matching sha256,
    and nothing else may be present — no extra files, symlinks or bytecode caches."""
    bundle = Path(bundle)
    mpath = bundle / "manifest.json"
    if not mpath.is_file():
        raise SystemExit(f"bundle has no manifest.json: {bundle}")
    try:
        manifest = json.loads(mpath.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError, OSError):
        raise SystemExit(f"bundle manifest is unreadable: {mpath}")
    files = manifest.get("files")
    if not isinstance(files, dict) or not files:
        raise SystemExit("bundle manifest has no file table")
    bad = []
    for rel, want in files.items():
        pure = Path(rel)
        if pure.is_absolute() or ".." in pure.parts:
            bad.append(f"{rel}: unsafe path in manifest")
            continue
        path = bundle / rel
        if path.is_symlink():
            bad.append(f"{rel}: symlink not allowed")
        elif not path.is_file():
            bad.append(f"{rel}: missing")
        elif sha256_file(path) != want:
            bad.append(f"{rel}: sha256 differs")
    actual, symlinks, bytecode = set(), [], []
    for p in bundle.rglob("*"):
        rel = p.relative_to(bundle).as_posix()
        if p.is_symlink():
            symlinks.append(rel)
        elif p.is_file():
            if p.suffix == ".pyc" or "__pycache__" in p.parts:
                bytecode.append(rel)
            actual.add(rel)
    actual.discard("manifest.json")
    if symlinks:
        bad.append(f"symlinks in the bundle: {symlinks[:5]}")
    if bytecode:
        bad.append(f"bytecode files not allowed (run with python -B): {bytecode[:5]}")
    extra = sorted(actual - set(files))
    if extra:
        bad.append(f"not in the manifest (remove them / run with python -B): {extra[:5]}")
    if bad:
        raise SystemExit(f"bundle does not match its manifest: {bad[:5]} ({len(bad)} problems)")
    return manifest


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def atomic_write(path: Path, text: str) -> None:
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def atomic_write_json(path: Path, obj, **kw) -> None:
    atomic_write(path, json.dumps(obj, ensure_ascii=False, allow_nan=False, **kw) + "\n")


def prepare_model_dir(snapshot: Path, work_dir: Path) -> dict:
    """Copy the snapshot's small files to work_dir, symlink its single safetensors file, and
    apply the exp001 modeling patch (clone inputs_embeds before the vision loop) to the copy.
    The ModelScope snapshot itself is never written. Idempotent."""
    snapshot, work_dir = Path(snapshot).resolve(), Path(work_dir)
    if not (snapshot / "config.json").is_file():
        raise SystemExit(f"snapshot has no config.json: {snapshot}")
    weights = sorted(snapshot.glob("model*.safetensors"))
    if len(weights) != 1:
        raise SystemExit(f"expected 1 safetensors file in the snapshot, got {weights}")
    weight = weights[0]
    work_dir.mkdir(parents=True, exist_ok=True)
    for p in sorted(snapshot.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(snapshot)
        dst = work_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if p == weight:
            if dst.is_symlink() or dst.exists():
                dst.unlink()
            os.symlink(p, dst)
        elif dst.is_symlink():
            dst.unlink()
            shutil.copyfile(p, dst)
        else:
            shutil.copyfile(p, dst)
    model_file = work_dir / "modeling_unlimitedsvg.py"
    src = model_file.read_text(encoding="utf-8")
    if (MODELING_CLONE + MODELING_ANCHOR) not in src:
        if MODELING_ANCHOR not in src:
            raise SystemExit("modeling patch anchor not found in modeling_unlimitedsvg.py")
        src = src.replace(MODELING_ANCHOR, MODELING_CLONE + MODELING_ANCHOR, 1)
        model_file.write_text(src, encoding="utf-8")
    return {"patched_model_sha256": sha256_file(model_file),
            "work_model_dir": str(work_dir),
            "snapshot": str(snapshot)}


def torch_image_to_tensor(image):
    """Torch-only equivalent of train_lora.image_to_tensor (same ops, no torchvision dependency):
    pad to 2048x2048 on grey (127) with BICUBIC, x/255 then (x-0.5)/0.5, bfloat16."""
    import numpy as np
    import torch
    from PIL import Image, ImageOps

    if image.mode not in ("RGBA", "LA", "PA") and "transparency" not in image.info:
        flat = image.convert("RGB")
    else:
        rgba = image.convert("RGBA")
        flat = Image.new("RGB", rgba.size, (255, 255, 255))
        flat.paste(rgba, mask=rgba.getchannel("A"))
    padded = ImageOps.pad(ImageOps.exif_transpose(flat), (2048, 2048),
                          method=Image.Resampling.BICUBIC, color=(127, 127, 127))
    arr = np.asarray(padded, dtype=np.float32) / 255.0
    tensor = torch.from_numpy(arr).permute(2, 0, 1)
    return ((tensor - 0.5) / 0.5).to(torch.bfloat16)


def patch_train_lora_image_fn() -> None:
    """train_lora.SvgCollator calls the module-level image_to_tensor; point it at the
    torch-only equivalent so the probe does not need torchvision."""
    import train_lora
    train_lora.image_to_tensor = torch_image_to_tensor


def to_device(batch):
    import torch
    if torch.is_tensor(batch):
        return batch.cuda()
    if isinstance(batch, list):
        return [to_device(v) for v in batch]
    if isinstance(batch, tuple):
        return tuple(to_device(v) for v in batch)
    if isinstance(batch, dict):
        return {k: to_device(v) for k, v in batch.items()}
    return batch


def acquire_lock(out: Path) -> int:
    """One run per --out (non-blocking exclusive flock held for the process lifetime)."""
    out.mkdir(parents=True, exist_ok=True)
    fd = os.open(out / "run.lock", os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        try:
            pid = os.pread(fd, 32, 0).decode("utf-8", "ignore").strip()
        except OSError:
            pid = "?"
        os.close(fd)
        raise SystemExit(f"another run appears active (lock {out / 'run.lock'}, pid {pid or '?'})")
    os.ftruncate(fd, 0)
    os.write(fd, f"{os.getpid()}\n".encode())
    os.fsync(fd)
    return fd


def beat(out: Path, **fields) -> None:
    fields = {"updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **fields}
    atomic_write_json(out / "heartbeat.json", fields)
