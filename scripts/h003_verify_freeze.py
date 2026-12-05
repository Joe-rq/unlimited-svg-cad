#!/usr/bin/env python3
"""Verify the worktree matches research/h003-structural/freeze-manifest.json.

Same tag-anchor scheme as h002: annotated tag h003-freeze carries
`manifest-sha256: <sha>`; C must be an ancestor of HEAD. Modal images have no
.git, so operators pass H003_MANIFEST_SHA. Fails loudly.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT = ROOT / "research/h003-structural/freeze-manifest.json"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default=str(DEFAULT))
    ap.add_argument("--root", default=str(ROOT))
    a = ap.parse_args()
    root = Path(a.root)
    man = json.loads(Path(a.manifest).read_text())
    bad = []
    for rel, want in man["files"].items():
        p = root / rel
        if not p.is_file():
            bad.append(f"missing: {rel}")
        elif hashlib.sha256(p.read_bytes()).hexdigest() != want:
            bad.append(f"hash mismatch: {rel}")
    fc = man.get("freeze_commit", "")
    if not fc or fc.startswith("冻结时填"):
        bad.append("freeze_commit not filled")
    cur = hashlib.sha256(Path(a.manifest).read_bytes()).hexdigest()
    tag = man.get("freeze_tag", "h003-freeze")
    if (root / ".git").exists():
        import subprocess
        if fc and not fc.startswith("冻结时填"):
            r = subprocess.run(["git", "-C", str(root), "merge-base",
                                "--is-ancestor", fc, "HEAD"])
            if r.returncode != 0:
                bad.append(f"freeze_commit {fc[:12]} not an ancestor of HEAD")
        t = subprocess.run(["git", "-C", str(root), "rev-parse", tag],
                           capture_output=True, text=True)
        if t.returncode != 0:
            bad.append(f"freeze tag {tag} missing")
        else:
            r2 = subprocess.run(["git", "-C", str(root), "merge-base",
                                 "--is-ancestor", tag, "HEAD"])
            if r2.returncode != 0:
                bad.append(f"tag {tag} not an ancestor of HEAD")
            msg = subprocess.run(["git", "-C", str(root), "tag", "-l",
                                  "--format=%(contents)", tag],
                                 capture_output=True, text=True).stdout
            if f"manifest-sha256: {cur}" not in msg:
                bad.append("tag does not carry the current manifest sha")
    else:
        import os
        if os.environ.get("H003_MANIFEST_SHA") != cur:
            bad.append("H003_MANIFEST_SHA missing or != current manifest sha")
    if bad:
        print("FREEZE_VERIFY_FAIL:\n  " + "\n  ".join(bad))
        sys.exit(1)
    print(f"FREEZE_VERIFY_OK: {len(man['files'])} files match manifest")


if __name__ == "__main__":
    main()
