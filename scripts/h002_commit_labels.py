#!/usr/bin/env python3
"""Write the pre-unblinding label commitment (before mapping decryption).

Freezes the hash of both locked label files, source cases, and cases index.
Created BEFORE the mapping is decrypted; its hash goes into run_manifest.

Usage:
  python3 scripts/h002_commit_labels.py --cases cases.jsonl \
      --cases-index cases_index.json --mapping-ciphertext mapping.enc \
      --out commitment.json
"""
import argparse
import hashlib
import json
import time
from pathlib import Path


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    for name in ("cases", "cases-index", "mapping-ciphertext", "out"):
        ap.add_argument(f"--{name}", required=True)
    a = ap.parse_args()
    out = {"cases_sha256": sha(a.cases),
           "cases_index_sha256": sha(a.cases_index),
           "mapping_ciphertext_sha256": sha(a.mapping_ciphertext),
           "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    Path(a.out).write_text(json.dumps(out, indent=2))
    print(json.dumps({"out": a.out,
                      "commitment_sha256": sha(a.out)}))


if __name__ == "__main__":
    main()
