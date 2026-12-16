#!/usr/bin/env python3
"""h005: source-level double dedup audit (read-only on frozen artifacts).

The frozen prereg design requires that the 1,000-row training source is
deduplicated against held-out 50 / confirm 36 / fresh 24 on BOTH the part id
and the ORIGINAL source target SVG SHA-256 (19 rows excluded -> 981 kept),
and that any supplement pass the same check.

This script materialises the ordered exclusion list, checks whether the
corrected 1,000-part run actually obeyed it (candidates / train rows whose
part comes from an excluded source), and writes a separate revised training
JSONL with those rows removed. It never overwrites the frozen training data
or any manifest-bound script.

Usage:
  .venv/bin/python scripts/h005_dedup_audit.py \
      --out runs/h005/dedup_audit_1000.json \
      --revised-out runs/h005/train_rft_1000_dedup.jsonl
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SOURCE = "_tmp/20261204-ac-overlays/data/h002_finetune_1000.jsonl"
DEFAULT_SPLITS = [
    ("heldout50", "_tmp/20261204-ac-overlays/data/heldout.jsonl"),
    ("confirm36", "_tmp/20261206-confirm36/confirm36.jsonl"),
    ("fresh24", "_tmp/20261206-bestofn/fresh24.jsonl"),
]
DEFAULT_CANDIDATES = "_tmp/h005-candidates-1000.jsonl"
DEFAULT_TRAIN = "runs/h005/train_rft_1000.jsonl"


def sha_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8")
            .splitlines() if line.strip()]


def part_id(row):
    return Path(row["image"]).stem


def _display(path):
    try:
        return str(Path(path).resolve().relative_to(ROOT))
    except ValueError:
        return str(path)


def audit(source_rows, splits):
    """splits: {name: rows}. Returns (ordered_rows, excluded, kept)."""
    split_parts = {name: {part_id(r) for r in rows}
                   for name, rows in splits.items()}
    split_targets = {name: {} for name in splits}
    for name, rows in splits.items():
        for r in rows:
            split_targets[name].setdefault(sha_text(r["target"]), part_id(r))

    ordered = []
    excluded = []
    kept = []
    for index, row in enumerate(source_rows):
        part = part_id(row)
        target_sha = sha_text(row["target"])
        reasons = []
        for name in splits:
            if part in split_parts[name]:
                reasons.append({"split": name, "kind": "part_match",
                                "matched_part": part})
            if target_sha in split_targets[name]:
                reasons.append({"split": name, "kind": "target_sha256_match",
                                "matched_part": split_targets[name][target_sha]})
        item = {"index": index, "part": part, "part_sha256": sha_text(part),
                "target_sha256": target_sha, "kept": not reasons}
        if reasons:
            item["reasons"] = reasons
            excluded.append(item)
        else:
            kept.append(item)
        ordered.append(item)
    return ordered, excluded, kept


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default=DEFAULT_SOURCE)
    ap.add_argument("--split", action="append", default=None,
                    metavar="NAME=PATH",
                    help="evaluation split jsonl (repeatable; defaults to "
                         "heldout50/confirm36/fresh24)")
    ap.add_argument("--candidates", default=DEFAULT_CANDIDATES)
    ap.add_argument("--train", default=DEFAULT_TRAIN)
    ap.add_argument("--out", default="runs/h005/dedup_audit_1000.json")
    ap.add_argument("--revised-out",
                    default="runs/h005/train_rft_1000_dedup.jsonl")
    ap.add_argument("--expect-kept", type=int, default=981)
    args = ap.parse_args()

    source_path = ROOT / args.source
    source_rows = read_jsonl(source_path)
    split_paths = {}
    if args.split:
        for spec in args.split:
            name, path = spec.split("=", 1)
            split_paths[name] = path
    else:
        split_paths = dict(DEFAULT_SPLITS)
    splits = {name: read_jsonl(ROOT / path)
              for name, path in split_paths.items()}

    ordered, excluded, kept = audit(source_rows, splits)
    if args.expect_kept is not None and len(kept) != args.expect_kept:
        raise SystemExit(f"dedup audit: kept {len(kept)} != expected "
                         f"{args.expect_kept}")

    excluded_parts = {e["part"] for e in excluded}
    candidates = read_jsonl(ROOT / args.candidates)
    cand_parts = {c["part"] for c in candidates}
    cand_hits = sorted(cand_parts & excluded_parts)
    cand_hit_rows = sum(1 for c in candidates if c["part"] in excluded_parts)

    train_path = ROOT / args.train
    train_rows = read_jsonl(train_path)
    train_hits = [{"part": r["part"], "sample": r.get("sample"),
                   "selector": r.get("selector"),
                   "dup_seg_len_ratio": r.get("dup_seg_len_ratio")}
                  for r in train_rows if r["part"] in excluded_parts]
    revised_rows = [r for r in train_rows if r["part"] not in excluded_parts]

    report = {
        "report_type": "h005_source_dedup_audit",
        "rule": "part-level AND original source target SVG SHA-256 against "
                "held-out 50 / confirm 36 / fresh 24",
        "inputs": {
            "source": {"path": args.source,
                       "sha256": sha_file(source_path),
                       "n_rows": len(source_rows)},
            "splits": {name: {"path": split_paths[name],
                              "sha256": sha_file(ROOT / split_paths[name]),
                              "n_rows": len(rows)}
                       for name, rows in splits.items()},
            "candidates": {"path": args.candidates,
                           "sha256": sha_file(ROOT / args.candidates),
                           "n_rows": len(candidates)},
            "train": {"path": args.train,
                      "sha256": sha_file(train_path),
                      "n_rows": len(train_rows)},
        },
        "counts": {
            "source_rows": len(source_rows),
            "excluded": len(excluded),
            "kept": len(kept),
            "excluded_by_split": {
                name: sum(1 for e in excluded
                          if any(r["split"] == name for r in e["reasons"]))
                for name in split_paths},
            "unique_matched_parts_by_split": {
                name: sorted({r["matched_part"] for e in excluded
                              for r in e["reasons"] if r["split"] == name})
                for name in split_paths},
        },
        "excluded_ordered": excluded,
        "kept_ordered": [{"index": k["index"], "part": k["part"],
                          "part_sha256": k["part_sha256"],
                          "target_sha256": k["target_sha256"]}
                         for k in kept],
        "deviation": {
            "candidate_pool_parts_in_excluded": len(cand_hits),
            "candidate_pool_rows_in_excluded": cand_hit_rows,
            "candidate_pool_part_ids": cand_hits,
            "train_rows_in_excluded": len(train_hits),
            "train_parts_in_excluded": len({h["part"] for h in train_hits}),
            "train_rows_detail": train_hits,
            "applied_in_corrected_run": False if train_hits else True,
        },
    }

    out = ROOT / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")

    summary = {"out": _display(out), "sha256": sha_file(out),
               "kept": len(kept), "excluded": len(excluded),
               "train_rows_in_excluded": len(train_hits)}
    if args.revised_out:
        revised_path = ROOT / args.revised_out
        revised_path.parent.mkdir(parents=True, exist_ok=True)
        revised_path.write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n"
                    for r in revised_rows), encoding="utf-8")
        summary.update({"revised_out": _display(revised_path),
                        "revised_sha256": sha_file(revised_path),
                        "revised_rows": len(revised_rows)})
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
