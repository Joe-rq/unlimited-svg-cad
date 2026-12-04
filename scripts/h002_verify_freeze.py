#!/usr/bin/env python3
"""Verify the worktree matches research/h002-pilot-5k/freeze-manifest.json.

Run at the start of registered Modal train/evaluate jobs (and before freeze).
Fails loudly on any mismatch: the run must use exactly the frozen files.

Usage: python3 scripts/h002_verify_freeze.py [--manifest PATH]
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT = ROOT / "research/h002-pilot-5k/freeze-manifest.json"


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
            continue
        got = hashlib.sha256(p.read_bytes()).hexdigest()
        if got != want:
            bad.append(f"hash mismatch: {rel}")
    fc = man.get("freeze_commit", "")
    if not fc or fc.startswith("冻结时填"):
        bad.append("freeze_commit not filled (freeze not finalised)")
    cur = hashlib.sha256(Path(a.manifest).read_bytes()).hexdigest()
    tag = man.get("freeze_tag", "h002-freeze")
    if Path(a.root, ".git").exists():
        # freeze commit C is the prereg commit; the run happens from the
        # receipt commit R (which contains the filled manifest). C must be
        # an ancestor of HEAD, not equal to it.
        import subprocess
        r = subprocess.run(["git", "-C", str(root), "merge-base",
                            "--is-ancestor", fc, "HEAD"])
        if r.returncode != 0:
            bad.append(f"freeze_commit {fc[:12]} is not an ancestor of HEAD")
        t = subprocess.run(["git", "-C", str(root), "rev-parse", tag],
                           capture_output=True, text=True)
        if t.returncode != 0:
            bad.append(f"freeze tag {tag} missing")
        else:
            r2 = subprocess.run(["git", "-C", str(root), "merge-base",
                                 "--is-ancestor", tag, "HEAD"])
            if r2.returncode != 0:
                bad.append(f"freeze tag {tag} is not an ancestor of HEAD")
            msg = subprocess.run(["git", "-C", str(root), "tag", "-l",
                                  "--format=%(contents)", tag],
                                 capture_output=True, text=True).stdout
            if f"manifest-sha256: {cur}" not in msg:
                bad.append("freeze tag does not carry the current manifest sha")
    else:
        import os
        env = os.environ.get("H002_MANIFEST_SHA")
        if not env or env != cur:
            bad.append("H002_MANIFEST_SHA missing or != current manifest sha "
                       "(no .git in image; operator must pass the tagged sha)")
    if bad:
        print("FREEZE_VERIFY_FAIL:\n  " + "\n  ".join(bad))
        sys.exit(1)
    print(f"FREEZE_VERIFY_OK: {len(man['files'])} files match manifest")


if __name__ == "__main__":
    main()
