#!/usr/bin/env python3
"""Export the registered-run manifest: attempts + lock-chain hashes.

Ties tally inputs to files on disk (no self-reported booleans):
  {"attempts": [{"attempt_id": ..., "kind": "train"|"eval", "registered": true}],
   "cases_sha256", "mapping_sha256", "cases_index_sha256"}

Usage:
  python3 scripts/h002_export_run_manifest.py \
      --attempts-dir /data/runs/attempts --attempts-file /data/runs/train-attempt.json \
      --cases cases.jsonl --mapping mapping.sealed.json \
      --cases-index cases_index.json --out run_manifest.json
"""
import argparse
import hashlib
import json
from pathlib import Path


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--attempts-dir", required=True)
    ap.add_argument("--attempts-file", default=None,
                    help="train attempt marker (single registered run)")
    ap.add_argument("--cases", required=True)
    ap.add_argument("--mapping", required=True)
    ap.add_argument("--cases-index", required=True)
    ap.add_argument("--calibration", required=True)
    ap.add_argument("--lora-eval", required=True)
    ap.add_argument("--base-eval", required=True)
    ap.add_argument("--commitment", default=None)
    ap.add_argument("--mapping-ciphertext", required=True)
    ap.add_argument("--raw-a", required=True)
    ap.add_argument("--raw-b", required=True)
    ap.add_argument("--truth", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    attempts = []
    if a.attempts_file:
        m = json.loads(Path(a.attempts_file).read_text())
        attempts.append({"attempt_id": m["attempt_id"], "kind": "train",
                         "registered": True})
    d = Path(a.attempts_dir)
    if d.is_dir():
        for f in sorted(d.glob("eval-*.json")):
            m = json.loads(f.read_text())
            attempts.append({"attempt_id": m["attempt_id"], "kind": "eval",
                             "registered": bool(m.get("registered", False))})
    out = {"attempts": attempts,
           "cases_sha256": sha(a.cases),
           "mapping_sha256": sha(a.mapping),
           "cases_index_sha256": sha(a.cases_index),
           "calibration_sha256": sha(a.calibration),
           "lora_eval_sha256": sha(a.lora_eval),
           "base_eval_sha256": sha(a.base_eval),
           "mapping_ciphertext_sha256": sha(a.mapping_ciphertext),
           "raw_a_sha256": sha(a.raw_a),
           "raw_b_sha256": sha(a.raw_b),
           "truth_sha256": sha(a.truth)}
    if a.commitment:
        out["commitment_sha256"] = sha(a.commitment)
    Path(a.out).write_text(json.dumps(out, indent=2))
    print(json.dumps({"n_attempts": len(attempts), "out": a.out}))


if __name__ == "__main__":
    main()
