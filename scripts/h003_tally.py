#!/usr/bin/env python3
"""h003-B verdict tally (fixed thresholds; no dynamic baseline).

Frozen: N (vector A/C on h002 base) must equal 17 -> otherwise uncertain.
success: L <= 8; failure: L >= 17; 9-16: uncertain. Guards first.
Vector instrument: scripts/h003_vector_ac.py (A_frac>0.01 or C_ang>10 deg).

Usage:
  python3 scripts/h003_tally.py --lora-eval L --base-eval B \
      --lora-gen-dir GEN --base-gen-dir BGEN --heldout H \
      --manifest research/h003-structural/freeze-manifest.json --out OUT
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import h003_vector_ac as v  # noqa: E402

F1_MIN = 0.8564653866435797
RENDER_MIN = 0.980
N_FROZEN = 17
SUCCESS_MAX = 8


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def vector_flags(gt, gen_dir, renderable_ids):
    flags = {}
    for part, gsvg in gt.items():
        if part not in renderable_ids:
            flags[part] = "E"
            continue
        gf = Path(gen_dir) / f"{part}_gen.svg"
        if not gf.exists():
            flags[part] = "E"
            continue
        af, ca = v.ac_metrics(gsvg, gf.read_text())
        flags[part] = "A" if af > v.EXTRA_FRAC else ("C" if ca > v.ANG_C else "none")
    return flags


def ac_count(flags):
    return sum(1 for t in flags.values() if t in ("A", "C"))


def check_report(rep, man, arm, lora):
    assert len(rep["rows"]) == 50, f"{arm}: n != 50"
    assert rep.get("base_model_revision") == man["model_revision"], f"{arm}: revision"
    assert "L4" in str(rep.get("device_name")), f"{arm}: device"
    assert rep.get("model_dtype") == "torch.bfloat16", f"{arm}: dtype"
    if lora:
        assert rep.get("adapter") not in (None, "base"), f"{arm}: adapter"
        assert rep.get("registered") is True and rep.get("attempt_id"), f"{arm}: attempt"
        b = rep.get("adapter_binding") or {}
        assert b.get("checkpoint") == "checkpoint-500", f"{arm}: checkpoint"
        assert b.get("config_sha256") == man["files"]["configs/lora_h003_pair.yaml"], f"{arm}: config"
        assert b.get("data_sha256") == man["data"]["pairs_sha256"], f"{arm}: data"
    for r in rep["rows"]:
        assert r.get("gen_status") in ("ok", "empty"), f"{arm}/{r.get('part_id')}: status"
        assert "svg_present" in r, f"{arm}/{r.get('part_id')}: svg_present"


def main():
    ap = argparse.ArgumentParser()
    for name in ("lora-eval", "base-eval", "lora-gen-dir", "base-gen-dir",
                 "heldout", "manifest", "out"):
        ap.add_argument(f"--{name}", required=True)
    ap.add_argument("--lora-gen-hashes", required=True)
    ap.add_argument("--base-gen-hashes", required=True)
    a = ap.parse_args()
    man = json.loads(Path(a.manifest).read_text())
    errors = []
    try:
        assert sha(a.base_eval) == man["base_eval"]["sha256"], "base eval hash"
        le = json.loads(Path(a.lora_eval).read_text())
        be = json.loads(Path(a.base_eval).read_text())
        check_report(be, man, "base", lora=False)
        check_report(le, man, "lora", lora=True)
    except AssertionError as e:
        errors.append(str(e))
    if errors:
        print(json.dumps({"verdict": "uncertain", "reason": "completeness",
                          "errors": errors}, ensure_ascii=False))
        return
    gt = {}
    for line in Path(a.heldout).read_text().splitlines():
        if line.strip():
            r = json.loads(line)
            gt[Path(r["image"]).stem.split("_")[0]] = r["target"]
    if errors:
        print(json.dumps({"verdict": "uncertain", "reason": "completeness",
                          "errors": errors}, ensure_ascii=False))
        return
    errs2 = []
    for arm, rep, hpath, gdir in (("lora", le, a.lora_gen_hashes, a.lora_gen_dir),
                                  ("base", be, a.base_gen_hashes, a.base_gen_dir)):
        hashes = json.loads(Path(hpath).read_text())
        if set(hashes) != set(gt) or len(hashes) != 50:
            errs2.append(f"{arm}: hash file ids != heldout 50")
        if {r["part_id"] for r in rep["rows"]} != set(gt):
            errs2.append(f"{arm}: report ids != heldout 50")
        for r in rep["rows"]:
            pth = Path(gdir) / f'{r["part_id"]}_FrontTopRight.svg'
            want = hashes.get(r["part_id"])
            got = sha(pth) if pth.is_file() else None
            if got != want:
                errs2.append(f"{arm}/{r['part_id']}: svg hash mismatch")
            if (want is None) != (not r["renderable"]):
                errs2.append(f"{arm}/{r['part_id']}: E/renderable mismatch")
    if errs2:
        print(json.dumps({"verdict": "uncertain", "reason": "completeness",
                          "errors": errs2}, ensure_ascii=False))
        return
    l_rend = {r["part_id"] for r in le["rows"] if r["renderable"]}
    b_rend = {r["part_id"] for r in be["rows"] if r["renderable"]}
    lf = vector_flags(gt, a.lora_gen_dir, l_rend)
    bf = vector_flags(gt, a.base_gen_dir, b_rend)
    N, L = ac_count(bf), ac_count(lf)
    out = {"N_vector": N, "L_vector": L, "base_flags": bf, "lora_flags": lf,
           "guards": {"renderable": le["renderable_rate"],
                      "f1_all": le["line_f1_mean_all"]},
           "thresholds": {"N_frozen": N_FROZEN, "success_max": SUCCESS_MAX}}
    if N != N_FROZEN:
        out.update(verdict="uncertain", reason=f"N_vector={N} != frozen 17")
    elif le["renderable_rate"] < RENDER_MIN or le["line_f1_mean_all"] < F1_MIN:
        out.update(verdict="failure", reason="guard breached")
    elif L <= SUCCESS_MAX:
        out.update(verdict="success")
    elif L >= N_FROZEN:
        out.update(verdict="failure", reason="A+C not reduced")
    else:
        out.update(verdict="uncertain")
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(out, indent=2, ensure_ascii=False))
    print(json.dumps({k: out[k] for k in ("N_vector", "L_vector", "verdict", "reason")
                      if k in out}, ensure_ascii=False))


if __name__ == "__main__":
    main()
