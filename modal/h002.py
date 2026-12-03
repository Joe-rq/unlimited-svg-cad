"""Isolated h002 training entry point. Run from the repository root."""
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

# Share the tested image and Volume without editing the registered h001 files.
shared = runpy.run_path(str(Path(__file__).with_name('app.py')))
app = shared['app']
volume = shared['volume']


@app.function(image=shared['image'], gpu='L4', volumes={'/data': volume},
              timeout=4 * 3600, cpu=4, memory=32768)
def train_h002(manifest_sha256: str):
    import yaml

    config_path = Path('configs/lora_h002_500.yaml')
    config = yaml.safe_load(config_path.read_text())
    manifest = Path(config['data'])
    content = manifest.read_bytes()
    if hashlib.sha256(content).hexdigest() != manifest_sha256:
        raise ValueError('Mounted training manifest differs from the reviewed SHA-256')
    rows = [json.loads(line) for line in content.splitlines() if line.strip()]
    if len(rows) != 500 or config['n_samples'] != 500 or config['epochs'] != 1:
        raise ValueError('Expected 500 rows and one epoch')
    for row in rows:
        if not (manifest.parent / row['image']).is_file():
            raise FileNotFoundError(row['image'])
    root = Path(config['output_dir'])
    root.mkdir(parents=True, exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix='run-', dir=root))
    (out / 'manifest.sha256').write_text(manifest_sha256 + '\n')
    print(f'h002 output: {out} | adapter: {out / "adapter"}', flush=True)
    try:
        subprocess.run([sys.executable, 'scripts/train_lora.py', '--config',
                        str(config_path), '--output-dir', str(out)], check=True)
    finally:
        volume.commit()
