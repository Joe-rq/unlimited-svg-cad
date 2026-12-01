#!/usr/bin/env python3
"""Verify the 7 hard constraints of runs/r001-pilot-smoke/standard.md
from a smoke run's log + smoke_report.json + adapter dir.

This is the machine check the h001 prereg's inference_criteria points at.
check.sh only greps negative patterns — it cannot verify any of the 7,
so this script does the positive verification instead.

Usage:
    python scripts/verify_smoke.py --log <smoke log> --report <smoke_report.json>
        [--adapter-dir runs/r001-pilot-smoke/adapter] [--steps 10]

Exit 0 + VERIFY_PASS iff all 7 pass; else exit 1 + VERIFY_FAIL.
A missing/corrupt log or report is a VERIFY_FAIL, never a traceback.
"""
import argparse
import json
import math
import re
import sys
from pathlib import Path

EXPECTED_KEYS = ["attention_mask", "images", "images_seq_mask",
                 "images_spatial_crop", "input_ids", "labels"]
GPU_RE = re.compile(r"\bL4\b")  # word-boundary: "NVIDIA L4" yes, "L40S" no


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", required=True)
    ap.add_argument("--report", required=True)
    ap.add_argument("--adapter-dir", default="runs/r001-pilot-smoke/adapter")
    ap.add_argument("--steps", type=int, default=10)
    args = ap.parse_args()

    if args.steps < 1:
        print("VERIFY_FAIL: --steps must be >= 1 "
              f"(got {args.steps})")
        return 2

    try:
        log = Path(args.log).read_text(errors="replace")
    except (OSError, UnicodeError) as e:
        print(f"VERIFY_FAIL: cannot read log {args.log}: {e}")
        return 1
    try:
        report = json.loads(Path(args.report).read_text())
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as e:
        print(f"VERIFY_FAIL: cannot read report {args.report}: {e}")
        return 1
    if not isinstance(report, dict):
        print("VERIFY_FAIL: report is not a JSON object")
        return 1
    fails = []

    def check(n, name, ok, detail=""):
        print(f"{'✓' if ok else '✗'} {n}. {name}" + (f" — {detail}" if detail else ""))
        if not ok:
            fails.append(n)

    losses = report.get("losses") or []
    # The registered constants (prereg: 10 steps, 8 samples, r=16) are
    # checked here, not just via --steps: a report from a different
    # invocation must not pass. These literals intentionally duplicate
    # the prereg — verify_smoke.py is the enforcement point.
    # samples_actual is the dataset's real length, not the CLI request
    # (a short JSONL must not report "8 samples"). The model revision
    # is NOT checked here: it is an instrument-identity value, verified
    # at verdict time against the frozen value (prereg limitations);
    # a revision mismatch is uncertain, not a failure of constraint 1.
    check(1, "loss 全程有限且末步 < 首步（恰好 %d 步、8 样本、r=16）" % args.steps,
          len(losses) >= 1 and len(losses) == args.steps
          and all(isinstance(x, (int, float)) and math.isfinite(x) for x in losses)
          and losses[-1] < losses[0]
          and "SMOKE_PASS" in log
          and report.get("smoke_steps_requested") == 10
          and report.get("smoke_samples") == 8
          and report.get("samples_actual") == 8
          and report.get("lora_r") == 16,
          f"steps={len(losses)} first={report.get('first')} last={report.get('last')} "
          f"requested={report.get('smoke_steps_requested')} "
          f"samples={report.get('smoke_samples')} actual={report.get('samples_actual')} "
          f"lora_r={report.get('lora_r')} model_revision={report.get('model_revision')}")

    step_lines = re.findall(r"^step (\d+) loss (\d+\.\d+)$", log, re.M)
    nums = [int(n) for n, _ in step_lines]
    log_losses = [float(v) for _, v in step_lines]
    # Reconcile: the log's per-step values must match the report's losses
    # (4-decimal print rounding), so a report cannot be swapped in.
    log_matches = (len(log_losses) == len(losses)
                   and all(abs(a - b) < 5e-5
                           for a, b in zip(log_losses, losses)))
    check(2, "每步打印 step N loss 行，N=1..%d 顺序齐全且与报告一致" % args.steps,
          nums == list(range(1, args.steps + 1)) and log_matches,
          f"found {len(step_lines)} step lines, log/report match={log_matches}")

    audit_keys = None
    m = re.search(r"audit batch: keys=([a-z_,]+)", log)
    if m:
        audit_keys = sorted(m.group(1).split(","))
    check(3, "batch 键恰为 6 个且无 pixel_values",
          report.get("batch_keys") == EXPECTED_KEYS
          and audit_keys == EXPECTED_KEYS
          and "pixel_values" not in log,
          f"batch_keys={report.get('batch_keys')} audit_keys={audit_keys}")

    check(4, "每图图像 token=1057（实测计数），images_spatial_crop=[[1,1]]，images_seq_mask 与图像 token 位置对齐",
          report.get("image_tokens_counted") == 1057
          and report.get("spatial_crop") == [[1, 1]]
          and report.get("seq_mask_aligned") is True,
          f"counted={report.get('image_tokens_counted')} "
          f"crop={report.get('spatial_crop')} "
          f"seq_mask_aligned={report.get('seq_mask_aligned')}")

    nm, tot = report.get("labels_nonmasked"), report.get("labels_total")
    nmf = report.get("labels_nonmasked_first")
    pl, ll = report.get("prompt_len"), report.get("labels_len")
    fnm = report.get("labels_first_nonmasked")
    # Position-aware: the non-masked span must START at prompt_len and be
    # exactly the target segment (labels_len - prompt_len), measured on
    # the FIRST item (batch-level totals cannot pin a position). An
    # inverted mask (non-masked = prompt region) fails this even when
    # the batch count alone looks plausible.
    check(5, "labels 只在 target 段非 -100（从 prompt_len 起，恰为 target 长）",
          isinstance(nm, int) and isinstance(tot, int)
          and isinstance(nmf, int) and isinstance(pl, int)
          and isinstance(ll, int) and isinstance(fnm, int)
          and 0 < nm < tot and fnm == pl and nmf == ll - pl,
          f"nonmasked={nm}/{tot} first={nmf} prompt_len={pl} "
          f"labels_len={ll} first_nonmasked={fnm}")

    adir = Path(args.adapter_dir)
    # Weights, not just the config: a dir with only adapter_config.json
    # means the weights were never written. And the adapter must be a
    # LoRA adapter (peft_type LORA), not a full fine-tune saved in
    # adapter clothing: vision-frozen alone does not prove LoRA-only.
    cfg_path = adir / "adapter_config.json"
    peft_type = None
    if cfg_path.is_file():
        try:
            peft_type = json.loads(cfg_path.read_text()).get("peft_type")
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            peft_type = None
    adapter_ok = (adir.is_dir()
                  and (adir / "adapter_model.safetensors").is_file()
                  and peft_type == "LORA")
    check(6, "adapter 权重已保存（adapter_model.safetensors）且为 LoRA（peft_type=LORA）",
          adapter_ok, f"adapter_dir={adir} peft_type={peft_type}")

    gpu = report.get("gpu") or ""
    check(7, "全程 L4（不用 T4/L40S），vision trainable params=0（含 LoRA 后）",
          bool(GPU_RE.search(gpu)) and "L40S" not in gpu and "T4" not in gpu
          and report.get("vision_trainable_params") == 0
          and report.get("lora_vision_trainable") == 0
          and "vision trainable params: 0" in log,
          f"gpu={gpu} vision_trainable={report.get('vision_trainable_params')} "
          f"lora_vision={report.get('lora_vision_trainable')}")

    if fails:
        print(f"VERIFY_FAIL: constraints {fails} failed")
        return 1
    print(f"registered: config_sha256={report.get('config_sha256')} "
          f"model_revision={report.get('model_revision')}")
    print("VERIFY_PASS 7/7")
    return 0


if __name__ == "__main__":
    sys.exit(main())
