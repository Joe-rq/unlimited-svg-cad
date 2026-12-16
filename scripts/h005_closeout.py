#!/usr/bin/env python3
"""Build a deterministic offline closeout from already-downloaded h005 rows.

This is post-hoc evidence assembly, not a replacement for the frozen evaluator.
It never invents the missing 12 base-retest rows.
"""
import hashlib
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from h005_common import mechanical_gate, paired_statistics  # noqa: E402
from scipy.stats import wilcoxon  # noqa: E402

ROWS_DIR = ROOT / "_tmp/20261216-h005-eval"
CONFIRM = ROOT / "_tmp/20261206-confirm36/confirm36.jsonl"
OUT = ROOT / "runs/h005/eval_closeout_1000.json"
MANIFEST = ROOT / "research/h005-distill/freeze-manifest-1000-utf8.json"
RECEIPT = ROOT / "research/h005-distill/prereg-1000-utf8.receipt.json"
PREREG = ROOT / "research/h005-distill/prereg.md"


def read_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines()
            if line.strip()]


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def f1(rec):
    value = rec.get("line_f1")
    return float(value) if value is not None else 0.0


def dup_values(rows):
    return [r["dup_seg_len_ratio"] for r in rows
            if r.get("vector_ok") and r.get("dup_seg_len_ratio") is not None]


def verify_frozen_chain():
    """Fail loudly if any frozen code/data/ruling file drifted before closeout."""
    manifest = json.loads(MANIFEST.read_text())
    receipt = json.loads(RECEIPT.read_text())
    if receipt.get("signed_off_by") != "Sato":
        raise SystemExit("receipt is not signed by Sato")
    if receipt.get("manifest_sha256") != sha256(MANIFEST):
        raise SystemExit("receipt manifest hash mismatch")
    if receipt.get("file_sha256") != sha256(PREREG) or \
            manifest.get("prereg_sha256") != receipt.get("file_sha256"):
        raise SystemExit("prereg hash mismatch")
    if receipt.get("code_commit") != manifest.get("code_commit"):
        raise SystemExit("code commit mismatch between receipt and manifest")
    for rel, expected in manifest["scripts"].items():
        if sha256(ROOT / rel) != expected:
            raise SystemExit(f"frozen script drift: {rel}")
    config = manifest["config"]
    if sha256(ROOT / config["path"]) != config["sha256"]:
        raise SystemExit(f"frozen config drift: {config['path']}")
    return manifest, receipt


def main():
    manifest, receipt = verify_frozen_chain()
    base = read_jsonl(ROWS_DIR / "base_rows.jsonl")
    rft = read_jsonl(ROWS_DIR / "rft_rows.jsonl")
    retest = read_jsonl(ROWS_DIR / "base_retest_rows.jsonl")
    confirm = read_jsonl(CONFIRM)[:36]
    expected_parts = [Path(r["image"]).stem for r in confirm]
    for label, rows, count in (("base", base, 36), ("rft", rft, 36),
                               ("base_retest", retest, 24)):
        if len(rows) != count or len({r["part"] for r in rows}) != count:
            raise SystemExit(f"{label}: unexpected rows or duplicate parts")
    if [r["part"] for r in base] != expected_parts or \
            [r["part"] for r in rft] != expected_parts:
        raise SystemExit("base/RFT order differs from frozen confirm 36")

    retest_by_part = {r["part"]: r for r in retest}
    missing_retest = [p for p in expected_parts if p not in retest_by_part]
    mismatches = [b["part"] for b in base if b["part"] in retest_by_part and
                  (b.get("gen_sha256") != retest_by_part[b["part"]].get("gen_sha256")
                   or b.get("status") != retest_by_part[b["part"]].get("status"))]
    incomplete = [r["part"] for rows in (base, rft, retest) for r in rows
                  if r.get("status") not in ("ok", "unrenderable")]

    binding_path = ROOT / "_tmp/h005-binding-1000.json"
    smoke_path = ROOT / "_tmp/h005-smoke-1000.json"
    loss_path = ROOT / "_tmp/h005-loss-1000.json"
    length_path = ROOT / "_tmp/h005-length-remote-1000.json"
    binding = json.loads(binding_path.read_text())
    smoke = json.loads(smoke_path.read_text())
    loss = json.loads(loss_path.read_text())
    if binding.get("data_sha256") != manifest["datasets"]["train_rft_1000"]["sha256"]:
        raise SystemExit("adapter binding training-data hash mismatch")
    if binding.get("routed_expert_target_count") != 0 or any(
            ".mlp.experts." in name for name in binding.get("target_modules", [])):
        raise SystemExit("adapter binding includes routed experts")
    if not any(".mlp.shared_experts." in name
               for name in binding.get("target_modules", [])):
        raise SystemExit("adapter binding lacks shared-expert targets")
    smoke_ok = bool(smoke.get("pre", {}).get("guard_pass")
                    and smoke.get("post", {}).get("guard_pass"))
    loss_ok = bool(loss.get("finite") and loss.get("decreased")
                   and not loss.get("stopped_by_guard"))

    base_f1 = [f1(r) for r in base]
    rft_f1 = [f1(r) for r in rft]
    stats = paired_statistics(base_f1, rft_f1, n_boot=10000, seed=42)
    stats["base_renderable_rate"] = sum(bool(r.get("renderable")) for r in base) / 36
    stats["rft_renderable_rate"] = sum(bool(r.get("renderable")) for r in rft) / 36
    differences = [r - b for b, r in zip(base_f1, rft_f1)]
    stats["wilcoxon_p"] = float(wilcoxon(
        rft_f1, base_f1, zero_method="wilcox", alternative="greater"
    ).pvalue) if any(d != 0 for d in differences) else 1.0

    integrity = (not missing_retest and not mismatches and not incomplete
                 and smoke_ok and loss_ok)
    gate = mechanical_gate(stats, stats["rft_renderable_rate"], integrity, 36)
    quality_failures = [key for key in
                        ("renderable", "line_f1", "wins_gt_losses",
                         "significant", "no_severe_degradation")
                        if not gate["checks"][key]]
    base_dup, rft_dup = dup_values(base), dup_values(rft)
    review_indices = sorted(random.Random(42).sample(range(36), 4))

    source_paths = [
        ROWS_DIR / "base_rows.jsonl", ROWS_DIR / "rft_rows.jsonl",
        ROWS_DIR / "base_retest_rows.jsonl", CONFIRM,
        binding_path, smoke_path, loss_path, length_path,
        ROOT / "runs/h005/train_rft_1000.jsonl",
        ROOT / "runs/h005/calibration-1000.json",
        ROOT / "research/h005-distill/freeze-manifest-1000-utf8.json",
        ROOT / "research/h005-distill/prereg-1000-utf8.receipt.json",
    ]
    source_paths.extend(ROOT / rel for rel in manifest["scripts"])
    source_paths.extend([ROOT / manifest["config"]["path"], PREREG])
    report = {
        "report_type": "offline_closeout_not_frozen_evaluator_output",
        "protocol": "hf-greedy-30000_512px_2px_ink200_v1",
        "closeout_decision": "Sato: close on existing evidence; no further GPU spend (2026-12-16)",
        "frozen_chain": {
            "verified": True,
            "manifest": str(MANIFEST.relative_to(ROOT)),
            "manifest_sha256": sha256(MANIFEST),
            "receipt": str(RECEIPT.relative_to(ROOT)),
            "receipt_signed_off_by": receipt["signed_off_by"],
            "code_commit": manifest["code_commit"],
            "prereg_sha256": manifest["prereg_sha256"],
            "config_sha256": manifest["config"]["sha256"],
            "verified_script_count": len(manifest["scripts"]),
        },
        "n": 36,
        "coverage": {"base": len(base), "rft": len(rft),
                     "base_retest": len(retest)},
        "summary": stats,
        "paired_rows": [{"part": b["part"], "base_f1": f1(b), "rft_f1": f1(r),
                         "diff": f1(r) - f1(b)} for b, r in zip(base, rft)],
        "rft_unrenderable_parts": [r["part"] for r in rft if not r.get("renderable")],
        "severe_degradation_parts": [r["part"] for b, r in zip(base, rft)
                                     if f1(r) - f1(b) < -0.10 - 1e-12],
        "dup_summary": {
            "base_measurable": len(base_dup), "rft_measurable": len(rft_dup),
            "base_unmeasurable": 36 - len(base_dup),
            "rft_unmeasurable": 36 - len(rft_dup),
            "base_mean": sum(base_dup) / len(base_dup) if base_dup else None,
            "rft_mean": sum(rft_dup) / len(rft_dup) if rft_dup else None,
        },
        "base_retest_exact_for_completed": not mismatches,
        "base_retest_mismatches": mismatches,
        "missing_base_retest_parts": missing_retest,
        "incomplete_parts": incomplete,
        "smoke_ok": smoke_ok, "loss_ok": loss_ok,
        "integrity": integrity,
        "quality_gate": "failure",
        "quality_gate_failures": quality_failures,
        "mechanical_gate": gate,
        "verdict_note": "Complete base/RFT rows conclusively fail quality gates; missing base-retest rows keep the frozen mechanical integrity verdict uncertain.",
        "adapter": "/data/runs/h005-rft-1000/adapter",
        "adapter_binding": binding,
        "manual_review": {
            "status": "pending_human_not_performed",
            "parts": [confirm[i]["image"] for i in review_indices],
            "sampling": "ceil(n/10), random.Random(42), sorted indices",
        },
        "limitations": [
            "Non-blind, previously seen confirm 36; no independent generalization claim.",
            "12 base-retest rows are missing after Modal spend-limit stop; no final frozen evaluator report exists.",
            "Manual structural review was not performed; dup summaries are automatic metrics only.",
            "No DPO or further RFT tuning was run.",
        ],
        "source_sha256": {str(p.relative_to(ROOT)): sha256(p) for p in source_paths},
        "rows": [{"part": b["part"], "base": b, "rft": r,
                  "base_retest": retest_by_part.get(b["part"]),
                  "paired_f1_diff": f1(r) - f1(b)}
                 for b, r in zip(base, rft)],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"out": str(OUT.relative_to(ROOT)),
                      "sha256": sha256(OUT), "coverage": report["coverage"],
                      "quality_gate": report["quality_gate"],
                      "quality_gate_failures": quality_failures,
                      "mechanical_verdict": gate["verdict"],
                      "summary": stats}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
