#!/usr/bin/env python3
"""h004 mechanical Gate verdict (native-trace recomputation).

Every metric is recomputed from the raw request traces:
  pilot vLLM base : 3 requests per part (n=4@42, n=4@47, n=1 greedy)
  HF baseline     : base + 8 candidate timings
  vLLM cost       : n=4@42 + optional n=4@47 (+ lazy base)
  confirm quality : early stop trace + evaluation greedy base

Decision order (fail-closed, staged):
  1. manifest / receipt / datasets / smoke completeness -> uncertain
  2. calibration: valid no-tau -> failure; mismatch -> uncertain
  3. quality: complete and failing -> failure; incomplete -> uncertain
  4. cost: incomplete -> uncertain; failing -> failure
  5. success

Usage: see research/h004-adaptive-bestofn/FREEZE-HANDOFF.md
"""
import argparse
import hashlib
import json
import math
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from h004_early_stop import calibrate, rows_to_parts  # noqa: E402

QUALITY_MEAN_MIN = 0.960
COST_MAX_RATIO = 0.60
SEVERE_DROP = 0.10
TOL = 1e-6
EXPECTED = {"pilot": 24, "confirm": 36}
BASE_SAMPLE = 99


def _code_sha(files):
    h = hashlib.sha256()
    for rel in files:
        h.update((ROOT / rel).read_bytes())
    return h.hexdigest()


HF_CODE = _code_sha(("scripts/deploy_bestofn.py", "scripts/eval_render.py",
                     "scripts/h004_cost_bench.py"))
VLLM_CODE = _code_sha(("scripts/deploy_bestofn.py", "scripts/eval_render.py",
                       "modal/h004_vllm_cost.py",
                       "modal/patch_vllm_processor.py"))


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def finite(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(float(value)))


def safe_json(path, issues, label):
    try:
        return json.loads(Path(path).read_text())
    except Exception as exc:
        issues.append(f"{label}: cannot load ({type(exc).__name__}: {exc})")
        return None


def safe_rows(path, issues, label):
    rows = {}
    try:
        for line in Path(path).read_text().splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            part = row.get("part")
            if not isinstance(part, str):
                issues.append(f"{label}: row without part id")
                continue
            if part in rows:
                issues.append(f"{label}: duplicate part {part}")
                continue
            rows[part] = row
    except Exception as exc:
        issues.append(f"{label}: cannot load rows ({type(exc).__name__}: "
                      f"{exc})")
    return rows


def safe_hash(path, issues, label):
    try:
        return sha256(path)
    except Exception as exc:
        issues.append(f"{label}: cannot hash ({type(exc).__name__}: {exc})")
        return None


def check_manifest_files(manifest, issues):
    if sha256(ROOT / manifest["prereg"]) != manifest["prereg_sha256"]:
        issues.append("prereg hash mismatch")
    if sha256(ROOT / manifest["hypothesis"]) != manifest["hypothesis_sha256"]:
        issues.append("hypothesis hash mismatch")
    for path, digest in manifest["scripts"].items():
        if sha256(ROOT / path) != digest:
            issues.append(f"script hash mismatch: {path}")
    for name, spec in manifest["datasets"].items():
        jsonl = ROOT / spec["jsonl"]
        if sha256(jsonl) != spec["jsonl_sha256"]:
            issues.append(f"{name}: JSONL hash mismatch")
        try:
            rows = [json.loads(line) for line in jsonl.read_text().splitlines()
                    if line.strip()]
            parts = sorted(Path(r["image"]).stem.split("_")[0] for r in rows)
        except Exception as exc:
            issues.append(f"{name}: JSONL unreadable ({exc})")
            continue
        if parts != spec["parts"]:
            issues.append(f"{name}: part list mismatch")
        if len(parts) != EXPECTED[name] or len(set(parts)) != len(parts):
            issues.append(f"{name}: expected {EXPECTED[name]} unique parts")
        for part in spec["parts"]:
            image = ROOT / spec["images_dir"] / f"{part}_FrontTopRight.png"
            if not image.exists():
                issues.append(f"{name}: missing image {part}")
            elif sha256(image) != spec["images"].get(part):
                issues.append(f"{name}: image hash mismatch {part}")


def check_receipt(receipt, manifest, manifest_path, issues):
    if receipt.get("signed_off_by") != "Sato":
        issues.append("receipt signed_off_by is not Sato")
    if receipt.get("file_sha256") != manifest["prereg_sha256"]:
        issues.append("receipt prereg hash mismatch")
    if receipt.get("prereg_id") != manifest["prereg_id"]:
        issues.append("receipt prereg_id mismatch")
    if receipt.get("manifest_sha256") != sha256(manifest_path):
        issues.append("receipt manifest_sha256 missing or mismatch")
    commit = receipt.get("prereg_commit")
    mcommit = manifest.get("prereg_commit")
    if not commit:
        issues.append("receipt has no prereg_commit")
        return
    if not mcommit:
        issues.append("manifest has no prereg_commit")
    elif mcommit != commit:
        issues.append("manifest prereg_commit != receipt prereg_commit")
    proc = subprocess.run(
        ["git", "merge-base", "--is-ancestor", commit, "HEAD"],
        cwd=ROOT, capture_output=True)
    if proc.returncode != 0:
        issues.append(f"prereg commit {commit} not an ancestor of HEAD")
        return
    blob = subprocess.run(
        ["git", "show", f"{commit}:{manifest['prereg']}"],
        cwd=ROOT, capture_output=True)
    if blob.returncode != 0:
        issues.append("cannot read prereg blob from prereg_commit")
    elif hashlib.sha256(blob.stdout).hexdigest() != manifest["prereg_sha256"]:
        issues.append("prereg blob in commit does not match manifest hash")


def check_smoke(manifest, issues):
    for mode, want_cache in (("on", True), ("off", False)):
        entry = (manifest.get("smoke") or {}).get(mode)
        if not entry:
            issues.append(f"smoke {mode} not bound")
            continue
        path = Path(entry["path"])
        if not path.exists():
            issues.append(f"smoke {mode} file missing")
            continue
        if sha256(path) != entry["sha256"]:
            issues.append(f"smoke {mode} hash mismatch")
            continue
        data = json.loads(path.read_text())
        if data.get("revision") != manifest["deployment"]["revision"]:
            issues.append(f"smoke {mode}: revision mismatch")
        if data.get("prefix_caching_enabled") is not want_cache:
            issues.append(f"smoke {mode}: prefix caching flag mismatch")
        reqs = data.get("requests") or []
        names = [r.get("name") for r in reqs]
        for need in ("n4_a", "n4_b", "n8"):
            if names.count(need) != 1:
                issues.append(f"smoke {mode}: {need} missing/duplicate")
        cross = [n for n in names if str(n).startswith("cross_")]
        if len(cross) != 1:
            issues.append(f"smoke {mode}: cross-image request missing")
        for req in reqs:
            n = req.get("n")
            choices = req.get("choices") or []
            slots = sorted(c.get("index") for c in choices
                           if isinstance(c.get("index"), int))
            if not isinstance(n, int) or slots != list(range(n)):
                issues.append(f"smoke {mode}: bad choice traces "
                              f"for {req.get('name')}")
            if req.get("valid") != n:
                issues.append(f"smoke {mode}: valid != n "
                              f"for {req.get('name')}")
        judgement = data.get("judgement") or {}
        if judgement.get("pass") is not True:
            issues.append(f"smoke {mode}: judgement not pass")


def check_common_row(manifest, dataset, row, mode, tau, issues,
                     expected_code=None):
    spec = manifest["datasets"][dataset]
    part = row.get("part")
    if part not in spec["parts"]:
        issues.append(f"{dataset}: unknown part {part}")
        return
    digest = row.get("input_sha256")
    if not isinstance(digest, str) or len(digest) != 64:
        issues.append(f"{dataset}: input hash missing {part}")
    elif digest != spec["images"].get(part):
        issues.append(f"{dataset}: input hash mismatch {part}")
    if row.get("mode") != mode:
        issues.append(f"{dataset}: row mode {row.get('mode')} != {mode}")
    if tau is not None:
        rt = row.get("tau")
        if not finite(rt) or abs(float(rt) - float(tau)) > TOL:
            issues.append(f"{dataset}: row tau {rt!r} != {tau}")
    env = row.get("env") or {}
    if env.get("revision") != manifest["deployment"]["revision"]:
        issues.append(f"{dataset}: revision mismatch {part}")
    if expected_code is not None and \
            env.get("code_sha256") != expected_code:
        issues.append(f"{dataset}: code_sha256 mismatch {part}")


def check_pilot_trace(row, issues):
    part = row.get("part")
    reqs = row.get("requests") or []
    if len(reqs) != 3:
        issues.append(f"pilot: expected 3 requests for {part}, "
                      f"got {len(reqs)}")
        return
    expected = [(4, 42, list(range(4))),
                (4, 47, list(range(4, 8))),
                (1, 42, [BASE_SAMPLE])]
    for req, (n, seed, slots) in zip(reqs, expected):
        if req.get("n") != n or req.get("seed") != seed:
            issues.append(f"pilot: request identity mismatch for {part}")
        got = sorted(c.get("sample") for c in req.get("choices") or [])
        if got != slots:
            issues.append(f"pilot: slot set {got} != {slots} for {part}")
        idxs = sorted(c.get("index") for c in req.get("choices") or []
                      if isinstance(c.get("index"), int))
        if idxs != list(range(n)):
            issues.append(f"pilot: choice index set {idxs} != 0..{n-1} "
                          f"for {part}")
        if req.get("first_error"):
            issues.append(f"pilot: retry/ambiguous request for {part}")


def vllm_trace(row, dataset, tau, quality, issues):
    """Validate a vLLM request trace and recompute its metrics."""
    part = row.get("part")
    reqs = row.get("requests")
    if not isinstance(reqs, list) or not reqs:
        issues.append(f"{dataset}: no requests for {part}")
        return None
    cands = []
    base_choices = []
    for req in reqs:
        n = req.get("n")
        seed = req.get("seed")
        temp = req.get("temperature")
        choices = req.get("choices") or []
        if req.get("first_error"):
            issues.append(f"{dataset}: retry/ambiguous request for {part}")
        if not isinstance(n, int) or len(choices) != n:
            issues.append(f"{dataset}: request length mismatch for {part}")
            continue
        idxs = sorted(c.get("index") for c in choices
                      if isinstance(c.get("index"), int))
        if idxs != list(range(n)):
            issues.append(f"{dataset}: choice index set {idxs} for {part}")
        sec = req.get("seconds")
        if not finite(sec) or sec <= 0:
            issues.append(f"{dataset}: bad request seconds for {part}")
        if n == 4:
            if seed not in (42, 47) or temp != 0.7:
                issues.append(f"{dataset}: bad sampling params for {part}")
            offset = 0 if seed == 42 else 4
            for cand in choices:
                sample = cand.get("sample")
                if sample != offset + cand.get("index", -1):
                    issues.append(f"{dataset}: bad sample mapping for {part}")
                    continue
                if cand.get("has_svg") is not True:
                    issues.append(f"{dataset}: candidate not renderable "
                                  f"for {part}")
                cands.append(cand)
        elif n == 1:
            if seed != 42 or temp != 0.0:
                issues.append(f"{dataset}: bad base params for {part}")
            if len(choices) != 1 or choices[0].get("sample") != BASE_SAMPLE:
                issues.append(f"{dataset}: bad base choice for {part}")
            else:
                base_choices.append((req, choices[0]))
        else:
            issues.append(f"{dataset}: unexpected request n={n} for {part}")
    if not cands:
        issues.append(f"{dataset}: no candidates for {part}")
        return None
    if len(base_choices) > 1:
        issues.append(f"{dataset}: duplicate base requests for {part}")
    first4 = [c for c in cands if c.get("sample") < 4]
    if sorted(c.get("sample") for c in first4) != list(range(4)):
        issues.append(f"{dataset}: first batch slots invalid for {part}")
    usable4 = [c for c in first4 if finite(c.get("selector"))]
    best4 = max(usable4, key=lambda c: (c["selector"], -c["sample"])) \
        if usable4 else None
    expected_stop = bool(best4 is not None and best4["selector"] >= tau)
    if bool(row.get("stopped_at_4")) != expected_stop:
        issues.append(f"{dataset}: stopped_at_4 != recomputed for {part}")
    expected_slots = list(range(4)) if expected_stop else list(range(8))
    if sorted(c["sample"] for c in cands) != expected_slots:
        issues.append(f"{dataset}: candidate slots invalid for {part}")
    for cand in cands:
        for key in ("selector", "f1"):
            if not finite(cand.get(key)):
                issues.append(f"{dataset}: bad {key} for {part}")
    usable = [c for c in cands if finite(c.get("selector"))]
    fallback = not usable
    base_req, base_choice = (base_choices[0] if base_choices else (None, None))
    if quality:
        if base_choice is None:
            issues.append(f"{dataset}: eval base missing for {part}")
    else:
        if fallback and base_choice is None:
            issues.append(f"{dataset}: fallback base missing for {part}")
        if not fallback and base_choice is not None:
            issues.append(f"{dataset}: unexpected base for {part}")
    if base_choice is not None:
        if not finite(base_choice.get("f1")):
            issues.append(f"{dataset}: bad base f1 for {part}")
        if base_choice.get("has_svg") is not True:
            issues.append(f"{dataset}: base not renderable for {part}")
    if usable:
        best = max(usable, key=lambda c: (c["selector"], -c["sample"]))
        expected_sample = best["sample"]
    elif base_choice is not None:
        best = base_choice
        expected_sample = None
    else:
        return None
    if row.get("selected_sample") != expected_sample or \
            not finite(row.get("selected_f1")) or \
            abs(float(row["selected_f1"]) - float(best["f1"])) > TOL or \
            not finite(row.get("selected_selector")) or \
            abs(float(row["selected_selector"])
                - float(best["selector"])) > TOL:
        issues.append(f"{dataset}: selected record != recomputed "
                      f"for {part}")
    severe = None
    if quality and base_choice is not None and finite(base_choice.get("f1")):
        severe = bool(float(base_choice["f1"])
                      - float(best["f1"]) > SEVERE_DROP)
        if bool(row.get("severe")) != severe:
            issues.append(f"{dataset}: severe != recomputed for {part}")
        if abs(float(row.get("base_f1", -1))
               - float(base_choice["f1"])) > TOL:
            issues.append(f"{dataset}: base_f1 != trace for {part}")
    gpu = sum(float(r.get("seconds") or 0) for r in reqs
              if r.get("n") != 1)
    if fallback and base_req is not None:
        gpu += float(base_req.get("seconds") or 0)
    if not finite(row.get("gpu_seconds")) or \
            abs(float(row["gpu_seconds"]) - gpu) > TOL:
        issues.append(f"{dataset}: gpu_seconds != trace for {part}")
    return {"part": part, "selected_f1": float(best["f1"]),
            "base_f1": (float(base_choice["f1"]) if base_choice else None),
            "severe": severe, "gpu_seconds": gpu}


def hf_trace(row, dataset, issues):
    part = row.get("part")
    cands = row.get("candidates") or []
    base = row.get("base")
    slots = sorted(c.get("sample") for c in cands
                   if isinstance(c.get("sample"), int))
    if slots != list(range(8)):
        issues.append(f"{dataset}: HF candidate slots {slots} for {part}")
    total = 0.0
    for cand in cands:
        if cand.get("has_svg") is not True:
            issues.append(f"{dataset}: HF candidate not renderable {part}")
        sec = cand.get("seconds")
        if not finite(sec) or sec <= 0:
            issues.append(f"{dataset}: bad HF candidate seconds {part}")
            continue
        total += float(sec)
    if not isinstance(base, dict):
        issues.append(f"{dataset}: HF base missing {part}")
    else:
        if base.get("has_svg") is not True:
            issues.append(f"{dataset}: HF base not renderable {part}")
        sec = base.get("seconds")
        if not finite(sec) or sec <= 0:
            issues.append(f"{dataset}: bad HF base seconds {part}")
        else:
            total += float(sec)
    if not finite(row.get("gpu_seconds")) or \
            abs(float(row["gpu_seconds"]) - total) > TOL:
        issues.append(f"{dataset}: HF gpu_seconds != trace for {part}")
    return total


def cross_summary(summary, key, recomputed, label, issues):
    if summary is None:
        issues.append(f"{label}: summary missing")
        return
    value = summary.get(key)
    if not finite(value):
        issues.append(f"{label}: {key} missing/non-finite")
    elif abs(float(value) - float(recomputed)) > TOL:
        issues.append(f"{label}: {key} {value} != {recomputed}")
    if summary.get("complete") is not True:
        issues.append(f"{label}: complete is not true")


def write_verdict(path, result):
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


def early_exit(path, verdict, reason):
    write_verdict(path, {"verdict": verdict, "reason": reason})
    return


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--receipt", required=True)
    ap.add_argument("--pilot-rows", required=True)
    ap.add_argument("--pilot-summary", required=True)
    ap.add_argument("--hf-rows", required=True)
    ap.add_argument("--hf-summary", required=True)
    ap.add_argument("--vllm-rows", required=True)
    ap.add_argument("--vllm-summary", required=True)
    ap.add_argument("--quality-rows", required=True)
    ap.add_argument("--quality-summary", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--spend-usd", type=float, default=None)
    args = ap.parse_args()

    manifest = safe_json(args.manifest, [], "manifest")
    receipt = safe_json(args.receipt, [], "receipt")
    if manifest is None or receipt is None:
        early_exit(args.out, "uncertain", "manifest/receipt unreadable")
        return
    tau = manifest["calibration"].get("tau")

    global_issues = []
    check_manifest_files(manifest, global_issues)
    check_receipt(receipt, manifest, args.manifest, global_issues)
    check_smoke(manifest, global_issues)

    calibration = safe_json(manifest["calibration"]["path"],
                            global_issues, "calibration")
    calibration_report = safe_json(manifest["calibration"]["report_path"],
                                   global_issues, "calibration_report")
    pilot_rows = safe_rows(args.pilot_rows, global_issues, "pilot_rows")
    pilot_summary = safe_json(args.pilot_summary, global_issues,
                              "pilot_summary")

    if manifest["calibration"].get("pilot_rows_sha256") != \
            safe_hash(args.pilot_rows, global_issues, "pilot_rows"):
        global_issues.append("pilot rows hash mismatch")
    if manifest["calibration"].get("pilot_summary_sha256") != \
            safe_hash(args.pilot_summary, global_issues, "pilot_summary"):
        global_issues.append("pilot summary hash mismatch")
    if manifest["calibration"].get("report_sha256") != \
            safe_hash(manifest["calibration"]["report_path"],
                      global_issues, "calibration_report"):
        global_issues.append("calibration report hash mismatch")

    checks = {"global": global_issues}
    if global_issues:
        write_verdict(args.out, {"verdict": "uncertain",
                                 "reason": "freeze integrity failed",
                                 "checks": checks})
        return

    # calibration stage
    cal_issues = []
    cal_path = Path(manifest["calibration"]["path"])
    if sha256(cal_path) != manifest["calibration"]["sha256"]:
        cal_issues.append("calibration file hash mismatch")
    if calibration.get("report_sha256") != \
            manifest["calibration"]["report_sha256"]:
        cal_issues.append("calibration report_sha mismatch")
    if set(pilot_rows) != set(manifest["datasets"]["pilot"]["parts"]):
        cal_issues.append("pilot part set mismatch")
    for part, row in pilot_rows.items():
        check_common_row(manifest, "pilot", row, "base", None, cal_issues,
                         VLLM_CODE)
        check_pilot_trace(row, cal_issues)
    if pilot_summary is not None:
        if pilot_summary.get("complete") is not True:
            cal_issues.append("pilot summary incomplete")
        if pilot_summary.get("n_parts") != EXPECTED["pilot"]:
            cal_issues.append("pilot summary n_parts mismatch")
        if pilot_rows:
            mean_gpu = sum(float(r.get("gpu_seconds") or 0)
                           for r in pilot_rows.values()) / len(pilot_rows)
            cross_summary(pilot_summary, "mean_gpu_seconds", mean_gpu,
                          "pilot", cal_issues)
    cal_parts = rows_to_parts(pilot_rows.values())
    recomputed = calibrate(
        cal_parts, report_sha=manifest["calibration"]["report_sha256"],
        expected_parts=24)
    verdicts = (manifest["calibration"]["verdict"],
                calibration.get("verdict"),
                recomputed.get("verdict"))
    if not (verdicts[0] == verdicts[1] == verdicts[2]):
        cal_issues.append(
            f"verdict mismatch manifest/calibration/recompute: {verdicts}")
    if manifest["calibration"]["verdict"] == "failure_no_tau":
        if cal_issues or recomputed.get("verdict") != "failure_no_tau":
            write_verdict(args.out, {"verdict": "uncertain",
                                     "reason": "no-tau evidence inconsistent",
                                     "checks": {**checks,
                                                "calibration": cal_issues}})
        else:
            write_verdict(args.out, {
                "verdict": "failure", "reason": "failure_no_tau",
                "checks": {**checks, "calibration": cal_issues}})
        return
    if recomputed.get("verdict") != "calibrated":
        cal_issues.append(f"recompute {recomputed.get('verdict')}")
    elif tau is None or recomputed.get("tau") is None or \
            abs(float(recomputed["tau"]) - float(tau)) > TOL:
        cal_issues.append("recomputed tau mismatch")
    if calibration.get("tau") != tau:
        cal_issues.append("calibration tau != manifest tau")
    if calibration.get("n_parts_used") != len(pilot_rows):
        cal_issues.append("calibration n_parts != pilot rows")
    report_parts = (calibration_report or {}).get("parts") or []
    if len(report_parts) != len(cal_parts):
        cal_issues.append("report parts != pilot rows")
    else:
        cal_map = {p["part"]: p for p in cal_parts}
        for rp in report_parts:
            part = rp.get("part")
            cp = cal_map.get(part)
            if cp is None:
                cal_issues.append(f"report unknown part {part}")
                continue
            if not finite(rp.get("base_f1")) or \
                    abs(float(rp["base_f1"]) - cp["base_f1"]) > TOL:
                cal_issues.append(f"report base_f1 mismatch {part}")
            rc = {c.get("sample"): c
                  for c in (rp.get("candidates") or [])}
            cc = {c.get("sample"): c
                  for c in (cp.get("candidates") or [])}
            if set(rc) != set(cc):
                cal_issues.append(f"report slot set mismatch {part}")
                continue
            for sample, cand in rc.items():
                other = cc[sample]
                for key in ("selector", "f1"):
                    if not finite(cand.get(key)) or \
                            abs(float(cand[key])
                                - float(other[key])) > TOL:
                        cal_issues.append(
                            f"report {key} mismatch {part} s{sample}")
    checks["calibration"] = cal_issues
    if cal_issues:
        write_verdict(args.out, {"verdict": "uncertain",
                                 "reason": "calibration integrity failed",
                                 "checks": checks})
        return

    # quality stage
    quality_issues = []
    q_rows = safe_rows(args.quality_rows, quality_issues, "quality_rows")
    q_summary = safe_json(args.quality_summary, quality_issues,
                          "quality_summary")
    q_metrics = []
    for part, row in q_rows.items():
        check_common_row(manifest, "confirm", row, "early", tau,
                         quality_issues, VLLM_CODE)
        m = vllm_trace(row, "confirm", tau, True, quality_issues)
        if m:
            q_metrics.append(m)
    q_complete = (len(q_metrics) == EXPECTED["confirm"]
                  and set(q_rows) == set(
                      manifest["datasets"]["confirm"]["parts"])
                  and not quality_issues)
    q_mean = q_severe = None
    if q_complete:
        q_mean = sum(m["selected_f1"] for m in q_metrics) / len(q_metrics)
        q_severe = sum(1 for m in q_metrics if m["severe"])
        cross_summary(q_summary, "mean_f1", q_mean, "quality",
                      quality_issues)
        cross_summary(q_summary, "severe", q_severe, "quality",
                      quality_issues)
    else:
        quality_issues.append("quality evidence incomplete")
    checks["quality"] = quality_issues
    if quality_issues:
        write_verdict(args.out, {"verdict": "uncertain",
                                 "reason": "quality evidence incomplete",
                                 "checks": checks})
        return
    if q_mean < QUALITY_MEAN_MIN or q_severe != 0:
        write_verdict(args.out, {
            "verdict": "failure", "reason": "quality gate failed",
            "checks": checks,
            "recomputed": {"quality_mean_f1": q_mean,
                           "quality_severe": q_severe}})
        return

    # cost stage
    cost_issues = []
    hf_rows = safe_rows(args.hf_rows, cost_issues, "hf_rows")
    hf_summary = safe_json(args.hf_summary, cost_issues, "hf_summary")
    vllm_rows = safe_rows(args.vllm_rows, cost_issues, "vllm_rows")
    vllm_summary = safe_json(args.vllm_summary, cost_issues,
                             "vllm_summary")
    hf_totals = []
    for part, row in hf_rows.items():
        check_common_row(manifest, "pilot", row, "base", None, cost_issues,
                         HF_CODE)
        hf_totals.append(hf_trace(row, "pilot", cost_issues))
    vllm_totals = []
    for part, row in vllm_rows.items():
        check_common_row(manifest, "pilot", row, "early", tau, cost_issues,
                         VLLM_CODE)
        m = vllm_trace(row, "pilot", tau, False, cost_issues)
        if m:
            vllm_totals.append(m["gpu_seconds"])
    pilot_parts = set(manifest["datasets"]["pilot"]["parts"])
    cost_complete = (len(hf_totals) == EXPECTED["pilot"]
                     and len(vllm_totals) == EXPECTED["pilot"]
                     and set(hf_rows) == pilot_parts
                     and set(vllm_rows) == pilot_parts
                     and not cost_issues)
    ratio = None
    if cost_complete:
        hf_mean = sum(hf_totals) / len(hf_totals)
        vllm_mean = sum(vllm_totals) / len(vllm_totals)
        ratio = vllm_mean / hf_mean if hf_mean > 0 else None
        cross_summary(hf_summary, "mean_gpu_seconds", hf_mean,
                      "hf_baseline", cost_issues)
        cross_summary(vllm_summary, "mean_gpu_seconds", vllm_mean,
                      "vllm_cost", cost_issues)
        if ratio is None:
            cost_issues.append("cost ratio undefined")
    checks["cost"] = cost_issues
    if args.spend_usd is None or not math.isfinite(args.spend_usd):
        cost_issues.append("spend-usd missing/non-finite")
    elif args.spend_usd > manifest["budget"]["cap"]:
        cost_issues.append("budget exhausted")
    if cost_issues or ratio is None:
        write_verdict(args.out, {"verdict": "uncertain",
                                 "reason": "cost evidence incomplete",
                                 "checks": checks})
        return
    if ratio > COST_MAX_RATIO:
        write_verdict(args.out, {
            "verdict": "failure", "reason": "cost gate failed",
            "checks": checks,
            "recomputed": {"cost_ratio": ratio}})
        return

    evidence = {}
    for name, path in {
        "manifest": args.manifest, "receipt": args.receipt,
        "pilot_rows": args.pilot_rows, "pilot_summary": args.pilot_summary,
        "hf_rows": args.hf_rows, "hf_summary": args.hf_summary,
        "vllm_rows": args.vllm_rows, "vllm_summary": args.vllm_summary,
        "quality_rows": args.quality_rows,
        "quality_summary": args.quality_summary,
        "calibration": manifest["calibration"]["path"],
        "calibration_report": manifest["calibration"]["report_path"],
    }.items():
        evidence[name] = {"path": path,
                          "sha256": safe_hash(path, [], name)}
    write_verdict(args.out, {
        "verdict": "success",
        "tau": tau,
        "checks": checks,
        "recomputed": {"quality_mean_f1": q_mean,
                       "quality_severe": q_severe,
                       "cost_ratio": ratio,
                       "cost_saving": 1.0 - ratio},
        "evidence": evidence,
    })


if __name__ == "__main__":
    main()
