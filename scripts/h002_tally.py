#!/usr/bin/env python3
"""h002 verdict tally: per-part blind labels + eval reports -> three-way verdict.

Frozen with research/h002-pilot-5k/prereg.md (amendment 5). Zero deps.

Usage:
  python3 scripts/h002_tally.py BASE_LABELS.json LORA_LABELS.json \
      LORA_EVAL.json BASE_RETEST_EVAL.json HELDOUT.jsonl FREEZE_MANIFEST.json

Bindings: frozen baseline report comes from manifest["baseline_eval"] (path
+ sha256, threshold only); both retest reports must carry identity fields
(base revision, data hash, frozen scoring params) and per-row generation
terminal state; the LoRA report must carry the training binding
(checkpoint-500 + matching adapter_sha256); E labels must match the same-round
eval renderable=false, per arm; labels must be locked (h002_stitch_labels.py).

Decision order (frozen): completeness -> guards -> counts.
  guards: renderable_rate >= 0.980 AND f1_all50_raw >= base_f1_all50_raw
  counts (only with N >= 4): N = base A+C union (same-round blind),
    L = lora A+C union, PLUS base-A/C parts whose lora output is E
    (paired conservative rule: losing renderability never counts as repair)
    N < 4                    -> uncertain (too few sick parts to test repair)
    L <= ceil(N/2) - 1       -> success
    L >= N                   -> failure
    otherwise                -> uncertain
"""
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from h002_calibrate import main as _calib_main  # noqa: F401  (recomputed below)


def _load_cases(p):
    d = {}
    for line in open(p):
        if line.strip():
            o = json.loads(line)
            d[o["case_id"]] = o
    return d


def _recompute_calibration(a, b, truth):
    A, B = _load_cases(a), _load_cases(b)
    truth = json.load(open(truth))
    valid = pos_total = pos_hit = neg_total = neg_hit = agree = 0
    for cid, cls in truth.items():
        va, vb = A.get(cid), B.get(cid)
        usable = (va is not None and vb is not None
                  and not va.get("borderline") and not vb.get("borderline")
                  and "E" not in va["tags"] and "E" not in vb["tags"])
        valid += int(usable)
        va_ac = usable and (("A" in va["tags"]) or ("C" in va["tags"]))
        vb_ac = usable and (("A" in vb["tags"]) or ("C" in vb["tags"]))
        if usable and va_ac == vb_ac:
            agree += 1
        if cls in ("A", "C"):
            pos_total += 1
            pos_hit += int(bool(va_ac and vb_ac))
        else:
            neg_total += 1
            neg_hit += int(bool(usable and not va_ac and not vb_ac))
    return (valid == 10 and pos_hit >= 4 and neg_hit >= 3 and agree >= 8,
            {"valid": valid, "pos_hit": pos_hit, "neg_hit": neg_hit,
             "agree": agree})


def load_labels(p):
    d = json.load(open(p))
    assert d.get("locked") is True, f"{p}: labels not locked (need {{'locked': true, ...}} from h002_stitch_labels.py)"
    for k in ("locked_cases_sha256", "cases_index_sha256", "mapping_sha256"):
        assert d.get(k), f"{p}: missing lock-chain field {k}"
    return ({k: (v["tags"] if isinstance(v, dict) else v)
             for k, v in d["labels"].items()}, d)


def ac_union(labels):
    return {p for p, t in labels.items()
            if ("A" in t or "C" in t) and "E" not in t}


def eval_stats(p):
    rows = json.load(open(p))["rows"]
    n = len(rows)
    rend = sum(1 for r in rows if r["renderable"])
    f1_all = sum((r.get("line_f1") or 0.0) for r in rows) / n
    return {"n": n, "renderable_rate": rend / n, "f1_all50_raw": f1_all,
            "ids": {r["part_id"] for r in rows},
            "e_ids": {r["part_id"] for r in rows if not r["renderable"]}}


def sha256(p):
    import hashlib
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


FROZEN_EVAL = {"eval_size": 512, "tol": 2.0, "ink_threshold": 200,
               "max_new_tokens": 30000}


def check_report(report, manifest, arm, require_adapter):
    assert report.get("base_model_revision") == manifest["model_revision"], \
        f"{arm}: base_model_revision mismatch"
    assert report.get("data_sha256") == manifest["data"]["heldout.jsonl"], \
        f"{arm}: data hash mismatch"
    for k, v in FROZEN_EVAL.items():
        assert report.get(k) == v, f"{arm}: scoring param {k}={report.get(k)} != {v}"
    if require_adapter:
        assert report.get("adapter") not in (None, "base"), \
            f"{arm}: must be a LoRA adapter run"
        assert report.get("adapter_sha256") not in (None, "", "base"), \
            f"{arm}: lacks adapter_sha256"
        assert report.get("registered") is True, f"{arm}: exploratory run (not registered)"
        assert report.get("attempt_id"), f"{arm}: missing attempt_id"
        bind = report.get("adapter_binding") or {}
        assert report.get("training_attempt_id") == bind.get("attempt_id"), \
            f"{arm}: report training_attempt_id != adapter binding attempt_id"
        assert bind.get("checkpoint") == "checkpoint-500", \
            f"{arm}: adapter not bound to checkpoint-500"
        assert bind.get("adapter_sha256") == report.get("adapter_sha256"), \
            f"{arm}: adapter hash != training binding hash"
        assert bind.get("data_sha256") == manifest["data"]["h002_finetune_1000.jsonl"], \
            f"{arm}: training data hash != frozen 1000-sample jsonl"
        assert bind.get("config_sha256") == manifest["files"]["configs/lora_h002_finetune.yaml"], \
            f"{arm}: training config != frozen config"
        assert bind.get("seed") == 42, f"{arm}: binding seed != 42"
        assert bind.get("base_model_revision") == manifest["model_revision"], \
            f"{arm}: binding base revision mismatch"
        assert bind.get("step") == 500, f"{arm}: binding step != 500"
    else:
        assert report.get("adapter") == "base", f"{arm}: must be a base run"
        assert report.get("registered") is True and report.get("attempt_id"), \
            f"{arm}: base retest must be a registered run with attempt_id"
    for r in report["rows"]:
        assert "svg_present" in r, \
            f"{arm}/{r.get('part_id')}: svg_present missing (status undecidable)"
        combo = (r.get("gen_status"), r.get("svg_written"), r.get("svg_present"),
                 bool(r["renderable"]))
        allowed = {("ok", True, True, True), ("ok", True, True, False),
                   ("empty", False, False, False)}
        assert combo in allowed, \
            f"{arm}/{r.get('part_id')}: illegal status combo {combo}"
        assert r.get("gen_status") in ("ok", "empty"), \
            f"{arm}/{r.get('part_id')}: generation terminal state missing " \
            f"(cannot distinguish failed generation from lost artifact)"
        if not r["renderable"] and r.get("gen_status") == "ok" \
                and r.get("svg_written") and not r.get("svg_present"):
            raise AssertionError(
                f"{arm}/{r.get('part_id')}: SVG written then missing — "
                "artifact loss, completeness failure (not E)")


def main():
    (base_labels, lora_labels, lora_eval, base_retest_eval,
     heldout, manifest_p, calibration_p) = sys.argv[1:8]
    # Completeness failures do not crash: they produce the authoritative
    # table's row-1 verdict (uncertain) with a machine-readable record.
    errors = []
    def check(cond, msg):
        if not cond:
            errors.append(msg)
    def finish_uncertain():
        print(json.dumps({"verdict": "uncertain", "reason": "completeness",
                          "errors": errors}, indent=2, ensure_ascii=False))
        sys.exit(3)

    # Row 0 gates everything: calibration failure/unreadable is terminal and
    # is checked BEFORE completeness (a co-occurring completeness failure
    # must not reopen the registration).
    try:
        calib = json.load(open(calibration_p))
    except Exception:
        calib = {"passed": False, "note": "calibration.json unreadable"}
    # Recompute calibration from the raw responses (self-reported "passed"
    # is not trusted). Args: [7]=calibration.json [8]=run_manifest
    # [9]=raw A [10]=raw B [11]=truth.json
    recomputed_ok, recomputed = (False, {"note": "raw/truth args missing"})
    if len(sys.argv) >= 12:
        recomputed_ok, recomputed = _recompute_calibration(
            sys.argv[9], sys.argv[10], sys.argv[11])
    if not (calib.get("passed") and recomputed_ok):
        print(json.dumps({"verdict": "uncertain",
                          "reason": "calibration failed (instrument invalid)",
                          "registration_terminal": True,
                          "calibration": calib,
                          "calibration_recomputed": recomputed},
                         indent=2, ensure_ascii=False))
        sys.exit(0)

    manifest = json.load(open(manifest_p))
    root = Path(manifest_p).resolve().parents[2]
    baseline_eval = root / manifest["baseline_eval"]["path"]
    check(sha256(baseline_eval) == manifest["baseline_eval"]["sha256"],
          "frozen baseline eval_report does not match the manifest hash")
    check(sha256(heldout) == manifest["data"]["heldout.jsonl"],
          "HELDOUT jsonl does not match the frozen data hash")
    held_ids = set()
    for line in open(heldout):
        if line.strip():
            held_ids.add(Path(json.loads(line)["image"]).stem.split("_")[0])
    check(len(held_ids) == 50, f"heldout has {len(held_ids)} ids, expected 50")
    if errors:
        finish_uncertain()

    try:
        bl, bl_raw = load_labels(base_labels)
        ll, ll_raw = load_labels(lora_labels)
    except AssertionError as e:
        errors.append(str(e)); finish_uncertain()
    check(bl_raw["locked_cases_sha256"] == ll_raw["locked_cases_sha256"],
          "the two arms were stitched from different case-label files")
    check(bl_raw["cases_index_sha256"] == ll_raw["cases_index_sha256"],
          "the two arms reference different cases_index files")
    check(bl_raw["mapping_sha256"] == ll_raw["mapping_sha256"],
          "the two arms were stitched with different mapping files")
    if len(sys.argv) < 9:
        errors.append("run_manifest.json argument is required")
    else:
        rm = json.load(open(sys.argv[8]))
        check(rm.get("cases_sha256") == bl_raw["locked_cases_sha256"],
              "run manifest cases hash != stitched source cases hash")
        check(rm.get("mapping_sha256") == bl_raw["mapping_sha256"],
              "run manifest mapping hash != stitched mapping hash")
        check(rm.get("cases_index_sha256") == bl_raw["cases_index_sha256"],
              "run manifest cases_index hash != stitched labels' hash")
        check(rm.get("calibration_sha256") == sha256(calibration_p),
              "run manifest calibration hash mismatch")
        check(rm.get("lora_eval_sha256") == sha256(lora_eval),
              "run manifest lora report hash mismatch")
        check(rm.get("base_eval_sha256") == sha256(base_retest_eval),
              "run manifest base report hash mismatch")
        if len(sys.argv) >= 12:
            check(rm.get("raw_a_sha256") == sha256(sys.argv[9]),
                  "run manifest raw-A hash mismatch")
            check(rm.get("raw_b_sha256") == sha256(sys.argv[10]),
                  "run manifest raw-B hash mismatch")
            check(rm.get("truth_sha256") == sha256(sys.argv[11]),
                  "run manifest truth hash mismatch")
    if errors:
        finish_uncertain()
    base_sick = ac_union(bl)
    N = len(base_sick)
    # Paired conservative rule: a base-A/C part whose lora output is E
    # still counts toward L (not a repair).
    lora_ac = ac_union(ll)
    lora_e = {p for p, t in ll.items() if "E" in t}
    L = len(lora_ac | (base_sick & lora_e))
    try:
        b, l = eval_stats(base_retest_eval), eval_stats(lora_eval)
    except Exception as e:  # malformed/missing report -> uncertain record
        errors.append(f"eval report unreadable: {e}"); finish_uncertain()
    check(b["n"] == l["n"] == 50, f"eval n: base={b['n']} lora={l['n']}, expected 50")
    need = b["ids"] == l["ids"]
    if need:
        br = json.load(open(base_retest_eval)); lr = json.load(open(lora_eval))
        check(br.get("device_name") and lr.get("device_name")
              and br.get("device_name") == lr.get("device_name"),
              "base/lora generations ran on different devices (arm confounded)")
        check("L4" in str(br.get("device_name")),
              f"generations must run on L4, got {br.get('device_name')}")
        check(br.get("model_dtype") == lr.get("model_dtype"),
              "base/lora generations ran at different dtypes (arm confounded)")
    check(set(bl) == set(ll) == b["ids"] == l["ids"] == held_ids,
          "ID sets differ from the authoritative heldout list")
    check({p for p, t in bl.items() if "E" in t} == b["e_ids"],
          "base E labels != same-round base eval unrenderable")
    check(lora_e == l["e_ids"], "lora E labels != same-round lora eval unrenderable")
    try:
        check_report(json.load(open(base_retest_eval)), manifest, "base-retest",
                     require_adapter=False)
        check_report(json.load(open(lora_eval)), manifest, "lora", require_adapter=True)
    except AssertionError as e:
        errors.append(str(e))
    if errors:
        finish_uncertain()

    if len(sys.argv) >= 9:
        rm = json.load(open(sys.argv[8]))
        reg = {a["attempt_id"] for a in rm.get("attempts", [])
               if a.get("registered") and a.get("kind") in ("train", "eval")}
        lr = json.load(open(lora_eval)); br = json.load(open(base_retest_eval))
        check(lr.get("attempt_id") in reg,
              "lora eval attempt_id not in the registered-run manifest")
        check(br.get("attempt_id") in reg,
              "base retest attempt_id not in the registered-run manifest")
        bind = lr.get("adapter_binding") or {}
        check(bind.get("attempt_id") in reg,
              "training attempt_id not in the registered-run manifest")
        if errors:
            finish_uncertain()



    # Guard thresholds come from the frozen historical baseline report.
    base_hist = eval_stats(baseline_eval)
    # Locked labels must equal merge(raw A, raw B); disagreements must carry
    # a third-lineage adjudication record (Sato does not adjudicate cases).
    if len(sys.argv) >= 12:
        Araw, Braw = _load_cases(sys.argv[9]), _load_cases(sys.argv[10])
        mapping = json.loads(open(sys.argv[12]).read()) if len(sys.argv) >= 13 else {}
        adj = {}
        if len(sys.argv) >= 15 and Path(sys.argv[14]).exists():
            adj = json.loads(open(sys.argv[14]).read())
        for arm, lab in (("base", bl), ("lora", ll)):
            for cid, m in mapping.items():
                if m["arm"] != arm or not m.get("part_id") in lab:
                    continue
                va, vb = Araw.get(cid), Braw.get(cid)
                if va is None or vb is None:
                    errors.append(f"{arm}/{cid}: raw response missing")
                    continue
                if "E" in lab[m["part_id"]]:
                    continue
                ta, tb = set(va["tags"]), set(vb["tags"])
                locked = set(lab[m["part_id"]])
                if ta == tb:
                    if locked != ta:
                        errors.append(f"{arm}/{m['part_id']}: locked != raw merge")
                else:
                    rec = adj.get(cid)
                    if not rec or rec.get("adjudicator") != "third-lineage":
                        errors.append(
                            f"{arm}/{cid}: disagreement lacks third-lineage adjudication")
                    elif locked != set(rec.get("tags", [])):
                        errors.append(
                            f"{arm}/{m['part_id']}: locked != adjudication record")
        if errors:
            finish_uncertain()

    # Pre-unblinding commitment, if provided, must match the label files and
    # the run manifest's hash of it.
    if len(sys.argv) < 14 or not Path(sys.argv[13]).exists():
        errors.append("commitment.json argument missing (pre-unblinding commitment required)")
        finish_uncertain()
    if True:
        cm = json.loads(open(sys.argv[13]).read())
        cases_path = Path(sys.argv[9].rsplit("raw_a", 1)[0] + "cases.jsonl")
        if cases_path.exists():
            check(cm.get("cases_sha256") == sha256(cases_path),
                  "commitment cases hash mismatch")
        check(cm.get("cases_index_sha256") == bl_raw["cases_index_sha256"],
              "commitment cases_index hash mismatch")
        if len(sys.argv) >= 9:
            rm3 = json.load(open(sys.argv[8]))
            check(cm.get("mapping_ciphertext_sha256") == rm3.get("mapping_ciphertext_sha256"),
                  "commitment ciphertext hash != run manifest ciphertext hash")
        if len(sys.argv) >= 9:
            rm2 = json.load(open(sys.argv[8]))
            check(rm2.get("commitment_sha256") == sha256(sys.argv[13]),
                  "run manifest commitment hash mismatch")
        # Derived check: locked arm labels must equal stitch(cases, mapping).
        if len(sys.argv) >= 13:
            cases = _load_cases(cases_path) if cases_path.exists() else None
            mapping2 = json.loads(open(sys.argv[12]).read())
            if cases is not None:
                derived = {"base": {}, "lora": {}}
                for cid, m in mapping2.items():
                    if cid in cases:
                        derived[m["arm"]][m["part_id"]] = set(cases[cid]["tags"])
                for arm, lab in (("base", bl), ("lora", ll)):
                    for part, tags in derived[arm].items():
                        if set(lab.get(part, [])) != tags:
                            errors.append(
                                f"{arm}/{part}: locked != stitch(cases, mapping)")
        if errors:
            finish_uncertain()

    thr = math.ceil(N / 2) - 1
    b_out = {k: v for k, v in b.items() if k not in ("ids", "e_ids")}
    l_out = {k: v for k, v in l.items() if k not in ("ids", "e_ids")}
    b_out["f1_all50_frozen"] = base_hist["f1_all50_raw"]
    out = {"N_blind": N, "L": L, "success_threshold": thr,
           "base": b_out, "lora": l_out}
    base_guard_ok = (b["renderable_rate"] >= 0.980 and
                     b["f1_all50_raw"] >= base_hist["f1_all50_raw"])
    if not base_guard_ok:
        out["verdict"] = "failure"
        out["reason"] = "base control degraded (guard breached)"
    elif l["renderable_rate"] < 0.980 or l["f1_all50_raw"] < base_hist["f1_all50_raw"]:
        out["verdict"] = "failure"
        out["reason"] = "guard breached"
    elif N < 4:
        out["verdict"] = "uncertain"
        out["reason"] = "N_blind < 4"
    elif abs(N - 13) > 3:
        out["verdict"] = "uncertain"
        out["reason"] = "N_blind far from historical baseline (|N-13|>3)"
    elif L <= thr:
        out["verdict"] = "success"
    elif L >= N:
        out["verdict"] = "failure"
        out["reason"] = "A+C not reduced"
    else:
        out["verdict"] = "uncertain"
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
