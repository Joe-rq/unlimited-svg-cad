#!/usr/bin/env python3
"""h009 (#35): seal the training-probe freeze manifest (fail-closed).

Refuses to write the manifest unless all of the following hold:
  * git working tree is clean and --prereg-commit is an ancestor commit whose ONLY changed
    file is the prereg (git diff-tree), and the committed prereg bytes equal the file on disk;
  * the prereg passes the rd-prereg format gate (run when check_prereg.py is available) and
    foreknowledge.human is filled; no ⬜ / 待定 / TBD / TODO / XXX markers remain;
  * the Sato-signed receipt exists, its file_sha256 == the prereg SHA-256, its prereg_commit
    and prereg_id match, and signed_off_by is a non-empty human name;
  * at least two distinct, non-empty review artifacts are given;
  * the length-smoke readings contain all three cases (3072/4096/8192, status ok|oom), the
    frozen selection rule picks the config's max_seq_len, and the committed smoke bundle
    receipt matches the readings (same cases, same target token counts);
  * config.json equals the frozen default config for the chosen max_seq_len and the data SHA;
  * the train subset summary is for the chosen max_seq_len (1,000 views, 20 families,
    isolation intersection 0, files on disk hash-match);
  * the #32 model snapshot digest (18 files) is present; all listed scripts / eval artifacts
    exist and hash-match.

  uv run --no-project python -I scripts/h009_probe_freeze.py \
      --prereg-commit <prereg-only commit> \
      --review research/h009-dimensioned-svg/review/issue35-round1-gpt-6.2-sol.md \
      --review research/h009-dimensioned-svg/review/issue35-round1-stepfun-step5.md
Freeze order: prereg alone commit -> Sato signs receipt (separate commit) -> this script
(clean tree) -> freeze-manifest.json committed separately.
Writes research/h009-dimensioned-svg/freeze-manifest.json.
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import h009_make_train_bundle as mtb  # noqa: E402

PROBE_SCRIPTS = [
    "scripts/h009_probe_freeze.py",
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
    "scripts/eval_vector_metrics.py",
    "scripts/h009_score.py",
    "scripts/h009_dim_metrics.py",
    "scripts/h006_ood_score.py",
    "scripts/h009_make_subset.py",
    "scripts/h009_fetch_draftforge.py",
    "scripts/h005_common.py",
    "scripts/train_lora.py",
    "scripts/infer_service.py",
    "scripts/deploy_bestofn.py",
    "scripts/h007_modelscope_bench.py",
    "scripts/h009_modelscope_infer.py",
]
SMOKE_CASES = {3072, 4096, 8192}
SMOKE_BUNDLE_SCRIPTS = {
    "h009_length_smoke.py", "h009_probe_common.py", "h009_modelscope_infer.py",
    "h007_modelscope_bench.py", "infer_service.py", "deploy_bestofn.py", "eval_render.py",
    "train_lora.py", "h005_common.py",
}
TRAIN_BUNDLE_SCRIPTS = {
    "h009_train_probe.py", "h009_probe_common.py", "h009_modelscope_infer.py",
    "deploy_bestofn.py", "eval_render.py", "train_lora.py", "h005_common.py",
}
TODO_MARKS = ("⬜", "待定", "TBD", "TODO", "XXX")
MODEL_NAME_RE = re.compile(r"(?i)\b(gpt|claude|glm|deepseek|qwen|kimi|llama|ai|模型|bot)\b")
PREREG_ID = "20261220-h009-training-probe"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *args],
                          capture_output=True, text=True, check=True).stdout.strip()


def entry(rel: str) -> dict:
    p = ROOT / rel
    if not p.is_file():
        raise SystemExit(f"missing frozen file: {rel}")
    return {"path": rel, "sha256": sha256_file(p)}


def verify_bundle_zip(zip_path: Path, expect_zip_sha: str) -> tuple:
    """Open the actual bundle zip: sha match, internal manifest.json present, every listed
    file present with matching sha256, no extra files. Returns (failures, manifest_bytes,
    file_sha map)."""
    import zipfile
    failures = []
    if not zip_path.is_file():
        return [f"bundle zip missing: {zip_path}"], None, {}
    if sha256_file(zip_path) != expect_zip_sha:
        failures.append(f"{zip_path.name}: zip sha256 != receipt")
    try:
        with zipfile.ZipFile(zip_path) as zf:
            names = [n for n in zf.namelist() if not n.endswith("/")]
            if "manifest.json" not in names:
                return failures + [f"{zip_path.name}: manifest.json missing inside the zip"], None, {}
            manifest_bytes = zf.read("manifest.json")
            files = json.loads(manifest_bytes.decode("utf-8")).get("files")
            if not isinstance(files, dict) or not files:
                return failures + [f"{zip_path.name}: inner manifest has no file table"], manifest_bytes, {}
            file_sha = {}
            for n in names:
                if n == "manifest.json":
                    continue
                data = zf.read(n)
                file_sha[n] = hashlib.sha256(data).hexdigest()
            extra = sorted(set(file_sha) - set(files))
            if extra:
                failures.append(f"{zip_path.name}: files not in inner manifest: {extra[:5]}")
            for rel, want in files.items():
                if rel not in file_sha:
                    failures.append(f"{zip_path.name}: listed file missing: {rel}")
                elif file_sha[rel] != want:
                    failures.append(f"{zip_path.name}: inner sha mismatch: {rel}")
            return failures, manifest_bytes, file_sha
    except (zipfile.BadZipFile, OSError, ValueError, json.JSONDecodeError) as exc:
        return failures + [f"{zip_path.name}: unreadable zip: {exc}"], None, {}


def select_case(cases: list) -> dict:
    """Frozen rule: all three cases must be present with status ok|oom; from 8192 down, the
    first ok case with peak_reserved_gib <= 22.5 and 1000 * step_seconds_median <= 4 h."""
    seen = {}
    for c in cases:
        case = c.get("case")
        if case not in SMOKE_CASES or case in seen:
            raise ValueError(f"length-smoke case list is not exactly {sorted(SMOKE_CASES)}: "
                             f"bad or duplicate case {case!r}")
        if c.get("status") not in ("ok", "oom"):
            raise ValueError(f"length-smoke case {case}: status {c.get('status')!r} not in ok|oom")
        seen[case] = c
    if set(seen) != SMOKE_CASES:
        raise ValueError(f"length-smoke cases incomplete: have {sorted(seen)}, need "
                         f"{sorted(SMOKE_CASES)}")
    for case in sorted(seen, reverse=True):
        c = seen[case]
        if (c["status"] == "ok" and c.get("peak_reserved_gib") is not None
                and c["peak_reserved_gib"] <= 22.5
                and c.get("step_seconds_median") is not None
                and 1000 * c["step_seconds_median"] <= 4 * 3600):
            return c
    raise ValueError("no length-smoke case satisfies the frozen selection rule")


def check_prereg_file(prereg_path: Path) -> list:
    failures = []
    text = prereg_path.read_text(encoding="utf-8")
    for mark in TODO_MARKS:
        if mark in text:
            failures.append(f"prereg still contains a TODO marker {mark!r}")
    if not re.search(r"^prereg_id:\s*" + re.escape(PREREG_ID) + r"\s*$", text, re.M):
        failures.append(f"prereg_id is not {PREREG_ID}")
    m = re.search(r"^foreknowledge:\s*\n(?:[ \t]+.*\n)*?[ \t]+human:\s*(\S+)\s*$", text, re.M)
    if not m or not re.fullmatch(r"[1-8]", m.group(1)):
        failures.append("foreknowledge.human is not filled with a 1-8 integer")
    checker = Path.home() / ".claude/skills/rd-prereg/scripts/check_prereg.py"
    if not checker.is_file():
        failures.append(f"prereg format checker not found: {checker}")
    else:
        proc = subprocess.run([sys.executable, str(checker), "check", str(prereg_path)],
                              capture_output=True, text=True)
        if proc.returncode != 0:
            failures.append(f"check_prereg.py check failed: "
                            f"{(proc.stdout or proc.stderr).strip()[:300]}")
    return failures


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--prereg", default="research/h009-dimensioned-svg/prereg.md")
    ap.add_argument("--prereg-commit", required=True)
    ap.add_argument("--receipt", default="research/h009-dimensioned-svg/prereg.receipt.json")
    ap.add_argument("--train-subset-summary",
                    default="docs/experiments/exp006-training-probe/train-subset.json")
    ap.add_argument("--train-jsonl", default="data/draftforge-train-subset/train.jsonl")
    ap.add_argument("--train-items", default="data/draftforge-train-subset/items.jsonl")
    ap.add_argument("--config", default="docs/experiments/exp006-training-probe/config.json")
    ap.add_argument("--train-bundle-receipt",
                    default="docs/experiments/exp006-training-probe/train-bundle.json")
    ap.add_argument("--length-smoke",
                    default="docs/experiments/exp006-training-probe/length_smoke.json")
    ap.add_argument("--smoke-bundle-receipt",
                    default="docs/experiments/exp006-training-probe/length-smoke-bundle.json")
    ap.add_argument("--base-env", default="_tmp/20261219-issue32/modelscope/full/out/env.json")
    ap.add_argument("--smoke-bundle-zip",
                    default="_tmp/20261220-issue35/length-smoke/usvg-h009-length-smoke-bundle.zip")
    ap.add_argument("--train-bundle-zip",
                    default="_tmp/20261220-issue35/train-bundle/usvg-h009-train-bundle.zip")
    ap.add_argument("--review", action="append", default=[])
    ap.add_argument("--out", default="research/h009-dimensioned-svg/freeze-manifest.json")
    args = ap.parse_args()

    failures = []
    # ---- git / commit / prereg / receipt / reviews
    if git("status", "--porcelain"):
        failures.append("git working tree is not clean — commit or stash before freezing")
    prereg = ROOT / args.prereg
    if not prereg.is_file():
        raise SystemExit(f"missing prereg: {prereg}")
    prereg_commit_full = args.prereg_commit
    try:
        git("cat-file", "-e", f"{args.prereg_commit}^{{commit}}")
        prereg_commit_full = git("rev-parse", f"{args.prereg_commit}^{{commit}}")
        git("merge-base", "--is-ancestor", prereg_commit_full, "HEAD")
        names = [x for x in git("diff-tree", "--no-commit-id", "--name-only", "-r",
                                prereg_commit_full).splitlines() if x.strip()]
        if names != [args.prereg]:
            failures.append(f"prereg commit {prereg_commit_full[:12]} changed {names}, "
                            f"expected exactly [{args.prereg}]")
        committed = subprocess.run(["git", "-C", str(ROOT), "show",
                                    f"{prereg_commit_full}:{args.prereg}"],
                                   capture_output=True).stdout
        if hashlib.sha256(committed).hexdigest() != sha256_file(prereg):
            failures.append("prereg bytes on disk differ from the prereg commit")
    except subprocess.CalledProcessError as exc:
        failures.append(f"prereg commit check failed: {exc}")
    failures += check_prereg_file(prereg)
    receipt_path = ROOT / args.receipt
    if not receipt_path.is_file():
        failures.append(f"missing receipt: {receipt_path}")
    else:
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        if receipt.get("file_sha256") != sha256_file(prereg):
            failures.append("receipt file_sha256 != prereg sha256")
        if receipt.get("prereg_commit") != prereg_commit_full:
            failures.append("receipt prereg_commit != --prereg-commit (full hash)")
        if receipt.get("prereg_id") != PREREG_ID:
            failures.append(f"receipt prereg_id != {PREREG_ID}")
        signer = str(receipt.get("signed_off_by") or "").strip()
        if not signer or MODEL_NAME_RE.search(signer):
            failures.append(f"receipt signed_off_by is empty or looks like a model: {signer!r}")
        if not str(receipt.get("signed_off_at") or "").strip():
            failures.append("receipt signed_off_at is empty")
    reviews, review_resolved, review_hashes = [], set(), set()
    for rel in args.review:
        p = (ROOT / rel).resolve()
        if not p.is_file() or not p.read_text(encoding="utf-8", errors="ignore").strip():
            failures.append(f"review artifact missing or blank: {rel}")
        else:
            key = p.relative_to(ROOT.resolve()).as_posix() if p.is_relative_to(ROOT.resolve()) else str(p)
            digest = sha256_file(p)
            if key in review_resolved or digest in review_hashes:
                failures.append(f"duplicate review artifact (path or identical content): {rel}")
            review_resolved.add(key)
            review_hashes.add(digest)
            reviews.append({"path": rel, "sha256": digest})
    if len(review_resolved) < 2 or len(review_hashes) < 2:
        failures.append("need at least two distinct non-empty review artifacts")
    for rel in args.review:
        p = (ROOT / rel).resolve()
        if not p.is_file():
            continue
        try:
            key = (p.relative_to(ROOT.resolve()).as_posix()
                   if p.is_relative_to(ROOT.resolve()) else str(p))
            proc = subprocess.run(["git", "-C", str(ROOT), "show",
                                   f"{prereg_commit_full}:{key}"], capture_output=True)
            if proc.returncode != 0:
                failures.append(f"review artifact {rel} is not in the prereg commit tree")
            elif hashlib.sha256(proc.stdout).hexdigest() != sha256_file(p):
                failures.append(f"review artifact {rel} content differs from the prereg commit "
                                f"(the signed version must be the committed one)")
        except subprocess.CalledProcessError as exc:
            failures.append(f"review commit check failed for {rel}: {exc}")
    if receipt_path.is_file():
        signed_reviews = receipt.get("review_artifacts") if isinstance(receipt, dict) else None
        if not isinstance(signed_reviews, list) or len(signed_reviews) < 2:
            failures.append("receipt lists fewer than two review artifacts")
        else:
            signed_resolved, signed_hashes = set(), set()
            for rel in signed_reviews:
                p = (ROOT / rel).resolve()
                if not p.is_file() or not p.read_text(encoding="utf-8", errors="ignore").strip():
                    failures.append(f"receipt review artifact missing or blank: {rel}")
                else:
                    signed_resolved.add(p.relative_to(ROOT.resolve()).as_posix()
                                        if p.is_relative_to(ROOT.resolve()) else str(p))
                    signed_hashes.add(sha256_file(p))
            if len(signed_resolved) < 2 or len(signed_hashes) < 2 or \
                    signed_resolved != review_resolved:
                failures.append("receipt review_artifacts do not match the supplied distinct "
                                "review artifacts")

    # ---- length smoke readings + smoke bundle receipt
    smoke = json.loads((ROOT / args.length_smoke).read_text(encoding="utf-8"))
    try:
        chosen = select_case(smoke.get("cases") or [])
    except ValueError as exc:
        failures.append(str(exc))
        chosen = None
    if chosen is not None:
        if chosen["case"] not in (3072, 4096, 8192) or chosen.get("gpu") != "NVIDIA A10":
            failures.append("length-smoke selected case is not an A10 reading")
        if not isinstance(chosen.get("versions"), dict) or not chosen["versions"]:
            failures.append("length-smoke selected case lacks version info")
    smoke_receipt = None
    try:
        smoke_receipt = json.loads((ROOT / args.smoke_bundle_receipt).read_text(encoding="utf-8"))
        rcases = {c["max_seq_len"]: c for c in smoke_receipt.get("cases", [])}
        smile_cases = {c["case"]: c for c in smoke.get("cases", [])}
        if set(rcases) != SMOKE_CASES or set(smile_cases) != SMOKE_CASES:
            failures.append("smoke bundle receipt / readings do not cover the three cases")
        else:
            for case, rc in rcases.items():
                if rc.get("tokens_view") != smile_cases[case].get("target_tokens"):
                    failures.append(f"smoke bundle receipt case {case}: tokens_view "
                                    f"{rc.get('tokens_view')} != reading target_tokens "
                                    f"{smile_cases[case].get('target_tokens')}")
        if not re.fullmatch(r"[0-9a-f]{64}", str(smoke_receipt.get("zip_sha256") or "")):
            failures.append("smoke bundle receipt has no zip_sha256")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        failures.append(f"smoke bundle receipt check failed: {exc}")

    # ---- config / train subset / bundle receipt
    config = json.loads((ROOT / args.config).read_text(encoding="utf-8"))
    train_summary = json.loads((ROOT / args.train_subset_summary).read_text(encoding="utf-8"))
    train_jsonl_sha = sha256_file(ROOT / args.train_jsonl)
    train_items_sha = sha256_file(ROOT / args.train_items)
    if chosen is not None:
        if config.get("max_seq_len") != chosen["case"]:
            failures.append(f"config max_seq_len {config.get('max_seq_len')} != selected "
                            f"{chosen['case']}")
        expected_cfg = mtb.build_config(chosen["case"], train_jsonl_sha)
        if config != expected_cfg:
            failures.append("config.json differs from the frozen default config")
    if train_summary.get("rules", {}).get("max_seq_len") != config.get("max_seq_len"):
        failures.append("train subset was not derived for the selected max_seq_len")
    if train_summary.get("subset", {}).get("n") != config.get("n_samples", 1000):
        failures.append("train subset size != config n_samples")
    if len(train_summary.get("subset", {}).get("families", {})) != 20:
        failures.append("train subset does not cover 20 families")
    iso = train_summary.get("isolation") or {}
    if iso.get("train_test_part_id_intersection") != 0 or not iso.get("n_test_part_ids"):
        failures.append("train subset isolation summary missing or non-zero intersection")
    if not isinstance(iso.get("n_train_part_ids_all"), int) or iso["n_train_part_ids_all"] <= 0:
        failures.append("train subset isolation lacks n_train_part_ids_all from the full scan")
    test_manifest = ROOT / "research/h009-dimensioned-svg/draftforge-test-manifest.json"
    if iso.get("test_manifest_sha256") != sha256_file(test_manifest):
        failures.append("train subset isolation test_manifest_sha256 != test manifest")
    cand_sum_path = ROOT / "data/draftforge-train-subset/candidates_summary.json"
    if not cand_sum_path.is_file() or sha256_file(cand_sum_path) != \
            iso.get("candidates_summary_sha256"):
        failures.append("candidates_summary.json missing or sha != subset summary")
    if train_summary.get("files", {}).get("train_jsonl_sha256") != train_jsonl_sha:
        failures.append("train.jsonl sha256 != train subset summary")
    if train_summary.get("files", {}).get("items_sha256") != train_items_sha:
        failures.append("train subset items.jsonl sha256 != summary")
    cand_path = ROOT / "data/draftforge-train-subset/candidates.jsonl"
    if not cand_path.is_file() or sha256_file(cand_path) != \
            (train_summary.get("candidates_source") or {}).get("candidates_sha256"):
        failures.append("candidates.jsonl missing or sha != train subset summary")
    train_receipt = {}
    try:
        train_receipt = json.loads((ROOT / args.train_bundle_receipt).read_text(encoding="utf-8"))
        if train_receipt.get("schema") != "h009-train-bundle-v1":
            failures.append("train-bundle receipt schema is not h009-train-bundle-v1")
        if set(train_receipt.get("scripts_sha256") or {}) != TRAIN_BUNDLE_SCRIPTS:
            failures.append("train-bundle receipt scripts_sha256 table is not the expected set")
        if train_receipt.get("items_sha256") != train_items_sha:
            failures.append("train-bundle receipt items_sha256 != train subset items.jsonl")
        if train_receipt.get("n_items") != train_summary.get("subset", {}).get("n"):
            failures.append("train-bundle receipt n_items != train subset size")
        if train_receipt.get("max_seq_len") != config.get("max_seq_len"):
            failures.append("train-bundle receipt max_seq_len != config max_seq_len")
        if train_receipt.get("train_jsonl_sha256") != train_jsonl_sha:
            failures.append("train-bundle receipt train_jsonl_sha256 != train.jsonl")
        if train_receipt.get("config_sha256") != sha256_file(ROOT / args.config):
            failures.append("train-bundle receipt config_sha256 != config.json")
        if not re.fullmatch(r"[0-9a-f]{64}", str(train_receipt.get("bundle_manifest_sha256") or "")):
            failures.append("train-bundle receipt has no bundle_manifest_sha256")
    except (OSError, json.JSONDecodeError) as exc:
        failures.append(f"train-bundle receipt check failed: {exc}")

    # ---- actual bundle zips against receipts + inner manifests + current scripts
    try:
        if smoke_receipt is None:
            raise ValueError("smoke bundle receipt unavailable")
        if set(smoke_receipt.get("scripts_sha256") or {}) != SMOKE_BUNDLE_SCRIPTS:
            failures.append("smoke bundle receipt scripts_sha256 table is not the expected set")
        zip_fails, smoke_manifest, smoke_files = verify_bundle_zip(
            Path(args.smoke_bundle_zip), smoke_receipt.get("zip_sha256", ""))
        failures += zip_fails
        for name, want in (smoke_receipt.get("scripts_sha256") or {}).items():
            if smoke_files.get(name) != want:
                failures.append(f"smoke zip {name} sha != receipt scripts_sha256")
        for name, want in (smoke_receipt.get("scripts_sha256") or {}).items():
            cur = sha256_file(ROOT / "scripts" / name)
            if name == "h009_probe_common.py":
                continue        # registered difference (additive verify_bundle_files, unused by smoke)
            if cur != want:
                failures.append(f"smoke bundle script {name} differs from HEAD outside the "
                                f"registered probe_common exception")
        zip_fails, train_manifest, train_files = verify_bundle_zip(
            Path(args.train_bundle_zip), train_receipt.get("zip_sha256", "") if train_receipt else "")
        failures += zip_fails
        if train_manifest is not None and \
                hashlib.sha256(train_manifest).hexdigest() != train_receipt.get("bundle_manifest_sha256"):
            failures.append("train zip inner manifest sha != receipt bundle_manifest_sha256")
        for name, want in (train_receipt.get("scripts_sha256") or {}).items():
            if train_files.get(name) != want:
                failures.append(f"train zip {name} sha != receipt scripts_sha256")
            if sha256_file(ROOT / "scripts" / name) != want:
                failures.append(f"train bundle script {name} differs from HEAD")
        if train_files.get("train.jsonl") != train_jsonl_sha:
            failures.append("train zip train.jsonl sha != local train.jsonl")
        if train_files.get("config.json") != sha256_file(ROOT / args.config):
            failures.append("train zip config.json sha != local config.json")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        failures.append(f"bundle zip verification error: {type(exc).__name__}: {exc}")

    # ---- model snapshot from #32 env + eval artifacts + script hashes
    base_env = None
    try:
        env_path = ROOT / args.base_env
        base_env = json.loads(env_path.read_text(encoding="utf-8"))
        if not isinstance(base_env.get("model_files_sha256"), dict) or \
                len(base_env["model_files_sha256"]) < 10:
            failures.append("base env model_files_sha256 missing or too short")
    except (OSError, json.JSONDecodeError) as exc:
        failures.append(f"base env check failed: {exc}")
    eval_summary = json.loads((ROOT / "docs/experiments/exp003-dimensioned-baseline/subset.json")
                              .read_text(encoding="utf-8"))
    try:
        probe_scripts = {rel: entry(rel)["sha256"] for rel in PROBE_SCRIPTS}
        frozen_scripts = {rel: entry(rel)["sha256"] for rel in FROZEN_EVAL_SCRIPTS}
        eval_artifacts = {
            "exp003_scores": entry("docs/experiments/exp003-dimensioned-baseline/scores.json"),
            "exp004_scores": entry("docs/experiments/exp004-dimension-metrics/scores.json"),
            "exp004_baseline_outputs":
                entry("docs/experiments/exp004-dimension-metrics/baseline-outputs.json"),
            "exp003_subset": entry("docs/experiments/exp003-dimensioned-baseline/subset.json"),
        }
    except SystemExit as exc:
        failures.append(str(exc))
        probe_scripts, frozen_scripts, eval_artifacts = {}, {}, {}

    if failures:
        print("⛔ freeze manifest NOT written:")
        for f in failures:
            print(" -", f)
        return 1

    manifest = {
        "schema": "h009-probe-freeze-manifest-v1",
        "prereg_id": PREREG_ID,
        "prereg": entry(args.prereg),
        "prereg_commit": prereg_commit_full,
        "code_commit": git("rev-parse", "HEAD"),
        "receipt": entry(args.receipt),
        "probe_scripts": probe_scripts,
        "frozen_eval_scripts": frozen_scripts,
        "config": {"path": args.config, "sha256": sha256_file(ROOT / args.config),
                   "parsed": config},
        "length_smoke": {
            "path": args.length_smoke, "sha256": sha256_file(ROOT / args.length_smoke),
            "selection_rule": "all three cases 3072/4096/8192 present (status ok|oom); from "
                              "8192 down: first ok case with peak_reserved_gib <= 22.5 and "
                              "1000 * step_seconds_median <= 4 h",
            "selected_max_seq_len": chosen["case"],
            "budget_tokens": {3072: 2011, 4096: 3035, 8192: 7131}[chosen["case"]],
            "readings": [{k: c.get(k) for k in ("case", "status", "peak_allocated_gib",
                                                "peak_reserved_gib", "step_seconds_median",
                                                "seq_len", "target_tokens")}
                         for c in smoke["cases"]],
            "smoke_bundle_receipt": entry(args.smoke_bundle_receipt),
        },
        "train_subset": {
            "summary": entry(args.train_subset_summary),
            "train_jsonl_sha256": train_jsonl_sha,
            "items_jsonl_sha256": train_items_sha,
            "train_manifest": entry("research/h009-dimensioned-svg/draftforge-train-manifest.json"),
            "candidates_sha256": train_summary["candidates_source"]["candidates_sha256"],
            "n_views": train_summary["subset"]["n"],
            "families": train_summary["subset"]["families"],
            "isolation": train_summary["isolation"],
            "train_bundle_receipt": entry(args.train_bundle_receipt),
        },
        "eval_subset": {
            "summary": entry("docs/experiments/exp003-dimensioned-baseline/subset.json"),
            "items_sha256": eval_summary["files"]["items_sha256"],
        },
        "eval_artifacts": eval_artifacts,
        "model_snapshot": {
            "source": "#32 inference env.json",
            "env_file_sha256": sha256_file(ROOT / args.base_env),
            "model_files_sha256": base_env["model_files_sha256"],
            "model_path": base_env.get("model_path"),
        },
        "reviews": reviews,
    }
    out = ROOT / args.out
    out.write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"freeze manifest -> {out}")
    print(f"selected max_seq_len={chosen['case']} prereg_commit={prereg_commit_full[:12]} "
          f"code_commit={manifest['code_commit'][:12]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
