Unable to write `review-v9-step5.md`: the read-only sandbox rejected `apply_patch`. The file remains 0 bytes. Review content follows.

VERDICT: FAIL  
COUNTS: P0=4 P1=0 P2=0 P3=0

### P0-1 — Real failed-train `VERIFY_FAIL` preempts infra/data classification; P0-2b is not closed

- **Severity:** P0
- **File+line:** `modal/app.py:156`, `modal/app.py:246`, `scripts/verify_gate.py:155`; conflict with `research/h001-pilot-smoke/prereg.md:28`.
- **Conflicting text:** The prereg says “数据未就绪的 SMOKE_FAIL 不拦重试” and “check.sh 的两行只在 train 与 verify 均通过时定档”; infrastructure termination is `uncertain` and retriable. The gate instead executes `if m: ... raise SystemExit(2)` for any `VERIFY_FAIL` before reaching the terminating-cause block, while `forward_smoke()` runs verify unconditionally after every train exit.
- **Concrete scenario:** Train terminates on `RuntimeError: CUDA out of memory` after an independent mid-log `TypeError`. Because the report/adapter are absent, the real verify step writes `VERIFY_FAIL`; check.sh also reports the `TypeError` contract hit. Running the exact gate block on `OOM traceback + VERIFY_FAIL + check TypeError` returned `block`, but the prereg requires `allow`. The bundled P0-2b fixture avoids this by supplying `VERIFY_PASS` after a failed train, a state the real chain does not produce; `scripts/verify_gate.py:142` itself notes that a missing report produces `VERIFY_FAIL`. The same end-to-end test for `SMOKE_FAIL: dataset has 5 samples, need 8` plus the resulting `VERIFY_FAIL` returned `block`, so data-not-ready retries are still blocked despite the precise two-message loss match.
- **Fix direction:** Persist the train exit status and classify a nonzero train before downstream verify/check results, or skip verify/check for failed train runs. A data-not-ready exit 2 and a terminating infra exception must remain retriable even when verify would fail on absent artifacts.

### P0-2 — Verify/check failure evidence is not durable until after check

- **Severity:** P0
- **File+line:** `modal/app.py:250`, `modal/app.py:254`, `modal/app.py:256`; conflict with `research/h001-pilot-smoke/prereg.md:19`.
- **Conflicting text:** The prereg requires “日志全部保留” and prohibits retry after a verify failure. The code writes `verify.log`, then runs check.sh, then writes `check.log`, and only then calls `volume.commit()`.
- **Concrete scenario:** Train passes and its smoke log is committed at `modal/app.py:242`. Verify then fails and writes `verify.log`; the container is preempted while check.sh is running, before the commit at `modal/app.py:256`. On the next invocation the committed state contains `SMOKE_PASS` but no verify/check logs. The exact gate block on that visible state returned `allow`, permitting another attempt despite the already-observed verify failure. A check contract failure has the same exposure between `modal/app.py:254` and `modal/app.py:256`.
- **Fix direction:** Commit immediately after writing `verify.log` and immediately after writing `check.log`, or write and commit a durable terminal status before starting any later subprocess.

### P0-3 — Terminating-cause parsing still fails open; P0-3a is not fully closed

- **Severity:** P0
- **File+line:** `modal/app.py:178`, `modal/app.py:182`, `modal/app.py:191`; conflict with `research/h001-pilot-smoke/prereg.md:28`.
- **Conflicting text:** The prereg says “终行异常除基础设施清单与 SystemExit: 0/2 外，一律按代码缺陷处理，不重试” and explicitly lists `TypeError` and `IndexError` as code defects. The gate does not parse the exception class; it searches for infra substrings anywhere in the first non-indented line after the last `Traceback`.
- **Concrete scenario:** Exact gate-block runs returned `allow` for `TypeError: invalid literal; got 'ConnectionError'`, for `IndexError: list index out of range (CUDA out of memory)`, and for a truncated traceback followed by the non-exception line `Killed`. The first two are code defects and must block; the third has a Traceback but no terminating exception line and must fail closed. A non-Python crash with no Traceback correctly remains `allow` under the prereg, but that does not justify accepting a malformed or truncated Traceback.
- **Fix direction:** Parse and validate the actual terminating exception line and class. Apply message-based infra rules only to appropriate exception types, and if any Traceback exists without a valid terminating exception line, block regardless of trailing tokens.

### P0-4 — Disk-quota termination is omitted from the infra whitelist

- **Severity:** P0
- **File+line:** `modal/app.py:182`, `modal/app.py:188`; conflict with `runs/r001-pilot-smoke/negatives.md:60` and `research/h001-pilot-smoke/prereg.md:28`.
- **Conflicting text:** The executable negative definition classifies `No space left on device|Disk quota exceeded` as an infrastructure pattern, and the prereg includes “磁盘满” in infrastructure causes. The new terminating-cause whitelist includes only `No space left on device`.
- **Concrete scenario:** An exact gate-block run with a terminal `OSError: [Errno 122] Disk quota exceeded` traceback returned `block`. This is a disk-full infrastructure termination and should be `uncertain` with a frozen-code retry, not a non-retriable code defect.
- **Fix direction:** Add `Disk quota exceeded` / `OSError` errno 122 to the infra whitelist and add a regression fixture distinguishing it from ordinary `OSError`.

SUMMARY: The narrow P0-2a loss fix is correct at the print-site level: `scripts/train_lora.py:524` and `scripts/train_lora.py:527` emit exactly the two matched loss messages, while the data-not-ready sites at `scripts/train_lora.py:297`, `scripts/train_lora.py:306`, `scripts/train_lora.py:417`, and `scripts/train_lora.py:422` do not match, and the new post-train commit makes a normally returned smoke log durable. Operationally, however, data-not-ready is still blocked by the unconditional downstream `VERIFY_FAIL`, so P0-2a is not fully closed end to end; P0-2b is also not closed because realistic failed-train verify output preempts terminating-cause classification. P0-3a's finite-enumeration default is gone, but substring/non-exception parsing and the disk-quota omission leave new fail-open/fail-closed P0 paths, and verify/check failure logs remain vulnerable to preemption before commit. The required fixture command was run: plain `python3 scripts/verify_gate.py` failed only because the read-only sandbox had no writable temporary directory; `TMPDIR=/dev/shm python3 scripts/verify_gate.py` then passed 43/43 fixtures, which do not cover the scenarios above.
