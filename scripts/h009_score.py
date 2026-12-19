#!/usr/bin/env python3
"""h009 (#32): score base-model SVGs on the DraftForge subset and on the Voron real sheets.

Metrics (rules frozen before any model output is seen):
  main
    renderable        eval_render.score_one: XML parses and cairosvg renders
    line_f1           eval_render.score_one(gen, target, 512 px / 2 px / ink 200); unrenderable = 0
    dim_numeric_recall  h006_ood_score.text_metrics (upper-case substring — loose, position-blind)
                      against the DIMENSION texts only: <text> inside <g id="d_…">, "dN", "dN_…", "r_…".
                      Items whose view has no dimension text are skipped (h006 convention).
    generated_tokens / hit_token_limit / generation_seconds   copied from the inference side
  diagnostic (never enters the decision rule)
    numeric_recall / token_recall / exact_text_recall   same matching against ALL target <text>
                      (titles and section marks included)
    dim_token_recall / dim_exact_recall   the two stricter/looser siblings on dimension texts
    geom_f1           both sides with <text> removed: geometry and dimension lines only
    f1_vs_input       generated SVG against the cropped input PNG

Decision rule on layer L1 (thresholds Sato, 2026-12-19; reference set narrowed to dimension
texts before freezing — implementation-notes D11), applied by `decide()`:
    far       dim_numeric_recall < 0.90  or  line_f1(all) < 0.85
    near      dim_numeric_recall >= 0.97 and line_f1(all) >= 0.916
    uncertain anything else, including fewer than 90% of the planned L1 items scored, or fewer
              than 60% of the planned L1 items with a numeric-dimension reading

Modes
  default      score --gen-dir against data/draftforge-subset
  --real       re-score the 20 h006 Voron outputs against both ground truths ($0, no GPU)
  --selftest   ruler sensitivity: known perturbations of the truth must move each metric the
               predicted way (identity scores full marks)

  DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib uv run --no-project --with numpy --with scipy \\
      python -I scripts/h009_score.py --subset data/draftforge-subset \\
      --gen-dir <dir with <item_id>.svg> --out <scores.json>
"""
import argparse
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import eval_render  # noqa: E402
import h006_ood_score as h6  # noqa: E402  (frozen h006 wording of the text recall)
import h009_make_subset as ms  # noqa: E402  (crop_mask, EVAL_*)

NS = "{http://www.w3.org/2000/svg}"
SIZE, TOL, INK = ms.EVAL_SIZE, ms.EVAL_TOL, ms.EVAL_INK
# Dimension groups in DraftForge targets carry one of three spellings — <g id="d_<param>">,
# <g id="d7"> (numbered, no suffix) and <g id="d3_<param>"> — plus reference dimensions
# <g id="r_<param>"> ("(33)"). Everything else that holds text (title_*, cut_*) is not a dimension.
DIMENSION_ID = re.compile(r"^(?:d(?:_|\d+(?:_|$))|r_)")

# ---- frozen decision thresholds (Sato, 2026-12-19)
FAR_NUMERIC, FAR_F1 = 0.90, 0.85
NEAR_NUMERIC, NEAR_F1 = 0.97, 0.916
MIN_SHARE = 0.90          # fewer scored L1 items than this share of the planned size -> uncertain
MIN_DIM_SHARE = 0.60      # fewer L1 items with a numeric-dimension reading than this share -> uncertain
LAYERS = ("smoke", "L1", "L2")
# The frozen subset (items.jsonl) is bound by hash: scoring refuses any other subset. The only
# allowed plans are the full draw (100 / 20) and the smoke-time reduced draw (60 / 12).
FROZEN_ITEMS_SHA256 = "f620834a5e6b42c26f9f8e5d5037a3145f8ca70219db16774de75f919b9fce14"
ALLOWED_L1_PLANS = (100, 60)
ALLOWED_L2_PLANS = (20, 12)
ALLOWED_PLANS = ((100, 20), (60, 12))   # the pair used when both layers are scored


def min_scored(l1_plan: int) -> int:
    """ceil(MIN_SHARE * l1_plan) in integer arithmetic (no float / banker's rounding): 90, 54."""
    return (9 * l1_plan + 9) // 10


def min_dim(l1_plan: int) -> int:
    """ceil(MIN_DIM_SHARE * l1_plan): 60 for the 100-item plan, 36 for a 60-item plan."""
    return (6 * l1_plan + 9) // 10


def norm_text(text: str) -> str:
    return " ".join(text.split()).upper()


def exact_text_recall(gen_svg: str, ref_pieces: list) -> float | None:
    ref = {norm_text(t) for t in ref_pieces if norm_text(t)}
    if not ref:
        return None
    got = {norm_text(t) for t in h6.gen_text_pieces(gen_svg)}
    return len(ref & got) / len(ref)


def without_text(svg: str) -> str:
    root = ET.fromstring(svg)
    for parent in root.iter():
        for child in list(parent):
            if child.tag.split("}")[-1] == "text":
                parent.remove(child)
    return ET.tostring(root, encoding="unicode")


def _round(value, digits: int = 6):
    return None if value is None else round(value, digits)


def _mask(svg: str):
    try:
        return eval_render.svg_to_mask(svg, SIZE, INK)
    except Exception:
        return None


def dimension_pieces(svg: str) -> list:
    """Visible <text> contents that sit inside a dimension group. Visibility is judged by the
    frozen h006 walker: every <text> outside a dimension group is removed first."""
    try:
        root = ET.fromstring(svg)
    except ET.ParseError:
        return []
    parent = {c: p for p in root.iter() for c in p}
    for node in [e for e in root.iter() if e.tag.split("}")[-1] == "text"]:   # like the h006 walker
        n, inside = node, False
        while n in parent:
            n = parent[n]
            if DIMENSION_ID.match(n.get("id") or ""):
                inside = True
                break
        if not inside:
            parent[node].remove(node)
    return h6.gen_text_pieces(ET.tostring(root, encoding="unicode"))


def check_item_hashes(it: dict, target_bytes: bytes, png_bytes: bytes) -> None:
    """Refuse to score a subset whose files do not match the frozen item hashes."""
    if ms.sha256_bytes(png_bytes) != it["input_sha256"]:
        raise SystemExit(f"{it['item_id']}: input image hash differs from items.jsonl")
    if ms.sha256_bytes(target_bytes) != it["target_sha256"]:
        raise SystemExit(f"{it['item_id']}: target hash differs from items.jsonl")


def score_item(gen_svg: str | None, target_svg: str, input_png: bytes | None,
               crop_wh, diag: dict | None = None, diagnostics: bool = True) -> dict:
    """One item. Unrenderable / missing outputs score line_f1 = None (counted 0 in aggregates).
    diagnostics=False skips the extra renders behind geom_f1 / f1_vs_input (the self-test)."""
    diag = diag or {}
    geom = eval_render.score_one(gen_svg, target_svg, SIZE, TOL, INK)
    row = {"svg_present": gen_svg is not None,
           "xml_valid": geom["xml_valid"], "renderable": geom["renderable"],
           "line_f1": _round(geom["line_f1"]),
           "n_text": geom["n_text"], "ink_gt": geom["ink_gt"], "ink_gen": geom["ink_gen"],
           "generated_tokens": diag.get("generated_tokens"),
           "hit_token_limit": diag.get("hit_token_limit"),
           "generation_seconds": diag.get("generation_seconds"),
           "gen_status": diag.get("status")}
    gen_svg = gen_svg or ""
    ref_pieces = h6.gen_text_pieces(target_svg)
    text = h6.text_metrics(gen_svg, " ".join(ref_pieces))
    dim_pieces = dimension_pieces(target_svg)
    dim = h6.text_metrics(gen_svg, " ".join(dim_pieces))
    row.update(text_present=text["text_present"],
               # main reading: dimension texts only
               dim_token_recall=dim["token_recall"], dim_numeric_recall=dim["numeric_recall"],
               ref_dim_numeric_unique=dim["ref_numeric_unique"],
               dim_exact_recall=exact_text_recall(gen_svg, dim_pieces),
               # diagnostics: every text in the target
               token_recall=text["token_recall"], numeric_recall=text["numeric_recall"],
               ref_numeric_unique=text["ref_numeric_unique"],
               exact_text_recall=exact_text_recall(gen_svg, ref_pieces))
    if not geom["renderable"]:
        # "unrenderable = 0" applies to every recall, not only to line F1: an XML-valid output
        # that cairo cannot draw must not keep text hits (a reference-less view stays None)
        for key in ("dim_token_recall", "dim_numeric_recall", "dim_exact_recall",
                    "token_recall", "numeric_recall", "exact_text_recall"):
            if row[key] is not None:
                row[key] = 0.0
    # diagnostics
    row["geom_f1"] = row["f1_vs_input"] = None
    if diagnostics and geom["renderable"]:
        row["geom_f1"] = _round(_geom_f1(gen_svg, target_svg))
        gen_mask = _mask(gen_svg)
        if input_png is not None and gen_mask is not None:
            try:
                row["f1_vs_input"] = _round(eval_render.line_f1(
                    gen_mask, ms.crop_mask(input_png, *crop_wh), TOL))
            except Exception:
                row["f1_vs_input"] = None
    return row


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return round(float(np.mean(xs)), 6) if xs else None


def _quantile(xs, q):
    xs = [x for x in xs if x is not None]
    return round(float(np.quantile(xs, q)), 6) if xs else None


def _mean_key(rows: list, key: str):
    return _mean([r.get(key) for r in rows])


def summarize(rows: list) -> dict:
    if not rows:
        return {"n": 0}
    f1_all = [r["line_f1"] if r["line_f1"] is not None else 0.0 for r in rows]
    out = {
        "n": len(rows),
        "missing_outputs": sum(1 for r in rows if not r["svg_present"]),
        "renderable_rate": _mean([1.0 if r["renderable"] else 0.0 for r in rows]),
        "line_f1_all_mean": _mean(f1_all),
        "line_f1_renderable_mean": _mean([r["line_f1"] for r in rows]),
        "line_f1_all_median": _quantile(f1_all, 0.5),
        "line_f1_all_p10": _quantile(f1_all, 0.10),
        "line_f1_all_p90": _quantile(f1_all, 0.90),
        "line_f1_all_min": round(min(f1_all), 6),
        "text_present_rate": _mean([1.0 if r.get("text_present") else 0.0 for r in rows]),
        "token_recall_mean": _mean([r.get("token_recall") for r in rows]),
        "numeric_recall_mean": _mean([r.get("numeric_recall") for r in rows]),
        "numeric_recall_n": sum(1 for r in rows if r.get("numeric_recall") is not None),
        "exact_text_recall_mean": _mean([r.get("exact_text_recall") for r in rows]),
        "dim_token_recall_mean": _mean([r.get("dim_token_recall") for r in rows]),
        "dim_numeric_recall_mean": _mean([r.get("dim_numeric_recall") for r in rows]),
        "dim_numeric_recall_n": sum(1 for r in rows if r.get("dim_numeric_recall") is not None),
        "dim_exact_recall_mean": _mean([r.get("dim_exact_recall") for r in rows]),
        "geom_f1_all_mean": _mean([r.get("geom_f1") if r.get("geom_f1") is not None else 0.0
                                   for r in rows]),
        "f1_vs_input_all_mean": _mean([r.get("f1_vs_input") if r.get("f1_vs_input") is not None else 0.0
                                       for r in rows]),
        "gt_gt_f1_mean": _mean([r.get("gt_gt_f1") for r in rows]),
        "generated_tokens_median": _quantile([r.get("generated_tokens") for r in rows], 0.5),
        "generated_tokens_max": _quantile([r.get("generated_tokens") for r in rows], 1.0),
        "hit_token_limit_n": sum(1 for r in rows if r.get("hit_token_limit")),
        "seconds_median": _quantile([r.get("generation_seconds") for r in rows], 0.5),
        "seconds_p95": _quantile([r.get("generation_seconds") for r in rows], 0.95),
        "seconds_max": _quantile([r.get("generation_seconds") for r in rows], 1.0),
    }
    out["below_f1_0.5_n"] = sum(1 for x in f1_all if x < 0.5)
    return out


def bucket_upscale(u: float) -> str:
    return "<=3x" if u <= 3 else ("3-6x" if u <= 6 else ">6x")


def plan_from_limits(limits) -> tuple:
    """(l1_plan, l2_plan) implied by the inference run's --limit-* values saved in env.json
    (0 = no cap). The scoring plan must equal what the inference run was actually limited to."""
    if not isinstance(limits, dict) or "L1" not in limits or "L2" not in limits:
        raise SystemExit(f"env.json has no limits table: {limits!r}")
    try:
        l1, l2 = int(limits["L1"]), int(limits["L2"])
    except (TypeError, ValueError):
        raise SystemExit(f"env.json limits are not integers: {limits!r}")
    if l1 < 0 or l2 < 0:
        raise SystemExit(f"env.json limits are negative: {limits!r}")
    return (l1 or 100, l2 or 20)


def check_plans(want: set, l1_plan: int, l2_plan: int, counts: dict) -> None:
    """The only allowed plans are the full draw and the smoke-time reduced draw."""
    for layer, plan in (("L1", l1_plan), ("L2", l2_plan)):
        if not 1 <= plan <= counts[layer]:
            raise SystemExit(f"--{layer.lower()}-plan {plan} is outside 1..{counts[layer]}")
    if l1_plan not in ALLOWED_L1_PLANS or l2_plan not in ALLOWED_L2_PLANS:
        raise SystemExit(f"plan ({l1_plan}, {l2_plan}) is not allowed: "
                         f"L1 in {ALLOWED_L1_PLANS}, L2 in {ALLOWED_L2_PLANS}")
    if {"L1", "L2"} <= want and (l1_plan, l2_plan) not in ALLOWED_PLANS:
        raise SystemExit(f"plan pair ({l1_plan}, {l2_plan}) is not one of {ALLOWED_PLANS}")


def plan_items(items: list, layers: set, plans: dict) -> list:
    """The scored pool for one run, in the frozen draw order of items.jsonl: for every wanted
    layer only its first plans[layer] items (None = the whole layer). The smoke-time reduction
    (--limit-l1 60 --limit-l2 12 on the inference side) is mirrored by --l1-plan 60 --l2-plan 12
    here, so an un-run item is never counted as a missing (= 0) output."""
    out = []
    for layer in sorted(layers):
        rows = [it for it in items if it["layer"] == layer]
        plan = plans.get(layer)
        if plan is not None:
            if not 1 <= plan <= len(rows):
                raise SystemExit(f"{layer}: plan {plan} is outside 1..{len(rows)}")
            rows = rows[:plan]
        out.extend(rows)
    return out


def grouped(rows: list, key) -> dict:
    out = {}
    for value in sorted({key(r) for r in rows}, key=str):
        sub = [r for r in rows if key(r) == value]
        s = summarize(sub)
        out[str(value)] = {k: s[k] for k in ("n", "renderable_rate", "line_f1_all_mean",
                                             "dim_numeric_recall_mean", "numeric_recall_mean",
                                             "dim_exact_recall_mean")}
    return out


def decide(layer_summaries: dict, l1_plan: int = 100) -> dict:
    """Three-way verdict on L1: far / near / uncertain — mutually exclusive and exhaustive.
    `l1_plan` is the planned L1 size after any smoke-time reduction allowed by the frozen rules."""
    s = layer_summaries.get("L1") or {"n": 0}
    scored = s.get("n", 0) - s.get("missing_outputs", 0)
    f1, num = s.get("line_f1_all_mean"), s.get("dim_numeric_recall_mean")
    need, need_dim = min_scored(l1_plan), min_dim(l1_plan)
    out = {"rule": {"far": f"dim_numeric_recall < {FAR_NUMERIC} or line_f1 < {FAR_F1}",
                    "near": f"dim_numeric_recall >= {NEAR_NUMERIC} and line_f1 >= {NEAR_F1}",
                    "min_scored_share_of_plan": MIN_SHARE, "l1_plan": l1_plan, "min_scored_L1": need,
                    "min_dim_share_of_plan": MIN_DIM_SHARE,
                    "min_L1_items_with_numeric_dimension": need_dim},
           "readings": {"L1": {"n": s.get("n", 0), "scored": scored, "line_f1_all_mean": f1,
                               "dim_numeric_recall_mean": num}}}
    if scored < need:
        return dict(out, verdict="uncertain", basis=f"{scored} scored L1 items < {need}")
    dim_n = s.get("dim_numeric_recall_n", 0)
    out["readings"]["L1"]["dim_numeric_recall_n"] = dim_n
    if f1 is None or num is None:
        return dict(out, verdict="uncertain", basis="a main reading is undefined")
    if dim_n < need_dim:
        return dict(out, verdict="uncertain",
                    basis=f"{dim_n} L1 items with a numeric-dimension reading < {need_dim}")
    if num < FAR_NUMERIC or f1 < FAR_F1:
        return dict(out, verdict="far", basis=f"dim_numeric_recall {num} / line_f1 {f1}")
    if num >= NEAR_NUMERIC and f1 >= NEAR_F1:
        return dict(out, verdict="near", basis=f"dim_numeric_recall {num} / line_f1 {f1}")
    return dict(out, verdict="uncertain",
                basis=f"between the bands: dim_numeric_recall {num} / line_f1 {f1}")


def verdict_of(f1: float, num: float, l1_plan: int = 100) -> str:
    """The rule alone, on two readings (used to enumerate the reading space in tests)."""
    return decide({"L1": {"n": min_scored(l1_plan), "missing_outputs": 0, "line_f1_all_mean": f1,
                          "dim_numeric_recall_mean": num, "dim_numeric_recall_n": min_dim(l1_plan)}},
                  l1_plan)["verdict"]


# ---- perturbations of the truth (ruler self-test)

def perturb(target_svg: str, kind: str) -> str:
    root = ET.fromstring(target_svg)
    if kind == "identity":
        return target_svg
    if kind == "drop_text":
        return without_text(target_svg)
    if kind == "drop_dimensions":
        for parent in root.iter():
            for child in list(parent):
                if DIMENSION_ID.match(child.get("id") or ""):
                    parent.remove(child)
    elif kind == "typos":
        for node in [e for e in root.iter() if e.tag.split("}")[-1] == "text"]:
            node.text = re.sub(r"\d+", lambda m: str(int(m.group()) + 1), "".join(node.itertext()))
            for child in list(node):
                node.remove(child)
    elif kind == "shift":
        x, y, w, h = (float(v) for v in root.get("viewBox").split())
        moved = ET.Element(NS + "g", {"transform": f"translate({w * 0.03:.4f} 0)"})
        for child in list(root):
            if child.tag.split("}")[-1] != "style":
                root.remove(child)
                moved.append(child)
        root.append(moved)
    else:
        raise ValueError(kind)
    return ET.tostring(root, encoding="unicode")


# Expected direction of each metric under each perturbation: metric -> (relation, margin).
#   ge / le   absolute threshold
#   drops     line F1 falls more than margin below the truth's own F1
#   stays     line F1 stays within margin of the truth's own F1
#   falls     the mean falls at least margin below the identity run's mean of the same metric
SELFTEST_METRICS = ("line_f1", "dim_numeric_recall", "dim_token_recall", "dim_exact_recall")
EXPECTED = {
    "identity": {"line_f1": ("ge", 0.95), "dim_numeric_recall": ("ge", 0.999),
                 "dim_token_recall": ("ge", 0.999), "dim_exact_recall": ("ge", 0.999)},
    "drop_dimensions": {"line_f1": ("drops", 0.02), "dim_numeric_recall": ("le", 0.001),
                        "dim_token_recall": ("le", 0.001), "dim_exact_recall": ("le", 0.001)},
    "drop_text": {"line_f1": ("drops", 0.01), "dim_numeric_recall": ("le", 0.001)},
    "typos": {"line_f1": ("stays", 0.02), "dim_numeric_recall": ("le", 0.2),
              "dim_exact_recall": ("falls", 0.6)},
    "shift": {"line_f1": ("drops", 0.05), "dim_numeric_recall": ("ge", 0.999)},
}


def selftest(items: list, subset_dir: Path, n_l1: int = 20, n_l2: int = 5) -> dict:
    """The truth plays the model: every perturbation must move the named metric as predicted."""
    chosen = [it for it in items if it["layer"] == "L1"][:n_l1] + \
             [it for it in items if it["layer"] == "L2"][:n_l2]
    if len(chosen) < 5:
        raise SystemExit("self-test needs at least 5 subset items")

    # the truth is scored once per item and reused for every perturbation
    truths = []
    for it in chosen:
        target = (subset_dir / it["target_file"]).read_text(encoding="utf-8")
        png = (subset_dir / it["image_file"]).read_bytes()
        truths.append((target, png, it["crop_wh"],
                       score_item(target, target, png, it["crop_wh"], diagnostics=False)))

    def run(kind: str) -> dict:
        per, truth = [], []
        for target, png, crop_wh, good in truths:
            row = good if kind == "identity" else score_item(
                perturb(target, kind), target, png, crop_wh, diagnostics=False)
            truth.append(good["line_f1"] or 0.0)
            per.append({m: row.get(m) for m in SELFTEST_METRICS})
        # None = this view has no dimension text at all: skipped, exactly as summarize() does
        counted = {m: sum(1 for p in per if p[m] is not None) for m in SELFTEST_METRICS}
        if counted["dim_numeric_recall"] < 5:
            raise SystemExit(f"self-test: too few items with dimension text ({counted})")
        return {"n": len(per), "counted": counted,
                "means": {m: _mean([p[m] for p in per]) for m in SELFTEST_METRICS},
                "truth_line_f1": _mean(truth)}

    table = {kind: run(kind) for kind in EXPECTED}
    failures = []
    for kind, expectations in EXPECTED.items():
        entry = table[kind]
        checks = {}
        for metric, (relation, margin) in expectations.items():
            v = entry["means"][metric]
            if v is None:
                checks[metric] = False
            elif relation == "ge":
                checks[metric] = v >= margin
            elif relation == "le":
                checks[metric] = v <= margin
            elif relation == "drops":
                checks[metric] = v < entry["truth_line_f1"] - margin
            elif relation == "stays":
                checks[metric] = abs(v - entry["truth_line_f1"]) <= margin
            elif relation == "falls":
                base = table["identity"]["means"][metric]
                checks[metric] = base is not None and base - v >= margin
            else:
                raise ValueError(relation)
        entry["checks"] = {m: bool(v) for m, v in checks.items()}
        entry["pass"] = all(checks.values())
        if not entry["pass"]:
            failures.append(kind)
    if failures:
        raise SystemExit(f"ruler self-test FAILED for: {failures}; table: {json.dumps(table)}")
    return table


# ---- real arm

def score_real(gen_dir: Path, ood_dir: Path, pymupdf_dir: Path, h006_report: Path) -> dict:
    """Re-score the h006 Voron outputs. The cairo GT column must reproduce runs/h006/ood_report.json."""
    old = {r["part"]: r for r in json.loads(h006_report.read_text(encoding="utf-8"))["rows"]}
    if not gen_dir.is_dir():
        raise SystemExit(f"--real: gen_dir not found: {gen_dir}")
    rows, mismatches = [], []
    for gen_path in sorted(gen_dir.glob("*.svg")):
        stem = gen_path.stem
        gen = gen_path.read_text(encoding="utf-8")
        cairo_gt = (ood_dir / "svg" / f"{stem}.svg").read_text(encoding="utf-8")
        ref_txt = (ood_dir / "txt" / f"{stem}.txt").read_text(encoding="utf-8")
        row = {"part": stem}
        cairo = eval_render.score_one(gen, cairo_gt, SIZE, TOL, INK)
        row["line_f1_cairo"] = _round(cairo["line_f1"], 10)
        text = h6.text_metrics(gen, ref_txt)
        row["token_recall_pdftotext"] = text["token_recall"]
        row["numeric_recall_pdftotext"] = text["numeric_recall"]
        if stem in old:
            was = old[stem]
            was_f1 = was["geometry"]["line_f1"]
            if (was_f1 is None) != (cairo["line_f1"] is None) or \
                    (cairo["line_f1"] is not None and abs(was_f1 - cairo["line_f1"]) > 1e-9) or \
                    was["text"]["token_recall"] != text["token_recall"] or \
                    was["text"]["numeric_recall"] != text["numeric_recall"]:
                mismatches.append({"part": stem, "h006": {"line_f1": was_f1,
                                                          "token_recall": was["text"]["token_recall"],
                                                          "numeric_recall": was["text"]["numeric_recall"]},
                                   "now": {"line_f1": cairo["line_f1"], "token_recall": text["token_recall"],
                                           "numeric_recall": text["numeric_recall"]}})
        py = pymupdf_dir / f"{stem}.svg"
        if py.is_file():
            py_svg = py.read_text(encoding="utf-8")
            row["line_f1_pymupdf"] = _round(
                eval_render.score_one(gen, py_svg, SIZE, TOL, INK)["line_f1"], 10)
            pieces = h6.gen_text_pieces(py_svg)
            t2 = h6.text_metrics(gen, " ".join(pieces))
            row.update(n_text_ref_pymupdf=len(pieces), token_recall_pymupdf=t2["token_recall"],
                       numeric_recall_pymupdf=t2["numeric_recall"],
                       exact_text_recall_pymupdf=exact_text_recall(gen, pieces),
                       # no "geometry only" score against the cairo GT: its text is glyph
                       # outlines (<use>), which removing <text> cannot strip — not comparable
                       line_f1_pymupdf_geom=_round(_geom_f1(gen, py_svg), 10))
        rows.append(row)
    if mismatches:
        raise SystemExit(f"cairo-GT column does not reproduce the h006 report: {mismatches[:3]}")
    missing = sorted(set(old) - {r["part"] for r in rows})
    if missing or len(rows) != len(old):
        raise SystemExit(f"real arm: gen_dir has {len(rows)} outputs, the h006 report has {len(old)} "
                         f"parts; missing {missing[:5]}")
    no_py = sorted(r["part"] for r in rows if "line_f1_pymupdf" not in r)
    if no_py:
        raise SystemExit(f"real arm: no PyMuPDF ground-truth SVG for {len(no_py)} parts: {no_py[:5]}")

    old_all = [r["geometry"]["line_f1"] if r["geometry"]["line_f1"] is not None else 0.0
               for r in old.values()]
    return {
        "schema": "h009-real-scores-v1",
        "n": len(rows),
        "source": {"gen_dir": _display_path(gen_dir),
                   "model_output": "h006 vLLM greedy (temp 0, max 12288 tokens), "
                                   "base baidu/Unlimited-SVG@b6398465, Modal L4, 2026-12-11",
                   "h006_report": _display_path(h006_report)},
        "summary": {
            "line_f1_cairo_mean": _mean_key(rows, "line_f1_cairo"),
            "line_f1_cairo_mean_all_zero": _mean([r.get("line_f1_cairo") or 0.0 for r in rows]),
            "h006_report_mean_all_zero": _mean(old_all),
            "line_f1_pymupdf_mean": _mean_key(rows, "line_f1_pymupdf"),
            "line_f1_pymupdf_geom_mean": _mean_key(rows, "line_f1_pymupdf_geom"),
            "token_recall_pdftotext_mean": _mean_key(rows, "token_recall_pdftotext"),
            "numeric_recall_pdftotext_mean": _mean_key(rows, "numeric_recall_pdftotext"),
            "token_recall_pymupdf_mean": _mean_key(rows, "token_recall_pymupdf"),
            "numeric_recall_pymupdf_mean": _mean_key(rows, "numeric_recall_pymupdf"),
            "exact_text_recall_pymupdf_mean": _mean_key(rows, "exact_text_recall_pymupdf"),
            "n_text_ref_pymupdf_total": sum(r.get("n_text_ref_pymupdf", 0) for r in rows),
            "n_pymupdf_readings": sum(1 for r in rows if "line_f1_pymupdf" in r),
            "n_cairo_readings": sum(1 for r in rows if "line_f1_cairo" in r),
        },
        "reproduces_h006": True,   # any mismatch raised above
        "rows": rows,
    }


def _safe_f1(a: str, b: str):
    ma, mb = _mask(a), _mask(b)
    if ma is None or mb is None:
        return None
    return eval_render.line_f1(ma, mb, TOL)


def _geom_f1(a: str, b: str):
    """line F1 with <text> removed from both sides; None when either side cannot be parsed."""
    try:
        return _safe_f1(without_text(a), without_text(b))
    except ET.ParseError:
        return None


def _display_path(path: Path) -> str:
    """Repo-relative path for committed reports (no local absolute path / user name leaks)."""
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return path.name


def load_diag(gen_dir: Path, item_id: str, input_sha256: str | None = None) -> dict:
    """The per-item diagnostics sidecar written by scripts/h009_modelscope_infer.py.
    Anything unreadable, of the wrong shape, or belonging to another input is discarded ({});
    non-finite / mistyped numbers become None so no NaN can reach the report."""
    p = gen_dir / f"{item_id}.json"
    if not p.is_file():
        return {}
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError, OSError):
        return {}
    if not isinstance(d, dict):
        return {}
    if input_sha256 is not None and d.get("input_sha256") != input_sha256:
        return {}
    for key in ("generated_tokens",):
        if d.get(key) is not None and (not isinstance(d[key], int) or isinstance(d[key], bool)):
            d[key] = None
    sec = d.get("generation_seconds")
    if sec is not None and (not isinstance(sec, (int, float)) or isinstance(sec, bool)
                            or not math.isfinite(sec)):
        d["generation_seconds"] = None
    if not isinstance(d.get("hit_token_limit"), bool):
        d["hit_token_limit"] = None
    return d


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--subset", default=None)
    ap.add_argument("--gen-dir", default=None)
    ap.add_argument("--layers", default="L1,L2")
    ap.add_argument("--out", required=True)
    ap.add_argument("--real", action="store_true")
    ap.add_argument("--ood-dir", default=None)
    ap.add_argument("--pymupdf-dir", default=None)
    ap.add_argument("--h006-report", default=str(ROOT / "runs/h006/ood_report.json"))
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--l1-plan", type=int, default=None,
                    help="planned L1 size after a smoke-time reduction allowed by the frozen rules; "
                         "default = number of L1 items in items.jsonl")
    ap.add_argument("--l2-plan", type=int, default=None,
                    help="planned L2 size (same meaning as --l1-plan); default = all L2 items")
    args = ap.parse_args()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)

    if args.real:
        if not (args.gen_dir and args.ood_dir and args.pymupdf_dir):
            raise SystemExit("--real needs --gen-dir, --ood-dir and --pymupdf-dir")
        report = score_real(Path(args.gen_dir), Path(args.ood_dir), Path(args.pymupdf_dir),
                            Path(args.h006_report))
        out.write_text(json.dumps(report, indent=1, ensure_ascii=False, allow_nan=False) + "\n",
                       encoding="utf-8")
        print(json.dumps(report["summary"], ensure_ascii=False, indent=1))
        print(f"reproduces h006: {report['reproduces_h006']} -> {out}")
        return 0

    subset = Path(args.subset or ROOT / "data/draftforge-subset")
    items_bytes = (subset / "items.jsonl").read_bytes()
    if ms.sha256_bytes(items_bytes) != FROZEN_ITEMS_SHA256:
        raise SystemExit(f"{subset / 'items.jsonl'} is not the frozen subset "
                         f"(sha256 {ms.sha256_bytes(items_bytes)[:16]} != {FROZEN_ITEMS_SHA256[:16]})")
    items = [json.loads(l) for l in items_bytes.decode("utf-8").splitlines() if l.strip()]

    if args.selftest:
        table = selftest(items, subset)
        out.write_text(json.dumps({"schema": "h009-ruler-selftest-v1", "expected": EXPECTED,
                                   "table": table}, indent=1, ensure_ascii=False, allow_nan=False) + "\n",
                       encoding="utf-8")
        print(json.dumps(table, ensure_ascii=False, indent=1))
        return 0

    if not args.gen_dir:
        raise SystemExit("--gen-dir is required")
    gen_dir = Path(args.gen_dir)
    want = set(args.layers.split(","))
    unknown = want - set(LAYERS)
    if unknown or not want:
        raise SystemExit(f"--layers must be a non-empty subset of {LAYERS}, got {sorted(want)}")
    counts = {layer: sum(1 for it in items if it["layer"] == layer) for layer in LAYERS}
    l1_plan = args.l1_plan if args.l1_plan is not None else counts["L1"]
    l2_plan = args.l2_plan if args.l2_plan is not None else counts["L2"]
    # the plan is bound to the inference run: env.json (written by h009_modelscope_infer.py) records
    # the --limit-* the run actually used, and scoring must agree with it
    env_path = gen_dir.parent / "env.json"
    if not env_path.is_file():
        raise SystemExit(f"missing {env_path} — formal scoring needs the inference run's env.json")
    try:
        infer_env = json.loads(env_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError, OSError):
        raise SystemExit(f"{env_path} is unreadable")
    if not isinstance(infer_env, dict):
        raise SystemExit(f"{env_path} is not a JSON object")
    plan_from_env = plan_from_limits(infer_env.get("limits"))
    if (l1_plan, l2_plan) != plan_from_env:
        raise SystemExit(f"plan ({l1_plan}, {l2_plan}) differs from the inference run's limits "
                         f"in {env_path}: {plan_from_env}")
    check_plans(want, l1_plan, l2_plan, counts)
    plans = {"smoke": counts["smoke"], "L1": l1_plan, "L2": l2_plan}
    selected = plan_items(items, want, plans)
    rows = []
    missing_reasons = {}
    for it in selected:
        gen_path = gen_dir / f"{it['item_id']}.svg"
        diag = load_diag(gen_dir, it["item_id"], it["input_sha256"])
        gen, reason = None, None
        if not diag:
            reason = "no_valid_sidecar"          # missing / corrupt / other-input / no fingerprint match
        elif diag.get("status") != "ok":
            reason = f"status_{diag.get('status')}"
        elif not gen_path.is_file():
            reason = "svg_missing"
        else:
            try:
                text = gen_path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                text = ""
            if not text.strip():
                reason = "svg_empty_or_unreadable"
            elif ms.sha256_bytes(text.encode("utf-8")) != diag.get("svg_sha256"):
                reason = "svg_sha256_mismatch"   # svg changed after the sidecar was written
            else:
                gen = text
        if reason is not None:
            missing_reasons[reason] = missing_reasons.get(reason, 0) + 1
        target_bytes = (subset / it["target_file"]).read_bytes()
        png = (subset / it["image_file"]).read_bytes()
        check_item_hashes(it, target_bytes, png)
        target = target_bytes.decode("utf-8")
        row = {"item_id": it["item_id"], "layer": it["layer"], "family": it["family"],
               "view": it["view"], "view_kind": it["view_kind"], "projection": it["projection"],
               "tokens_view": it["tokens_view"], "upscale": it["upscale"],
               "n_annotations": it["n_annotations"], "gt_gt_f1": it["gt_gt_f1"]}
        row.update(score_item(gen, target, png, it["crop_wh"], diag))
        rows.append(row)

    layers = {}
    for layer in sorted(want):
        sub = [r for r in rows if r["layer"] == layer]
        s = summarize(sub)
        s["by_family"] = grouped(sub, lambda r: r["family"])
        s["by_upscale"] = grouped(sub, lambda r: bucket_upscale(r["upscale"]))
        s["by_projection"] = grouped(sub, lambda r: r["projection"] or "<none>")
        s["by_view_kind"] = grouped(sub, lambda r: r["view_kind"] or "<none>")
        layers[layer] = s
    report = {
        "schema": "h009-scores-v1",
        "subset": {"items_sha256": ms.sha256_bytes(items_bytes),
                   "n_items": len(items)},
        "gen_dir": _display_path(gen_dir),
        "metrics": {"line_f1": f"eval_render.score_one {SIZE}px / {TOL}px / ink {INK}, unrenderable = 0",
                    "dim_numeric_recall": "h006_ood_score.text_metrics (loose substring) vs the target's "
                                          "dimension texts (<text> inside <g id=d_…|dN|dN_…|r_…>); views "
                                          "without dimension text are skipped"},
        "plans": {"L1": l1_plan, "L2": l2_plan},
        "inference_env": {"path": _display_path(env_path),
                          "config_fingerprint": infer_env.get("config_fingerprint"),
                          "limits": infer_env.get("limits")},
        "missing_reasons": missing_reasons,
        "decision": decide(layers, l1_plan),
        "layers": layers,
        "rows": rows,
    }
    out.write_text(json.dumps(report, indent=1, ensure_ascii=False, allow_nan=False) + "\n",
                   encoding="utf-8")
    for layer, s in layers.items():
        print(f"{layer}: n={s['n']} renderable={s['renderable_rate']} f1_all={s['line_f1_all_mean']} "
              f"f1_renderable={s['line_f1_renderable_mean']} dim_numeric_recall={s['dim_numeric_recall_mean']} "
              f"(n={s['dim_numeric_recall_n']}) dim_exact={s['dim_exact_recall_mean']} "
              f"hit_limit={s['hit_token_limit_n']} "
              f"sec p50/p95={s['seconds_median']}/{s['seconds_p95']}")
    print("decision:", json.dumps(report["decision"], ensure_ascii=False))
    print(f"-> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
