#!/usr/bin/env python3
"""Self-test for scripts/h002_tally.py against the frozen decision rules.

Frozen with research/h002-pilot-5k/prereg.md (amendment 7). Run:
  python3 scripts/test_h002_tally.py
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE_LABELS_RAW = ROOT / "runs/h002-baseline-full50/ac-labels.json"
MANIFEST = ROOT / "research/h002-pilot-5k/freeze-manifest.json"
HELDOUT = ROOT / "_tmp/20261204-ac-overlays/data/heldout.jsonl"
TMP = Path(tempfile.mkdtemp())
import hashlib
_idx = TMP / "cases_index.json"; _idx.write_text('{"case-001": "o"}')
_cas = TMP / "cases.jsonl"; _cas.write_text('{"case_id":"case-001"}\n')
_map = TMP / "mapping.json"; _map.write_text('{"case-001":"x"}')
IDX_SHA = hashlib.sha256(_idx.read_bytes()).hexdigest()
CASE_SHA = hashlib.sha256(_cas.read_bytes()).hexdigest()
MAP_SHA = hashlib.sha256(_map.read_bytes()).hexdigest()
MAN = json.loads(MANIFEST.read_text())
RAW = json.loads(BASE_LABELS_RAW.read_text())["labels"]
IDS = sorted(RAW)
SICK = ["00041959", "00138560", "00145272", "00329618", "00351870",
        "00379809", "00416466", "00611940", "00894924", "00955664",
        "00277525", "00494164", "00583441"]
BASE_E = {"00306516"}  # historical base runaway, no SVG


def locked(tags_by_part, from_raw=False):
    default = (lambda p: RAW[p]["tags"]) if from_raw else (lambda p: ["none"])
    return {"locked": True,
            "locked_cases_sha256": CASE_SHA,
            "cases_index_sha256": IDX_SHA,
            "mapping_sha256": MAP_SHA,
            "labels": {p: {"tags": tags_by_part.get(p, default(p))} for p in IDS}}


def make_eval(f1=0.9, unrenderable=(), adapter="base", with_status=True):
    rows = []
    for p in IDS:
        bad = p in unrenderable
        row = {"part_id": p, "renderable": not bad,
               "line_f1": None if bad else f1}
        if with_status:
            row.update(gen_status="empty" if bad else "ok",
                       svg_written=not bad, svg_present=not bad)
        rows.append(row)
    rep = {"adapter": adapter,
           "adapter_sha256": "base" if adapter == "base" else "a" * 64,
           "base_model_revision": MAN["model_revision"],
           "data_sha256": MAN["data"]["heldout.jsonl"],
           "eval_size": 512, "tol": 2.0, "ink_threshold": 200,
           "max_new_tokens": 30000,
           "device_name": "L4", "model_dtype": "torch.bfloat16",
           "attempt_id": "eval-att", "registered": True,
           "training_attempt_id": None if adapter == "base" else "train-att",
           "rows": rows}
    if adapter != "base":
        rep["adapter_binding"] = {"checkpoint": "checkpoint-500",
                                  "attempt_id": "train-att",
                                  "config_sha256": MAN["files"]["configs/lora_h002_finetune.yaml"],
                                  "seed": 42, "step": 500,
                                  "base_model_revision": MAN["model_revision"],
                                  "adapter_sha256": "a" * 64,
                                  "data_sha256": MAN["data"]["h002_finetune_1000.jsonl"]}
    return rep


def raw_fixtures(base_labels, lora_labels):
    mapping, ra, rb = {}, [], []
    for i, p in enumerate(IDS):
        for arm, lab in (("base", base_labels), ("lora", lora_labels)):
            cid = f"{arm[0]}-{i:03d}"
            tags = lab["labels"].get(p, {"tags": ["none"]})["tags"]
            line = json.dumps({"case_id": cid, "tags": tags})
            ra.append(line); rb.append(line)
            mapping[cid] = {"arm": arm, "part_id": p}
    truth = {}
    for j in range(1, 11):
        cid = f"calib-{j:02d}"
        cls = "A" if j <= 3 else ("C" if j <= 6 else "none")
        truth[cid] = cls
        ra.append(json.dumps({"case_id": cid, "tags": [cls]}))
        rb.append(json.dumps({"case_id": cid, "tags": [cls]}))
    fa = TMP / "raw_a.jsonl"; fa.write_text("\n".join(ra) + "\n")
    fb = TMP / "raw_b.jsonl"; fb.write_text("\n".join(rb) + "\n")
    ft = TMP / "truth.json"; ft.write_text(json.dumps(truth))
    fm = TMP / "mapping_public.json"; fm.write_text(json.dumps(mapping))
    return fa, fb, ft, fm


def run(base_labels, lora_labels, lora_eval, base_eval=None, manifest=None):
    calib = TMP / "calib.json"
    calib.write_text(json.dumps({"n": 10, "valid": 10, "agree": 9, "rate": 0.9,
                                 "positive_hit": 5, "threshold": 0.8,
                                 "passed": True}))
    files = {"b": base_labels, "l": lora_labels, "le": lora_eval,
             "be": base_eval or make_eval(unrenderable=BASE_E)}
    paths = {}
    for name, obj in files.items():
        p = TMP / f"{name}.json"
        p.write_text(json.dumps(obj))
        paths[name] = p
    ra, rb, ft, fm = raw_fixtures(base_labels, lora_labels)
    cipher = TMP / "mapping.enc"; cipher.write_bytes(b"sealed")
    import subprocess as _sp
    commit_out = TMP / "commitment.json"
    _sp.run([sys.executable, str(ROOT / "scripts/h002_commit_labels.py"),
             "--cases", str(_cas), "--cases-index", str(_idx),
             "--mapping-ciphertext", str(cipher), "--out", str(commit_out)],
            check=True, capture_output=True)
    rm = TMP / "run_manifest.json"
    rm.write_text(json.dumps({"attempts": [
        {"attempt_id": "train-att", "kind": "train", "registered": True},
        {"attempt_id": "eval-att", "kind": "eval", "registered": True}],
        "cases_sha256": CASE_SHA, "mapping_sha256": MAP_SHA,
        "cases_index_sha256": IDX_SHA,
        "calibration_sha256": hashlib.sha256(calib.read_bytes()).hexdigest(),
        "lora_eval_sha256": hashlib.sha256(paths["le"].read_bytes()).hexdigest(),
        "base_eval_sha256": hashlib.sha256(paths["be"].read_bytes()).hexdigest(),
        "raw_a_sha256": hashlib.sha256(ra.read_bytes()).hexdigest(),
        "raw_b_sha256": hashlib.sha256(rb.read_bytes()).hexdigest(),
        "truth_sha256": hashlib.sha256(ft.read_bytes()).hexdigest(),
        "mapping_ciphertext_sha256": hashlib.sha256(cipher.read_bytes()).hexdigest(),
        "commitment_sha256": hashlib.sha256(commit_out.read_bytes()).hexdigest()}))
    mp = MANIFEST
    if manifest is not None:
        p = TMP / "manifest.json"
        p.write_text(json.dumps(manifest))
        mp = p
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts/h002_tally.py"),
         str(paths["b"]), str(paths["l"]), str(paths["le"]), str(paths["be"]),
         str(HELDOUT), str(mp), str(calib), str(rm),
         str(ra), str(rb), str(ft), str(fm), str(commit_out)], capture_output=True, text=True)


def ok(r):
    assert r.returncode == 0, r.stderr[-600:]
    return json.loads(r.stdout)


lora_ok = lambda **kw: make_eval(adapter="runs/h002-finetune/adapter", **kw)

out = ok(run(locked({}, True), locked({}), lora_ok()))
assert out["N_blind"] == 13 and out["success_threshold"] == 6, out
assert out["verdict"] == "success" and out["L"] == 0, out

for n, want in [(6, "success"), (7, "uncertain"), (12, "uncertain"), (13, "failure")]:
    out = ok(run(locked({}, True), locked({p: ["A"] for p in SICK[:n]}), lora_ok()))
    assert out["L"] == n and out["verdict"] == want, (n, out)

out = ok(run(locked({}, True), locked({p: ["A"] for p in SICK[:6]}), lora_ok(f1=0.1)))
assert out["verdict"] == "failure" and out["reason"] == "guard breached", out

out = ok(run(locked({}, True), locked({"00186798": ["E"]}),
             lora_ok(unrenderable={"00186798"})))
assert out["L"] == 0 and out["verdict"] == "success", out

tags = {p: ["A"] for p in SICK[:6]}
tags.update({p: ["E"] for p in SICK[6:]})
out = ok(run(locked({}, True), locked(tags), lora_ok(unrenderable=set(SICK[6:]))))
assert out["L"] == 13 and out["verdict"] == "failure", out

small = {p: ["none"] for p in SICK}
small.update({p: ["A"] for p in SICK[:3]})
out = ok(run(locked(small, True), locked({}), lora_ok()))
assert out["N_blind"] == 3 and out["verdict"] == "uncertain", out
out = ok(run(locked(small, True), locked({}), lora_ok(f1=0.1)))
assert out["verdict"] == "failure", out

# ---- loud failures -------------------------------------------------------
assert run(locked({}, True), locked({"00186798": ["E"]}), lora_ok()).returncode != 0
assert run(locked({}, True), locked({}), lora_ok(with_status=False)).returncode != 0
bad_lora = lora_ok(); del bad_lora["adapter_binding"]
assert run(locked({}, True), locked({}), bad_lora).returncode != 0
bad_lora = lora_ok(); bad_lora["eval_size"] = 256
assert run(locked({}, True), locked({}), bad_lora).returncode != 0
bad_base = make_eval(unrenderable=BASE_E); bad_base["adapter"] = "runs/x"
assert run(locked({}, True), locked({}), lora_ok(), base_eval=bad_base).returncode != 0
unlocked = {"labels": {p: {"tags": ["none"]} for p in IDS}}
assert run(unlocked, locked({}), lora_ok()).returncode != 0
bad = locked({}, True); del bad["labels"]["00186798"]
r = run(bad, locked({}), lora_ok())
assert r.returncode == 3, r.stderr
assert json.loads(r.stdout)["verdict"] == "uncertain"
tampered = json.loads(json.dumps(MAN)); tampered["baseline_eval"]["sha256"] = "0" * 64
assert run(locked({}, True), locked({}), lora_ok(), manifest=tampered).returncode != 0

# calibration failure -> uncertain verdict, registration terminal
calib_bad = TMP / "calib_bad.json"
calib_bad.write_text(json.dumps({"n": 10, "agree": 7, "rate": 0.7,
                                 "threshold": 0.8, "passed": False}))
ra2, rb2, ft2, fm2 = raw_fixtures(locked({}, True), locked({}))
cipher2 = TMP / "mapping2.enc"; cipher2.write_bytes(b"sealed2")
commit2 = TMP / "commitment2.json"
subprocess.run([sys.executable, str(ROOT / "scripts/h002_commit_labels.py"),
                "--cases", str(_cas), "--cases-index", str(_idx),
                "--mapping-ciphertext", str(cipher2), "--out", str(commit2)],
               check=True, capture_output=True)
p = TMP / "b.json"; p.write_text(json.dumps(locked({}, True)))
p2 = TMP / "l.json"; p2.write_text(json.dumps(locked({})))
p3 = TMP / "le.json"; p3.write_text(json.dumps(lora_ok()))
p4 = TMP / "be.json"; p4.write_text(json.dumps(make_eval(unrenderable=BASE_E)))
rm2 = TMP / "run_manifest2.json"
rm2.write_text(json.dumps({"attempts": [
    {"attempt_id": "train-att", "kind": "train", "registered": True},
    {"attempt_id": "eval-att", "kind": "eval", "registered": True}],
    "cases_sha256": CASE_SHA, "mapping_sha256": MAP_SHA,
    "cases_index_sha256": IDX_SHA,
    "calibration_sha256": hashlib.sha256(calib_bad.read_bytes()).hexdigest(),
    "lora_eval_sha256": hashlib.sha256(p3.read_bytes()).hexdigest(),
    "base_eval_sha256": hashlib.sha256(p4.read_bytes()).hexdigest(),
    "raw_a_sha256": hashlib.sha256(ra2.read_bytes()).hexdigest(),
    "raw_b_sha256": hashlib.sha256(rb2.read_bytes()).hexdigest(),
    "truth_sha256": hashlib.sha256(ft2.read_bytes()).hexdigest(),
    "mapping_ciphertext_sha256": hashlib.sha256(cipher2.read_bytes()).hexdigest(),
    "commitment_sha256": hashlib.sha256(commit2.read_bytes()).hexdigest()}))
r = subprocess.run([sys.executable, str(ROOT / "scripts/h002_tally.py"),
                    str(p), str(p2), str(p3), str(p4), str(HELDOUT),
                    str(MANIFEST), str(calib_bad), str(rm2),
                    str(ra2), str(rb2), str(ft2), str(fm2), str(commit2)], capture_output=True, text=True)
assert r.returncode == 0 and json.loads(r.stdout)["reason"].startswith("calibration"), r.stdout

print("ALL TALLY TESTS PASS: N=13 thr=6; 6/7-12/13 bands; guard priority incl. N<4; "
      "E exclusion & paired L=13; N<4; locked schema; E/eval cross-check; "
      "gen terminal state; adapter binding; scoring params; base-retest identity; "
      "ID set; manifest hash binding")
