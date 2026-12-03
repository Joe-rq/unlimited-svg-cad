"""Prepare h002-500.jsonl beside the pilot images. Run from the repository root."""
import argparse
import csv
import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REVIEW = ROOT / 'research/h002-pilot-5k/review-50.csv'


def part_id(row):
    stem = Path(row['image']).stem
    part, view = stem.rsplit('_', 1)
    if not part.isdigit() or view != 'FrontTopRight':
        raise ValueError(f'Unexpected single-view image: {stem}')
    return part


def read_rows(path):
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def prepare(directory):
    with REVIEW.open(encoding='utf-8') as source:
        expected = {r['part_id'] for r in csv.DictReader(source)}
    heldout = [part_id(r) for r in read_rows(directory / 'heldout.jsonl')]
    if len(heldout) != 50 or len(expected) != 50 or set(heldout) != expected:
        raise ValueError('Held-out IDs differ from the 50 baseline parts')
    pool = {}
    for row in read_rows(directory / 'pilot.jsonl'):
        part = part_id(row)
        if part in expected or part in pool:
            raise ValueError(f'Duplicate or held-out training part: {part}')
        pool[part] = row
    selected = sorted(pool, key=lambda p: (hashlib.sha256(p.encode()).digest(), p))[:500]
    if len(selected) != 500:
        raise ValueError('Need at least 500 distinct training parts')
    for part in selected:
        if not (directory / pool[part]['image']).is_file():
            raise FileNotFoundError(pool[part]['image'])
    content = ''.join(json.dumps(pool[p], ensure_ascii=False, sort_keys=True) + '\n' for p in selected).encode()
    output = directory / 'h002-500.jsonl'
    if output.exists() and output.read_bytes() != content:
        raise ValueError(f'Existing manifest differs: {output}')
    if not output.exists():
        with output.open('xb') as f:
            f.write(content)
    print(f'{hashlib.sha256(content).hexdigest()}  {output}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path, help='Folder containing pilot.jsonl, heldout.jsonl and images/')
    prepare(parser.parse_args().directory)
