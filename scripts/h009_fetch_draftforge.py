#!/usr/bin/env python3
"""h009 (#32): fetch the DraftForge *test* shards, pinned to one commit, with a manifest.

Only `data/<family>/test-00000-of-00001.parquet` is ever requested (family whitelist +
path assertion), so a train shard cannot be fetched by this script. Each file is checked
against the git-lfs pointer's sha256 read at the pinned commit; a mismatch is an error.

  DYLD... not needed. Run:
Files land in <out>/v2.0/<family>/test-00000-of-00001.parquet (data/ is gitignored).
  uv run --no-project --with pyarrow python -I scripts/h009_fetch_draftforge.py \
      --out data/draftforge \
      --manifest research/h009-dimensioned-svg/draftforge-test-manifest.json \
      [--seed-from DIR]      # DIR/<family>-test.parquet copies to reuse when hashes match

`meta.canary` is never copied into the manifest: it records ids, hashes and counts only.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATASET = "dattasid/draftforge-cad-engineering-drawings"
TAG = "v2.0"
# refs API reports targetCommit 3bd33b9146f7e784f68197bdb2c3c10d20596e04 for the tag;
# `revision/v2.0` resolves to the commit below. Downloads are pinned to the commit.
COMMIT = "c9bd71eaf44075f8a589f38297d5b4312cd9dafa"
LICENSE = "CC-BY-4.0"
FAMILIES = [
    "clevis", "conrod", "disc", "eyebolt", "flangehousing", "graphlink", "hexnut",
    "key", "knob", "lever", "linearblock", "link", "locknut", "masterrod",
    "pillowblock", "pin", "plate", "shaft", "square_nut", "wingnut",
]
BASE_URL = f"https://huggingface.co/datasets/{DATASET}"
USER_AGENT = "usvg-h009-fetch/1.0"
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
POINTER_RE = re.compile(
    r"^version https://git-lfs\.github\.com/spec/v1\n"
    r"oid sha256:(?P<sha>[0-9a-f]{64})\n"
    r"size (?P<size>[0-9]+)\n?$")


def parse_pointer(text: str) -> dict:
    """Strict git-lfs pointer: anything else raises (never returns a null hash)."""
    m = POINTER_RE.match(text.strip("\n"))
    if m is None:
        raise ValueError(f"not a git-lfs pointer: {text[:80]!r}")
    return {"sha256": m.group("sha"), "size": int(m.group("size"))}


def shard_path(family: str) -> str:
    if family not in FAMILIES:
        raise ValueError(f"family not in whitelist: {family!r}")
    return f"data/{family}/test-00000-of-00001.parquet"


def local_rel(repo_rel: str) -> Path:
    """Where a repo file lands under --out: the `data/` prefix of the hub repo is dropped."""
    return Path(repo_rel).relative_to("data")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_sha(actual: str, expected: str) -> None:
    """Raise unless both are well-formed 64-hex digests and equal."""
    for name, value in (("actual", actual), ("expected", expected)):
        if not isinstance(value, str) or not SHA256_RE.match(value):
            raise ValueError(f"{name} sha256 is not a 64-hex digest: {value!r}")
    if actual != expected:
        raise ValueError(f"sha256 mismatch: actual {actual} expected {expected}")


def _get(url: str, dest: Path | None = None, retries: int = 3):
    """GET with retries. dest=None -> response bytes; dest=path -> (sha256 hex, bytes written)."""
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=120) as resp:
                if dest is None:
                    return resp.read()
                h, n = hashlib.sha256(), 0
                with open(dest, "wb") as f:
                    while True:
                        chunk = resp.read(1 << 20)
                        if not chunk:
                            break
                        f.write(chunk)
                        h.update(chunk)
                        n += len(chunk)
                return h.hexdigest(), n
        except Exception as exc:  # network errors: retry, then fail loudly
            last = exc
            if dest is not None:
                dest.unlink(missing_ok=True)      # never leave a half-written .part behind
            time.sleep(2 ** attempt)
    raise RuntimeError(f"GET failed after {retries} attempts: {url}: {last}")


def obtain(family: str, out_root: Path, seed_from: Path | None, expected: dict) -> str:
    """Bring the shard to out_root/<tag>/<family>/<name>; returns how ('link', 'copy', 'download', 'kept').
    A corrupt file already at the destination is discarded and fetched again; every write goes
    through a .part file that is verified before os.replace, so a killed run leaves no half shard."""
    rel = shard_path(family)
    dest = out_root / TAG / local_rel(rel)
    if dest.is_file():
        try:
            verify_sha(sha256_file(dest), expected["sha256"])
            return "kept"
        except ValueError:
            print(f"{dest}: existing file does not match the pointer — fetching again", flush=True)
            dest.unlink()
    part = dest.with_name(f"{dest.name}.part.{os.getpid()}")   # unique per process
    seed = (seed_from / f"{family}-test.parquet") if seed_from else None
    if seed is not None and seed.is_file():
        verify_sha(sha256_file(seed), expected["sha256"])
        if os.path.getsize(seed) != expected["size"]:
            raise ValueError(f"{seed}: size differs from pointer")
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.link(seed, dest)
            return "link"
        except OSError:
            shutil.copyfile(seed, part)
            verify_sha(sha256_file(part), expected["sha256"])
            os.replace(part, dest)
            return "copy"
    dest.parent.mkdir(parents=True, exist_ok=True)
    url = f"{BASE_URL}/resolve/{COMMIT}/{rel}"
    digest, nbytes = _get(url, part)
    if nbytes != expected["size"]:
        part.unlink(missing_ok=True)
        raise ValueError(f"{family}: downloaded {nbytes} bytes, pointer says {expected['size']}")
    try:
        verify_sha(digest, expected["sha256"])
    except ValueError:
        part.unlink(missing_ok=True)
        raise
    os.replace(part, dest)
    return "download"


def describe_shard(path: Path, family: str) -> dict:
    import pyarrow.parquet as pq
    pf = pq.ParquetFile(path)
    table = pf.read(columns=["family", "split", "part_id"])
    fams = sorted(set(table.column("family").to_pylist()))
    splits = sorted(set(table.column("split").to_pylist()))
    if fams != [family] or splits != ["test"]:
        raise ValueError(f"{path}: family={fams} split={splits}, expected [{family}] ['test']")
    return {"rows": pf.metadata.num_rows,
            "part_ids": len(set(table.column("part_id").to_pylist())),
            "columns": list(pf.schema_arrow.names)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "data" / "draftforge"))
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--seed-from", default=None,
                    help="DIR with <family>-test.parquet copies to reuse when hashes match")
    args = ap.parse_args()
    out_root, manifest_path = Path(args.out), Path(args.manifest)
    seed_from = Path(args.seed_from) if args.seed_from else None

    families = {}
    for fam in FAMILIES:
        rel = shard_path(fam)
        pointer = parse_pointer(
            _get(f"{BASE_URL}/raw/{COMMIT}/{rel}").decode("utf-8"))
        kind = obtain(fam, out_root, seed_from, pointer)     # verifies the destination hash
        path = out_root / TAG / local_rel(rel)
        info = describe_shard(path, fam)
        families[fam] = {"path": rel, "local_path": str(Path(TAG) / local_rel(rel)),
                         "bytes": pointer["size"],
                         "sha256": pointer["sha256"], **info}
        print(f"{fam:13s} {kind:8s} rows {info['rows']:5d} parts {info['part_ids']:5d} "
              f"{pointer['size'] / 1e6:7.2f} MB {pointer['sha256'][:12]}", flush=True)

    manifest = {
        "schema": "h009-draftforge-test-manifest-v1",
        "dataset": DATASET, "tag": TAG, "commit": COMMIT,
        "tag_target_commit_per_refs_api": "3bd33b9146f7e784f68197bdb2c3c10d20596e04",
        "license": LICENSE,
        "fetched_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "url_template": f"{BASE_URL}/resolve/{COMMIT}/{{path}}",
        "families": families,
        "totals": {"families": len(families),
                   "rows": sum(f["rows"] for f in families.values()),
                   "bytes": sum(f["bytes"] for f in families.values())},
        "excluded": ["data/dirty/* (styled-variant set, not a part family)",
                     "data/*/train-* (training shards are not fetched)",
                     "data/extra.parquet"],
        "canary_policy": "meta.canary is never copied into any committed file",
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    previous = None
    if manifest_path.is_file():
        try:
            previous = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            previous = None
    strip = lambda d: {k: v for k, v in d.items() if k != "fetched_at"}  # noqa: E731
    if isinstance(previous, dict) and strip(previous) == strip(manifest):
        print(f"manifest unchanged (fetched_at kept): {manifest_path}")      # idempotent re-run
    else:
        tmp = manifest_path.with_name(manifest_path.name + f".tmp.{os.getpid()}")
        tmp.write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, manifest_path)
        print(f"manifest: {manifest['totals']} -> {manifest_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
