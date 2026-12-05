#!/usr/bin/env python3
"""Hash per-part generated SVGs after a run (binds artifacts to a report).

Usage: python3 scripts/h003_bind_gen.py --gen-dir GEN --eval-report EVAL.json --out hashes.json
Writes {part_id: sha256} for every row; asserts the report has 50 unique IDs.
"""
import argparse
import hashlib
import json
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gen-dir", required=True)
    ap.add_argument("--eval-report", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rep = json.loads(Path(a.eval_report).read_text())
    ids = [r["part_id"] for r in rep["rows"]]
    assert len(ids) == 50 and len(set(ids)) == 50, "report must have 50 unique ids"
    out = {}
    for r in rep["rows"]:
        p = Path(a.gen_dir) / f'{r["part_id"]}_FrontTopRight.svg'
        out[r["part_id"]] = (hashlib.sha256(p.read_bytes()).hexdigest()
                             if p.is_file() else None)
    Path(a.out).write_text(json.dumps(out, indent=2))
    print(json.dumps({"n": len(out),
                      "missing": [k for k, v in out.items() if v is None]}))


if __name__ == "__main__":
    main()
