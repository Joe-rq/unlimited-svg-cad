#!/usr/bin/env python3
"""Regression fixtures for the retry gate (single-attempt cap) and the
prereg text checks (rounds 7–8 + scope narrowing).

History: rounds 7–8 built a retry-classification gate (SMOKE_FAIL /
train_ok / VERIFY_FAIL / terminating-cause) with 31 gate fixtures.
Scope narrowed 2026-12-01 to SINGLE-ATTEMPT: the cap is now 1, so the
classification block was REMOVED from modal/app.py (it is not dead code
any more — it is gone). This script now execs the remaining gate block
(nums + cap check) and checks the cap only; the prereg text checks
below still cover the tier-exclusivity and classification wording.

Usage: python3 scripts/verify_gate.py  (exit 0 iff all fixtures pass)
"""
import os
import re
import sys
import tempfile
import textwrap
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
APP = REPO / "modal" / "app.py"
PREREG = REPO / "research" / "h001-pilot-smoke" / "prereg.md"


def gate_block():
    src = APP.read_text()
    i = src.index("# --- retry gate: begin ---")
    # Start at the beginning of the marker's line, or dedent() sees a
    # zero-indent first line and strips nothing from the rest.
    begin = src.rindex("\n", 0, i) + 1
    end = src.index("# --- retry gate: end ---")
    return textwrap.dedent(src[begin:end])


def run_gate(files):
    """files: {relpath: content} under a temp base dir. Returns
    'allow', 'block', or an error description."""
    block = gate_block()
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        for rel, content in files.items():
            p = base / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content)
        ns = {"os": os, "re": re, "Path": Path,
              "print": lambda *a, **k: None, "base": str(base)}
        try:
            exec(compile(block, "retry-gate-block", "exec"), ns)
            return "allow"
        except SystemExit as e:
            return "block" if e.code == 2 else f"exit({e.code})"
        except Exception as e:  # noqa: BLE001 - fixture must report, not crash
            return f"error({type(e).__name__}: {e})"


CASES = [
    # (name, files, expected)
    ("no attempts -> allow", {}, "allow"),
    ("cap: 1 attempt exists -> block (single-attempt)",
     {"attempt-01/smoke.log": "step 1 loss 3.7585\nstep 10 loss 2.0953\nSMOKE_PASS\n"},
     "block"),
    ("cap: 1 failed attempt exists -> block (single-attempt)",
     {"attempt-01/smoke.log": "Traceback (most recent call last):\n"
                              "RuntimeError: CUDA out of memory.\n"}, "block"),
    ("cap: 3 attempts exist -> block",
     {"attempt-01/smoke.log": "x", "attempt-02/smoke.log": "x",
      "attempt-03/smoke.log": "x"}, "block"),
]


def prereg_checks():
    """Tier-exclusivity (P0-1), classification (P0-3), round-8 and
    single-attempt text checks."""
    t = PREREG.read_text()
    out = []
    out.append(("success tier requires hash consistency",
                "哈希核对一致" in t.split("success:")[1].split("\n")[0]))
    m = t.split("## 宣判映射")[1].split("## 已知局限")[0]
    out.append(("mapping success row requires hash consistency",
                "绿，且哈希核对一致 | success" in m))
    out.append(("mapping has check exit-2 row", "exit 2" in m))
    out.append(("mapping infra class lists disk-full", "磁盘满" in m))
    out.append(("no '零星' anywhere in prereg", "零星" not in t))
    out.append(("freeze bullet names GitHub main push",
                "GitHub main" in t))
    out.append(("freeze bullet discloses no time-travel",
                "不能倒填时间线" in t))
    out.append(("residual-risk list present", "残余风险清单" in t))
    out.append(("fail-closed default in classification (round 8)",
                "fail-closed 默认" in t))
    out.append(("infra whitelist includes TimeoutError (round 8)",
                "TimeoutError" in t))
    out.append(("mapping has loss SMOKE_FAIL row (round 8)",
                "SMOKE_FAIL：loss 不降" in m))
    out.append(("SMOKE_FAIL distinction note present (round 8)",
                "SMOKE_FAIL 的区分" in t))
    out.append(("stopping_rule narrowed to single-attempt",
                "单次尝试" in t))
    out.append(("v9 narrowing subsection present",
                "v9 评审后收窄" in t))
    # The classification block must be gone from the gate (single-attempt).
    g = gate_block()
    out.append(("no retry-classification code in the gate block",
                "train_ok" not in g and "VERIFY_FAIL" not in g
                and "terminating" not in g.lower()))
    return out


def main():
    fails = 0
    for name, files, expected in CASES:
        got = run_gate(files)
        ok = got == expected
        fails += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {name}: got {got}, want {expected}")
    for name, ok in prereg_checks():
        fails += not ok
        print(f"{'PASS' if ok else 'FAIL'}  prereg: {name}")
    n = len(CASES) + len(prereg_checks())
    print(f"{n - fails}/{n} fixtures pass")
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
