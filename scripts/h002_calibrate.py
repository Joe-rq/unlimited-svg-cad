#!/usr/bin/env python3
"""Compute the calibration gate from the two lineage outputs.

Frozen with prereg (amendment 10). The 10 calibration cases are both arms of
5 pre-selected parts (3 historical A/C + 2 none). Agreement = identical A/C
*presence* (A or C vs not). Invalid/missing/borderline outputs count as
disagreement. passed = agree/10 >= 0.8.

Usage: python3 scripts/h002_calibrate.py \
    --a A.jsonl --b B.jsonl --mapping mapping.sealed.json \
    --calibration-parts calibration_parts.json --out calibration.json
"""
import argparse
import json
from pathlib import Path


def load(p):
    d = {}
    for line in Path(p).read_text().splitlines():
        if line.strip():
            o = json.loads(line)
            d[o["case_id"]] = o
    return d


def ac_present(tags):
    return ("A" in tags) or ("C" in tags)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--a", required=True)
    ap.add_argument("--b", required=True)
    ap.add_argument("--truth", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    A, B = load(a.a), load(a.b)
    truth = json.loads(Path(a.truth).read_text())
    valid = pos_total = pos_hit = neg_total = neg_hit = agree = 0
    detail = []
    for cid, cls in sorted(truth.items()):
        va, vb = A.get(cid), B.get(cid)
        usable = (va is not None and vb is not None
                  and not va.get("borderline") and not vb.get("borderline")
                  and "E" not in va["tags"] and "E" not in vb["tags"])
        valid += int(usable)
        if usable:
            same = ac_present(va["tags"]) == ac_present(vb["tags"])
            agree += int(same)
        both_ac = usable and ac_present(va["tags"]) and ac_present(vb["tags"])
        both_none = usable and not ac_present(va["tags"]) \
            and not ac_present(vb["tags"])
        if cls in ("A", "C"):
            pos_total += 1; pos_hit += int(both_ac)
        else:
            neg_total += 1; neg_hit += int(both_none)
        detail.append({"case_id": cid, "truth": cls, "usable": usable,
                       "both_ac": bool(both_ac), "both_none": bool(both_none)})
    out = {"n": len(truth), "valid": valid,
           "sensitivity": f"{pos_hit}/{pos_total}",
           "specificity": f"{neg_hit}/{neg_total}",
           "agreement": f"{agree}/10",
           "threshold": {"valid": 10, "sensitivity_min": "4/6",
                         "specificity_min": "3/4", "agreement_min": "8/10"},
           "passed": (valid == 10 and pos_hit >= 4 and neg_hit >= 3
                      and agree >= 8),
           "detail": detail}
    json.dump(out, open(a.out, "w"), indent=2)
    print(json.dumps({k: out[k] for k in
                      ("valid", "sensitivity", "specificity", "passed")}))


if __name__ == "__main__":
    main()
