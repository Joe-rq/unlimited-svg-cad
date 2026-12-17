#!/usr/bin/env python3
"""Verify the report ledger: source hashes and cited entry ids."""
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEDGER = ROOT / "papers/usvg-tech-report/ledger.json"
REPORT = ROOT / "papers/usvg-tech-report/report.md"


def main():
    ledger = json.loads(LEDGER.read_text(encoding="utf-8"))
    ids = {e["id"] for e in ledger["entries"]}
    for e in ledger["entries"]:
        src = ROOT / e["source"]
        if not src.is_file():
            raise SystemExit(f"missing source: {e['source']} ({e['id']})")
        if hashlib.sha256(src.read_bytes()).hexdigest() != e["source_sha256"]:
            raise SystemExit(f"hash drift: {e['source']} ({e['id']})")
    cited = set(re.findall(r"L:([A-Za-z0-9_.]+)",
                           REPORT.read_text(encoding="utf-8")))
    missing = sorted(cited - ids)
    if missing:
        raise SystemExit(f"report cites unknown ledger ids: {missing}")
    print(json.dumps({"entries": len(ledger["entries"]),
                      "cited": len(cited), "sources_ok": True,
                      "missing_citations": missing}, ensure_ascii=False))


if __name__ == "__main__":
    main()
