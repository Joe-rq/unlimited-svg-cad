#!/usr/bin/env python3
"""h009 (#35): seal the training-probe freeze manifest.

Binds, in one JSON: the prereg (file SHA-256 + its dedicated commit), the code commit,
the probe scripts and the frozen evaluation scripts, the training config, the frozen
1,000-view train subset (summary + train.jsonl + items.jsonl), the frozen #32/#33
evaluation artifacts, the length-smoke readings + chosen max_seq_len, the #32 model
snapshot digest, and the dual-lineage review artifacts.

  uv run --no-project python -I scripts/h009_probe_freeze.py \
      --prereg-commit <prereg commit> \
      --review research/h009-dimensioned-svg/review/issue35-...-gpt.md \
      --review research/h009-dimensioned-svg/review/issue35-...-step5.md
Writes research/h009-dimensioned-svg/freeze-manifest.json (deterministic, no timestamp
in the hashed part; created_at is informational).
"""
import argparse
import datetime as dt
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

PROBE_SCRIPTS = [
    "scripts/h009_fetch_draftforge_train.py",
    "scripts/h009_make_train_subset.py",
    "scripts/h009_length_smoke.py",
    "scripts/h009_make_length_smoke_bundle.py",
    "scripts/h009_train_probe.py",
    "scripts/h009_probe_infer.py",
    "scripts/h009_probe_report.py",
    "scripts/h009_make_train_bundle.py",
    "scripts/h009_make_probe_bundle.py",
    "scripts/h009_probe_common.py",
    "scripts/test_h009_fetch_draftforge_train.py",
    "scripts/test_h009_make_train_subset.py",
    "scripts/test_h009_probe_pipeline.py",
]
FROZEN_EVAL_SCRIPTS = [
    "scripts/eval_render.py",
    "scripts/h009_score.py",
    "scripts/h009_dim_metrics.py",
    "scripts/h006_ood_score.py",
    "scripts/h009_make_subset.py",
    "scripts/h005_common.py",
    "scripts/train_lora.py",
    "scripts/infer_service.py",
    "scripts/deploy_bestofn.py",
    "scripts/h007_modelscope_bench.py",
    "scripts/h009_modelscope_infer.py",
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def git_head() -> str:
    return subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                          capture_output=True, text=True, check=True).stdout.strip()


def entry(rel: str, with_sha: bool = True) -> dict:
    p = ROOT / rel
    if not p.is_file():
        raise SystemExit(f"missing frozen file: {rel}")
    out = {"path": rel}
    if with_sha:
        out["sha256"] = sha256_file(p)
    return out


def select_case(cases: list) -> dict | None:
    """Frozen rule: from 8192 down, the first case with status ok, peak_reserved <= 22.5 GiB
    and 1000 * step_seconds_median <= 4 h."""
    for case in sorted(cases, key=lambda c: -c["case"]):
        if (case["status"] == "ok" and case.get("peak_reserved_gib") is not None
                and case["peak_reserved_gib"] <= 22.5
                and case.get("step_seconds_median") is not None
                and 1000 * case["step_seconds_median"] <= 4 * 3600):
            return case
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--prereg", default="research/h009-dimensioned-svg/prereg.md")
    ap.add_argument("--prereg-commit", required=True)
    ap.add_argument("--train-subset-summary",
                    default="docs/experiments/exp006-training-probe/train-subset.json")
    ap.add_argument("--train-jsonl", default="data/draftforge-train-subset/train.jsonl")
    ap.add_argument("--train-items", default="data/draftforge-train-subset/items.jsonl")
    ap.add_argument("--config", default="docs/experiments/exp006-training-probe/config.json")
    ap.add_argument("--length-smoke",
                    default="docs/experiments/exp006-training-probe/length_smoke.json")
    ap.add_argument("--base-env", default="_tmp/20261219-issue32/modelscope/full/out/env.json")
    ap.add_argument("--review", action="append", default=[])
    ap.add_argument("--out", default="research/h009-dimensioned-svg/freeze-manifest.json")
    args = ap.parse_args()
    if not args.review:
        raise SystemExit("--review is required (dual-lineage review artifacts)")

    prereg = ROOT / args.prereg
    if not prereg.is_file():
        raise SystemExit(f"missing prereg: {prereg}")
    smoke = json.loads((ROOT / args.length_smoke).read_text(encoding="utf-8"))
    chosen = select_case(smoke["cases"])
    if chosen is None:
        raise SystemExit("no length-smoke case satisfies the frozen selection rule")
    config = json.loads((ROOT / args.config).read_text(encoding="utf-8"))
    if config["max_seq_len"] != chosen["case"]:
        raise SystemExit(f"config max_seq_len {config['max_seq_len']} != selected {chosen['case']}")
    train_summary = json.loads((ROOT / args.train_subset_summary).read_text(encoding="utf-8"))
    if train_summary["rules"]["max_seq_len"] != chosen["case"]:
        raise SystemExit("train subset was not derived for the selected max_seq_len")
    if sha256_file(ROOT / args.train_jsonl) != train_summary["files"]["train_jsonl_sha256"]:
        raise SystemExit("train.jsonl sha256 differs from the subset summary")
    if sha256_file(ROOT / args.train_items) != train_summary["files"]["items_sha256"]:
        raise SystemExit("train subset items.jsonl sha256 differs from the summary")
    eval_summary = json.loads((ROOT / "docs/experiments/exp003-dimensioned-baseline/subset.json")
                              .read_text(encoding="utf-8"))

    env_path = ROOT / args.base_env
    base_env = json.loads(env_path.read_text(encoding="utf-8")) if env_path.is_file() else None
    manifest = {
        "schema": "h009-probe-freeze-manifest-v1",
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "prereg_id": "20261220-h009-training-probe",
        "prereg": entry(args.prereg),
        "prereg_commit": args.prereg_commit,
        "code_commit": git_head(),
        "probe_scripts": {rel: entry(rel)["sha256"] for rel in PROBE_SCRIPTS},
        "frozen_eval_scripts": {rel: entry(rel)["sha256"] for rel in FROZEN_EVAL_SCRIPTS},
        "config": {"path": args.config, "sha256": sha256_file(ROOT / args.config),
                   "parsed": config},
        "length_smoke": {
            "path": args.length_smoke, "sha256": sha256_file(ROOT / args.length_smoke),
            "selection_rule": "from 8192 down: first case with status ok, peak_reserved_gib "
                              "<= 22.5 and 1000 * step_seconds_median <= 4 h",
            "selected_max_seq_len": chosen["case"],
            "budget_tokens": {"3072": 2011, "4096": 3035, "8192": 7131}[str(chosen["case"])],
            "readings": [{k: c.get(k) for k in ("case", "status", "peak_allocated_gib",
                                                "peak_reserved_gib", "step_seconds_median")}
                         for c in smoke["cases"]],
        },
        "train_subset": {
            "summary": entry(args.train_subset_summary),
            "train_jsonl_sha256": sha256_file(ROOT / args.train_jsonl),
            "items_jsonl_sha256": sha256_file(ROOT / args.train_items),
            "train_manifest": entry("research/h009-dimensioned-svg/draftforge-train-manifest.json"),
            "candidates_sha256": train_summary["candidates_source"]["candidates_sha256"],
            "n_views": train_summary["subset"]["n"],
            "families": train_summary["subset"]["families"],
            "isolation": train_summary["isolation"],
        },
        "eval_subset": {
            "summary": entry("docs/experiments/exp003-dimensioned-baseline/subset.json"),
            "items_sha256": eval_summary["files"]["items_sha256"],
        },
        "eval_artifacts": {
            "exp003_scores": entry("docs/experiments/exp003-dimensioned-baseline/scores.json"),
            "exp004_scores": entry("docs/experiments/exp004-dimension-metrics/scores.json"),
            "exp004_baseline_outputs":
                entry("docs/experiments/exp004-dimension-metrics/baseline-outputs.json"),
        },
        "model_snapshot": {
            "source": "#32 inference env.json",
            "env_file_sha256": sha256_file(env_path) if env_path.is_file() else None,
            "model_files_sha256": base_env.get("model_files_sha256") if base_env else None,
            "model_path": base_env.get("model_path") if base_env else None,
        },
        "reviews": [entry(rel) for rel in args.review],
    }
    out = ROOT / args.out
    out.write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"freeze manifest -> {out}")
    print(f"selected max_seq_len={chosen['case']} (prereg_commit={args.prereg_commit[:12]}, "
          f"code_commit={manifest['code_commit'][:12]})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
