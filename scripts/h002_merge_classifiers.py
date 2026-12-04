#!/usr/bin/env python3
"""Merge the two lineage classification outputs into one cases.jsonl.

Frozen with research/h002-pilot-5k/prereg.md. Disagreements are marked
borderline (stitch refuses them until Sato adjudicates and rewrites the
merged file). Source hashes are recorded in a sidecar for traceability.

Usage:
  python3 scripts/h002_merge_classifiers.py --a A.jsonl --b B.jsonl \
      --out cases.jsonl --meta cases.meta.json
"""
import argparse
import hashlib
import json
from pathlib import Path


def load(p):
    d = {}
    for line in Path(p).read_text().splitlines():
        if line.strip():
            o = json.loads(line)
            d[o["case_id"]] = o
    return d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--a", required=True)
    ap.add_argument("--b", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--meta", required=True)
    a = ap.parse_args()
    A, B = load(a.a), load(a.b)
    if set(A) != set(B):
        raise SystemExit("lineage outputs cover different case sets")
    merged = []
    for cid in sorted(A):
        ta, tb = sorted(set(A[cid]["tags"])), sorted(set(B[cid]["tags"]))
        border = ta != tb or bool(A[cid].get("borderline")) or bool(B[cid].get("borderline"))
        merged.append({
            "case_id": cid,
            "tags": sorted(set(ta) | set(tb)) or ["none"],
            "note": f"A:{A[cid].get('note', '')} | B:{B[cid].get('note', '')}",
            "borderline": border,
        })
    Path(a.out).write_text("\n".join(json.dumps(m, ensure_ascii=False)
                                     for m in merged) + "\n")
    meta = {"a_sha256": hashlib.sha256(Path(a.a).read_bytes()).hexdigest(),
            "b_sha256": hashlib.sha256(Path(a.b).read_bytes()).hexdigest(),
            "merged_sha256": hashlib.sha256(Path(a.out).read_bytes()).hexdigest(),
            "n": len(merged),
            "borderline": [m["case_id"] for m in merged if m["borderline"]]}
    Path(a.meta).write_text(json.dumps(meta, indent=2))
    print(json.dumps(meta))


if __name__ == "__main__":
    main()
