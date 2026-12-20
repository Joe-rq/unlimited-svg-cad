#!/usr/bin/env python3
"""h009 (#35): derive the DraftForge *train*-split single-view training subset.

Same single-view definition, crop box and eligibility rules as the frozen test subset
(`scripts/h009_make_subset.py`, imported read-only — that file is not modified):
  crop box    = raster bounding box of everything the view group draws + 12 px, clamped to page
  target SVG  = sheet <style> + the whole <g id="view-NAME"> group, viewBox = crop box
  input PNG   = the shipped PNG cropped to that same box (alpha flattened onto white)
  eligible    = foreign ink <= 3 % and GT-vs-GT line F1 >= 0.95 (512 px / 2 px / ink 200)

The token budget is parameterised by the chosen max_seq_len (length smoke, #35):
  budget = max_seq_len - 1 - 1057 - 2 - 1   (train_lora.SvgCollator: 3072 -> 2011, 4096 -> 3035,
  8192 -> 7131).
The split is made by part_id in DraftForge (README v2.0); this script asserts, before
deriving anything, that no train part_id occurs in any of the 20 test shards, that every
sampled row is split=train & dirty=False, and that no row meta carries a canary.

Two stages (state stays under --out):
  candidates : sample drawings per family (deterministic, hash order, --max-drawings in
               total), derive every view, write candidates.jsonl (ids / counts / stats only —
               no SVG text, no annotation text)
  select     : keep eligible views with tokens_view <= budget, family-stratified draw of
               --n-views (one view per drawing, a part_id used once), pass-2 re-derivation
               with a determinism check, write images/ targets/ train.jsonl items.jsonl

  # stage 1 (before the length smoke sets max_seq_len)
  DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib uv run --no-project --with pyarrow \
      --with "tokenizers<1" --with pillow --with cairosvg python -I scripts/h009_make_train_subset.py \
      candidates --data data/draftforge-train \
      --manifest research/h009-dimensioned-svg/draftforge-train-manifest.json \
      --test-data data/draftforge \
      --test-manifest research/h009-dimensioned-svg/draftforge-test-manifest.json \
      --tokenizer _tmp/20261219-exp002/usvg-tokenizer/tokenizer.json \
      --out data/draftforge-train-subset --seed 20261220 --max-drawings 2500

  # stage 2 (after the length smoke chose max_seq_len = 4096; then frozen)
  DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib uv run --no-project --with pyarrow \
      --with "tokenizers<1" --with pillow --with cairosvg python -I scripts/h009_make_train_subset.py \
      select --data data/draftforge-train \
      --manifest research/h009-dimensioned-svg/draftforge-train-manifest.json \
      --test-data data/draftforge \
      --test-manifest research/h009-dimensioned-svg/draftforge-test-manifest.json \
      --tokenizer _tmp/20261219-exp002/usvg-tokenizer/tokenizer.json \
      --out data/draftforge-train-subset --seed 20261220 \
      --max-seq-len 4096 --n-views 1000 \
      --summary docs/experiments/exp006-training-probe/train-subset.json

  Draw order: candidate drawings sha256(seed|drawing|drawing_id); selected views
  sha256(seed|drawing_id|view) (ms.order_key).

Derivables under --out stay out of git (data/); --summary holds ids, hashes and counts only.
"""
import argparse
import datetime as dt
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import h009_make_subset as ms  # noqa: E402  (frozen #32 module, read-only import)
from h009_fetch_draftforge import sha256_file  # noqa: E402

MARKER = ".h009-train-subset"
MAX_SEQ_LENS = (3072, 4096, 8192)
IMG_TOKENS = 1057
PROMPT_TEXT_TOKENS = 2          # "<image> SVG:" outside the <image> placeholder, real tokenizer
MAX_DRAWINGS_DEFAULT = 2500
N_VIEWS_DEFAULT = 1000


def budget_for(max_seq_len: int, prompt_text_tokens: int = PROMPT_TEXT_TOKENS) -> int:
    """SVG target budget of train_lora.SvgCollator for a given max_seq_len."""
    if max_seq_len not in MAX_SEQ_LENS:
        raise ValueError(f"max_seq_len must be one of {MAX_SEQ_LENS}, got {max_seq_len}")
    return max_seq_len - 1 - IMG_TOKENS - prompt_text_tokens - 1


def n_tokens_fn(tok):
    return lambda text: len(tok.encode(text, add_special_tokens=False).ids)


def drawing_order_key(seed: int, drawing_id: str) -> str:
    return hashlib.sha256(f"{seed}|drawing|{drawing_id}".encode()).hexdigest()


def sample_drawings(rows: list, seed: int, cap: int) -> list:
    """Deterministic hash-order sample of up to `cap` drawings (keeps the input row dicts)."""
    return sorted(rows, key=lambda r: drawing_order_key(seed, r["id"]))[:max(cap, 0)]


def select_views(cands: list, n_views: int, seed: int, budget: int):
    """Family-stratified draw of n_views eligible views within budget.
    Order: sha256(seed|drawing_id|view); a drawing is used once, a part_id is used once.
    Quotas come from ms.allocate over the distinct part count of each family's pool (equal
    split, remainder to the larger pools; a family whose pool is smaller than its quota
    leaves the remainder to be re-split among the others). The caller fails if the draw
    cannot fill n_views."""
    pool = [c for c in cands if c.get("eligible") and c["tokens_view"] <= budget]
    pool.sort(key=lambda c: ms.order_key(seed, c["drawing_id"], c["view"]))
    parts_by_family = defaultdict(set)
    for c in pool:
        parts_by_family[c["family"]].add(c["part_id"])
    quota = ms.allocate(n_views, {f: len(p) for f, p in parts_by_family.items()})
    taken, used_parts, used_drawings, out = Counter(), set(), set(), []
    for c in pool:
        fam = c["family"]
        if taken[fam] >= quota.get(fam, 0):
            continue
        if c["part_id"] in used_parts or c["drawing_id"] in used_drawings:
            continue
        used_parts.add(c["part_id"])
        used_drawings.add(c["drawing_id"])
        taken[fam] += 1
        out.append(dict(c))
    return out, quota


def load_manifest_shards(manifest_path: Path, data_root: Path, split: str) -> dict:
    """family -> list of shard paths, verified against the manifest's sha256."""
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    shards = {}
    for fam, info in manifest["families"].items():
        if split == "train":
            files = info["files"]
        else:
            files = [info]
        paths = []
        for f in files:
            p = data_root / f["local_path"]
            if sha256_file(p) != f["sha256"]:
                raise SystemExit(f"{p}: sha256 differs from the manifest")
            paths.append(p)
        shards[fam] = paths
    return shards


def test_part_ids(shards: dict) -> set:
    import pyarrow.parquet as pq
    ids = set()
    for fam, paths in sorted(shards.items()):
        for p in paths:
            ids.update(pq.read_table(p, columns=["part_id"]).column("part_id").to_pylist())
    return ids


TRAIN_COLUMNS = ["id", "part_id", "family", "split", "dirty", "meta", "svg", "image"]


def read_train_rows_by_ids(paths: list, ids: set) -> list:
    """Every row whose id is in `ids`, across the given shards (each shard read once)."""
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.parquet as pq
    rows = []
    wanted = pa.array(sorted(ids))
    for p in paths:
        table = pq.read_table(p, columns=TRAIN_COLUMNS)
        rows.extend(table.filter(pc.is_in(table.column("id"), value_set=wanted)).to_pylist())
    return rows


def check_train_row(r: dict, family: str, test_ids: set) -> None:
    if r.get("split") != "train":
        raise SystemExit(f"{r.get('id')}: split={r.get('split')} (train shard expected)")
    if r.get("family") != family:
        raise SystemExit(f"{r.get('id')}: family={r.get('family')} != shard family {family}")
    if r.get("dirty") is not False:
        raise SystemExit(f"{r.get('id')}: dirty={r.get('dirty')} (only clean train rows are used)")
    if r.get("part_id") in test_ids:
        raise SystemExit(f"{r.get('id')}: part_id {r.get('part_id')!r} also occurs in a test shard")
    raw_meta = r.get("meta") or ""
    if "canary" in raw_meta:
        raise SystemExit(f"{r.get('id')}: meta carries a canary (must never enter training data)")


def stage_candidates(args) -> int:
    import pyarrow.parquet as pq
    import tokenizers

    tok = tokenizers.Tokenizer.from_file(args.tokenizer)
    n_tokens = n_tokens_fn(tok)
    train_shards = load_manifest_shards(Path(args.manifest), Path(args.data), "train")
    test_shards = load_manifest_shards(Path(args.test_manifest), Path(args.test_data), "test")
    ids_test = test_part_ids(test_shards)

    out = Path(args.out)
    if out.exists() and any(out.iterdir()) and not (out / MARKER).is_file():
        raise SystemExit(f"{out} is not empty and has no {MARKER} marker — refusing to clean it")

    # per-family pools + FULL train part_id set (all 37 train shards vs all 20 test shards)
    pools, all_train_parts = {}, set()
    for fam, paths in sorted(train_shards.items()):
        row_ids = []
        for p in paths:
            table = pq.read_table(p, columns=["id", "part_id"])
            row_ids.extend(table.column("id").to_pylist())
            all_train_parts.update(table.column("part_id").to_pylist())
        if len(set(row_ids)) != len(row_ids):
            raise SystemExit(f"{fam}: duplicate drawing ids across train shards")
        pools[fam] = row_ids
    inter = sorted(all_train_parts & ids_test)
    if inter:
        raise SystemExit(f"train/test part_id intersection is not empty: {inter[:5]} "
                         f"({len(inter)} ids)")
    isolation = {"scope": "full 37 train shards x 20 test shards (part_id columns)",
                 "n_test_part_ids": len(ids_test),
                 "n_train_part_ids_all": len(all_train_parts),
                 "train_test_part_id_intersection": 0}
    caps = ms.allocate(args.max_drawings, {f: len(v) for f, v in pools.items()})

    candidates, per_family = [], defaultdict(Counter)
    total_drawings = 0
    for fam in sorted(train_shards):
        row_ids = pools[fam]
        sampled_ids = [r["id"] for r in sample_drawings(
            [{"id": rid} for rid in row_ids], args.seed, caps.get(fam, 0))]
        rows = read_train_rows_by_ids(train_shards[fam], set(sampled_ids))
        sampled = sorted(rows, key=lambda r: drawing_order_key(args.seed, r["id"]))
        if len(sampled) != len(sampled_ids):
            raise SystemExit(f"{fam}: sampled {len(sampled_ids)} ids, read {len(sampled)} rows")
        per_family[fam]["drawings_in_split"] = len(row_ids)
        per_family[fam]["drawings_sampled"] = len(sampled)
        total_drawings += len(sampled)
        for r in sampled:
            check_train_row(r, fam, ids_test)
            try:
                meta_raw = r["meta"]
                fields, view_heads, anns = ms.read_meta(meta_raw)
                base = {"family": fam, "drawing_id": r["id"], "part_id": r["part_id"],
                        "full_tokens_after_strip": n_tokens(ms.strip_images(r["svg"])),
                        "had_embedded_image": "<image" in r["svg"], **fields}
                heads = [dict(base, **h) for h in view_heads]
                meta = json.loads(meta_raw)
            except Exception as exc:
                per_family[fam]["drawing_error"] += 1
                candidates.append({"family": fam, "drawing_id": r["id"], "part_id": r["part_id"],
                                   "eligible": False, "reason": ms.why("drawing_error", exc)})
                continue
            per_family[fam]["views"] += len(heads)
            try:
                ctx = ms.open_drawing(r, meta)
            except Exception as exc:
                per_family[fam]["drawing_error"] += 1
                candidates += [dict(h, eligible=False, reason=ms.why("drawing_error", exc))
                               for h in heads]
                continue
            for head in heads:
                try:
                    full = ms.view_record(ctx, head["view"])
                    mine = [a for a in anns if a.get("view") == head["view"]]
                    rec = {k: full[k] for k in ms.STAT_KEYS}
                    rec.update(head)
                    rec.update(tokens_view=n_tokens(full["target"]),
                               n_annotations=len(mine),
                               annotation_kinds=dict(Counter(a.get("kind") or "unknown"
                                                             for a in mine)))
                    rec["eligible"], rec["reason"] = ms.eligibility(rec)
                    rec["input_sha256"] = ms.sha256_bytes(full["png"])
                    rec["target_sha256"] = ms.sha256_bytes(full["target"].encode())
                except Exception as exc:
                    per_family[fam]["view_error"] += 1
                    candidates.append(dict(head, eligible=False, reason=ms.why("view_error", exc)))
                    continue
                per_family[fam]["eligible"] += rec["eligible"]
                for budget in (budget_for(s) for s in MAX_SEQ_LENS):
                    per_family[fam][f"within_{budget}"] += rec["eligible"] and rec["tokens_view"] <= budget
                candidates.append(rec)
        pf = per_family[fam]
        print(f"{fam:13s} sampled {pf['drawings_sampled']:4d}/{pf['drawings_in_split']:5d} "
              f"views {pf['views']:4d} eligible {pf['eligible']:4d} "
              f"within 2011/3035/7131: {pf['within_2011']}/{pf['within_3035']}/{pf['within_7131']}",
              flush=True)

    eligible = [c for c in candidates if c["eligible"]]
    reasons = Counter(c["reason"] for c in candidates if not c["eligible"])
    summary = {
        "schema": "h009-train-candidates-v1",
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "seed": args.seed,
        "sampling_order": {"drawings": "sha256(seed|drawing|drawing_id)",
                           "views": "sha256(seed|drawing_id|view)"},
        "max_drawings": args.max_drawings,
        "rules": {"margin_px": ms.MARGIN_PX, "foreign_ink_max": ms.FOREIGN_MAX,
                  "gt_gt_f1_min": ms.GT_F1_MIN,
                  "eval": {"size": ms.EVAL_SIZE, "tol": ms.EVAL_TOL, "ink": ms.EVAL_INK},
                  "input_canvas": ms.INPUT_CANVAS},
        "data": {"dataset": "dattasid/draftforge-cad-engineering-drawings",
                 "split": "train", "manifest": ms.display_path(Path(args.manifest)),
                 "manifest_sha256": sha256_file(Path(args.manifest)),
                 "test_manifest_sha256": sha256_file(Path(args.test_manifest))},
        "tokenizer": {"file": Path(args.tokenizer).name,
                      "sha256": sha256_file(Path(args.tokenizer))},
        "candidates": {"drawings_sampled": total_drawings,
                       "views": sum(pf["views"] for pf in per_family.values()),
                       "eligible": len(eligible), "rejected": dict(sorted(reasons.items())),
                       "by_family": {fam: dict(sorted(cnt.items()))
                                     for fam, cnt in sorted(per_family.items())}},
        "isolation": isolation,
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / MARKER).write_text("derived by scripts/h009_make_train_subset.py; safe to delete and rebuild\n")
    cand_bytes = ("".join(json.dumps(c, ensure_ascii=False, allow_nan=False) + "\n"
                          for c in candidates)).encode()
    (out / "candidates.jsonl").write_bytes(cand_bytes)
    summary["files"] = {"candidates_sha256": ms.sha256_bytes(cand_bytes)}
    (out / "candidates_summary.json").write_text(
        json.dumps(summary, indent=1, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    print("rejected:", dict(reasons))
    print(f"candidates {len(candidates)} -> {out}; summary -> {out / 'candidates_summary.json'}")
    return 0


def stage_select(args) -> int:
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.parquet as pq
    import tokenizers

    tok = tokenizers.Tokenizer.from_file(args.tokenizer)
    n_tokens = n_tokens_fn(tok)
    text_tokens = sum(len(tok.encode(part, add_special_tokens=False).ids)
                      for part in ms.PROMPT.split("<image>"))
    if text_tokens != PROMPT_TEXT_TOKENS:
        raise SystemExit(f"prompt text token count is {text_tokens}, expected {PROMPT_TEXT_TOKENS}")
    if budget_for(3072) != 2011:
        raise SystemExit("budget formula drifted from the frozen 3072 -> 2011 value")
    budget = args.max_seq_len - 1 - IMG_TOKENS - text_tokens - 1

    train_shards = load_manifest_shards(Path(args.manifest), Path(args.data), "train")
    test_shards = load_manifest_shards(Path(args.test_manifest), Path(args.test_data), "test")
    ids_test = test_part_ids(test_shards)
    out = Path(args.out)
    cand_path = out / "candidates.jsonl"
    if not cand_path.is_file():
        raise SystemExit(f"missing {cand_path} — run the candidates stage first")
    if out.exists() and any(out.iterdir()) and not (out / MARKER).is_file():
        raise SystemExit(f"{out} is not empty and has no {MARKER} marker — refusing to clean it")
    cand_summary_path = out / "candidates_summary.json"
    if not cand_summary_path.is_file():
        raise SystemExit(f"missing {cand_summary_path} — the candidates stage summary is required")
    cand_summary = json.loads(cand_summary_path.read_text(encoding="utf-8"))
    if cand_summary.get("seed") != args.seed:
        raise SystemExit(f"candidates summary seed {cand_summary.get('seed')} != --seed {args.seed}")
    if (cand_summary.get("tokenizer") or {}).get("sha256") != sha256_file(Path(args.tokenizer)):
        raise SystemExit("candidates summary tokenizer sha256 differs from --tokenizer")
    if (cand_summary.get("data") or {}).get("manifest_sha256") != sha256_file(Path(args.manifest)):
        raise SystemExit("candidates summary train-manifest sha256 differs from --manifest")
    if (cand_summary.get("data") or {}).get("test_manifest_sha256") != \
            sha256_file(Path(args.test_manifest)):
        raise SystemExit("candidates summary test-manifest sha256 differs from --test-manifest")
    if (cand_summary.get("files") or {}).get("candidates_sha256") != ms.sha256_bytes(cand_path.read_bytes()):
        raise SystemExit("candidates summary sha256 differs from candidates.jsonl")
    cand_iso = cand_summary.get("isolation") or {}
    if cand_iso.get("n_test_part_ids") != len(ids_test):
        raise SystemExit("candidates summary test part_id count differs from the test manifest")
    if cand_iso.get("train_test_part_id_intersection") != 0 or \
            cand_iso.get("scope", "").find("full") < 0:
        raise SystemExit("candidates summary lacks the full train/test isolation scan")
    if not isinstance(cand_iso.get("n_train_part_ids_all"), int) or \
            cand_iso["n_train_part_ids_all"] <= 0:
        raise SystemExit("candidates summary lacks n_train_part_ids_all from the full scan")
    if (cand_summary.get("data") or {}).get("test_manifest_sha256") != \
            sha256_file(Path(args.test_manifest)):
        raise SystemExit("candidates summary test-manifest sha256 differs from --test-manifest")
    cands = [json.loads(l) for l in cand_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    chosen, quota = select_views(cands, args.n_views, args.seed, budget)
    got = Counter(c["family"] for c in chosen)
    if len(chosen) < args.n_views:
        raise SystemExit(f"wanted {args.n_views} views, the within-budget pool allowed only "
                         f"{len(chosen)} — refusing to write an under-filled subset")
    for fam, q in quota.items():
        if got[fam] < q:
            raise SystemExit(f"{fam}: quota {q}, got {got[fam]} — refusing an under-filled subset")

    # pass 2: re-derive only the drawn views; numbers must match pass 1 exactly
    need = defaultdict(lambda: defaultdict(set))
    for c in chosen:
        need[c["family"]][c["drawing_id"]].add(c["view"])
    derived = {}
    for fam, by_drawing in sorted(need.items()):
        for p in train_shards[fam]:
            table = pq.read_table(p, columns=TRAIN_COLUMNS)
            ids = table.column("id")
            mask = pc.is_in(ids, value_set=pa.array(sorted(by_drawing)))
            for r in table.filter(mask).to_pylist():
                if r["id"] not in by_drawing:
                    continue
                check_train_row(r, fam, ids_test)
                ctx = ms.open_drawing(r)
                fields, heads, anns = ms.read_meta(r["meta"])
                for view_name in sorted(by_drawing[r["id"]]):
                    rec = ms.view_record(ctx, view_name)
                    head = next((h for h in heads if h["view"] == view_name), None)
                    if head is None:
                        raise SystemExit(f"{r['id']}__{view_name}: view not in meta views on pass 2")
                    mine = [a for a in anns if a.get("view") == view_name]
                    derived[(r["id"], view_name)] = dict(
                        rec, tokens=n_tokens(rec["target"]),
                        input_sha256=ms.sha256_bytes(rec["png"]),
                        target_sha256=ms.sha256_bytes(rec["target"].encode()),
                        full_tokens_before_strip=n_tokens(r["svg"]),
                        full_tokens_after_strip=n_tokens(ms.strip_images(r["svg"])),
                        part_id=r["part_id"], family=r["family"],
                        projection=(fields or {}).get("projection"),
                        view_kind=head.get("view_kind"), n_annotations=len(mine),
                        annotation_kinds=dict(Counter(a.get("kind") or "unknown" for a in mine)),
                        had_embedded_image="<image" in r["svg"])
    items = []
    for c in chosen:
        key = (c["drawing_id"], c["view"])
        if key not in derived:
            raise SystemExit(f"{key}: selected view is missing on pass 2")
        rec = derived[key]
        same = (rec["gt_gt_f1"] == c["gt_gt_f1"] and rec["box"] == c["box"]
                and rec["foreign_ink"] == c["foreign_ink"] and rec["tokens"] == c["tokens_view"]
                and rec["part_id"] == c["part_id"] and rec["family"] == c["family"]
                and rec["projection"] == c.get("projection")
                and rec["view_kind"] == c.get("view_kind")
                and rec["n_annotations"] == c.get("n_annotations")
                and rec["annotation_kinds"] == c.get("annotation_kinds")
                and rec["full_tokens_after_strip"] == c.get("full_tokens_after_strip")
                and rec["had_embedded_image"] == c.get("had_embedded_image")
                and rec["input_sha256"] == c.get("input_sha256")
                and rec["target_sha256"] == c.get("target_sha256"))
        if not same:
            raise SystemExit(f"{key}: pass 2 differs from pass 1 — derivation is not deterministic")
        if rec["tokens"] > budget:
            raise SystemExit(f"{key}: tokens {rec['tokens']} > budget {budget}")
        if "canary" in rec["target"].lower():
            raise SystemExit(f"{key}: target carries a canary")
        item_id = f"{c['drawing_id']}__{c['view']}"
        it = {"family": rec["family"], "drawing_id": c["drawing_id"], "part_id": rec["part_id"],
              "view": c["view"], "view_kind": rec["view_kind"], "projection": rec["projection"],
              "crop_wh": rec["crop_wh"], "upscale": rec["upscale"],
              "full_tokens_after_strip": rec["full_tokens_after_strip"],
              "had_embedded_image": rec["had_embedded_image"],
              "n_annotations": rec["n_annotations"],
              "annotation_kinds": rec["annotation_kinds"]}
        it.update(item_id=item_id, max_seq_len=args.max_seq_len, budget=budget,
                  tokens_view=rec["tokens"], crop_box=rec["box"],
                  gt_gt_f1=round(rec["gt_gt_f1"], 6), foreign_ink=round(rec["foreign_ink"], 6),
                  input_sha256=rec["input_sha256"], target_sha256=rec["target_sha256"],
                  image_file=f"images/{item_id}.png",
                  target_file=f"targets/{item_id}.svg")
        items.append(it)

    # self checks before anything is written
    parts = [it["part_id"] for it in items]
    drawings = [it["drawing_id"] for it in items]
    if len(parts) != len(set(parts)) or len(drawings) != len(set(drawings)):
        raise SystemExit("a part_id or drawing_id was drawn twice")
    if set(parts) & ids_test:
        raise SystemExit("a selected train part_id also occurs in a test shard")
    for it in items:
        if not (it["gt_gt_f1"] >= ms.GT_F1_MIN and it["foreign_ink"] <= ms.FOREIGN_MAX
                and it["tokens_view"] <= budget):
            raise SystemExit(f"{it['item_id']}: outside the frozen rules")
    if len(items) != args.n_views:
        raise SystemExit(f"drawn {len(items)} items, wanted {args.n_views}")

    for sub in ("images", "targets"):
        (out / sub).mkdir(parents=True, exist_ok=True)
        for f in (out / sub).iterdir():
            if f.is_file():
                f.unlink()
    for it in items:
        rec = derived[(it["drawing_id"], it["view"])]
        (out / it["image_file"]).write_bytes(rec["png"])
        (out / it["target_file"]).write_text(rec["target"], encoding="utf-8")
    items_bytes = ("".join(json.dumps(it, ensure_ascii=False, allow_nan=False) + "\n"
                           for it in items)).encode()
    (out / "items.jsonl").write_bytes(items_bytes)
    train_rows = []
    for it in items:
        rec = derived[(it["drawing_id"], it["view"])]
        train_rows.append({"item_id": it["item_id"], "family": it["family"],
                           "image": it["image_file"], "prompt": ms.PROMPT,
                           "target": rec["target"]})
    train_bytes = ("".join(json.dumps(r, ensure_ascii=False, allow_nan=False) + "\n"
                           for r in train_rows)).encode()
    (out / "train.jsonl").write_bytes(train_bytes)

    med = lambda xs: round(float(np.median(xs)), 4) if xs else None  # noqa: E731
    summary = {
        "schema": "h009-train-subset-v1",
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "seed": args.seed,
        "sampling_order": {"drawings": "sha256(seed|drawing|drawing_id)",
                           "views": "sha256(seed|drawing_id|view)"},
        "rules": {"max_seq_len": args.max_seq_len, "budget_tokens": budget,
                  "budget_formula": "max_seq_len - 1 - 1057 - text tokens of '<image> SVG:' "
                                    "outside the '<image>' placeholder - 1  (train_lora.SvgCollator)",
                  "margin_px": ms.MARGIN_PX, "foreign_ink_max": ms.FOREIGN_MAX,
                  "gt_gt_f1_min": ms.GT_F1_MIN, "n_views": args.n_views,
                  "eval": {"size": ms.EVAL_SIZE, "tol": ms.EVAL_TOL, "ink": ms.EVAL_INK},
                  "input_canvas": ms.INPUT_CANVAS},
        "data": {"dataset": "dattasid/draftforge-cad-engineering-drawings", "split": "train",
                 "manifest": ms.display_path(Path(args.manifest)),
                 "manifest_sha256": sha256_file(Path(args.manifest))},
        "tokenizer": {"file": Path(args.tokenizer).name,
                      "sha256": sha256_file(Path(args.tokenizer))},
        "candidates_source": {"candidates_sha256": ms.sha256_bytes(cand_path.read_bytes())},
        "isolation": {"scope": cand_iso.get("scope"),
                      "n_test_part_ids": len(ids_test),
                      "n_train_part_ids_all": cand_iso.get("n_train_part_ids_all"),
                      "n_train_part_ids_selected": len(parts),
                      "train_test_part_id_intersection": cand_iso.get("train_test_part_id_intersection"),
                      "test_manifest_sha256": (cand_summary.get("data") or {}).get("test_manifest_sha256"),
                      "candidates_summary_sha256": ms.sha256_bytes(cand_summary_path.read_bytes())},
        "subset": {"n": len(items),
                   "families": dict(sorted(Counter(it["family"] for it in items).items())),
                   "tokens_median": med([it["tokens_view"] for it in items]),
                   "tokens_max": max(it["tokens_view"] for it in items),
                   "gt_gt_f1_min": min(it["gt_gt_f1"] for it in items),
                   "foreign_ink_max": max(it["foreign_ink"] for it in items),
                   "upscale_median": med([it["upscale"] for it in items]),
                   "upscale_max": max(it["upscale"] for it in items),
                   "annotations_total": sum(it["n_annotations"] for it in items),
                   "projection": dict(sorted(Counter(it["projection"] or "<none>"
                                                     for it in items).items()))},
        "files": {"items_sha256": ms.sha256_bytes(items_bytes),
                  "train_jsonl_sha256": ms.sha256_bytes(train_bytes)},
        "items": [{k: it[k] for k in ("item_id", "family", "view", "tokens_view", "crop_wh",
                                      "upscale", "gt_gt_f1", "foreign_ink", "input_sha256",
                                      "target_sha256")} for it in items],
    }
    summary_path = Path(args.summary)
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(summary, indent=1, ensure_ascii=False, allow_nan=False) + "\n",
                            encoding="utf-8")
    print(f"selected {len(items)} views, tokens median {summary['subset']['tokens_median']} "
          f"max {summary['subset']['tokens_max']}, families {len(summary['subset']['families'])}")
    print(f"items {len(items)} -> {out}; summary -> {summary_path}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="stage", required=True)
    for name in ("candidates", "select"):
        p = sub.add_parser(name)
        p.add_argument("--data", required=True)
        p.add_argument("--manifest", required=True)
        p.add_argument("--test-data", required=True)
        p.add_argument("--test-manifest", required=True)
        p.add_argument("--tokenizer", required=True)
        p.add_argument("--out", required=True)
        p.add_argument("--seed", type=int, default=20261220)
        if name == "candidates":
            p.add_argument("--max-drawings", type=int, default=MAX_DRAWINGS_DEFAULT)
        else:
            p.add_argument("--max-seq-len", type=int, choices=MAX_SEQ_LENS, required=True)
            p.add_argument("--n-views", type=int, default=N_VIEWS_DEFAULT)
            p.add_argument("--summary", required=True)
    args = ap.parse_args()
    if args.stage == "candidates":
        if args.max_drawings < 1:
            raise SystemExit("--max-drawings must be >= 1")
        return stage_candidates(args)
    if args.n_views < 1:
        raise SystemExit("--n-views must be >= 1")
    return stage_select(args)


if __name__ == "__main__":
    sys.exit(main())
