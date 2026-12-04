#!/usr/bin/env python3
"""End-to-end pipeline test: blind mapping + E sidecar -> stitch -> tally.

Covers the deterministic failure mode found in review round 6: E parts have
no triptych, so they must enter labels mechanically from e_parts.json, and
stitch must refuse borderline/unlocked-hash inputs.

Run: python3 scripts/test_h002_pipeline.py
"""
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "research/h002-pilot-5k/freeze-manifest.json"
HELDOUT = ROOT / "_tmp/20261204-ac-overlays/data/heldout.jsonl"
MAN = json.loads(MANIFEST.read_text())
RAW = json.loads((ROOT / "runs/h002-baseline-full50/ac-labels.json").read_text())["labels"]
IDS = sorted(RAW)
E_BASE = {"00306516"}
SICK = [p for p, v in RAW.items() if ("A" in v["tags"] or "C" in v["tags"])]
TMP = Path(tempfile.mkdtemp())


def write(name, obj):
    p = TMP / name
    p.write_text(json.dumps(obj))
    return p


def make_eval(unrenderable, adapter):
    rows = [{"part_id": p, "renderable": p not in unrenderable,
             "line_f1": None if p in unrenderable else 0.9,
             "gen_status": "empty" if p in unrenderable else "ok",
             "svg_written": p not in unrenderable,
               "svg_present": p not in unrenderable} for p in IDS]
    rep = {"adapter": adapter, "adapter_sha256": "base" if adapter == "base" else "a" * 64,
           "adapter_binding": None if adapter == "base" else
           {"checkpoint": "checkpoint-500", "attempt_id": "train-att",
            "config_sha256": MAN["files"]["configs/lora_h002_finetune.yaml"],
            "seed": 42, "step": 500,
            "base_model_revision": MAN["model_revision"],
            "adapter_sha256": "a" * 64,
                             "data_sha256": MAN["data"]["h002_finetune_1000.jsonl"]},
           "base_model_revision": MAN["model_revision"],
           "data_sha256": MAN["data"]["heldout.jsonl"],
           "eval_size": 512, "tol": 2.0, "ink_threshold": 200,
           "max_new_tokens": 30000,
           "device_name": "L4", "model_dtype": "torch.bfloat16",
           "attempt_id": "eval-att", "registered": True,
           "training_attempt_id": None if adapter == "base" else "train-att",
           "rows": rows}
    return rep


mapping, e_parts, case_lines = {}, [], []
cid = 0
for arm in ("base", "lora"):
    for p in IDS:
        if arm == "base" and p in E_BASE:
            e_parts.append({"arm": arm, "part_id": p})
            continue
        cid += 1
        case = f"case-{cid:03d}"
        mapping[case] = {"arm": arm, "part_id": p}
        tags = ["A"] if (arm == "base" and p in SICK) else ["none"]
        case_lines.append(json.dumps({"case_id": case, "tags": tags,
                                      "note": "t", "borderline": False}))
cases = TMP / "cases.jsonl"
cases.write_text("\n".join(case_lines) + "\n")
cases_sha = hashlib.sha256(cases.read_bytes()).hexdigest()
write("mapping.json", mapping)
write("e_parts.json", e_parts)
idx = TMP / "cases_index.json"
idx.write_text(json.dumps({f"case-{i:03d}": "o" * 64 for i in range(1, cid + 1)}))
(TMP / "calib.json").write_text(json.dumps({"n": 10, "agree": 9, "rate": 0.9,
                                            "threshold": 0.8, "passed": True}))


def stitch(arm, out, sha=None, cases_path=None):
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts/h002_stitch_labels.py"),
         "--mapping", str(TMP / "mapping.json"),
         "--e-parts", str(TMP / "e_parts.json"),
         "--cases", str(cases_path or cases),
         "--locked-cases-sha256", sha or cases_sha,
         "--cases-index", str(TMP / "cases_index.json"),
         "--arm", arm, "--out", str(out)], capture_output=True, text=True)


for arm in ("base", "lora"):
    r = stitch(arm, TMP / f"{arm}.json")
    assert r.returncode == 0, r.stderr
    lab = json.loads((TMP / f"{arm}.json").read_text())
    assert lab["locked"] is True and lab["n"] == 50, (arm, lab["n"])
    assert {p for p, v in lab["labels"].items() if "E" in v["tags"]} == \
        (E_BASE if arm == "base" else set()), arm

# borderline must be refused
b = TMP / "border.jsonl"
lines = [json.loads(l) for l in cases.read_text().splitlines()]
lines[0]["borderline"] = True
b.write_text("\n".join(json.dumps(x) for x in lines) + "\n")
b_sha = hashlib.sha256(b.read_bytes()).hexdigest()
assert stitch("base", TMP / "x.json", sha=b_sha, cases_path=b).returncode != 0
# changed hash must be refused
assert stitch("base", TMP / "x.json", sha="0" * 64).returncode != 0

# raw lineage outputs: both lineages identical to the locked labels for each case
blab = json.loads((TMP / "base.json").read_text())["labels"]
llab = json.loads((TMP / "lora.json").read_text())["labels"]
ra, rb = [], []
for cid, m in mapping.items():
    tags = (blab if m["arm"] == "base" else llab)[m["part_id"]]["tags"]
    line = json.dumps({"case_id": cid, "tags": tags})
    ra.append(line); rb.append(line)
truth = {}
for j in range(1, 11):
    cid = f"calib-{j:02d}"
    cls = "A" if j <= 3 else ("C" if j <= 6 else "none")
    truth[cid] = cls
    for out in (ra, rb):
        out.append(json.dumps({"case_id": cid, "tags": [cls]}))
raw_a = TMP / "raw_a.jsonl"; raw_a.write_text("\n".join(ra) + "\n")
raw_b = TMP / "raw_b.jsonl"; raw_b.write_text("\n".join(rb) + "\n")
truth_f = TMP / "truth.json"; truth_f.write_text(json.dumps(truth))
lora_ev = write("lora_eval.json", make_eval(set(), "runs/h002-finetune/adapter"))
base_ev = write("base_eval.json", make_eval(E_BASE, "base"))
att = TMP / "attempts"; att.mkdir()
(att / "eval-lora-aaaa-n50.json").write_text(json.dumps({"attempt_id": "eval-att", "registered": True}))
train_marker = TMP / "train_marker.json"
train_marker.write_text(json.dumps({"attempt_id": "train-att"}))
cipher = TMP / "mapping.enc"; cipher.write_bytes((TMP / "mapping.json").read_bytes())
commit = TMP / "commitment.json"
subprocess.run([sys.executable, str(ROOT / "scripts/h002_commit_labels.py"),
                "--cases", str(cases), "--cases-index", str(idx),
                "--mapping-ciphertext", str(cipher), "--out", str(commit)],
               check=True, capture_output=True)
export = subprocess.run(
    [sys.executable, str(ROOT / "scripts/h002_export_run_manifest.py"),
     "--attempts-dir", str(att), "--attempts-file", str(train_marker),
     "--cases", str(cases), "--mapping", str(TMP / "mapping.json"),
     "--cases-index", str(idx), "--calibration", str(TMP / "calib.json"),
     "--lora-eval", str(lora_ev),
     "--base-eval", str(base_ev),
     "--mapping-ciphertext", str(cipher),
     "--raw-a", str(raw_a), "--raw-b", str(raw_b), "--truth", str(truth_f),
     "--commitment", str(commit),
     "--out", str(TMP / "run_manifest.json")],
    capture_output=True, text=True)
assert export.returncode == 0, export.stderr
r = subprocess.run(
    [sys.executable, str(ROOT / "scripts/h002_tally.py"),
     str(TMP / "base.json"), str(TMP / "lora.json"),
     str(lora_ev), str(base_ev),
     str(HELDOUT), str(MANIFEST), str(TMP / "calib.json"),
     str(TMP / "run_manifest.json"),
     str(raw_a), str(raw_b), str(truth_f), str(TMP / "mapping.json"),
     str(commit)],
    capture_output=True, text=True)
assert r.returncode == 0, r.stderr[-600:]
out = json.loads(r.stdout)
assert out["N_blind"] == 13 and out["L"] == 0 and out["verdict"] == "success", out

print("PIPELINE TEST PASS: E sidecar -> stitch (50/50, E by instrument) -> "
      "tally success; borderline & hash-change refused")
