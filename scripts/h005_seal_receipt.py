#!/usr/bin/env python3
"""Human-invoked receipt sealing for the corrected h005 manifest."""
import argparse
import datetime
import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = "research/h005-distill/freeze-manifest-1000.json"
RECEIPT = "research/h005-distill/prereg-1000.receipt.json"


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--signer", required=True)
    parser.add_argument("--manifest-sha", required=True)
    parser.add_argument("--manifest", default=MANIFEST)
    parser.add_argument("--out", default=RECEIPT)
    args = parser.parse_args()
    if args.signer != "Sato":
        raise SystemExit("h005 receipt may only be signed by Sato")
    for relative in (args.manifest, args.out):
        path = Path(relative)
        if path.is_absolute() or ".." in path.parts:
            raise SystemExit("manifest and receipt paths must stay inside the project")

    manifest_path = ROOT / args.manifest
    actual = sha256(manifest_path)
    if actual != args.manifest_sha:
        raise SystemExit(f"manifest SHA mismatch: actual {actual}")
    manifest_commit = subprocess.check_output(
        ["git", "log", "-1", "--format=%H", "--", args.manifest],
        cwd=ROOT, text=True).strip()
    blob = subprocess.run(["git", "show", f"{manifest_commit}:{args.manifest}"],
                          cwd=ROOT, capture_output=True)
    if blob.returncode or hashlib.sha256(blob.stdout).hexdigest() != actual:
        raise SystemExit("committed manifest differs from the file being signed")
    manifest = json.loads(manifest_path.read_text())

    receipt_path = ROOT / args.out
    if receipt_path.exists():
        raise SystemExit(f"refusing to overwrite existing receipt: {receipt_path}")
    receipt = {
        "prereg_id": manifest["prereg_id"],
        "file": manifest["prereg"],
        "file_sha256": manifest["prereg_sha256"],
        "prereg_commit": manifest["prereg_commit"],
        "code_commit": manifest["code_commit"],
        "manifest": args.manifest,
        "manifest_commit": manifest_commit,
        "manifest_sha256": actual,
        "review_artifacts": [
            "research/h005-distill/review/review-codex.md",
            "research/h005-distill/review/review-codex-v2.md",
            "research/h005-distill/review/review-codex-v3.md",
            "research/h005-distill/implementation-notes.md",
        ],
        "signed_off_by": args.signer,
        "signed_off_at": datetime.datetime.now().astimezone().isoformat(),
        "_限制": "本地 git 只提供【版本留痕】，不提供不可抵赖性 —— amend / rebase / 删 ref 都能重写历史，时间戳本身也可自设。本 receipt 证明的是「这份文件没被改过」，不是「这个时间点是真的」。",
    }
    receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"receipt": args.out, "manifest_sha256": actual,
                      "manifest_commit": manifest_commit,
                      "signed_off_by": args.signer,
                      "signed_off_at": receipt["signed_off_at"]},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
