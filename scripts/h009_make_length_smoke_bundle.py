#!/usr/bin/env python3
"""h009 (#35): build the ModelScope bundle for the length smoke.

Picks, from the train-split candidates (stage `candidates` of h009_make_train_subset.py),
one real view per case (max_seq_len 3072 / 4096 / 8192) whose target is the longest that
still fits the budget (= max_seq_len - 1 - 1057 - 2 - 1), re-derives it, and packs a flat
bundle + manifest + zip under _tmp/ (not committed). Targets here are train-split rows
(no canary); they stay in _tmp and in the temporary ModelScope workspace.

  DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib uv run --no-project --with pyarrow \
      --with "tokenizers<1" --with pillow --with cairosvg python -I \
      scripts/h009_make_length_smoke_bundle.py \
      --candidates data/draftforge-train-subset/candidates.jsonl \
      --data data/draftforge-train \
      --manifest research/h009-dimensioned-svg/draftforge-train-manifest.json \
      --tokenizer _tmp/20261219-exp002/usvg-tokenizer/tokenizer.json \
      --out-dir _tmp/20261220-issue35/length-smoke
"""
import argparse
import datetime as dt
import hashlib
import json
import shutil
import sys
import zipfile
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import h009_make_subset as ms  # noqa: E402
import h009_make_train_subset as mt  # noqa: E402
from h009_fetch_draftforge import sha256_file  # noqa: E402

FILES = [
    "h009_length_smoke.py",
    "h009_probe_common.py",
    "h009_modelscope_infer.py",
    "h007_modelscope_bench.py",
    "infer_service.py",
    "deploy_bestofn.py",
    "eval_render.py",
    "train_lora.py",
    "h005_common.py",
]
CASES = mt.MAX_SEQ_LENS


def pick_items(cands: list) -> dict:
    """For each max_seq_len: the eligible candidate with the largest tokens_view <= budget
    (ties broken by (drawing_id, view) lexicographically)."""
    picks = {}
    for case in CASES:
        budget = mt.budget_for(case)
        ok = [c for c in cands if c.get("eligible") and c["tokens_view"] <= budget]
        if not ok:
            raise SystemExit(f"no eligible candidate within budget {budget} for case {case}")
        picks[case] = min(ok, key=lambda c: (-c["tokens_view"], c["drawing_id"], c["view"]))
    return picks


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidates", required=True)
    ap.add_argument("--data", required=True)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--tokenizer", required=True)
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args()

    import tokenizers

    tok = tokenizers.Tokenizer.from_file(args.tokenizer)
    n_tokens = mt.n_tokens_fn(tok)
    cands = [json.loads(l) for l in Path(args.candidates).read_text(encoding="utf-8").splitlines()
             if l.strip()]
    picks = pick_items(cands)
    shards = mt.load_manifest_shards(Path(args.manifest), Path(args.data), "train")
    need = defaultdict(set)
    for c in picks.values():
        need[c["family"]].add(c["drawing_id"])
    rows = {}
    for fam, ids in need.items():
        for r in mt.read_train_rows_by_ids(shards[fam], ids):
            rows[(fam, r["id"])] = r

    out = Path(args.out_dir).resolve()
    bundle = out / "bundle"
    if bundle.exists():
        shutil.rmtree(bundle)
    (bundle / "images").mkdir(parents=True)
    smoke_rows = []
    for case in CASES:
        c = picks[case]
        r = rows[(c["family"], c["drawing_id"])]
        ctx = ms.open_drawing(r)
        rec = ms.view_record(ctx, c["view"])
        tokens = n_tokens(rec["target"])
        if tokens != c["tokens_view"] or tokens > mt.budget_for(case):
            raise SystemExit(f"{c['drawing_id']}__{c['view']}: tokens {tokens} vs candidate "
                             f"{c['tokens_view']} / budget {mt.budget_for(case)}")
        name = f"smoke_{case}"
        (bundle / "images" / f"{name}.png").write_bytes(rec["png"])
        smoke_rows.append({"max_seq_len": case, "item_id": f"{c['drawing_id']}__{c['view']}",
                           "family": c["family"], "tokens_view": tokens,
                           "budget": mt.budget_for(case), "image": f"images/{name}.png",
                           "prompt": ms.PROMPT, "target": rec["target"]})
        print(f"case {case}: {c['drawing_id']}__{c['view']} ({c['family']}) "
              f"tokens {tokens} / budget {mt.budget_for(case)}")
    (bundle / "length_smoke_items.jsonl").write_text(
        "".join(json.dumps(x, ensure_ascii=False, allow_nan=False) + "\n" for x in smoke_rows),
        encoding="utf-8")
    files = {}
    for name in FILES:
        shutil.copyfile(ROOT / "scripts" / name, bundle / name)
        files[name] = sha256_file(ROOT / "scripts" / name)
    for p in sorted(bundle.rglob("*")):
        if p.is_file():
            rel = p.relative_to(bundle).as_posix()
            files.setdefault(rel, sha256_file(p))
    (bundle / "manifest.json").write_text(
        json.dumps({"files": files}, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    zip_path = out / "usvg-h009-length-smoke-bundle.zip"
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(bundle.rglob("*")):
            if p.is_file():
                zf.write(p, p.relative_to(bundle))
    receipt = {
        "schema": "h009-length-smoke-bundle-v1",
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "zip": str(zip_path.relative_to(ROOT)), "zip_bytes": zip_path.stat().st_size,
        "zip_sha256": sha256_file(zip_path),
        "cases": [{"max_seq_len": x["max_seq_len"], "item_id": x["item_id"],
                   "tokens_view": x["tokens_view"], "budget": x["budget"]} for x in smoke_rows],
        "files": len(files),
        "scripts_sha256": {n: files[n] for n in FILES},
    }
    (out / "receipt.json").write_text(json.dumps(receipt, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: receipt[k] for k in ("zip", "zip_bytes", "zip_sha256")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
