#!/usr/bin/env python3
"""h009 (#35): three-arm probe report and frozen verdict rule.

Inputs are the frozen #32/#33 artifacts for the base arm, the two new probe runs
(base-retest and LoRA) scored by the frozen scripts, the training run outputs, and the
frozen chain (prereg + receipt + freeze manifest):

  h009_score.py        -> line F1 / renderable / dimension-text recalls      (--*-scores)
  h009_dim_metrics.py  -> #33 dimension hit rate / value-geometry consistency (--*-dim-scores)
  the generated SVG directories                                              (--*-gen-dir)
  train-out dir        -> adapter/, binding.json, loss_report.json, length_report.json, summary.json
  prereg / receipt / freeze-manifest / config / train receipt / train subset summary

The report re-derives every #33 per-annotation status from the SVGs with the frozen
h009_dim_metrics.score_item_dimensions (cross-checked field-by-field against the frozen
dim-scores rows), derives the verified valid-output set of every arm independently from the
sidecars + env.json (same rules as h009_score), and masks invalid/missing outputs as failures
in BOTH primary metrics. Verdict rule (research/h009-dimensioned-svg/prereg.md):

  integrity  : frozen chain (prereg sha == receipt.file_sha256 and manifest prereg sha;
               manifest script/config/data hashes match the files on disk), valid outputs
               (L1 >= 90/100, L2 >= 18/20) with sidecar-valid sets equal to the score rows,
               base-retest reproduces >= 99% of the 120 #32 outputs by SVG sha256, training
               identity (binding/adapter/config/train.jsonl/snapshot/loss/length/summary),
               env identity (snapshot digest, full plan limits, max_seconds 900, max_tokens
               12288, adapter digest == binding, base-retest adapter null)
  guards (L1): LoRA renderable count >= base renderable count; severe degradation
               (per-item all-sample F1 drop < -0.10) count == 0
  primary (L1): line F1  paired sign test p < 0.05 (wins/losses +-0.005 on 1e-6 integers) and
                mean diff >= 0.03 (exact integer micro-units, no early rounding of the mean)
                consistency  delta = (fail->pass - pass->fail) / n_evaluable > 0 with
                item-cluster bootstrap 95% CI lower bound > 0 (unrounded values)
  verdict    : integrity fails -> uncertain; guards or a primary criterion fail -> refuted;
               both primary criteria pass -> supported

  DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib uv run --no-project --with numpy --with scipy \
      --with pyarrow --with pillow --with cairosvg python -I scripts/h009_probe_report.py \
      --base-retest-scores <probe_scores>/base-retest-scores.json \
      --lora-scores <probe_scores>/lora-scores.json \
      --base-retest-dim-scores <probe_scores>/base-retest-dim.json \
      --lora-dim-scores <probe_scores>/lora-dim.json \
      --base-gen-dir _tmp/h009-exp003-out/out/gen \
      --base-retest-gen-dir <unzip-base-retest>/out/gen \
      --lora-gen-dir <unzip-lora>/out/gen \
      --train-out <downloaded train-out dir> \
      --out docs/experiments/exp006-training-probe/report.json
"""
import argparse
import datetime as dt
import hashlib
import json
import math
import random
import re
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import eval_render  # noqa: E402
import h005_common as h5  # noqa: E402
import h006_ood_score as h6  # noqa: E402
import h009_dim_metrics as dm  # noqa: E402
import h009_probe_freeze as _freeze  # noqa: E402
import h009_score as sc  # noqa: E402

# ---- frozen rule constants (must match research/h009-dimensioned-svg/prereg.md)
SIGN_DELTA_MICRO = 5_000        # win/loss threshold +-0.005 on per-item F1 (1e-6 units)
SEVERE_DROP_MICRO = 100_000     # severe degradation: per-item all-sample F1 drop < -0.10
MIN_MEAN_DIFF_MICRO = 30_000    # mean line F1 gain >= 0.03 (sum of micro diffs >= 30000 * n)
SIGN_ALPHA = 0.05               # one-sided exact sign test
RETEST_MIN_MATCH = 0.99         # base-retest vs #32 frozen outputs, by SVG sha256, of 120
MIN_VALID_L1 = 90               # completeness guards: L1 >= 90/100, L2 >= 18/20
MIN_VALID_L2 = 18
BOOT_REPS = 10000
BOOT_SEED = 42
MAX_SECONDS = 900.0
MAX_TOKENS = 12288
EXP004_SCORES_SHA256 = "3aa05f7d6594beb59694201e627f9ad52fa5da223ce44a6af7d64ec616e43376"
HEX64 = re.compile(r"^[0-9a-f]{64}$")
SCORE_KEYS = ("line_f1", "renderable", "svg_present", "gen_status")
DIM_ROW_KEYS = ("n_dims", "dim_hit", "n_labels", "label_hit", "consistency_applicable",
                "consistency_pass", "consistency_na", "parse_error", "hit_by_kind",
                "consistency_by_kind", "consistency_status")


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def _percentile(sorted_values, q):
    pos = (len(sorted_values) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(sorted_values) - 1)
    frac = pos - lo
    return sorted_values[lo] * (1 - frac) + sorted_values[hi] * frac


def statistics_fmean(xs) -> float:
    xs = list(xs)
    return sum(xs) / len(xs)


def load_items(subset: Path) -> list:
    items_bytes = (subset / "items.jsonl").read_bytes()
    if hashlib.sha256(items_bytes).hexdigest() != sc.FROZEN_ITEMS_SHA256:
        raise SystemExit(f"{subset / 'items.jsonl'} is not the frozen #32 subset")
    return [json.loads(l) for l in items_bytes.decode("utf-8").splitlines() if l.strip()]


def load_scores(path: Path, require_base_sha: bool = False) -> dict:
    raw = path.read_bytes()
    if require_base_sha and hashlib.sha256(raw).hexdigest() != dm.EXP003_SCORES_SHA256:
        raise SystemExit(f"{path}: base scores sha256 is not the frozen exp003 scores")
    rep = json.loads(raw)
    if rep.get("schema") != "h009-scores-v1":
        raise SystemExit(f"{path}: not a h009-scores-v1 report")
    if (rep.get("subset") or {}).get("items_sha256") != sc.FROZEN_ITEMS_SHA256:
        raise SystemExit(f"{path}: scored a different subset")
    return rep


def load_dim_scores(path: Path, require_base_sha: bool = False) -> dict:
    raw = path.read_bytes()
    if require_base_sha and hashlib.sha256(raw).hexdigest() != EXP004_SCORES_SHA256:
        raise SystemExit(f"{path}: base dim scores sha256 is not the frozen exp004 scores")
    rep = json.loads(raw)
    if rep.get("schema") != "h009-dim-metrics-scores-v1":
        raise SystemExit(f"{path}: not a h009-dim-metrics-scores-v1 report")
    if (rep.get("subset") or {}).get("items_sha256") != sc.FROZEN_ITEMS_SHA256:
        raise SystemExit(f"{path}: scored a different subset")
    return rep


def check_score_coverage(rep: dict, expected_layer: dict, label: str) -> tuple:
    """rows must cover every frozen L1/L2 item exactly once, with the right layer; returns
    (rows_by_id, failures)."""
    failures = []
    rows = rep.get("rows")
    if not isinstance(rows, list):
        return {}, [f"{label}: rows is not a list"]
    ids = [r.get("item_id") for r in rows if isinstance(r, dict)]
    if len(ids) != len(rows):
        failures.append(f"{label}: non-dict row")
    if len(ids) != len(set(ids)):
        failures.append(f"{label}: duplicate item_id rows")
    if set(ids) != set(expected_layer):
        missing = sorted(set(expected_layer) - set(ids))[:5]
        extra = sorted(set(ids) - set(expected_layer))[:5]
        failures.append(f"{label}: row set differs from the frozen L1/L2 items "
                        f"(missing {missing}, extra {extra})")
    by_id = {r["item_id"]: r for r in rows if isinstance(r, dict) and "item_id" in r}
    for iid, layer in expected_layer.items():
        r = by_id.get(iid)
        if r is None:
            continue
        if r.get("layer") != layer:
            failures.append(f"{label}: {iid} layer {r.get('layer')} != {layer}")
        for k in SCORE_KEYS:
            if k not in r:
                failures.append(f"{label}: {iid} missing key {k}")
    return by_id, failures


def check_dim_coverage(rep: dict, expected_layer: dict, label: str) -> tuple:
    failures = []
    rows = rep.get("rows")
    if not isinstance(rows, list):
        return {}, [f"{label}: rows is not a list"]
    ids = [r.get("item_id") for r in rows if isinstance(r, dict)]
    if len(ids) != len(rows) or len(ids) != len(set(ids)):
        failures.append(f"{label}: non-dict or duplicate item_id rows")
    if set(ids) != set(expected_layer):
        missing = sorted(set(expected_layer) - set(ids))[:5]
        extra = sorted(set(ids) - set(expected_layer))[:5]
        failures.append(f"{label}: row set differs from the frozen L1/L2 items "
                        f"(missing {missing}, extra {extra})")
    by_id = {r["item_id"]: r for r in rows if isinstance(r, dict) and "item_id" in r}
    for iid, layer in expected_layer.items():
        r = by_id.get(iid)
        if r is None:
            continue
        if r.get("layer") != layer:
            failures.append(f"{label}: {iid} layer {r.get('layer')} != {layer}")
        for k in DIM_ROW_KEYS:
            if k not in r:
                failures.append(f"{label}: {iid} missing key {k}")
    return by_id, failures


def all_rows(rows_by_arm_l1: dict, rows_by_arm_l2: dict, arm: str) -> dict:
    """All score rows of one arm (L1 + L2), keyed by item_id."""
    return {**rows_by_arm_l1.get(arm, {}), **rows_by_arm_l2.get(arm, {})}


def valid_score_ids(score_rows: dict, item_ids: list) -> set:
    """Ids whose score row says the output was present with sidecar status ok."""
    return {iid for iid in item_ids
            if iid in score_rows and score_rows[iid].get("svg_present")
            and score_rows[iid].get("gen_status") == "ok"}


def f1_all(row: dict) -> float:
    return float(row["line_f1"]) if row.get("line_f1") is not None else 0.0


def micro(v) -> int:
    return int(round(float(v) * 1_000_000))


def paired_f1(base_rows: dict, other_rows: dict, item_ids: list,
              boot_reps: int = BOOT_REPS, seed: int = BOOT_SEED) -> dict:
    """Paired line F1 comparison on frozen 6-decimal row values, in exact 1e-6 integers:
    win/loss thresholds +-5000 micro, mean-diff threshold 30000 micro (>= 0.03) on the exact
    integer sum (NOT on a rounded mean). Bootstrap CI is display-only."""
    diffs = [micro(f1_all(other_rows[i])) - micro(f1_all(base_rows[i])) for i in item_ids]
    n = len(diffs)
    wins = sum(d > SIGN_DELTA_MICRO for d in diffs)
    losses = sum(d < -SIGN_DELTA_MICRO for d in diffs)
    p = h5.exact_sign_p(wins, losses)
    sum_micro = sum(diffs)
    mean_diff = sum_micro / (1_000_000 * n)
    rng = random.Random(seed)
    boot = sorted(statistics_fmean(diffs[rng.randrange(n)] / 1_000_000 for _ in range(n))
                  for _ in range(boot_reps))
    return {
        "n": n,
        "base_mean": round(sum(micro(f1_all(base_rows[i])) for i in item_ids) / (1_000_000 * n), 6),
        "other_mean": round(sum(micro(f1_all(other_rows[i])) for i in item_ids) / (1_000_000 * n), 6),
        "mean_diff": round(mean_diff, 6),
        "mean_diff_micro_sum": sum_micro,
        "wins": wins, "losses": losses, "ties": n - wins - losses,
        "sign_p": p,
        "bootstrap_ci95": [round(_percentile(boot, 0.025), 6),
                           round(_percentile(boot, 0.975), 6)],
        "severe_degradation": sum(d < -SEVERE_DROP_MICRO for d in diffs),
        "passes": bool(p < SIGN_ALPHA and sum_micro >= MIN_MEAN_DIFF_MICRO * n),
    }


def recompute_dims(items: list, metas: dict, subset: Path, gen_dir: Path) -> dict:
    """Per-item #33 result (incl. per-annotation cons dict) from the generated SVGs."""
    out = {}
    for it in items:
        target = dm.read_target(subset, it)
        p = gen_dir / f"{it['item_id']}.svg"
        raw = p.read_bytes() if p.is_file() else None
        ev = "" if raw is None else raw.decode("utf-8")
        out[it["item_id"]] = dm.score_item_dimensions(it, metas[it["drawing_id"]], target, ev)
    return out


def cross_check_dims(recomputed: dict, dim_scores: dict, expected_layer: dict,
                     label: str) -> tuple:
    """Recomputed per-item #33 summary fields must equal the frozen dim-scores rows."""
    mismatches = []
    rows = dim_scores.get("rows") or []
    if len(rows) != len(expected_layer) or {r["item_id"] for r in rows} != set(expected_layer):
        mismatches.append({"why": "dim-scores row set differs from the frozen L1/L2 items"})
        return mismatches
    for r in rows:
        rec = recomputed.get(r["item_id"])
        if rec is None:
            mismatches.append({"item_id": r["item_id"], "why": "missing in recomputation"})
            continue
        for k in DIM_ROW_KEYS:
            if r.get(k) != rec.get(k):
                mismatches.append({"item_id": r["item_id"], "field": k,
                                   "dim_scores": r.get(k), "recomputed": rec.get(k)})
    return mismatches


def sidecar_valid_outputs(gen_dir: Path, items_l12: list, env: dict,
                          require_attempts: bool = False):
    """Independent reconstruction of the valid-output set from sidecars + env.json, using the
    same rules as the frozen h009_score (sidecar input hash, status ok, svg sha256).
    Returns (valid_ids set, problems list)."""
    valid, problems = set(), []
    fp = env.get("config_fingerprint")
    if not isinstance(fp, str) or not HEX64.match(fp):
        return set(), ["env config_fingerprint missing or not a 64-hex digest"]
    for it in items_l12:
        iid = it["item_id"]
        p = gen_dir / f"{iid}.json"
        if not p.is_file():
            continue
        try:
            rec = json.loads(p.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError, OSError):
            problems.append(f"{iid}: unreadable sidecar")
            continue
        if not isinstance(rec, dict):
            problems.append(f"{iid}: sidecar is not an object")
            continue
        if rec.get("input_sha256") != it["input_sha256"]:
            problems.append(f"{iid}: sidecar input_sha256 differs from items.jsonl")
            continue
        if fp is not None and rec.get("config_fingerprint") != fp:
            problems.append(f"{iid}: sidecar config_fingerprint differs from env.json")
            continue
        attempts = rec.get("attempts")
        if attempts is None and not require_attempts:
            attempts = 1            # legacy #32 sidecars predate the attempts field
        if not isinstance(attempts, int) or isinstance(attempts, bool) or not (1 <= attempts <= 2):
            problems.append(f"{iid}: attempts {rec.get('attempts')!r} missing or outside the "
                            f"1..2 retry budget")
            continue
        if rec.get("status") != "ok":
            continue
        want = rec.get("svg_sha256")
        svg = gen_dir / f"{iid}.svg"
        if not isinstance(want, str) or not svg.is_file():
            problems.append(f"{iid}: status ok without an SVG")
            continue
        if sha256_file(svg) != want:
            problems.append(f"{iid}: SVG sha256 differs from the sidecar")
            continue
        valid.add(iid)
    return valid, problems


def consistency_transitions(cons_base: dict, cons_other: dict, item_ids: list,
                            valid_base: set | None = None,
                            valid_other: set | None = None):
    """[(item_id, spec_id, base_status, other_status)] over annotations; keys must match.
    Reference-determined `na` must agree in both arms. If a valid-output set is given, an arm's
    invalid/missing outputs are masked as non-na failures (`no_text`) for every non-na spec,
    exactly like the frozen scorer treats missing/unrenderable outputs as 0."""
    out = []
    for iid in item_ids:
        cb = cons_base[iid]["cons"]
        co = cons_other[iid]["cons"]
        if set(cb) != set(co):
            raise SystemExit(f"{iid}: annotation key sets differ between arms")
        vb = True if valid_base is None else iid in valid_base
        vo = True if valid_other is None else iid in valid_other
        for sid in sorted(cb):
            sb, so = cb[sid][0], co[sid][0]
            if sb == "na" or so == "na":
                if sb != so:
                    raise SystemExit(f"{iid}/{sid}: na differs between arms ({sb} vs {so})")
            else:
                if not vb:
                    sb = "no_text"
                if not vo:
                    so = "no_text"
            out.append((iid, sid, sb, so))
    return out


def consistency_stats(transitions: list, seed: int = BOOT_SEED,
                      reps: int = BOOT_REPS) -> dict:
    evals = [t for t in transitions if t[2] != "na"]
    n_eval = len(evals)
    if n_eval == 0:
        raise SystemExit("no evaluable annotations")
    per_item = {}
    for iid, sid, sb, so in evals:
        if sb == "na" or so == "na":
            raise SystemExit(f"{iid}/{sid}: evaluable annotation is na in another arm")
        a, b, n = per_item.get(iid, (0, 0, 0))
        per_item[iid] = (a + int(sb != "pass" and so == "pass"),
                         b + int(sb == "pass" and so != "pass"), n + 1)
    item_ids = sorted(per_item)
    a_sum = sum(per_item[i][0] for i in item_ids)
    b_sum = sum(per_item[i][1] for i in item_ids)
    delta = (a_sum - b_sum) / n_eval
    base_pass = sum(1 for _, _, sb, _ in evals if sb == "pass")
    other_pass = sum(1 for _, _, _, so in evals if so == "pass")
    rng = random.Random(seed)
    boot = []
    for _ in range(reps):
        pick = [item_ids[rng.randrange(len(item_ids))] for _ in range(len(item_ids))]
        da = sum(per_item[i][0] for i in pick)
        db = sum(per_item[i][1] for i in pick)
        dn = sum(per_item[i][2] for i in pick)
        boot.append((da - db) / dn if dn else 0.0)
    boot.sort()
    ci_low, ci_high = _percentile(boot, 0.025), _percentile(boot, 0.975)
    return {
        "n_evaluable": n_eval,
        "n_items_resampled": len(item_ids),
        "percentile_method": "linear interpolation on sorted bootstrap values, pos=(N-1)*q",
        "base_pass": base_pass, "other_pass": other_pass,
        "base_rate": round(base_pass / n_eval, 6), "other_rate": round(other_pass / n_eval, 6),
        "fail_to_pass": a_sum, "pass_to_fail": b_sum,
        "delta": round(delta, 6),
        "bootstrap_ci95": [round(ci_low, 6), round(ci_high, 6)],
        "passes": bool(a_sum > b_sum and ci_low > 0),
    }


def base_retest_match(base_gen: Path, retest_gen: Path, item_ids: list,
                      manifest: dict, valid_retest: set | None = None) -> dict:
    """base-retest output SVG sha256 equals the #32 frozen manifest per item, restricted to
    sidecar-valid outputs (missing, sidecar-invalid or differing counts as NOT matched;
    denominator fixed at all 120 items)."""
    matched, diffs, missing = 0, [], []
    for iid in item_ids:
        want = (manifest.get("svg_sha256") or {}).get(iid)
        p = retest_gen / f"{iid}.svg"
        if valid_retest is not None and iid not in valid_retest:
            missing.append(iid)
            continue
        if not p.is_file():
            missing.append(iid)
            continue
        got = sha256_file(p)
        if got == want:
            matched += 1
        else:
            diffs.append({"item_id": iid, "want": want, "got": got})
    return {"n": len(item_ids), "matched": matched, "not_matched": len(item_ids) - matched,
            "match_rate": round(matched / len(item_ids), 6),
            "diffs": diffs, "missing": missing,
            "ok": bool(matched / len(item_ids) >= RETEST_MIN_MATCH)}


REQUIRED_MANIFEST_KEYS = (
    "schema", "prereg_id", "prereg", "prereg_commit", "code_commit", "receipt",
    "probe_scripts", "frozen_eval_scripts", "config", "length_smoke", "train_subset",
    "eval_subset", "eval_artifacts", "model_snapshot", "reviews",
)
REQUIRED_PROBE_SCRIPTS = tuple(_freeze.PROBE_SCRIPTS)
REQUIRED_EVAL_SCRIPTS = tuple(_freeze.FROZEN_EVAL_SCRIPTS)
REQUIRED_EVAL_ARTIFACTS = ("exp003_scores", "exp004_scores", "exp004_baseline_outputs",
                           "exp003_subset")


def frozen_chain_checks(args, config: dict) -> tuple:
    """prereg -> receipt -> freeze manifest -> files on disk -> data artifacts."""
    failures = []
    info = {}
    try:
        manifest_path = Path(args.freeze_manifest)
        prereg_path = Path(args.prereg)
        receipt_path = Path(args.prereg_receipt)
        config_path = Path(args.config)
        train_summary_path = Path(args.train_subset_summary)
        train_receipt_path = Path(args.train_receipt)
        for p in (manifest_path, prereg_path, receipt_path, config_path, train_summary_path,
                  train_receipt_path):
            if not p.is_file():
                failures.append(f"missing frozen file: {p}")
        if failures:
            return failures, info
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        train_summary = json.loads(train_summary_path.read_text(encoding="utf-8"))
        info = {"manifest": manifest, "receipt": receipt, "train_summary": train_summary}
        prereg_sha = sha256_file(prereg_path)
        if manifest.get("schema") != "h009-probe-freeze-manifest-v1":
            failures.append("freeze manifest schema is wrong")
        for k in REQUIRED_MANIFEST_KEYS:
            if k not in manifest:
                failures.append(f"freeze manifest missing required key {k}")
        for rel in REQUIRED_PROBE_SCRIPTS:
            if rel not in (manifest.get("probe_scripts") or {}):
                failures.append(f"freeze manifest probe_scripts missing {rel}")
        for rel in REQUIRED_EVAL_SCRIPTS:
            if rel not in (manifest.get("frozen_eval_scripts") or {}):
                failures.append(f"freeze manifest frozen_eval_scripts missing {rel}")
        for name in REQUIRED_EVAL_ARTIFACTS:
            if name not in (manifest.get("eval_artifacts") or {}):
                failures.append(f"freeze manifest eval_artifacts missing {name}")
        if (manifest.get("prereg") or {}).get("sha256") != prereg_sha:
            failures.append("freeze manifest prereg sha256 != prereg.md on disk")
        if receipt.get("file_sha256") != prereg_sha:
            failures.append("receipt file_sha256 != prereg.md on disk")
        if (manifest.get("receipt") or {}).get("sha256") != sha256_file(receipt_path):
            failures.append("freeze manifest receipt sha256 != the supplied receipt file")
        if receipt.get("prereg_commit") != manifest.get("prereg_commit"):
            failures.append("receipt prereg_commit != freeze manifest prereg_commit")
        if not str(receipt.get("signed_off_by") or "").strip():
            failures.append("receipt has no signed_off_by")
        if str(receipt.get("prereg_id")) != str(manifest.get("prereg_id")):
            failures.append("receipt prereg_id != freeze manifest prereg_id")
        if (manifest.get("config") or {}).get("sha256") != sha256_file(config_path):
            failures.append("config.json sha256 != freeze manifest")
        if (manifest.get("config") or {}).get("parsed") != config:
            failures.append("parsed config differs from the freeze manifest")
        for section in ("probe_scripts", "frozen_eval_scripts"):
            table = manifest.get(section) or {}
            if not isinstance(table, dict) or not table:
                failures.append(f"freeze manifest {section} is empty")
            for rel, want in table.items():
                if not isinstance(want, str) or not HEX64.match(want):
                    failures.append(f"{section}: {rel} sha256 is not a 64-hex digest")
                    continue
                p = ROOT / rel
                if not p.is_file():
                    failures.append(f"{section}: missing {rel}")
                elif sha256_file(p) != want:
                    failures.append(f"{section}: {rel} sha256 differs from the freeze manifest")
        for name, ent in (manifest.get("eval_artifacts") or {}).items():
            p = ROOT / ent["path"]
            if not p.is_file() or sha256_file(p) != ent["sha256"]:
                failures.append(f"eval artifact {name} sha256 differs from the freeze manifest")
        if sha256_file(args.base_scores) != dm.EXP003_SCORES_SHA256:
            failures.append("base scores sha256 != frozen exp003 scores")
        if sha256_file(args.base_dim_scores) != EXP004_SCORES_SHA256:
            failures.append("base dim scores sha256 != frozen exp004 scores")
        if (manifest.get("eval_subset") or {}).get("items_sha256") != sc.FROZEN_ITEMS_SHA256:
            failures.append("freeze manifest eval_subset items_sha256 != frozen #32 subset")
        if (manifest.get("train_subset") or {}).get("summary", {}).get("sha256") != \
                sha256_file(train_summary_path):
            failures.append("train-subset summary sha256 != freeze manifest")
        if (manifest.get("train_subset") or {}).get("train_bundle_receipt", {}).get("sha256") != \
                sha256_file(train_receipt_path):
            failures.append("train-bundle receipt sha256 != freeze manifest")
        smoke_ent = (manifest.get("length_smoke") or {}).get("smoke_bundle_receipt") or {}
        smoke_path = ROOT / smoke_ent.get("path", "")
        if not smoke_path.is_file() or sha256_file(smoke_path) != smoke_ent.get("sha256"):
            failures.append("length-smoke bundle receipt missing or sha256 != freeze manifest")
        if train_summary["files"]["train_jsonl_sha256"] != \
                (manifest.get("train_subset") or {}).get("train_jsonl_sha256"):
            failures.append("train.jsonl sha256 != freeze manifest")
        if train_summary["files"]["items_sha256"] != \
                (manifest.get("train_subset") or {}).get("items_jsonl_sha256"):
            failures.append("train subset items.jsonl sha256 != freeze manifest")
        for rel, want in (("train_jsonl", train_summary["files"]["train_jsonl_sha256"]),
                          ("train_items", train_summary["files"]["items_sha256"])):
            p = Path(args.train_jsonl if rel == "train_jsonl" else args.train_items)
            if not p.is_file():
                failures.append(f"missing local train artifact: {p}")
            elif sha256_file(p) != want:
                failures.append(f"{rel} sha256 != train-subset summary")
        iso = train_summary.get("isolation") or {}
        if iso.get("train_test_part_id_intersection") != 0:
            failures.append("train subset isolation: part_id intersection != 0")
        if iso.get("test_manifest_sha256") != sha256_file(
                ROOT / "research/h009-dimensioned-svg/draftforge-test-manifest.json"):
            failures.append("train subset isolation: test manifest sha256 differs")
        if not isinstance(iso.get("n_train_part_ids_all"), int) or iso["n_train_part_ids_all"] <= 0:
            failures.append("train subset isolation: n_train_part_ids_all missing")
        cand_sum_path = Path(args.train_items).parent / "candidates_summary.json"
        if not cand_sum_path.is_file() or sha256_file(cand_sum_path) != \
                iso.get("candidates_summary_sha256"):
            failures.append("candidates_summary.json missing or sha256 differs from subset summary")
        if (manifest.get("train_subset") or {}).get("isolation") != iso:
            failures.append("freeze manifest train_subset.isolation != subset summary")
        ls = manifest.get("length_smoke") or {}
        if ls.get("selected_max_seq_len") != config["max_seq_len"]:
            failures.append("freeze manifest selected max_seq_len != config max_seq_len")
        ls_path = ROOT / str(ls.get("path", ""))
        if not ls_path.is_file() or sha256_file(ls_path) != ls.get("sha256"):
            failures.append("length-smoke readings missing or sha256 != freeze manifest")
        snap = manifest.get("model_snapshot") or {}
        snap_dig = snap.get("model_files_sha256")
        if (not isinstance(snap_dig, dict) or len(snap_dig) < 10
                or not all(isinstance(k, str) and isinstance(v, str) and HEX64.match(v)
                           for k, v in snap_dig.items())):
            failures.append("freeze manifest model_snapshot.model_files_sha256 missing/invalid")
            info["model_files_sha256"] = None
        else:
            info["model_files_sha256"] = snap_dig
        if not (isinstance(snap.get("env_file_sha256"), str) and HEX64.match(snap["env_file_sha256"])):
            failures.append("freeze manifest model_snapshot.env_file_sha256 missing/invalid")
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        failures.append(f"frozen chain check error: {type(exc).__name__}: {exc}")
    return failures, info


def adapter_digest(adapter_dir: Path) -> str:
    digest = hashlib.sha256()
    for name in ("adapter_model.safetensors", "adapter_config.json"):
        digest.update(name.encode("utf-8"))
        digest.update((adapter_dir / name).read_bytes())
    return digest.hexdigest()


def training_checks(train_out: Path, binding_path: Path, config: dict, train_receipt: dict,
                    manifest: dict, config_path: Path) -> tuple:
    """Training identity: binding/adapter/config/train.jsonl/loss/length/summary all tied."""
    failures = []
    adapter_dir = train_out / "adapter"
    binding = {}
    try:
        if not train_out.is_dir():
            return ["train-out directory missing"], binding
        for p in (binding_path, adapter_dir / "adapter_model.safetensors",
                  adapter_dir / "adapter_config.json", train_out / "loss_report.json",
                  train_out / "length_report.json", train_out / "summary.json"):
            if not p.is_file():
                failures.append(f"missing training artifact: {p}")
        if failures:
            return failures, binding
        binding = json.loads(binding_path.read_text(encoding="utf-8"))
        if binding.get("schema") != "h009-probe-binding-v1":
            failures.append("binding schema is not h009-probe-binding-v1")
        adapter_sha = adapter_digest(adapter_dir)
        if not HEX64.match(str(binding.get("adapter_sha256") or "")):
            failures.append("binding adapter_sha256 is not a 64-hex digest")
        elif adapter_sha != binding["adapter_sha256"]:
            failures.append("adapter files digest != binding.adapter_sha256")
        cfg_sha = sha256_file(config_path)
        if binding.get("config_sha256") != cfg_sha:
            failures.append("binding config_sha256 != frozen config.json")
        if train_receipt.get("schema") != "h009-train-bundle-v1":
            failures.append("train-bundle receipt schema is not h009-train-bundle-v1")
        if train_receipt.get("config_sha256") != cfg_sha:
            failures.append("train-bundle receipt config_sha256 != frozen config.json")
        if train_receipt.get("train_jsonl_sha256") != binding.get("train_jsonl_sha256"):
            failures.append("binding train_jsonl_sha256 != train-bundle receipt")
        if (manifest.get("train_subset") or {}).get("train_jsonl_sha256") != \
                binding.get("train_jsonl_sha256"):
            failures.append("binding train_jsonl_sha256 != freeze manifest")
        if binding.get("bundle_manifest_sha256") != train_receipt.get("bundle_manifest_sha256"):
            failures.append("binding bundle_manifest_sha256 != train-bundle receipt")
        for k in ("max_seq_len", "lora_r", "lora_alpha", "lora_dropout", "learning_rate",
                  "gradient_accumulation_steps", "per_device_train_batch_size", "epochs",
                  "seed", "max_steps"):
            if binding.get(k) != config.get(k):
                failures.append(f"binding {k}={binding.get(k)!r} != config {config.get(k)!r}")
        if binding.get("global_step") != config["max_steps"]:
            failures.append(f"binding global_step {binding.get('global_step')} != "
                            f"config max_steps {config['max_steps']}")
        if binding.get("routed_expert_target_count") != 0:
            failures.append("binding routed_expert_target_count != 0")
        if not isinstance(binding.get("target_modules"), list) or not binding["target_modules"]:
            failures.append("binding target_modules empty")
        if binding.get("n_samples") != config["n_samples"]:
            failures.append("binding n_samples != config n_samples")
        if not isinstance(binding.get("snapshot_files_sha256"), dict) or \
                not binding["snapshot_files_sha256"]:
            failures.append("binding snapshot_files_sha256 missing")
        if not isinstance(binding.get("versions"), dict) or not binding["versions"]:
            failures.append("binding versions missing")
        if not str(binding.get("gpu") or "").strip():
            failures.append("binding gpu missing")
        loss = json.loads((train_out / "loss_report.json").read_text(encoding="utf-8"))
        if sha256_file(train_out / "loss_report.json") != binding.get("loss_report_sha256"):
            failures.append("loss_report.json sha256 != binding")
        if loss.get("finite") is not True or loss.get("non_finite") is not False:
            failures.append("loss_report is not finite")
        if loss.get("train_error") is not None:
            failures.append(f"training error recorded: {loss.get('train_error')}")
        if loss.get("n_logged_steps") != config["max_steps"]:
            failures.append(f"loss_report n_logged_steps {loss.get('n_logged_steps')} != "
                            f"{config['max_steps']}")
        losses = loss.get("losses")
        if not isinstance(losses, list) or len(losses) != config["max_steps"]:
            failures.append("loss_report.losses does not contain max_steps entries")
        else:
            steps, bad = [], None
            for pair in losses:
                if not (isinstance(pair, (list, tuple)) and len(pair) == 2):
                    bad = "malformed entry"
                    break
                step, val = pair
                if not isinstance(step, int) or isinstance(step, bool):
                    bad = f"step is not an int: {step!r}"
                    break
                if not isinstance(val, (int, float)) or isinstance(val, bool) or \
                        not math.isfinite(val):
                    bad = f"non-finite loss at step {step}"
                    break
                steps.append(step)
            if bad:
                failures.append(f"loss_report.losses: {bad}")
            elif steps != list(range(1, config["max_steps"] + 1)):
                failures.append("loss_report.losses steps are not exactly 1..max_steps")
        length = json.loads((train_out / "length_report.json").read_text(encoding="utf-8"))
        if sha256_file(train_out / "length_report.json") != binding.get("length_report_sha256"):
            failures.append("length_report.json sha256 != binding")
        if length.get("n_overlength") != 0:
            failures.append("length_report has overlength targets")
        if length.get("n") != config["n_samples"] or length.get("max_seq_len") != config["max_seq_len"]:
            failures.append("length_report n / max_seq_len differs from config")
        vals = [length.get(k) for k in ("min", "median", "max")]
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in vals):
            failures.append("length_report min/median/max missing or not numeric")
        else:
            lo, med, hi = vals
            if not (0 < lo <= med <= hi <= config["max_seq_len"]):
                failures.append(f"length_report min/median/max inconsistent or over max_seq_len: {vals}")
        summary = json.loads((train_out / "summary.json").read_text(encoding="utf-8"))
        if summary.get("status") != "finished":
            failures.append(f"training summary status {summary.get('status')!r} != finished")
        if summary.get("global_step") != config["max_steps"]:
            failures.append("training summary global_step != config max_steps")
        if summary.get("attempt_id") != binding.get("attempt_id"):
            failures.append("training summary attempt_id != binding attempt_id")
        if summary.get("adapter_sha256") != binding.get("adapter_sha256"):
            failures.append("training summary adapter_sha256 != binding adapter_sha256")
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        failures.append(f"training check error: {type(exc).__name__}: {exc}")
    return failures, binding


def env_checks(base_gen: Path, retest_gen: Path, lora_gen: Path, binding: dict,
               config: dict, train_out: Path, manifest: dict,
               manifest_model_digest: dict | None) -> tuple:
    checks, failures, envs = {}, [], {}
    for arm, gen in (("base", base_gen), ("base_retest", retest_gen), ("lora", lora_gen)):
        p = gen.parent / "env.json"
        if not p.is_file():
            failures.append(f"{arm}: missing {p}")
            continue
        try:
            env = json.loads(p.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError, OSError):
            failures.append(f"{arm}: unreadable env.json")
            continue
        if not isinstance(env, dict):
            failures.append(f"{arm}: env.json is not an object")
            continue
        envs[arm] = env
    if len(envs) != 3:
        return {"checks": checks, "failures": failures, "ok": False}
    checks["snapshot_digest_present"] = all(
        isinstance(e.get("model_files_sha256"), dict) and len(e["model_files_sha256"]) >= 10
        for e in envs.values())
    if not checks["snapshot_digest_present"]:
        failures.append("env model_files_sha256 missing or empty in an arm")
    digests = {a: json.dumps(e.get("model_files_sha256"), sort_keys=True) for a, e in envs.items()}
    checks["model_snapshot_digest_equal"] = len(set(digests.values())) == 1
    if not checks["model_snapshot_digest_equal"]:
        failures.append("model snapshot digest differs between arms")
    if not isinstance(manifest_model_digest, dict) or not manifest_model_digest:
        checks["snapshot_matches_freeze_manifest"] = False
        failures.append("freeze manifest model snapshot digest missing")
    else:
        checks["snapshot_matches_freeze_manifest"] = (
            envs["base"].get("model_files_sha256") == manifest_model_digest)
        if not checks["snapshot_matches_freeze_manifest"]:
            failures.append("model snapshot digest differs from the freeze manifest")
    checks["snapshot_matches_binding"] = (
        envs["base"].get("model_files_sha256") == binding.get("snapshot_files_sha256"))
    if not checks["snapshot_matches_binding"]:
        failures.append("model snapshot digest != binding snapshot_files_sha256")
    checks["limits_full_plan"] = all(
        isinstance(e.get("limits"), dict) and e["limits"].get("L1") == 0
        and e["limits"].get("L2") == 0 for e in envs.values())
    if not checks["limits_full_plan"]:
        failures.append("env.json limits missing or not exactly {L1:0, L2:0}")
    checks["max_seconds_formal"] = all(e.get("max_seconds") == MAX_SECONDS for e in envs.values())
    if not checks["max_seconds_formal"]:
        failures.append(f"env max_seconds != {MAX_SECONDS}")
    checks["max_tokens_formal"] = all(e.get("max_tokens") == MAX_TOKENS for e in envs.values())
    if not checks["max_tokens_formal"]:
        failures.append(f"env max_tokens != {MAX_TOKENS}")
    checks["base_adapter_is_null"] = envs["base"].get("adapter_sha256") is None
    if not checks["base_adapter_is_null"]:
        failures.append("base env records an adapter")
    checks["retest_adapter_is_null"] = envs["base_retest"].get("adapter_sha256") is None
    if not checks["retest_adapter_is_null"]:
        failures.append("base-retest env records an adapter")
    deploy_want = (manifest.get("frozen_eval_scripts") or {}).get("scripts/deploy_bestofn.py")
    infer_want = (manifest.get("frozen_eval_scripts") or {}).get("scripts/infer_service.py")
    want_ok = all(isinstance(x, str) and HEX64.match(x) for x in (deploy_want, infer_want))
    for arm, e in envs.items():
        dh, ih = e.get("deploy_bestofn_sha256"), e.get("infer_service_sha256")
        checks[f"{arm}_code_shas"] = bool(
            want_ok and isinstance(dh, str) and HEX64.match(dh) and dh == deploy_want
            and isinstance(ih, str) and HEX64.match(ih) and ih == infer_want)
        if not checks[f"{arm}_code_shas"]:
            failures.append(f"{arm}: inference-code sha256 missing or differs from the freeze "
                            f"manifest")
    entry_sha = (manifest.get("probe_scripts") or {}).get("scripts/h009_probe_infer.py")
    entry_want_ok = isinstance(entry_sha, str) and HEX64.match(entry_sha)
    for arm in ("base_retest", "lora"):
        e = envs[arm]
        checks[f"{arm}_entry_sha"] = bool(
            entry_want_ok and e.get("entry_sha256") == entry_sha)
        if not checks[f"{arm}_entry_sha"]:
            failures.append(f"{arm}: env entry_sha256 differs from the frozen h009_probe_infer.py")
        checks[f"{arm}_bundle_manifest_present"] = bool(
            isinstance(e.get("bundle_manifest_sha256"), str)
            and HEX64.match(e["bundle_manifest_sha256"]))
        if not checks[f"{arm}_bundle_manifest_present"]:
            failures.append(f"{arm}: env bundle_manifest_sha256 missing")
    lora_sha = envs["lora"].get("adapter_sha256")
    checks["lora_adapter_matches_binding"] = bool(
        isinstance(lora_sha, str) and HEX64.match(lora_sha)
        and lora_sha == binding.get("adapter_sha256"))
    if not checks["lora_adapter_matches_binding"]:
        failures.append("LoRA env adapter_sha256 is missing or differs from the training binding")
    checks["probe_envs"] = bool(envs["base_retest"].get("probe") is True
                                and envs["lora"].get("probe") is True)
    if not checks["probe_envs"]:
        failures.append("probe env.json missing probe=true")
    checks["env_fingerprints_valid"] = all(
        isinstance(e.get("config_fingerprint"), str) and HEX64.match(e["config_fingerprint"])
        for e in envs.values())
    if not checks["env_fingerprints_valid"]:
        failures.append("env config_fingerprint missing or not a 64-hex digest in an arm")
    adapter_dir = train_out / "adapter"
    try:
        want_files = {n: sha256_file(adapter_dir / n)
                      for n in ("adapter_model.safetensors", "adapter_config.json")}
        checks["lora_adapter_files_match_training"] = (
            envs["lora"].get("adapter_files") == want_files)
        if not checks["lora_adapter_files_match_training"]:
            failures.append("LoRA env adapter_files sha256 differ from the training adapter files")
        checks["retest_adapter_files_null"] = envs["base_retest"].get("adapter_files") is None
        if not checks["retest_adapter_files_null"]:
            failures.append("base-retest env records adapter_files")
    except OSError as exc:
        failures.append(f"cannot read training adapter files: {exc}")
    return {"checks": checks, "failures": failures, "ok": not failures}


def bundle_record_checks(record: dict | None, env: dict, manifest: dict, role: str,
                         expect_adapter) -> list:
    """Verify one arm's packed bundle record against its env.json and the freeze manifest."""
    failures = []
    if not isinstance(record, dict):
        return [f"bundle[{role}]: record missing"]
    bms = record.get("bundle_manifest_sha256")
    if not (isinstance(bms, str) and HEX64.match(bms)):
        failures.append(f"bundle[{role}]: bundle_manifest_sha256 missing/invalid")
    if bms != env.get("bundle_manifest_sha256"):
        failures.append(f"bundle[{role}]: manifest sha256 != env bundle_manifest_sha256")
    if record.get("adapter_sha256") != expect_adapter:
        failures.append(f"bundle[{role}]: adapter_sha256 != expected")
    zs = record.get("zip_sha256")
    if not (isinstance(zs, str) and HEX64.match(zs)):
        failures.append(f"bundle[{role}]: zip_sha256 missing/invalid")
    scripts = record.get("scripts_sha256")
    if not isinstance(scripts, dict) or not scripts:
        failures.append(f"bundle[{role}]: scripts_sha256 empty")
        scripts = {}
    for name, want in scripts.items():
        key = "scripts/" + name
        frozen = (manifest.get("probe_scripts") or {}).get(key) or \
                 (manifest.get("frozen_eval_scripts") or {}).get(key)
        if frozen is None or want != frozen:
            failures.append(f"bundle[{role}]: script {name} sha256 != frozen manifest")
    return failures


def score_env_binding(rep: dict, env: dict, label: str) -> list:
    """scores.<inference_env>.config_fingerprint / limits must equal this arm's env.json and
    both fingerprints must be non-empty 64-hex digests."""
    failures = []
    ie = rep.get("inference_env") or {}
    if not env:
        failures.append(f"scores[{label}]: env.json missing")
        return failures
    a, b = ie.get("config_fingerprint"), env.get("config_fingerprint")
    if not (isinstance(a, str) and HEX64.match(a)) or not (isinstance(b, str) and HEX64.match(b)):
        failures.append(f"scores[{label}]: config_fingerprint missing or not 64-hex "
                        f"(scores={a!r}, env={b!r})")
    elif a != b:
        failures.append(f"scores[{label}]: inference_env.config_fingerprint != env.json")
    if ie.get("limits") != env.get("limits"):
        failures.append(f"scores[{label}]: inference_env.limits != env.json limits")
    return failures


def recompute_line_f1(items_l12: list, subset: Path, gen_dir: Path, valid_ids: set) -> dict:
    """Recompute per-item line F1 / renderable with the frozen scorer from the verified
    valid-output set (invalid outputs -> no SVG -> line_f1 None, counted 0)."""
    out = {}
    for it in items_l12:
        iid = it["item_id"]
        svg = None
        if iid in valid_ids:
            svg = (gen_dir / f"{iid}.svg").read_text(encoding="utf-8")
        target = dm.read_target(subset, it)
        png = (subset / it["image_file"]).read_bytes()
        out[iid] = sc.score_item(svg, target, png, it["crop_wh"], diag={}, diagnostics=False)
    return out


def compare_line_f1(recomputed: dict, score_rows: dict, item_ids: list, label: str) -> list:
    failures = []
    for iid in item_ids:
        a, b = recomputed.get(iid), score_rows.get(iid)
        if a is None or b is None:
            failures.append(f"{label}: {iid} missing from recomputation or scores")
            continue
        if a.get("line_f1") != b.get("line_f1"):
            failures.append(f"{label}: {iid} line_f1 {b.get('line_f1')} != recomputed "
                            f"{a.get('line_f1')}")
        if a.get("renderable") != b.get("renderable"):
            failures.append(f"{label}: {iid} renderable {b.get('renderable')} != recomputed "
                            f"{a.get('renderable')}")
        if a.get("svg_present") != b.get("svg_present"):
            failures.append(f"{label}: {iid} svg_present {b.get('svg_present')} != recomputed "
                            f"{a.get('svg_present')}")
    return failures


def summarize_voron(gen_dir: Path, parts: list, ood_dir: Path, pymupdf_dir: Path,
                    env: dict | None = None) -> dict:
    """OOD descriptive arm (20 Voron pages): zero-filled means over ALL 20 parts for both
    reference modes — pdftotext (h006-comparable) and PyMuPDF — with coverage counts and
    denominators shown. Missing sidecar/SVG counts as a failed item (0), never dropped."""
    rows = []
    fp = (env or {}).get("config_fingerprint")
    for part in parts:
        gp = gen_dir / f"{part}.svg"
        sidecar = gen_dir / f"{part}.json"
        valid, rec = False, {}
        if sidecar.is_file():
            try:
                rec = json.loads(sidecar.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError, OSError):
                rec = {}
        png_path = ood_dir / "png" / f"{part}.png"
        expected_input = sha256_file(png_path) if png_path.is_file() else None
        attempts = rec.get("attempts") if isinstance(rec, dict) else None
        if (isinstance(rec, dict)
                and isinstance(fp, str) and HEX64.match(fp)
                and rec.get("config_fingerprint") == fp
                and rec.get("item_id") == part
                and expected_input is not None and rec.get("input_sha256") == expected_input
                and isinstance(attempts, int) and not isinstance(attempts, bool)
                and 1 <= attempts <= 2
                and rec.get("status") == "ok"
                and isinstance(rec.get("svg_sha256"), str) and gp.is_file()
                and sha256_file(gp) == rec["svg_sha256"]):
            valid = True
        gen = gp.read_text(encoding="utf-8") if valid else ""
        cairo_gt = (ood_dir / "svg" / f"{part}.svg").read_text(encoding="utf-8")
        py_svg = (pymupdf_dir / f"{part}.svg").read_text(encoding="utf-8")
        txt_path = ood_dir / "txt" / f"{part}.txt"
        txt = txt_path.read_text(encoding="utf-8") if txt_path.is_file() else None
        c = eval_render.score_one(gen or None, cairo_gt, 512, 2.0, 200)
        p = eval_render.score_one(gen or None, py_svg, 512, 2.0, 200)
        pieces = h6.gen_text_pieces(py_svg)
        t_pdftotext = h6.text_metrics(gen or "", txt) if txt is not None else {
            "token_recall": None, "numeric_recall": None}
        t_pymupdf = h6.text_metrics(gen or "", " ".join(pieces))
        rows.append({
            "part": part, "sidecar_valid": valid, "svg_present": gp.is_file(),
            "renderable": bool(c["renderable"]),
            "line_f1_cairo": c["line_f1"],
            "line_f1_pymupdf": p["line_f1"],
            "line_f1_pymupdf_geom": sc._geom_f1(gen, py_svg) if valid else None,
            "token_recall_pdftotext": t_pdftotext["token_recall"],
            "numeric_recall_pdftotext": t_pdftotext["numeric_recall"],
            "token_recall_pymupdf": t_pymupdf["token_recall"],
            "numeric_recall_pymupdf": t_pymupdf["numeric_recall"],
            "exact_text_recall_pymupdf": (sc.exact_text_recall(gen, pieces)
                                          if valid else None),
        })

    def mean_all(key):
        return round(sum((r[key] if r[key] is not None else 0.0) for r in rows) / len(rows), 6)

    def n_valid(key):
        return sum(1 for r in rows if r[key] is not None)

    cols = ("line_f1_cairo", "line_f1_pymupdf", "line_f1_pymupdf_geom",
            "token_recall_pdftotext", "numeric_recall_pdftotext",
            "token_recall_pymupdf", "numeric_recall_pymupdf", "exact_text_recall_pymupdf")
    summary = {
        "n": len(rows), "denominator": len(rows),
        "n_sidecar_valid": sum(1 for r in rows if r["sidecar_valid"]),
        "n_svg_present": sum(1 for r in rows if r["svg_present"]),
        "renderable_rate": round(sum(r["renderable"] for r in rows) / len(rows), 6),
    }
    for k in cols:
        summary[f"{k}_mean_all20"] = mean_all(k)
        summary[f"{k}_n_valid"] = n_valid(k)
    return {**summary, "rows": rows}


def decide(integrity_ok: bool, guard_ok: bool, p1_pass: bool, p2_pass: bool) -> tuple:
    if not integrity_ok:
        return "uncertain", ["integrity check failed"]
    reasons = []
    if not guard_ok:
        reasons.append("guard failed")
    if not p1_pass:
        reasons.append("line F1 primary criterion not met")
    if not p2_pass:
        reasons.append("consistency primary criterion not met")
    if not reasons:
        return "supported", ["integrity, guards and both primary criteria passed"]
    return "refuted", reasons


def frozen_rule_constants() -> dict:
    return {"sign_delta_micro": SIGN_DELTA_MICRO, "severe_drop_micro": SEVERE_DROP_MICRO,
            "min_mean_diff_micro": MIN_MEAN_DIFF_MICRO, "sign_alpha": SIGN_ALPHA,
            "retest_min_match": RETEST_MIN_MATCH, "min_valid_l1": MIN_VALID_L1,
            "min_valid_l2": MIN_VALID_L2, "boot_reps": BOOT_REPS, "boot_seed": BOOT_SEED,
            "max_seconds": MAX_SECONDS, "max_tokens": MAX_TOKENS}


def build_report(args) -> dict:
    subset = Path(args.subset)
    items = load_items(subset)
    expected_layer = {it["item_id"]: it["layer"] for it in items if it["layer"] in ("L1", "L2")}
    items_l12 = [it for it in items if it["layer"] in ("L1", "L2")]
    l1_ids = [it["item_id"] for it in items_l12 if it["layer"] == "L1"]
    l2_ids = [it["item_id"] for it in items_l12 if it["layer"] == "L2"]
    metas = dm.load_metas(args.data, args.manifest, items_l12)
    config = json.loads(Path(args.config).read_text(encoding="utf-8"))

    integrity_failures = []
    chain_failures, chain_info = frozen_chain_checks(args, config)
    integrity_failures += chain_failures
    manifest = chain_info.get("manifest") or {}
    train_summary = chain_info.get("train_summary") or {}
    model_digest = chain_info.get("model_files_sha256")

    train_out = Path(args.train_out)
    binding_path = Path(args.binding) if args.binding else (train_out / "adapter" / "binding.json")
    train_receipt = json.loads(Path(args.train_receipt).read_text(encoding="utf-8"))
    train_failures, binding = training_checks(
        train_out, binding_path, config, train_receipt, manifest, Path(args.config))
    integrity_failures += train_failures

    base_sc = load_scores(Path(args.base_scores), require_base_sha=True)
    retest_sc = load_scores(Path(args.base_retest_scores))
    lora_sc = load_scores(Path(args.lora_scores))
    base_dm = load_dim_scores(Path(args.base_dim_scores), require_base_sha=True)
    retest_dm = load_dim_scores(Path(args.base_retest_dim_scores))
    lora_dm = load_dim_scores(Path(args.lora_dim_scores))
    rows, rows_l2 = {}, {}
    for label, rep in (("base", base_sc), ("base_retest", retest_sc), ("lora", lora_sc)):
        by_id, fails = check_score_coverage(rep, expected_layer, f"scores[{label}]")
        integrity_failures += fails
        rows[label] = {i: by_id[i] for i in l1_ids if i in by_id}
        rows_l2[label] = {i: by_id[i] for i in l2_ids if i in by_id}
    for label, rep in (("base", base_dm), ("base_retest", retest_dm), ("lora", lora_dm)):
        by_id, fails = check_dim_coverage(rep, expected_layer, f"dim_scores[{label}]")
        integrity_failures += fails

    base_gen, retest_gen, lora_gen = (Path(args.base_gen_dir), Path(args.base_retest_gen_dir),
                                      Path(args.lora_gen_dir))
    manifest_out = dm.verify_baseline_output_manifest(
        Path(args.base_output_manifest).read_bytes())
    for iid in l1_ids + l2_ids:
        raw = (base_gen / f"{iid}.svg").read_bytes() if (base_gen / f"{iid}.svg").is_file() else None
        dm.verify_baseline_output(iid, raw, manifest_out)

    # ---- env + independent sidecar valid-output sets
    envs = {}
    for arm, gen in (("base", base_gen), ("base_retest", retest_gen), ("lora", lora_gen)):
        ep = gen.parent / "env.json"
        envs[arm] = (json.loads(ep.read_text(encoding="utf-8")) if ep.is_file() else {})
    env_res = env_checks(base_gen, retest_gen, lora_gen, binding, config, train_out,
                         manifest, model_digest)
    integrity_failures += env_res["failures"]
    probe_bundles = {}
    try:
        probe_bundles = json.loads(Path(args.probe_bundles).read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        integrity_failures.append(f"probe-bundles record unreadable: {exc}")
    if not isinstance(probe_bundles, dict):
        probe_bundles = {}
    for role, expect_adapter in (("base_retest", None),
                                 ("lora", binding.get("adapter_sha256"))):
        integrity_failures += bundle_record_checks(
            probe_bundles.get(role), envs.get(role) or {}, manifest, role, expect_adapter)
    br0 = (probe_bundles.get("base_retest") or {}).get("packed_items_sha256")
    br1 = (probe_bundles.get("lora") or {}).get("packed_items_sha256")
    if not br0 or br0 != br1:
        integrity_failures.append("bundle base_retest / lora packed_items_sha256 differ")
    valid_ids, sidecar_problems = {}, {}
    for arm, gen in (("base", base_gen), ("base_retest", retest_gen), ("lora", lora_gen)):
        v, probs = sidecar_valid_outputs(gen, items_l12, envs[arm],
                                         require_attempts=(arm != "base"))
        valid_ids[arm] = v
        sidecar_problems[arm] = probs
        integrity_failures += [f"sidecar[{arm}]: {p}" for p in probs[:10]]
        arm_rows = all_rows(rows, rows_l2, arm)
        score_valid = valid_score_ids(arm_rows, l1_ids + l2_ids)
        if score_valid != v:
            integrity_failures.append(
                f"sidecar[{arm}]: valid set differs from the score rows "
                f"({len(v)} vs {len(score_valid)})")

    for arm, rep in (("base", base_sc), ("base_retest", retest_sc), ("lora", lora_sc)):
        integrity_failures += score_env_binding(rep, envs[arm], arm)

    # ---- recompute #33 from the SVGs and cross-check the frozen dim-scores rows
    xcheck = {}
    recs = {}
    for arm, gen in (("base", base_gen), ("base_retest", retest_gen), ("lora", lora_gen)):
        try:
            rec = recompute_dims(items_l12, metas, subset, gen)
            recs[arm] = rec
            mismatches = cross_check_dims(rec, {"base": base_dm, "base_retest": retest_dm,
                                                "lora": lora_dm}[arm], expected_layer, arm)
            xcheck[arm] = {"n_items": len(rec), "mismatches": mismatches[:5],
                           "all_fields_match": not mismatches}
            if mismatches:
                integrity_failures.append(f"dim recompute[{arm}] disagrees with dim-scores: "
                                          f"{mismatches[:3]}")
        except (SystemExit, Exception) as exc:  # noqa: BLE001
            recs[arm] = None
            xcheck[arm] = {"error": f"{type(exc).__name__}: {exc}"}
            integrity_failures.append(f"dim recompute[{arm}] failed: {exc}")

    # ---- recompute line F1 for the two probe arms and bind the scores rows to the gen dirs
    line_f1_xcheck = {}
    for arm, gen in (("base_retest", retest_gen), ("lora", lora_gen)):
        try:
            rec_f1 = recompute_line_f1(items_l12, subset, gen, valid_ids[arm])
            mism = compare_line_f1(rec_f1, {**rows[arm], **rows_l2[arm]}, l1_ids + l2_ids, arm)
            line_f1_xcheck[arm] = {"n_items": len(rec_f1), "mismatches": mism[:5],
                                   "all_fields_match": not mism}
            if mism:
                integrity_failures.append(f"line_f1 recompute[{arm}] disagrees with scores: "
                                          f"{mism[:3]}")
        except (SystemExit, Exception) as exc:  # noqa: BLE001
            line_f1_xcheck[arm] = {"error": f"{type(exc).__name__}: {exc}"}
            integrity_failures.append(f"line_f1 recompute[{arm}] failed: {exc}")

    # ---- integrity: valid output counts + base-retest reproduction
    valid_l1 = {a: len(valid_score_ids(all_rows(rows, rows_l2, a), l1_ids))
                for a in ("base", "base_retest", "lora")}
    valid_l2 = {a: len(valid_score_ids(all_rows(rows, rows_l2, a), l2_ids))
                for a in ("base", "base_retest", "lora")}
    if min(valid_l1.values()) < MIN_VALID_L1:
        integrity_failures.append(f"L1 valid outputs below {MIN_VALID_L1}: {valid_l1}")
    if min(valid_l2.values()) < MIN_VALID_L2:
        integrity_failures.append(f"L2 valid outputs below {MIN_VALID_L2}: {valid_l2}")
    retest_match = base_retest_match(base_gen, retest_gen, l1_ids + l2_ids, manifest_out,
                                     valid_retest=valid_ids["base_retest"])
    if not retest_match["ok"]:
        integrity_failures.append(f"base-retest match rate {retest_match['match_rate']} < "
                                  f"{RETEST_MIN_MATCH}")
    integrity_ok = not integrity_failures

    # ---- primary criteria on L1 (LoRA vs base), validity-gated consistently
    primary = {"line_f1": None, "consistency": None, "both_pass": False}
    guards = {"ok": False, "failures": ["not computed"]}
    if all(recs[a] is not None for a in ("base", "base_retest", "lora")) and \
            all(set(rows[a]) == set(l1_ids) for a in rows):
        p1 = paired_f1(rows["base"], rows["lora"], l1_ids)
        trans = consistency_transitions(recs["base"], recs["lora"], l1_ids,
                                        valid_base=valid_ids["base"], valid_other=valid_ids["lora"])
        p2 = consistency_stats(trans)
        p2["base_rate_reported"] = base_dm["layers"]["L1"]["consistency_rate"]
        p2["lora_rate_reported"] = lora_dm["layers"]["L1"]["consistency_rate"]
        p1_retest = paired_f1(rows["base_retest"], rows["lora"], l1_ids)
        trans_retest = consistency_transitions(recs["base_retest"], recs["lora"], l1_ids,
                                               valid_base=valid_ids["base_retest"],
                                               valid_other=valid_ids["lora"])
        p2_retest = consistency_stats(trans_retest)
        primary = {"line_f1": p1, "consistency": p2, "both_pass": p1["passes"] and p2["passes"]}
        base_renderable = sum(1 for i in l1_ids if rows["base"][i]["renderable"])
        lora_renderable = sum(1 for i in l1_ids if rows["lora"][i]["renderable"])
        retest_renderable = sum(1 for i in l1_ids if rows["base_retest"][i]["renderable"])
        renderable_ok = lora_renderable >= base_renderable
        severe_ok = p1["severe_degradation"] == 0
        guard_failures = []
        if not renderable_ok:
            guard_failures.append(f"renderable {lora_renderable} < base {base_renderable}")
        if not severe_ok:
            guard_failures.append(f"severe degradation count {p1['severe_degradation']} != 0")
        guards = {
            "ok": renderable_ok and severe_ok,
            "renderable": {"base": base_renderable, "base_retest": retest_renderable,
                           "lora": lora_renderable, "ok": renderable_ok},
            "severe_degradation": {"count": p1["severe_degradation"], "ok": severe_ok,
                                   "threshold_micro": -SEVERE_DROP_MICRO},
            "failures": guard_failures,
        }
        sensitivity = {"line_f1": p1_retest, "consistency": p2_retest}
        diffs = sorted(((micro(f1_all(rows["lora"][i])) - micro(f1_all(rows["base"][i])), i)
                        for i in l1_ids))
        tail = {
            "L1": {
                "p10_line_f1_all": {"base": base_sc["layers"]["L1"]["line_f1_all_p10"],
                                    "base_retest": retest_sc["layers"]["L1"]["line_f1_all_p10"],
                                    "lora": lora_sc["layers"]["L1"]["line_f1_all_p10"]},
                "worst3_lora_minus_base": [{"item_id": i, "diff": round(d / 1_000_000, 6)}
                                           for d, i in diffs[:3]],
                "unrenderable": {
                    "base": sorted(i for i in l1_ids if not rows["base"][i]["renderable"]),
                    "base_retest": sorted(i for i in l1_ids
                                          if not rows["base_retest"][i]["renderable"]),
                    "lora": sorted(i for i in l1_ids if not rows["lora"][i]["renderable"]),
                },
                "n_drop_gt_0.05": sum(1 for d, _ in diffs if d < -50_000),
                "n_drop_gt_0.10": sum(1 for d, _ in diffs if d < -100_000),
            }
        }
        l2_desc = None
        try:
            l2_desc = {
                "paired_line_f1_lora_vs_base": paired_f1(rows_l2["base"], rows_l2["lora"], l2_ids),
                "consistency_lora_vs_base": consistency_stats(
                    consistency_transitions(recs["base"], recs["lora"], l2_ids,
                                            valid_base=valid_ids["base"],
                                            valid_other=valid_ids["lora"])),
            }
        except (Exception, SystemExit) as exc:  # noqa: BLE001
            l2_desc = {"error": f"{type(exc).__name__}: {exc}"}
    else:
        sensitivity, tail, l2_desc = None, None, {"error": "primary not computed"}
    verdict, reasons = decide(integrity_ok, guards["ok"], bool((primary["line_f1"] or {}).get("passes")),
                              bool((primary["consistency"] or {}).get("passes")))

    arms = {}
    for layer in ("L1", "L2"):
        arms[layer] = {
            "base": {"h009_score": base_sc["layers"].get(layer),
                     "dim": base_dm["layers"].get(layer)},
            "base_retest": {"h009_score": retest_sc["layers"].get(layer),
                            "dim": retest_dm["layers"].get(layer)},
            "lora": {"h009_score": lora_sc["layers"].get(layer),
                     "dim": lora_dm["layers"].get(layer)},
        }

    # ---- Voron OOD descriptive arm (never blocks the report)
    voron = None
    if args.voron_base_gen_dir and args.voron_lora_gen_dir:
        try:
            ood_dir, py_dir = Path(args.ood_dir), Path(args.pymupdf_dir)
            ood_manifest = ROOT / "research/h006-vector-eval/ood-manifest.json"
            parts = sorted(p["part_id"] for p in json.loads(
                ood_manifest.read_text(encoding="utf-8")).get("parts", []))
            if len(parts) != 20:
                raise SystemExit(f"ood-manifest part_ids != 20: {len(parts)}")
            png_parts = sorted(p.stem for p in (ood_dir / "png").glob("*.png"))
            if png_parts != parts:
                raise SystemExit("Voron PNG inputs do not match the ood-manifest part_ids")
            vbase_dir = Path(args.voron_base_gen_dir).resolve()
            vlora_dir = Path(args.voron_lora_gen_dir).resolve()
            venv = {}
            for arm, gd in (("base_retest", vbase_dir), ("lora", vlora_dir)):
                ep = gd.parent / "env.json"
                venv[arm] = (json.loads(ep.read_text(encoding="utf-8"))
                             if ep.is_file() else {})
            von_fail = []
            if vbase_dir == vlora_dir:
                von_fail.append("voron base-retest and lora point at the same gen dir")
            if venv["base_retest"].get("adapter_sha256") is not None:
                von_fail.append("voron base-retest env records an adapter")
            if not (isinstance(binding.get("adapter_sha256"), str)
                    and venv["lora"].get("adapter_sha256") == binding.get("adapter_sha256")):
                von_fail.append("voron lora adapter_sha256 != training binding")
            von_digests = [venv[a].get("model_files_sha256") for a in ("base_retest", "lora")]
            if not all(isinstance(d, dict) and len(d) >= 10 for d in von_digests) or \
                    not (von_digests[0] == von_digests[1] == envs["base"].get("model_files_sha256")):
                von_fail.append("voron snapshot digest missing or differs from the main arms")
            for a in ("base_retest", "lora"):
                if not (isinstance(venv[a].get("config_fingerprint"), str)
                        and HEX64.match(venv[a]["config_fingerprint"])):
                    von_fail.append(f"voron {a} env config_fingerprint missing/invalid")
            if von_fail:
                voron = {"error": "; ".join(von_fail), "checks": {"ok": False}}
            else:
                vbase = summarize_voron(vbase_dir, parts, ood_dir, py_dir,
                                        venv["base_retest"])
                vlora = summarize_voron(vlora_dir, parts, ood_dir, py_dir, venv["lora"])
                h006 = None
                h6p = Path(args.h006_report)
                if h6p.is_file():
                    h006 = json.loads(h6p.read_text(encoding="utf-8")).get("summary")
                von_bundle_fail = []
                for role, arm_key, expect_adapter in (
                        ("voron_base_retest", "base_retest", None),
                        ("voron_lora", "lora", binding.get("adapter_sha256"))):
                    von_bundle_fail += bundle_record_checks(
                        (probe_bundles or {}).get(role), venv[arm_key], manifest, role,
                        expect_adapter)
                if von_bundle_fail:
                    raise SystemExit("; ".join(von_bundle_fail[:3]))
                von_checks = {
                    "ok": True,
                    "n_parts": len(parts),
                    "part_ids_match_manifest": True,
                    "base_retest_adapter_null": True,
                    "lora_adapter_matches_binding": True,
                    "snapshot_digest_equal": True,
                    "base_retest_sidecar_valid": vbase["n_sidecar_valid"],
                    "lora_sidecar_valid": vlora["n_sidecar_valid"],
                }
                voron = {"n_parts": len(parts), "base_retest": vbase, "lora": vlora,
                         "h006_vllm_base_reference": h006, "checks": von_checks,
                         "note": "OOD descriptive arm only — not part of the verdict; "
                                 "base_retest and lora use the same ModelScope HF path; both "
                                 "reference modes (pdftotext h006-comparable + PyMuPDF) shown "
                                 "with all-20 zero-filled means and coverage counts"}
        except (Exception, SystemExit) as exc:  # noqa: BLE001
            voron = {"error": f"{type(exc).__name__}: {exc}", "checks": {"ok": False}}

    inputs = {}
    for k, p in (("base_scores", args.base_scores), ("base_retest_scores", args.base_retest_scores),
                 ("lora_scores", args.lora_scores), ("base_dim_scores", args.base_dim_scores),
                 ("base_retest_dim_scores", args.base_retest_dim_scores),
                 ("lora_dim_scores", args.lora_dim_scores), ("config", args.config),
                 ("train_receipt", args.train_receipt),
                 ("train_subset_summary", args.train_subset_summary),
                 ("freeze_manifest", args.freeze_manifest), ("prereg", args.prereg),
                 ("prereg_receipt", args.prereg_receipt)):
        try:
            inputs[k] = {"path": str(Path(p)), "sha256": sha256_file(p)}
        except OSError:
            inputs[k] = {"path": str(Path(p)), "sha256": None}
    return {
        "schema": "h009-probe-report-v1",
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "frozen_rule": frozen_rule_constants(),
        "inputs_sha256": inputs,
        "integrity": {
            "ok": integrity_ok, "failures": integrity_failures,
            "valid_outputs_L1": valid_l1, "valid_outputs_L2": valid_l2,
            "base_retest_match": retest_match,
            "sidecar_problems": {a: p[:10] for a, p in sidecar_problems.items()},
            "env_checks": env_res,
            "training_failures": train_failures,
            "chain_failures": chain_failures,
            "dim_scores_cross_check": xcheck,
            "line_f1_recompute": line_f1_xcheck,
        },
        "guards": guards,
        "primary": primary,
        "verdict": verdict,
        "verdict_reasons": reasons,
        "sensitivity_vs_base_retest": sensitivity,
        "arms": arms,
        "L2_descriptive": l2_desc,
        "tail": tail,
        "voron": voron,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--subset", default=str(ROOT / "data/draftforge-subset"))
    ap.add_argument("--data", default=str(ROOT / "data/draftforge"))
    ap.add_argument("--manifest", default=str(ROOT / "research/h009-dimensioned-svg/draftforge-test-manifest.json"))
    ap.add_argument("--base-scores", default=str(ROOT / "docs/experiments/exp003-dimensioned-baseline/scores.json"))
    ap.add_argument("--base-retest-scores", required=True)
    ap.add_argument("--lora-scores", required=True)
    ap.add_argument("--base-dim-scores", default=str(ROOT / "docs/experiments/exp004-dimension-metrics/scores.json"))
    ap.add_argument("--base-retest-dim-scores", required=True)
    ap.add_argument("--lora-dim-scores", required=True)
    ap.add_argument("--base-gen-dir", required=True)
    ap.add_argument("--base-retest-gen-dir", required=True)
    ap.add_argument("--lora-gen-dir", required=True)
    ap.add_argument("--base-output-manifest",
                    default=str(ROOT / "docs/experiments/exp004-dimension-metrics/baseline-outputs.json"))
    ap.add_argument("--config", default=str(ROOT / "docs/experiments/exp006-training-probe/config.json"))
    ap.add_argument("--train-receipt", default=str(ROOT / "docs/experiments/exp006-training-probe/train-bundle.json"))
    ap.add_argument("--train-subset-summary",
                    default=str(ROOT / "docs/experiments/exp006-training-probe/train-subset.json"))
    ap.add_argument("--train-jsonl", default=str(ROOT / "data/draftforge-train-subset/train.jsonl"))
    ap.add_argument("--train-items", default=str(ROOT / "data/draftforge-train-subset/items.jsonl"))
    ap.add_argument("--freeze-manifest",
                    default=str(ROOT / "research/h009-dimensioned-svg/freeze-manifest.json"))
    ap.add_argument("--prereg", default=str(ROOT / "research/h009-dimensioned-svg/prereg.md"))
    ap.add_argument("--prereg-receipt",
                    default=str(ROOT / "research/h009-dimensioned-svg/prereg.receipt.json"))
    ap.add_argument("--train-out", required=True,
                    help="downloaded training output dir (adapter/, loss_report.json, "
                         "length_report.json, summary.json)")
    ap.add_argument("--binding", default=None, help="default: <train-out>/adapter/binding.json")
    ap.add_argument("--probe-bundles",
                    default=str(ROOT / "docs/experiments/exp006-training-probe/probe-bundles.json"),
                    help="packed probe bundle records (bundle_manifest_sha256, zip sha, "
                         "scripts sha, adapter sha) per arm")
    ap.add_argument("--voron-base-gen-dir", default=None)
    ap.add_argument("--voron-lora-gen-dir", default=None)
    ap.add_argument("--ood-dir", default=str(ROOT / "_tmp/20261209-issue18/ood"))
    ap.add_argument("--pymupdf-dir", default=str(ROOT / "_tmp/20261219-exp002/real"))
    ap.add_argument("--h006-report", default=str(ROOT / "runs/h006/ood_report.json"))
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    try:
        report = build_report(args)
    except (Exception, SystemExit) as exc:  # noqa: BLE001 — always emit a tri-state product
        msg = f"{type(exc).__name__}: {exc}"
        report = {
            "schema": "h009-probe-report-v1",
            "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "frozen_rule": frozen_rule_constants(),
            "integrity": {"ok": False, "failures": [f"report pipeline error: {msg}"]},
            "guards": {"ok": False, "failures": ["not computed"]},
            "primary": {"line_f1": None, "consistency": None, "both_pass": False},
            "verdict": "uncertain",
            "verdict_reasons": ["integrity check failed", f"pipeline error: {msg}"],
            "error": msg,
        }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        text = json.dumps(report, indent=1, ensure_ascii=False, allow_nan=False) + "\n"
    except (TypeError, ValueError) as exc:
        report = {"schema": "h009-probe-report-v1", "verdict": "uncertain",
                  "verdict_reasons": ["integrity check failed",
                                      f"serialization error: {type(exc).__name__}: {exc}"],
                  "integrity": {"ok": False,
                                "failures": [f"serialization error: {type(exc).__name__}: {exc}"]},
                  "guards": {"ok": False, "failures": ["not computed"]},
                  "primary": {"line_f1": None, "consistency": None, "both_pass": False}}
        text = json.dumps(report, indent=1, ensure_ascii=False, allow_nan=False) + "\n"
    out.write_text(text, encoding="utf-8")
    summary = {"verdict": report.get("verdict"),
               "reasons": report.get("verdict_reasons"),
               "integrity_ok": (report.get("integrity") or {}).get("ok"),
               "guards_ok": (report.get("guards") or {}).get("ok")}
    for k in ("line_f1", "consistency"):
        prim = (report.get("primary") or {}).get(k)
        if prim:
            summary[k] = {kk: prim.get(kk) for kk in
                          ("base_mean", "other_mean", "mean_diff", "wins", "losses",
                           "sign_p", "bootstrap_ci95", "passes", "base_rate", "other_rate",
                           "delta", "fail_to_pass", "pass_to_fail") if kk in prim}
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    print(f"-> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
