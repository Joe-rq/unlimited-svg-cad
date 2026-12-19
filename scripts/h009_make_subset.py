#!/usr/bin/env python3
"""h009 (#32): derive the DraftForge single-view evaluation subset.

One sample = one view of one test drawing:
  * target SVG  = the sheet's <style> + the whole <g id="view-NAME"> group (geometry, dimensions,
                  section marks, view title), with a viewBox equal to the crop box;
  * input image = the shipped PNG cropped to that same box (alpha flattened onto white).
`meta.views[].box` is only the geometry box — about 90% of dimension annotations lie outside it —
so the crop box is the raster bounding box of everything the view group draws, plus a margin.

A view is eligible only if (rules frozen before any model output is seen):
  * foreign ink  <= FOREIGN_MAX : share of ink inside the crop box that is drawn by other views
  * GT-vs-GT F1  >= GT_F1_MIN   : line F1 between the cropped PNG and the target SVG
  (512 px / 2 px / ink 200, both through eval_render's cairosvg path).

Layers (fixed seed, family-stratified, one view per drawing, a part_id is used once):
  smoke  -- from the within-budget pool, never scored
  L1     -- target within the training budget (<= BUDGET tokens)
  L2     -- target over budget (descriptive only)

  DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib uv run --no-project --with pyarrow \
      --with "tokenizers<1" python -I scripts/h009_make_subset.py \
      --data data/draftforge --manifest research/h009-dimensioned-svg/draftforge-test-manifest.json \
      --tokenizer _tmp/20261219-exp002/usvg-tokenizer/tokenizer.json \
      --out data/draftforge-subset \
      --summary docs/experiments/exp003-dimensioned-baseline/subset.json

Derivables under --out stay out of git (data/); --summary holds ids, hashes and counts only.
`meta.canary` and annotation texts are not written to --summary.
"""
import argparse
import base64
import copy
import datetime as dt
import hashlib
import io
import json
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import eval_render  # noqa: E402
from deploy_bestofn import flatten_alpha as flatten_on_white  # noqa: E402
from h009_fetch_draftforge import sha256_file  # noqa: E402

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
NS = "{%s}" % SVG_NS
ET.register_namespace("", SVG_NS)

# ---- frozen rules (arguments may not change these)
MARGIN_PX = 12
FOREIGN_MAX = 0.03
GT_F1_MIN = 0.95
EVAL_SIZE, EVAL_TOL, EVAL_INK = 512, 2.0, 200
INPUT_CANVAS = 2048
MAX_SEQ_LEN, IMAGE_TOKENS = 3072, 1057
PROMPT = eval_render.PROMPT   # "<image> SVG:" — the collator splits on '<image>'
MARKER = ".h009-subset"
GUARD_N = 20          # items at the head of the draw that get the negative controls
GT_MEDIAN_MIN = 0.98  # K1: per-layer median of GT-vs-GT F1 must reach this, else the derivation exits
ASPECT_TOL = 0.01   # PNG/SVG scale may differ between axes by integer rounding only

EMBEDDED_IMAGE = re.compile(r"<image\b[^>]*?/>|<image\b[^>]*?>.*?</image>", re.S)


def strip_images(svg: str) -> str:
    """Remove the embedded base64 isometric inset (a raster, not part of any view group)."""
    return EMBEDDED_IMAGE.sub("", svg)


def crop_box(view_mask: np.ndarray, margin: int, shape) -> list | None:
    """Pixel box [x0, y0, x1, y1) enclosing all ink of the view, grown by margin, clamped to the page."""
    ys, xs = np.nonzero(view_mask)
    if xs.size == 0:
        return None
    h, w = shape
    return [max(0, int(xs.min()) - margin), max(0, int(ys.min()) - margin),
            min(w, int(xs.max()) + 1 + margin), min(h, int(ys.max()) + 1 + margin)]


def foreign_fraction(page: np.ndarray, view: np.ndarray, box) -> float | None:
    """Share of page ink inside the box that the view group itself did not draw."""
    x0, y0, x1, y1 = box
    inside = page[y0:y1, x0:x1]
    total = int(inside.sum())
    if total == 0:
        return None
    return float((inside & ~view[y0:y1, x0:x1]).sum() / total)


def view_box_units(vb, k, box):
    """Crop box in PNG pixels -> the same rectangle in sheet SVG units (k = px per unit, x and y)."""
    x0, y0, x1, y1 = box
    return [vb[0] + x0 / k[0], vb[1] + y0 / k[1], (x1 - x0) / k[0], (y1 - y0) / k[1]]


def target_svg(style, group, vb, k, box) -> str:
    x, y, w, h = view_box_units(vb, k, box)
    root = ET.Element(NS + "svg", {"viewBox": " ".join(f"{v:.4f}" for v in (x, y, w, h))})
    if style is not None:
        root.append(copy.deepcopy(style))
    root.append(copy.deepcopy(group))
    return ET.tostring(root, encoding="unicode")


def page_mask(svg: str, width: int, height: int) -> np.ndarray:
    """Ink mask of an SVG rasterised at its own page size (sheet coordinates).
    eval_render.svg_to_mask only renders square canvases, so this wraps cairosvg the same way."""
    import cairosvg
    from PIL import Image
    png = cairosvg.svg2png(bytestring=svg.encode("utf-8"), output_width=width,
                           output_height=height, background_color="white")
    with Image.open(io.BytesIO(png)) as im:
        return np.asarray(im.convert("L")) < EVAL_INK


def crop_mask(png_bytes: bytes, width: int, height: int) -> np.ndarray:
    """Ink mask of a cropped PNG at 512 px. The PNG is embedded in an SVG and rasterised by the
    same cairosvg call as the SVG targets, so scale-to-fit and centring are one code path."""
    uri = "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii")
    svg = (f'<svg xmlns="{SVG_NS}" xmlns:xlink="{XLINK_NS}" viewBox="0 0 {width} {height}">'
           f'<image width="{width}" height="{height}" xlink:href="{uri}"/></svg>')
    return eval_render.svg_to_mask(svg, EVAL_SIZE, EVAL_INK)


def budget_tokens(tok) -> int:
    """SVG target budget of the current training config, computed the way
    train_lora.SvgCollator._encode_prompt builds the prompt: [BOS] + '<image>' expanded to
    IMAGE_TOKENS ids + the text parts around it + target + [EOS], max_seq_len 3072."""
    text = sum(len(tok.encode(part, add_special_tokens=False).ids)
               for part in PROMPT.split("<image>"))
    return MAX_SEQ_LEN - 1 - IMAGE_TOKENS - text - 1


def order_key(seed: int, drawing_id: str, view: str) -> str:
    return hashlib.sha256(f"{seed}|{drawing_id}|{view}".encode()).hexdigest()


def allocate(total: int, pools: dict) -> dict:
    """Split `total` equally over families with a non-empty pool; the remainder goes to the larger
    pools (name as tie-break). Whatever a family cannot supply is re-split the same way."""
    fams = sorted(f for f, n in pools.items() if n > 0)
    if not fams or total <= 0:
        return {}
    ranked = sorted(fams, key=lambda f: (-pools[f], f))
    base, extra = divmod(total, len(fams))
    quota = {f: base + (1 if i < extra else 0) for i, f in enumerate(ranked)}
    while True:
        got = {f: min(quota[f], pools[f]) for f in fams}
        short = total - sum(got.values())
        if short <= 0:
            return got
        progressed = False
        for f in ranked:
            if short <= 0:
                break
            if got[f] < pools[f]:
                quota[f] += 1
                got[f] = min(quota[f], pools[f])
                short -= 1
                progressed = True
        if not progressed:
            return got


def select(cands: list, seed: int, sizes: dict) -> list:
    """Deterministic layered draw. Order of layers matters: a part_id already drawn is skipped."""
    pool = sorted(cands, key=lambda c: order_key(seed, c["drawing_id"], c["view"]))
    within = [c for c in pool if c["tokens_view"] <= c["budget"]]
    over = [c for c in pool if c["tokens_view"] > c["budget"]]
    used, out = set(), []

    def take(rows, n, layer):
        quota = allocate(n, dict(Counter(c["family"] for c in rows)))
        taken = Counter()
        for c in rows:
            fam = c["family"]
            if taken[fam] >= quota.get(fam, 0) or c["part_id"] in used:
                continue
            used.add(c["part_id"])
            taken[fam] += 1
            out.append(dict(c, layer=layer))

    take(within, sizes["smoke"], "smoke")
    take(within, sizes["L1"], "L1")
    take(over, sizes["L2"], "L2")
    return out


# ---- derivation

STAT_KEYS = ("box", "tight_box", "crop_wh", "upscale", "gt_gt_f1", "foreign_ink")


def open_drawing(row: dict, meta: dict | None = None) -> dict:
    """Decode one DraftForge row into what view derivation needs."""
    from PIL import Image
    meta = meta if meta is not None else json.loads(row["meta"])
    root = ET.fromstring(row["svg"])
    vb = [float(x) for x in root.get("viewBox").split()]
    image = flatten_on_white(Image.open(io.BytesIO(row["image"]["bytes"])))
    w, h = image.size
    # PNG pixels per SVG unit along each axis; they differ by integer rounding (<= 0.33% in v2.0)
    k = (w / vb[2], h / vb[3])
    if abs(k[0] - k[1]) / k[0] > ASPECT_TOL:
        raise ValueError("PNG aspect ratio differs from the SVG viewBox")
    return {"meta": meta, "vb": vb, "k": k, "image": image,
            "style": root.find(NS + "style"),
            "groups": {g.get("id"): g for g in root.iter(NS + "g")
                       if (g.get("id") or "").startswith("view-")},
            "ink_page": page_mask(strip_images(row["svg"]), w, h)}


def view_record(ctx: dict, view_name: str, box_override=None) -> dict:
    g = ctx["groups"].get("view-" + view_name)
    if g is None:
        raise LookupError(f"no <g id=\"view-{view_name}\">")
    return derive_view(ctx["ink_page"], ctx["style"], g, ctx["vb"], ctx["k"],
                       ctx["image"], box_override)


def derive_view(ink_page, style, group, vb, k, image_rgb, box_override=None):
    """Everything known about one view; raises ValueError when it cannot be derived."""
    h, w = ink_page.shape
    sheet_svg = target_svg(style, group, vb, k, [0, 0, w, h])
    view_mask = page_mask(sheet_svg, w, h)
    tight = crop_box(view_mask, 0, (h, w))
    if tight is None:
        raise ValueError("empty view group")
    box = box_override or crop_box(view_mask, MARGIN_PX, (h, w))
    crop = image_rgb.crop(box)
    buf = io.BytesIO()
    crop.save(buf, format="PNG")
    png = buf.getvalue()
    target = target_svg(style, group, vb, k, box)
    if "<image" in target:
        raise ValueError("embedded raster inside the view group")
    crop_m = crop_mask(png, crop.width, crop.height)
    target_m = eval_render.svg_to_mask(target, EVAL_SIZE, EVAL_INK)
    return {"box": box, "tight_box": tight, "png": png, "target": target,
            "crop_wh": [crop.width, crop.height],
            "upscale": round(INPUT_CANVAS / max(crop.size), 3),
            "gt_gt_f1": eval_render.line_f1(crop_m, target_m, EVAL_TOL),
            "foreign_ink": foreign_fraction(ink_page, view_mask, box),
            "crop_mask": crop_m, "gt_mask": target_m}


def read_meta(raw: str) -> tuple[dict, list, list]:
    """meta JSON -> (projection fields, view heads, annotations). Anything malformed raises;
    null annotations / missing optional fields are tolerated."""
    meta = json.loads(raw)
    if not isinstance(meta, dict):
        raise ValueError("meta is not a JSON object")
    heads = []
    for v in meta.get("views") or []:
        if not isinstance(v, dict) or not v.get("name"):
            raise ValueError("view entry without a name")
        heads.append({"view": v["name"], "view_kind": v.get("kind"), "geometry_box": v.get("box")})
    anns = [a for a in (meta.get("annotations") or []) if isinstance(a, dict)]
    return {"projection": (meta.get("drawing") or {}).get("projection")}, heads, anns


def eligibility(rec: dict) -> tuple[bool, str | None]:
    """Two rules, both observable: enough ink in the box, little of it foreign, GT-vs-GT fidelity.
    (The box is built from the view's own raster, clamped to the page, so there is no separate
    "clipped by the page edge" state: whatever the sheet shows is what both sides are given.)"""
    if rec["foreign_ink"] is None:
        return False, "no_ink_in_box"
    bad_foreign = rec["foreign_ink"] > FOREIGN_MAX
    bad_f1 = rec["gt_gt_f1"] < GT_F1_MIN
    if bad_foreign and bad_f1:
        return False, "foreign_and_gt_f1"
    if bad_foreign:
        return False, "foreign_ink"
    if bad_f1:
        return False, "gt_gt_f1"
    return True, None


def display_path(path: Path) -> str:
    """Repo-relative path when inside ROOT (no local absolute path in the committed summary)."""
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return str(path)


def why(kind: str, exc: Exception) -> str:
    return f"{kind}: {type(exc).__name__}: {str(exc)[:120]}"


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def self_check(items: list, masks: dict) -> dict:
    """Known-answer checks on the drawn subset; raises on failure.
    `masks` maps item_id -> {"crop_mask", "gt_mask"}."""
    for it in items:
        if it["gt_gt_f1"] < GT_F1_MIN or it["foreign_ink"] > FOREIGN_MAX:
            raise AssertionError(f"{it['item_id']} drawn but outside the eligibility rules")
        over = it["tokens_view"] > it["budget"]
        if (it["layer"] == "L1" and over) or (it["layer"] == "L2" and not over):
            raise AssertionError(f"{it['item_id']} in the wrong layer")
    parts = [it["part_id"] for it in items]
    if len(parts) != len(set(parts)):
        raise AssertionError("a part_id was drawn twice")
    report = {"mismatch_control": {}}
    for layer in ("L1", "L2"):
        rows = [it for it in items if it["layer"] == layer]
        if len(rows) < 2:
            continue
        xs = [eval_render.line_f1(masks[rows[i]["item_id"]]["crop_mask"],
                                  masks[rows[(i + 1) % len(rows)]["item_id"]]["gt_mask"], EVAL_TOL)
              for i in range(len(rows))]
        own = [r["gt_gt_f1"] for r in rows]
        if float(np.median(own)) < GT_MEDIAN_MIN:
            raise AssertionError(f"{layer}: GT-vs-GT median {float(np.median(own)):.4f} < {GT_MEDIAN_MIN} (K1)")
        low = float(np.median(own)) - 0.2
        report["mismatch_control"][layer] = {
            "n": len(rows), "f1_median": round(float(np.median(xs)), 4), "f1_max": round(max(xs), 4),
            "gt_gt_median": round(float(np.median(own)), 4),
            "share_below_gt_gt_median_minus_0.2": round(sum(x < low for x in xs) / len(xs), 4)}
        if float(np.median(xs)) >= low:
            raise AssertionError(f"{layer}: mismatched pairs score as high as the truth")
    return report


def guard_values(ctx: dict, view_name: str, rec: dict) -> dict:
    """Negative controls with known answers, computed where `ctx` belongs to this drawing.

    * target_shifted: the target SVG's viewport is moved by 15% while the input crop stays —
      geometric misalignment must be visible to the ruler;
    * whole_page:    the crop box is the whole sheet, so frames / other views flood in —
      the eligibility rules must refuse it.
    """
    x0, y0, x1, y1 = rec["box"]
    w, h = x1 - x0, y1 - y0
    moved = [x0 + int(w * 0.15), y0 + int(h * 0.15), x1 + int(w * 0.15), y1 + int(h * 0.15)]
    group = ctx["groups"]["view-" + view_name]
    shifted = target_svg(ctx["style"], group, ctx["vb"], ctx["k"], moved)
    shifted_f1 = eval_render.line_f1(
        rec["crop_mask"], eval_render.svg_to_mask(shifted, EVAL_SIZE, EVAL_INK), EVAL_TOL)
    page_h, page_w = ctx["ink_page"].shape
    whole = view_record(ctx, view_name, box_override=[0, 0, page_w, page_h])
    return {"shifted_f1": shifted_f1, "whole_page_rejected": not eligibility(whole)[0],
            "whole_page_foreign_ink": whole["foreign_ink"],
            "whole_page_gt_gt_f1": whole["gt_gt_f1"]}


def negative_guard(items: list, guards: dict, n: int) -> dict:
    """Both controls must hold for every checked item; raises otherwise."""
    rows = items[:n]
    if not rows:
        raise SystemExit("negative_guard: the draw is empty — nothing to check (refusing a half-built subset)")
    flat = [it["item_id"] for it in rows if guards[it["item_id"]]["shifted_f1"] >= GT_F1_MIN]
    if flat:
        raise AssertionError(f"shifted target still scores above the gate: {flat}")
    let_through = [it["item_id"] for it in rows if not guards[it["item_id"]]["whole_page_rejected"]]
    if let_through:
        raise AssertionError(f"whole-page crop box passed the eligibility rules: {let_through}")
    return {
        "target_shifted_15pct": {
            "n": len(rows), "below_gate": len(rows),
            "f1_median": round(float(np.median([guards[i["item_id"]]["shifted_f1"] for i in rows])), 4),
            "f1_max": round(max(guards[i["item_id"]]["shifted_f1"] for i in rows), 4)},
        "whole_page_box": {
            "n": len(rows), "rejected": len(rows),
            "foreign_ink_min": round(min(guards[i["item_id"]]["whole_page_foreign_ink"] or 0.0
                                         for i in rows), 4),
            "gt_gt_f1_max": round(max(guards[i["item_id"]]["whole_page_gt_gt_f1"] for i in rows), 4)},
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--tokenizer", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--summary", required=True)
    ap.add_argument("--seed", type=int, default=20261219)
    ap.add_argument("--n-smoke", type=int, default=3)
    ap.add_argument("--n-l1", type=int, default=100)
    ap.add_argument("--n-l2", type=int, default=20)
    ap.add_argument("--max-rows-per-family", type=int, default=0,
                    help="debug only: derive just the first N rows of each family")
    args = ap.parse_args()
    if min(args.n_smoke, args.n_l1, args.n_l2) < 0 or args.max_rows_per_family < 0:
        raise SystemExit("negative --n-* / --max-rows-per-family values are not allowed")

    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.parquet as pq
    import tokenizers

    tok = tokenizers.Tokenizer.from_file(args.tokenizer)
    budget = budget_tokens(tok)
    if budget != 2011:
        raise SystemExit(f"training budget recomputed as {budget}, exp002 recorded 2011")
    n_tokens = lambda text: len(tok.encode(text, add_special_tokens=False).ids)

    manifest_path = Path(args.manifest)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    shard_of = {fam: Path(args.data) / info["local_path"] for fam, info in manifest["families"].items()}
    for fam, info in manifest["families"].items():
        if sha256_file(shard_of[fam]) != info["sha256"]:
            raise SystemExit(f"{shard_of[fam]}: sha256 differs from the manifest")

    out = Path(args.out)
    if out.exists() and any(out.iterdir()) and not (out / MARKER).is_file():
        raise SystemExit(f"{out} is not empty and has no {MARKER} marker — refusing to clean it")
    # nothing is written or deleted until pass 1 + pass 2 + self_check + negative controls all pass

    # ---- pass 1: statistics for every view (no crop bytes kept)
    sizes = {"smoke": args.n_smoke, "L1": args.n_l1, "L2": args.n_l2}
    candidates, per_family = [], defaultdict(Counter)
    for fam, info in sorted(manifest["families"].items()):
        rows = pq.read_table(shard_of[fam]).to_pylist()
        if args.max_rows_per_family:
            rows = rows[:args.max_rows_per_family]
        per_family[fam]["drawings"] = len(rows)
        for r in rows:
            if r["split"] != "test" or r["family"] != fam:
                raise SystemExit(f"{r['id']}: split={r['split']} family={r['family']}")
            # a malformed drawing (bad meta / missing keys / null annotations) is recorded and
            # skipped, never allowed to abort the whole derivation
            try:
                meta_raw = r["meta"]
                fields, view_heads, anns = read_meta(meta_raw)
                base = {"family": fam, "drawing_id": r["id"], "part_id": r["part_id"], "budget": budget,
                        "full_tokens_after_strip": n_tokens(strip_images(r["svg"])),
                        "had_embedded_image": "<image" in r["svg"], **fields}
                heads = [dict(base, **h) for h in view_heads]
                meta = json.loads(meta_raw)
            except Exception as exc:
                per_family[fam]["drawing_error"] += 1
                candidates.append({"family": fam, "drawing_id": r["id"], "part_id": r["part_id"],
                                   "budget": budget, "eligible": False,
                                   "reason": why("drawing_error", exc)})
                continue
            per_family[fam]["views"] += len(heads)
            try:
                ctx = open_drawing(r, meta)
            except Exception as exc:
                per_family[fam]["drawing_error"] += 1
                candidates += [dict(h, eligible=False, reason=why("drawing_error", exc))
                               for h in heads]
                continue
            for head in heads:
                try:
                    full = view_record(ctx, head["view"])
                    mine = [a for a in anns if a.get("view") == head["view"]]
                    rec = {k: full[k] for k in STAT_KEYS}
                    rec.update(head)
                    rec.update(tokens_view=n_tokens(full["target"]),
                               n_annotations=len(mine),
                               annotation_kinds=dict(Counter(a.get("kind") or "unknown"
                                                             for a in mine)))
                    rec["eligible"], rec["reason"] = eligibility(rec)
                except Exception as exc:
                    per_family[fam]["view_error"] += 1
                    candidates.append(dict(head, eligible=False, reason=why("view_error", exc)))
                    continue
                per_family[fam]["eligible"] += rec["eligible"]
                per_family[fam]["L1"] += rec["eligible"] and rec["tokens_view"] <= budget
                per_family[fam]["L2"] += rec["eligible"] and rec["tokens_view"] > budget
                candidates.append(rec)
        pf = per_family[fam]
        print(f"{fam:13s} drawings {pf['drawings']:4d} views {pf['views']:4d} eligible {pf['eligible']:4d} "
              f"(L1 {pf['L1']:4d} L2 {pf['L2']:4d})", flush=True)

    eligible = [c for c in candidates if c["eligible"]]
    chosen = select(eligible, args.seed, sizes)
    got = Counter(c["layer"] for c in chosen)
    for layer, want in sizes.items():
        if got[layer] < want:
            raise SystemExit(f"{layer}: wanted {want} items, the eligible pool allowed only {got[layer]} "
                             f"— refusing to write an under-filled subset")

    # ---- pass 2: re-derive only the drawn views; the numbers must come out identical
    guard_keys = {(c["drawing_id"], c["view"]) for c in chosen[:GUARD_N]}
    need = defaultdict(lambda: defaultdict(set))
    for c in chosen:
        need[c["family"]][c["drawing_id"]].add(c["view"])
    derived = {}
    for fam, by_drawing in sorted(need.items()):
        table = pq.read_table(shard_of[fam], columns=["id", "svg", "image", "meta"])
        rows = table.filter(pc.is_in(table["id"], value_set=pa.array(sorted(by_drawing)))).to_pylist()
        for r in rows:
            ctx = open_drawing(r)
            full_before = n_tokens(r["svg"])       # whole sheet incl. any embedded inset
            for view_name in sorted(by_drawing[r["id"]]):
                rec = view_record(ctx, view_name)
                key = (r["id"], view_name)
                derived[key] = dict(rec, tokens=n_tokens(rec["target"]),
                                    full_tokens_before_strip=full_before)
                if key in guard_keys:   # computed here, where ctx is this drawing's
                    derived[key]["guards"] = guard_values(ctx, view_name, rec)
    items, masks, guards = [], {}, {}
    for c in chosen:
        key = (c["drawing_id"], c["view"])
        rec = derived[key]
        same = (rec["gt_gt_f1"] == c["gt_gt_f1"] and rec["box"] == c["box"]
                and rec["foreign_ink"] == c["foreign_ink"] and rec["tokens"] == c["tokens_view"])
        if not same:
            raise SystemExit(f"{key}: pass 2 differs from pass 1 — derivation is not deterministic")
        item_id = f"{c['drawing_id']}__{c['view']}"
        image_file, target_file = f"images/{item_id}.png", f"targets/{item_id}.svg"
        it = {k: c[k] for k in ("layer", "family", "drawing_id", "part_id", "view", "view_kind",
                                "projection", "crop_wh", "upscale")}
        it["full_tokens_before_strip"] = rec["full_tokens_before_strip"]
        it.update({k: c[k] for k in ("full_tokens_after_strip", "had_embedded_image", "n_annotations",
                                     "annotation_kinds", "budget", "tokens_view")})
        it.update(item_id=item_id, crop_box=rec["box"],
                  gt_gt_f1=round(rec["gt_gt_f1"], 6), foreign_ink=round(rec["foreign_ink"], 6),
                  input_sha256=sha256_bytes(rec["png"]),
                  target_sha256=sha256_bytes(rec["target"].encode()),
                  image_file=image_file, target_file=target_file)
        items.append(it)
        masks[item_id] = {"crop_mask": rec["crop_mask"], "gt_mask": rec["gt_mask"]}
        guards[item_id] = derived[key].get("guards")
    # every known-answer check runs BEFORE anything is published to --out
    check = self_check(items, masks)
    check["negative_guard"] = negative_guard(items, guards, GUARD_N)

    for sub in ("images", "targets"):
        (out / sub).mkdir(parents=True, exist_ok=True)
        for f in (out / sub).iterdir():
            if f.is_file():
                f.unlink()
    (out / MARKER).write_text("derived by scripts/h009_make_subset.py; safe to delete and rebuild\n")
    for it in items:
        rec = derived[(it["drawing_id"], it["view"])]
        (out / it["image_file"]).write_bytes(rec["png"])
        (out / it["target_file"]).write_text(rec["target"], encoding="utf-8")
    items_bytes = ("".join(json.dumps(it, ensure_ascii=False, allow_nan=False) + "\n"
                          for it in items)).encode()
    (out / "items.jsonl").write_bytes(items_bytes)
    cand_bytes = ("".join(json.dumps(c, ensure_ascii=False, allow_nan=False) + "\n"
                         for c in candidates)).encode()
    (out / "candidates.jsonl").write_bytes(cand_bytes)

    med = lambda xs: round(float(np.median(xs)), 4) if xs else None
    layers = {}
    for layer in sizes:
        rows = [it for it in items if it["layer"] == layer]
        layers[layer] = {"n": len(rows),
                         "families": dict(sorted(Counter(r["family"] for r in rows).items())),
                         "tokens_median": med([r["tokens_view"] for r in rows]),
                         "tokens_max": max((r["tokens_view"] for r in rows), default=None),
                         "gt_gt_f1_min": min((r["gt_gt_f1"] for r in rows), default=None),
                         "foreign_ink_max": max((r["foreign_ink"] for r in rows), default=None),
                         "upscale_median": med([r["upscale"] for r in rows]),
                         "upscale_max": max((r["upscale"] for r in rows), default=None),
                         "annotations_total": sum(r["n_annotations"] for r in rows)}
    reasons = Counter(c["reason"] for c in candidates if not c["eligible"])
    summary = {
        "schema": "h009-subset-v1",
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "seed": args.seed,
        "rules": {"margin_px": MARGIN_PX, "foreign_ink_max": FOREIGN_MAX, "gt_gt_f1_min": GT_F1_MIN,
                  "eval": {"size": EVAL_SIZE, "tol": EVAL_TOL, "ink": EVAL_INK},
                  "input_canvas": INPUT_CANVAS, "budget_tokens": budget,
                  "budget_formula": "3072 - 1 - 1057 - text tokens of '<image> SVG:' outside the "
                                    "'<image>' placeholder - 1  (train_lora.SvgCollator)",
                  "layer_sizes": sizes, "max_rows_per_family": args.max_rows_per_family},
        "data": {"dataset": manifest["dataset"], "tag": manifest["tag"], "commit": manifest["commit"],
                 "manifest": display_path(manifest_path),
                 "manifest_sha256": sha256_file(manifest_path)},
        "tokenizer": {"file": Path(args.tokenizer).name,
                      "sha256": sha256_file(Path(args.tokenizer))},
        "candidates": {"views": sum(pf["views"] for pf in per_family.values()),
                       "eligible": len(eligible), "rejected": dict(sorted(reasons.items())),
                       "by_family": {fam: dict(sorted(cnt.items())) for fam, cnt in sorted(per_family.items())}},
        "layers": layers,
        "self_check": check,
        "files": {"items_sha256": sha256_bytes(items_bytes),
                  "candidates_sha256": sha256_bytes(cand_bytes)},
        "items": [{k: it[k] for k in ("item_id", "layer", "family", "view", "tokens_view", "crop_wh",
                                      "upscale", "gt_gt_f1", "foreign_ink", "input_sha256", "target_sha256")}
                  for it in items],
    }
    summary_path = Path(args.summary)
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(summary, indent=1, ensure_ascii=False, allow_nan=False) + "\n",
                            encoding="utf-8")
    for layer, info in layers.items():
        print(f"{layer:5s} n={info['n']:3d} tokens med {info['tokens_median']} max {info['tokens_max']} "
              f"upscale med {info['upscale_median']} max {info['upscale_max']} families {len(info['families'])}")
    print("rejected:", dict(reasons))
    print("self-check:", json.dumps(check))
    print(f"items {len(items)} -> {out}; summary -> {summary_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
