#!/usr/bin/env python3
"""h009 (#35): three-arm probe report and frozen verdict rule.

Inputs are the frozen #32/#33 artifacts for the base arm and the two new probe runs
(base-retest and LoRA), all scored by the frozen scripts:
  h009_score.py        -> line F1 / renderable / dimension-text recalls   (--*-scores)
  h009_dim_metrics.py  -> #33 dimension hit rate / value-geometry consistency (--*-dim-scores)
  the generated SVG directories                                            (--*-gen-dir)
The report re-derives every #33 per-annotation status from the SVGs with the frozen
h009_dim_metrics.score_item_dimensions (so paired transitions are annotation-level and
cross-checked against the frozen dim-scores rows), then applies the prereg rule:

  integrity  : frozen hashes, valid outputs (L1 >= 90/100, L2 >= 18/20), base-retest
               reproduces the #32 frozen outputs by SVG sha256 (>= 99% of 120 items),
               env/adapter identity
  guards (L1): LoRA renderable count >= base renderable count; severe degradation
               (per-item all-sample F1 drop < -0.10) count == 0
  primary (L1): line F1  paired sign test p < 0.05 (wins/losses +-0.005) and mean diff >= 0.03
                consistency  delta = (fail->pass - pass->fail) / n_evaluable > 0 with
                item-cluster bootstrap 95% CI lower bound > 0
  verdict    : integrity fails -> uncertain; guards or a primary criterion fail -> refuted;
               both primary criteria pass -> supported

  DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib uv run --no-project --with numpy --with scipy \
      --with pyarrow --with pillow --with cairosvg python -I scripts/h009_probe_report.py \
      --base-scores docs/experiments/exp003-dimensioned-baseline/scores.json \
      --base-retest-scores <probe_scores>/base-retest-scores.json \
      --lora-scores <probe_scores>/lora-scores.json \
      --base-dim-scores docs/experiments/exp004-dimension-metrics/scores.json \
      --base-retest-dim-scores <probe_scores>/base-retest-dim.json \
      --lora-dim-scores <probe_scores>/lora-dim.json \
      --base-gen-dir _tmp/h009-exp003-out/out/gen \
      --base-retest-gen-dir <unzip-base-retest>/out/gen \
      --lora-gen-dir <unzip-lora>/out/gen \
      --binding <train-out>/adapter/binding.json \
      --train-receipt <train-out>/receipt.json \
      --out docs/experiments/exp006-training-probe/report.json
"""
import argparse
import datetime as dt
import hashlib
import json
import math
import random
import sys
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import eval_render  # noqa: E402
import h005_common as h5  # noqa: E402
import h006_ood_score as h6  # noqa: E402
import h009_dim_metrics as dm  # noqa: E402
import h009_score as sc  # noqa: E402

# ---- frozen rule constants (must match research/h009-dimensioned-svg/prereg.md)
SIGN_DELTA = 0.005          # win/loss threshold on per-item line F1 difference
SEVERE_DROP = 0.10          # severe degradation: per-item all-sample F1 drop below -0.10
MIN_MEAN_DIFF_F1 = 0.03     # minimum mean line F1 gain for "supported"
SIGN_ALPHA = 0.05           # one-sided exact sign test
RETEST_MIN_MATCH = 0.99     # base-retest vs #32 frozen outputs, by SVG sha256 (of 120 items)
MIN_VALID_L1 = 90           # completeness guards: L1 >= 90/100, L2 >= 18/20
MIN_VALID_L2 = 18
BOOT_REPS = 10000
BOOT_SEED = 42
EXP004_SCORES_SHA256 = "3aa05f7d6594beb59694201e627f9ad52fa5da223ce44a6af7d64ec616e43376"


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


def rows_by_id(rep: dict, layer: str) -> dict:
    return {r["item_id"]: r for r in rep["rows"] if r["layer"] == layer}


def valid_count(rows: dict) -> int:
    return sum(1 for r in rows.values() if r.get("svg_present") and r.get("gen_status") == "ok")


def f1_all(row: dict) -> float:
    return float(row["line_f1"]) if row.get("line_f1") is not None else 0.0


def paired_f1(base_rows: dict, other_rows: dict, item_ids: list) -> dict:
    diffs = [f1_all(other_rows[i]) - f1_all(base_rows[i]) for i in item_ids]
    n = len(diffs)
    eps = 1e-12
    wins = sum(d > SIGN_DELTA + eps for d in diffs)
    losses = sum(d < -SIGN_DELTA - eps for d in diffs)
    p = h5.exact_sign_p(wins, losses)
    rng = random.Random(BOOT_SEED)
    boot = sorted(statistics_fmean(diffs[rng.randrange(n)] for _ in range(n))
                  for _ in range(BOOT_REPS))
    mean_diff = sum(diffs) / n
    mean_diff_r = round(mean_diff, 6)
    return {
        "n": n, "base_mean": round(sum(f1_all(base_rows[i]) for i in item_ids) / n, 6),
        "other_mean": round(sum(f1_all(other_rows[i]) for i in item_ids) / n, 6),
        "mean_diff": mean_diff_r,
        "wins": wins, "losses": losses, "ties": n - wins - losses,
        "sign_p": p, "bootstrap_ci95": [round(_percentile(boot, 0.025), 6),
                                        round(_percentile(boot, 0.975), 6)],
        "severe_degradation": sum(d < -SEVERE_DROP - eps for d in diffs),
        "passes": bool(p < SIGN_ALPHA and mean_diff_r >= MIN_MEAN_DIFF_F1),
    }


def statistics_fmean(xs) -> float:
    xs = list(xs)
    return sum(xs) / len(xs)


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


def cross_check_dims(recomputed: dict, dim_scores: dict) -> dict:
    mismatches = []
    for r in dim_scores["rows"]:
        rec = recomputed.get(r["item_id"])
        if rec is None:
            mismatches.append({"item_id": r["item_id"], "why": "missing in recomputation"})
            continue
        for k in ("n_dims", "dim_hit", "consistency_applicable", "consistency_pass", "parse_error"):
            if r.get(k) != rec.get(k):
                mismatches.append({"item_id": r["item_id"], "field": k,
                                   "dim_scores": r.get(k), "recomputed": rec.get(k)})
    if mismatches:
        raise SystemExit(f"frozen dim-scores disagree with recomputation: {mismatches[:5]}")
    return {"n_items": len(dim_scores["rows"]), "all_fields_match": True}


def consistency_transitions(cons_base: dict, cons_other: dict, l1_ids: list):
    """[(item_id, spec_id, base_status, other_status)] over L1 annotations; keys must match."""
    out = []
    for iid in l1_ids:
        cb = cons_base[iid]["cons"]
        co = cons_other[iid]["cons"]
        if set(cb) != set(co):
            raise SystemExit(f"{iid}: annotation key sets differ between arms")
        for sid in sorted(cb):
            out.append((iid, sid, cb[sid][0], co[sid][0]))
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
    delta_r = round(delta, 6)
    ci_r = [round(ci_low, 6), round(ci_high, 6)]
    return {
        "n_evaluable": n_eval,
        "base_pass": base_pass, "other_pass": other_pass,
        "base_rate": round(base_pass / n_eval, 6), "other_rate": round(other_pass / n_eval, 6),
        "fail_to_pass": a_sum, "pass_to_fail": b_sum,
        "delta": delta_r,
        "bootstrap_ci95": ci_r,
        "passes": bool(delta_r > 0 and ci_r[0] > 0),
    }


def base_retest_match(base_gen: Path, retest_gen: Path, item_ids: list,
                      manifest: dict) -> dict:
    """base-retest output SVG sha256 equals the #32 frozen manifest per item."""
    matched, diffs, missing = 0, [], []
    for iid in item_ids:
        want = (manifest.get("svg_sha256") or {}).get(iid)
        p = retest_gen / f"{iid}.svg"
        if not p.is_file():
            missing.append(iid)
            continue
        got = sha256_file(p)
        if got == want:
            matched += 1
        else:
            diffs.append({"item_id": iid, "want": want, "got": got})
    return {"n": len(item_ids), "matched": matched, "match_rate": round(matched / len(item_ids), 6),
            "diffs": diffs, "missing": missing,
            "ok": bool(len(missing) == 0 and matched / len(item_ids) >= RETEST_MIN_MATCH)}


def env_checks(base_gen: Path, retest_gen: Path, lora_gen: Path, binding: dict,
               train_receipt: dict | None) -> dict:
    checks, failures = {}, []
    envs = {}
    for arm, gen in (("base", base_gen), ("base_retest", retest_gen), ("lora", lora_gen)):
        p = gen.parent / "env.json"
        if not p.is_file():
            failures.append(f"{arm}: missing {p}")
            continue
        envs[arm] = json.loads(p.read_text(encoding="utf-8"))
    if len(envs) == 3:
        digests = {a: json.dumps(e.get("model_files_sha256"), sort_keys=True) for a, e in envs.items()}
        checks["model_snapshot_digest_equal"] = len(set(digests.values())) == 1
        if not checks["model_snapshot_digest_equal"]:
            failures.append("model snapshot digest differs between arms")
        checks["retest_adapter_is_null"] = envs["base_retest"].get("adapter_sha256") is None
        if not checks["retest_adapter_is_null"]:
            failures.append("base-retest env records an adapter")
        checks["lora_adapter_matches_binding"] = (
            envs["lora"].get("adapter_sha256") == binding.get("adapter_sha256"))
        if not checks["lora_adapter_matches_binding"]:
            failures.append("LoRA env adapter_sha256 differs from the training binding")
        if train_receipt is not None:
            checks["binding_train_jsonl_matches_receipt"] = (
                binding.get("train_jsonl_sha256") == train_receipt.get("train_jsonl_sha256"))
            if not checks["binding_train_jsonl_matches_receipt"]:
                failures.append("binding train_jsonl_sha256 differs from the training receipt")
        checks["limits_full_plan"] = all(
            (e.get("limits") or {}).get("L1", 0) == 0 and (e.get("limits") or {}).get("L2", 0) == 0
            for e in envs.values())
        if not checks["limits_full_plan"]:
            failures.append("an arm was limited (env.json limits not 0/0)")
    return {"checks": checks, "failures": failures, "ok": not failures}


def summarize_voron(gen_dir: Path, parts: list, ood_dir: Path, pymupdf_dir: Path) -> dict:
    rows = []
    for part in parts:
        gp = gen_dir / f"{part}.svg"
        gen = gp.read_text(encoding="utf-8") if gp.is_file() else ""
        cairo_gt = (ood_dir / "svg" / f"{part}.svg").read_text(encoding="utf-8")
        py_svg = (pymupdf_dir / f"{part}.svg").read_text(encoding="utf-8")
        c = eval_render.score_one(gen or None, cairo_gt, 512, 2.0, 200)
        p = eval_render.score_one(gen or None, py_svg, 512, 2.0, 200)
        pieces = h6.gen_text_pieces(py_svg)
        t = h6.text_metrics(gen or "", " ".join(pieces))
        rows.append({
            "part": part, "svg_present": bool(gen), "renderable": bool(c["renderable"]),
            "line_f1_cairo": c["line_f1"] if c["line_f1"] is not None else 0.0,
            "line_f1_pymupdf": p["line_f1"] if p["line_f1"] is not None else 0.0,
            "line_f1_pymupdf_geom": sc._geom_f1(gen, py_svg) if gen else None,
            "token_recall_pymupdf": t["token_recall"],
            "numeric_recall_pymupdf": t["numeric_recall"],
            "exact_text_recall_pymupdf": sc.exact_text_recall(gen, pieces) if gen else None,
        })
    def mean(key):
        xs = [r[key] for r in rows if r[key] is not None]
        return round(float(np.mean(xs)), 6) if xs else None
    return {
        "n": len(rows),
        "renderable_rate": round(sum(r["renderable"] for r in rows) / len(rows), 6),
        "line_f1_cairo_mean": mean("line_f1_cairo"),
        "line_f1_pymupdf_mean": mean("line_f1_pymupdf"),
        "line_f1_pymupdf_geom_mean": mean("line_f1_pymupdf_geom"),
        "token_recall_pymupdf_mean": mean("token_recall_pymupdf"),
        "numeric_recall_pymupdf_mean": mean("numeric_recall_pymupdf"),
        "exact_text_recall_pymupdf_mean": mean("exact_text_recall_pymupdf"),
        "rows": rows,
    }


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
    ap.add_argument("--binding", required=True)
    ap.add_argument("--train-receipt", default=None)
    ap.add_argument("--voron-base-gen-dir", default=None)
    ap.add_argument("--voron-lora-gen-dir", default=None)
    ap.add_argument("--ood-dir", default=str(ROOT / "_tmp/20261209-issue18/ood"))
    ap.add_argument("--pymupdf-dir", default=str(ROOT / "_tmp/20261219-exp002/real"))
    ap.add_argument("--h006-report", default=str(ROOT / "runs/h006/ood_report.json"))
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    subset = Path(args.subset)
    items = load_items(subset)
    l1_ids = [it["item_id"] for it in items if it["layer"] == "L1"]
    l2_ids = [it["item_id"] for it in items if it["layer"] == "L2"]
    metas = dm.load_metas(args.data, args.manifest, items)

    base_sc = load_scores(Path(args.base_scores), require_base_sha=True)
    retest_sc = load_scores(Path(args.base_retest_scores))
    lora_sc = load_scores(Path(args.lora_scores))
    base_dm = load_dim_scores(Path(args.base_dim_scores), require_base_sha=True)
    retest_dm = load_dim_scores(Path(args.base_retest_dim_scores))
    lora_dm = load_dim_scores(Path(args.lora_dim_scores))

    base_gen = Path(args.base_gen_dir)
    retest_gen = Path(args.base_retest_gen_dir)
    lora_gen = Path(args.lora_gen_dir)
    manifest = dm.verify_baseline_output_manifest(Path(args.base_output_manifest).read_bytes())
    for iid in l1_ids + l2_ids:
        raw = (base_gen / f"{iid}.svg").read_bytes() if (base_gen / f"{iid}.svg").is_file() else None
        dm.verify_baseline_output(iid, raw, manifest)
    binding = json.loads(Path(args.binding).read_text(encoding="utf-8"))
    train_receipt = (json.loads(Path(args.train_receipt).read_text(encoding="utf-8"))
                     if args.train_receipt else None)

    # ---- recompute #33 per item/annotation and cross-check the frozen dim-scores rows
    rec_base = recompute_dims(items, metas, subset, base_gen)
    rec_retest = recompute_dims(items, metas, subset, retest_gen)
    rec_lora = recompute_dims(items, metas, subset, lora_gen)
    xcheck = {
        "base": cross_check_dims(rec_base, base_dm),
        "base_retest": cross_check_dims(rec_retest, retest_dm),
        "lora": cross_check_dims(rec_lora, lora_dm),
    }

    # ---- integrity
    sc_rows = {"base": rows_by_id(base_sc, "L1"), "retest": rows_by_id(retest_sc, "L1"),
               "lora": rows_by_id(lora_sc, "L1")}
    sc_rows_l2 = {"base": rows_by_id(base_sc, "L2"), "retest": rows_by_id(retest_sc, "L2"),
                  "lora": rows_by_id(lora_sc, "L2")}
    valid = {arm: valid_count(sc_rows[arm]) for arm in sc_rows}
    valid_l2 = {arm: valid_count(sc_rows_l2[arm]) for arm in sc_rows_l2}
    for arm in sc_rows:
        if set(sc_rows[arm]) != set(l1_ids) or set(sc_rows_l2[arm]) != set(l2_ids):
            raise SystemExit(f"{arm}: scores rows do not cover the frozen L1/L2 items")
    retest_match = base_retest_match(base_gen, retest_gen, l1_ids + l2_ids, manifest)
    envs = env_checks(base_gen, retest_gen, lora_gen, binding, train_receipt)
    integrity_failures = []
    if not (valid["base"] >= MIN_VALID_L1 and valid["retest"] >= MIN_VALID_L1
            and valid["lora"] >= MIN_VALID_L1):
        integrity_failures.append(f"L1 valid outputs: {valid}")
    if not (valid_l2["base"] >= MIN_VALID_L2 and valid_l2["retest"] >= MIN_VALID_L2
            and valid_l2["lora"] >= MIN_VALID_L2):
        integrity_failures.append(f"L2 valid outputs: {valid_l2}")
    if not retest_match["ok"]:
        integrity_failures.append(f"base-retest match rate {retest_match['match_rate']} < {RETEST_MIN_MATCH}")
    integrity_failures += envs["failures"]
    integrity_ok = not integrity_failures
    integrity = {
        "ok": integrity_ok, "failures": integrity_failures,
        "valid_outputs_L1": valid, "valid_outputs_L2": valid_l2,
        "base_retest_match": retest_match,
        "env_checks": envs,
        "dim_scores_cross_check": xcheck,
    }

    # ---- primary criteria on L1 (LoRA vs base)
    p1 = paired_f1(sc_rows["base"], sc_rows["lora"], l1_ids)
    trans = consistency_transitions(rec_base, rec_lora, l1_ids)
    p2 = consistency_stats(trans)
    p2["base_rate_reported"] = base_dm["layers"]["L1"]["consistency_rate"]
    p2["lora_rate_reported"] = lora_dm["layers"]["L1"]["consistency_rate"]
    # sensitivity: LoRA vs base-retest (should equal base when the retest reproduces it)
    p1_retest = paired_f1(sc_rows["retest"], sc_rows["lora"], l1_ids)
    trans_retest = consistency_transitions(rec_retest, rec_lora, l1_ids)
    p2_retest = consistency_stats(trans_retest)

    # ---- guards (L1)
    base_renderable = sum(1 for i in l1_ids if sc_rows["base"][i]["renderable"])
    lora_renderable = sum(1 for i in l1_ids if sc_rows["lora"][i]["renderable"])
    retest_renderable = sum(1 for i in l1_ids if sc_rows["retest"][i]["renderable"])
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
                               "threshold": -SEVERE_DROP},
        "failures": guard_failures,
    }

    verdict, reasons = decide(integrity_ok, guards["ok"], p1["passes"], p2["passes"])

    # ---- tail risk reporting (no exclusion; unrenderable counted as 0)
    diffs = sorted(((f1_all(sc_rows["lora"][i]) - f1_all(sc_rows["base"][i])), i) for i in l1_ids)
    tail = {
        "L1": {
            "p10_line_f1_all": {"base": base_sc["layers"]["L1"]["line_f1_all_p10"],
                                "base_retest": retest_sc["layers"]["L1"]["line_f1_all_p10"],
                                "lora": lora_sc["layers"]["L1"]["line_f1_all_p10"]},
            "worst3_lora_minus_base": [{"item_id": i, "diff": round(d, 6)} for d, i in diffs[:3]],
            "unrenderable": {
                "base": sorted(i for i in l1_ids if not sc_rows["base"][i]["renderable"]),
                "base_retest": sorted(i for i in l1_ids if not sc_rows["retest"][i]["renderable"]),
                "lora": sorted(i for i in l1_ids if not sc_rows["lora"][i]["renderable"]),
            },
            "n_drop_gt_0.05": sum(1 for d, _ in diffs if d < -0.05),
            "n_drop_gt_0.10": sum(1 for d, _ in diffs if d < -0.10),
        }
    }

    arms = {}
    for layer, ids in (("L1", l1_ids), ("L2", l2_ids)):
        arms[layer] = {
            "base": {"h009_score": base_sc["layers"][layer], "dim": base_dm["layers"][layer]},
            "base_retest": {"h009_score": retest_sc["layers"][layer],
                            "dim": retest_dm["layers"][layer]},
            "lora": {"h009_score": lora_sc["layers"][layer], "dim": lora_dm["layers"][layer]},
        }
    l2_desc = {
        "paired_line_f1_lora_vs_base": paired_f1(sc_rows_l2["base"], sc_rows_l2["lora"], l2_ids),
        "consistency_lora_vs_base": consistency_stats(
            consistency_transitions(rec_base, rec_lora, l2_ids)),
    }

    voron = None
    if args.voron_base_gen_dir and args.voron_lora_gen_dir:
        ood_dir, py_dir = Path(args.ood_dir), Path(args.pymupdf_dir)
        parts = sorted(p.stem for p in (ood_dir / "png").glob("*.png"))
        vbase = summarize_voron(Path(args.voron_base_gen_dir), parts, ood_dir, py_dir)
        vlora = summarize_voron(Path(args.voron_lora_gen_dir), parts, ood_dir, py_dir)
        h006 = None
        h6p = Path(args.h006_report)
        if h6p.is_file():
            h006 = json.loads(h6p.read_text(encoding="utf-8")).get("summary")
        voron = {"n_parts": len(parts), "base_retest": vbase, "lora": vlora,
                 "h006_vllm_base_reference": h006,
                 "note": "OOD descriptive arm only — not part of the verdict; "
                         "base_retest and lora use the same ModelScope HF path"}

    report = {
        "schema": "h009-probe-report-v1",
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "frozen_rule": {"sign_delta": SIGN_DELTA, "severe_drop": SEVERE_DROP,
                        "min_mean_diff_f1": MIN_MEAN_DIFF_F1, "sign_alpha": SIGN_ALPHA,
                        "retest_min_match": RETEST_MIN_MATCH,
                        "min_valid_l1": MIN_VALID_L1, "min_valid_l2": MIN_VALID_L2,
                        "boot_reps": BOOT_REPS, "boot_seed": BOOT_SEED},
        "integrity": integrity,
        "guards": guards,
        "primary": {"line_f1": p1, "consistency": p2, "both_pass": p1["passes"] and p2["passes"]},
        "verdict": verdict,
        "verdict_reasons": reasons,
        "sensitivity_vs_base_retest": {"line_f1": p1_retest, "consistency": p2_retest},
        "arms": arms,
        "L2_descriptive": l2_desc,
        "tail": tail,
        "voron": voron,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1, ensure_ascii=False, allow_nan=False) + "\n",
                   encoding="utf-8")
    print(json.dumps({"verdict": verdict, "reasons": reasons,
                      "line_f1": {k: p1[k] for k in ("base_mean", "other_mean", "mean_diff",
                                                     "wins", "losses", "sign_p",
                                                     "bootstrap_ci95", "passes")},
                      "consistency": {k: p2[k] for k in ("base_rate", "other_rate", "delta",
                                                         "fail_to_pass", "pass_to_fail",
                                                         "bootstrap_ci95", "passes")},
                      "guards": guards["ok"], "integrity": integrity_ok},
                     ensure_ascii=False, indent=1))
    print(f"-> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
