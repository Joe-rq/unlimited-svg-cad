#!/usr/bin/env python3
"""h009 (#35): fetch the DraftForge *train* shards, pinned to one commit, with a manifest.

Only `data/<family>/train-*.parquet` of the 20 known families is ever requested (family
whitelist + name pattern assertion), at the same pinned commit as the test manifest. Each
file is checked against the git-lfs pointer's sha256 read at the pinned commit; a mismatch
is an error. `data/dirty/*`, `data/extra.parquet` and the other split's files are never
requested.

  uv run --no-project --with pyarrow python -I scripts/h009_fetch_draftforge_train.py \
      --out data/draftforge-train \
      --manifest research/h009-dimensioned-svg/draftforge-train-manifest.json

Files land in <out>/v2.0/<family>/<name>.parquet (data/ is gitignored).
`meta` is never copied into the manifest: it records ids, hashes and counts only.
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from h009_fetch_draftforge import (  # noqa: E402
    BASE_URL, COMMIT, DATASET, FAMILIES, LICENSE, TAG, USER_AGENT, _get, local_rel,
    parse_pointer, sha256_file, verify_sha,
)

TRAIN_NAME_RE = re.compile(r"^train-\d{5}-(?:lead|of-\d{5})\.parquet$")
TREE_URL = f"https://huggingface.co/api/datasets/{DATASET}/tree/{COMMIT}/data/{{family}}"


def train_shard_paths(family: str, entries: list) -> list:
    """Validate the tree listing of one family and keep only its train parquet files."""
    if family not in FAMILIES:
        raise ValueError(f"family not in whitelist: {family!r}")
    if not isinstance(entries, list):
        raise ValueError(f"{family}: tree listing is not a list")
    prefix = f"data/{family}/"
    paths = []
    for entry in entries:
        if not isinstance(entry, dict) or entry.get("type") != "file":
            continue
        path = entry.get("path")
        if not isinstance(path, str) or not path.startswith(prefix):
            raise ValueError(f"{family}: unexpected tree path {path!r}")
        name = path[len(prefix):]
        if "/" in name or not name.endswith(".parquet"):
            raise ValueError(f"{family}: unexpected file name {name!r}")
        if name.startswith("test-"):
            continue
        if not TRAIN_NAME_RE.match(name):
            raise ValueError(f"{family}: not a train shard name: {name!r}")
        paths.append(path)
    if not paths:
        raise ValueError(f"{family}: no train shards listed")
    if len(set(paths)) != len(paths):
        raise ValueError(f"{family}: duplicate train shard entries")
    return sorted(paths)


def obtain(rel: str, out_root: Path, expected: dict) -> str:
    """Bring the shard to out_root/<tag>/<rel>; returns 'kept' or 'download'.
    Every write goes through a .part file that is verified before os.replace."""
    dest = out_root / TAG / local_rel(rel)
    if dest.is_file():
        try:
            verify_sha(sha256_file(dest), expected["sha256"])
            return "kept"
        except ValueError:
            print(f"{dest}: existing file does not match the pointer — fetching again", flush=True)
            dest.unlink()
    part = dest.with_name(f"{dest.name}.part.{os.getpid()}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    url = f"{BASE_URL}/resolve/{COMMIT}/{rel}"
    digest, nbytes = _get(url, part)
    if nbytes != expected["size"]:
        part.unlink(missing_ok=True)
        raise ValueError(f"{rel}: downloaded {nbytes} bytes, pointer says {expected['size']}")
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
    table = pf.read(columns=["family", "split", "part_id", "dirty"])
    fams = sorted(set(table.column("family").to_pylist()))
    splits = sorted(set(table.column("split").to_pylist()))
    dirty = sorted(set(table.column("dirty").to_pylist()))
    if fams != [family] or splits != ["train"] or dirty != [False]:
        raise ValueError(f"{path}: family={fams} split={splits} dirty={dirty}, "
                         f"expected [{family}] ['train'] [False]")
    return {"rows": pf.metadata.num_rows,
            "part_ids": len(set(table.column("part_id").to_pylist())),
            "columns": list(pf.schema_arrow.names)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "data" / "draftforge-train"))
    ap.add_argument("--manifest", required=True)
    args = ap.parse_args()
    out_root, manifest_path = Path(args.out), Path(args.manifest)

    families = {}
    for fam in FAMILIES:
        listing = json.loads(_get(TREE_URL.format(family=fam)).decode("utf-8"))
        files = []
        for rel in train_shard_paths(fam, listing):
            pointer = parse_pointer(_get(f"{BASE_URL}/raw/{COMMIT}/{rel}").decode("utf-8"))
            kind = obtain(rel, out_root, pointer)       # verifies the destination hash
            path = out_root / TAG / local_rel(rel)
            info = describe_shard(path, fam)
            files.append({"path": rel,
                          "local_path": str(Path(TAG) / local_rel(rel)),
                          "bytes": pointer["size"], "sha256": pointer["sha256"], **info})
            print(f"{fam:13s} {rel.split('/')[-1]:32s} {kind:8s} rows {info['rows']:5d} "
                  f"parts {info['part_ids']:5d} {pointer['size'] / 1e6:7.2f} MB "
                  f"{pointer['sha256'][:12]}", flush=True)
        families[fam] = {"files": files, "rows": sum(f["rows"] for f in files),
                         "bytes": sum(f["bytes"] for f in files)}

    manifest = {
        "schema": "h009-draftforge-train-manifest-v1",
        "dataset": DATASET, "tag": TAG, "commit": COMMIT,
        "tag_target_commit_per_refs_api": "3bd33b9146f7e784f68197bdb2c3c10d20596e04",
        "license": LICENSE,
        "fetched_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "url_template": f"{BASE_URL}/resolve/{COMMIT}/{{path}}",
        "families": families,
        "totals": {"families": len(families),
                   "files": sum(len(f["files"]) for f in families.values()),
                   "rows": sum(f["rows"] for f in families.values()),
                   "bytes": sum(f["bytes"] for f in families.values())},
        "excluded": ["data/dirty/*", "data/extra.parquet", "data/*/test-* (the other split)"],
        "canary_policy": "train rows carry no meta.canary; meta is never copied into any committed file",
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
