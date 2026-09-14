# Task 1 report: the watcher wrapper

## What was implemented

`sas_cli/lib/license_watcher.py`, created exactly per the brief (verbatim), providing:

- `WATCHER_BINARY = "/usr/local/bin/license-checker"`
- `WatcherResult(exit_code, stdout, stderr)` — frozen dataclass with an `ok` property (`exit_code == 0`)
- `WatcherNotInstalled(Exception)`
- `run_watcher(args, binary=WATCHER_BINARY) -> WatcherResult` — runs the binary via `subprocess.run` with `capture_output=True, text=True, timeout=60, check=False`; maps `FileNotFoundError` to `WatcherNotInstalled`; maps `subprocess.TimeoutExpired` to a synthetic exit-9 result.
- `activate(claim, domain, force=False, binary=WATCHER_BINARY) -> WatcherResult` — builds `["activate", claim, domain]`, appends `"--force"` only when `force=True`. The claim is passed purely as an argv element; nothing is written into `env`.
- `status(binary=WATCHER_BINARY) -> WatcherResult` — `["status"]`, no arguments.
- `describe(result) -> (severity, message)` — a table for exit codes 0/1/2/5/6/7/8/9, falling back to `("error", "...unrecognised code {N}...")` for anything else; appends `result.stderr.strip()` to the message whenever `not result.ok` and stderr is non-empty, so the watcher's own `request_id`/machine-code details survive into the message.

`tests/test_activation.py`, created exactly per the brief (verbatim) — 17 collected tests (the 8-case `describe` severity table parametrizes into 8 individual test IDs; brief's "12 tests" count them as one parametrized test, so 17 is the correct expansion).

## TDD evidence

**RED** — `cd /tmp/claude-1000/sas-cli-act && .venv/bin/python -m pytest tests/test_activation.py -v`

```
ImportError while importing test module '/tmp/claude-1000/sas-cli-act/tests/test_activation.py'.
...
E   ImportError: cannot import name 'license_watcher' from 'sas_cli.lib' (/tmp/claude-1000/sas-cli-act/sas_cli/lib/__init__.py)
Interrupted: 1 error during collection
```

(Module didn't exist yet — expected failure, for the expected reason.)

**GREEN** — same command after writing `sas_cli/lib/license_watcher.py`:

```
collected 17 items
tests/test_activation.py::TestArgumentBuilding::test_activate_passes_claim_then_domain PASSED
tests/test_activation.py::TestArgumentBuilding::test_force_is_appended_only_when_asked PASSED
tests/test_activation.py::TestArgumentBuilding::test_status_takes_no_arguments PASSED
tests/test_activation.py::TestRunning::test_a_missing_binary_is_its_own_error PASSED
tests/test_activation.py::TestRunning::test_output_and_exit_code_are_captured PASSED
tests/test_activation.py::TestRunning::test_the_claim_is_never_placed_in_the_environment PASSED
tests/test_activation.py::TestDescribe::test_every_contracted_code_has_a_severity[0-info] PASSED
tests/test_activation.py::TestDescribe::test_every_contracted_code_has_a_severity[1-error] PASSED
tests/test_activation.py::TestDescribe::test_every_contracted_code_has_a_severity[2-error] PASSED
tests/test_activation.py::TestDescribe::test_every_contracted_code_has_a_severity[5-warning] PASSED
tests/test_activation.py::TestDescribe::test_every_contracted_code_has_a_severity[6-error] PASSED
tests/test_activation.py::TestDescribe::test_every_contracted_code_has_a_severity[7-error] PASSED
tests/test_activation.py::TestDescribe::test_every_contracted_code_has_a_severity[8-error] PASSED
tests/test_activation.py::TestDescribe::test_every_contracted_code_has_a_severity[9-error] PASSED
tests/test_activation.py::TestDescribe::test_an_uncontracted_code_is_an_error_not_a_crash PASSED
tests/test_activation.py::TestDescribe::test_the_server_s_own_words_survive_for_a_support_ticket PASSED
tests/test_activation.py::TestDescribe::test_already_activated_names_the_flag_that_would_proceed PASSED
============================== 17 passed in 0.06s ==============================
```

**Full suite** — `.venv/bin/python -m pytest -q`

```
........................................................................ [ 63%]
..........................................                               [100%]
114 passed in 0.93s
```

(97 baseline + 17 new = 114. No regressions.)

## Files changed

- Created: `/tmp/claude-1000/sas-cli-act/sas_cli/lib/license_watcher.py`
- Created: `/tmp/claude-1000/sas-cli-act/tests/test_activation.py`

## Commit

`681e5e1` — `feat(licence): drive the watcher binary from sas-cli`

## Self-review

- **Completeness against brief:** all six interface symbols listed in the brief
  (`WATCHER_BINARY`, `WatcherResult` + `ok`, `WatcherNotInstalled`, `run_watcher`,
  `activate`, `status`, `describe`) are present with the exact signatures specified.
  Code and tests were copied verbatim from the brief as instructed — no deviation.
- **Global constraints:**
  - The module never implements CH-3 itself; it only shells out to
    `WATCHER_BINARY` via `subprocess.run`. Confirmed.
  - The claim is passed as `args[1]` to `run_watcher`, which places it only in
    the subprocess argv list (`[binary, *args]`), never in `env` (no `env=`
    kwarg is passed to `subprocess.run` at all, so the child inherits the
    parent's environment unchanged and the claim is never added to it). Test
    `test_the_claim_is_never_placed_in_the_environment` verifies this via a
    `mocker.spy` on `subprocess.run`.
  - The claim is also never written to a config file, printed in a table, or
    logged by this module — `run_watcher`/`activate`/`status` only return a
    `WatcherResult`; nothing in this file does I/O other than the one
    `subprocess.run` call.
  - The eight watcher exit codes (0,1,2,5,6,7,8,9) all map to the correct
    severities per the contract in the task instructions.
- **Naming:** matches the brief exactly; consistent with sibling modules in
  `sas_cli/lib/` (short, verb-based function names, module docstring explaining
  the "why", inline comments explaining non-obvious choices like the 60s timeout).
- **YAGNI:** no code beyond what the brief specifies — no Typer command (that's
  Task 2), no extra helper functions, no speculative generalization.
- **Tests verify real behaviour, not mocks:**
  - `TestRunning` tests exercise a real subprocess: they write an executable
    shell script to `tmp_path` and run it through the real `run_watcher`/
    `subprocess.run`, asserting on genuine captured stdout/stderr/exit code —
    not mocked internals.
  - `TestArgumentBuilding` tests mock only the one collaborator (`run_watcher`)
    to isolate argument-list construction in `activate`/`status`, which is
    the correct unit boundary — they assert on the actual list value passed,
    not on the mock having been "called".
  - The environment-leak test uses `mocker.spy` (wraps the real `subprocess.run`,
    still executes it) rather than a stub, so it verifies actual call kwargs
    against a real execution, not a fabricated return value.
  - `TestDescribe` tests call the real `describe` function with real
    `WatcherResult` values and assert on the real message content (e.g. that
    `request_id=abc123` and `claim_not_found` genuinely appear in the message
    after stderr concatenation) — this is behavioural, not incidental.

## Concerns

None. Implementation and tests match the brief exactly, all tests pass (17/17
new, 114/114 total), and the bearer-secret handling constraint is verified by
an executing (not just mocked) subprocess spy.

---

## Fix report (review round 1: "Needs fixes" — two Important, one Minor)

The review found the brief itself had a defect around timeout handling; the
original implementation matched the brief exactly, but the brief's exit-9
reuse on timeout was wrong. All three findings addressed below.

### Important 1 — timeout no longer claims exit 9's guarantee

`run_watcher` previously mapped `subprocess.TimeoutExpired` to
`WatcherResult(9, ...)`. Exit 9 contractually means "nothing was activated,
no claim was consumed, safe to retry" — but a `subprocess.run(timeout=...)`
expiry kills the watcher wherever it had gotten to in its own exchange with
the licence server, so the claim (single-use) may already have been sent
and redeemed. Reporting exit 9 here could cost the operator their claim.

Fix, in `sas_cli/lib/license_watcher.py`:
- Added `TIMEOUT_OUTCOME_UNKNOWN = -1`, a module-level sentinel with a
  comment explaining it is a sas-cli-side signal, deliberately not one of
  the watcher's own exit codes (0/1/2/5/6/7/8/9).
- `run_watcher` now returns `WatcherResult(TIMEOUT_OUTCOME_UNKNOWN, "", ...)`
  on `TimeoutExpired`, instead of the fabricated exit 9.
- Added a `_CODES[TIMEOUT_OUTCOME_UNKNOWN]` entry: severity `"error"`,
  message states plainly that the outcome is unknown, the claim may or may
  not have been consumed, and directs the operator to run
  `sas-cli license --action=status` before retrying. It does not say
  "safe to try again" anywhere.

### Important 2 — covering test for the timeout branch

Added `TestRunning::test_a_timeout_reports_unknown_outcome_not_safety` in
`tests/test_activation.py`: points `binary` at a script that
`sleep 5`s, monkeypatches `lw.TIMEOUT_SECONDS` to `0.2`, and asserts the
result's `exit_code == lw.TIMEOUT_OUTCOME_UNKNOWN`, that `describe()` returns
severity `"error"`, that the message does **not** contain `"safe to try
again"`, and that it does contain `"--action=status"`.

### Minor — missing-binary handling widened to OSError

`run_watcher` previously caught only `FileNotFoundError`. A binary that
exists but isn't executable raises `PermissionError` (a sibling of
`FileNotFoundError` under `OSError`), which is equally "the deployment role
ran wrong" and was previously left to propagate uncaught. Changed the
`except FileNotFoundError` clause to `except OSError`, keeping the same
`WatcherNotInstalled` exception but including the underlying error in the
message (`f"{binary} is not installed or not runnable on this appliance:
{exc}"`).

Added `TestRunning::test_a_non_executable_binary_is_also_not_installed`:
writes a script, `chmod(0o644)` (no execute bit), and asserts
`WatcherNotInstalled` is raised by `run_watcher`.

### TDD evidence for the fix

**RED** — `cd /tmp/claude-1000/sas-cli-act && .venv/bin/python -m pytest tests/test_activation.py -v` (tests added, implementation not yet changed):

```
FAILED tests/test_activation.py::TestRunning::test_a_non_executable_binary_is_also_not_installed
  ...
  E   PermissionError: [Errno 13] Permission denied: '.../license-checker'

FAILED tests/test_activation.py::TestRunning::test_a_timeout_reports_unknown_outcome_not_safety
  ...
  E   AttributeError: module 'sas_cli.lib.license_watcher' has no attribute 'TIMEOUT_OUTCOME_UNKNOWN'

2 failed, 17 passed in 0.64s
```

**GREEN** — same command after the implementation fix:

```
collected 19 items
tests/test_activation.py::TestArgumentBuilding::test_activate_passes_claim_then_domain PASSED
tests/test_activation.py::TestArgumentBuilding::test_force_is_appended_only_when_asked PASSED
tests/test_activation.py::TestArgumentBuilding::test_status_takes_no_arguments PASSED
tests/test_activation.py::TestRunning::test_a_missing_binary_is_its_own_error PASSED
tests/test_activation.py::TestRunning::test_output_and_exit_code_are_captured PASSED
tests/test_activation.py::TestRunning::test_the_claim_is_never_placed_in_the_environment PASSED
tests/test_activation.py::TestRunning::test_a_non_executable_binary_is_also_not_installed PASSED
tests/test_activation.py::TestRunning::test_a_timeout_reports_unknown_outcome_not_safety PASSED
tests/test_activation.py::TestDescribe::test_every_contracted_code_has_a_severity[0-info] PASSED
tests/test_activation.py::TestDescribe::test_every_contracted_code_has_a_severity[1-error] PASSED
tests/test_activation.py::TestDescribe::test_every_contracted_code_has_a_severity[2-error] PASSED
tests/test_activation.py::TestDescribe::test_every_contracted_code_has_a_severity[5-warning] PASSED
tests/test_activation.py::TestDescribe::test_every_contracted_code_has_a_severity[6-error] PASSED
tests/test_activation.py::TestDescribe::test_every_contracted_code_has_a_severity[7-error] PASSED
tests/test_activation.py::TestDescribe::test_every_contracted_code_has_a_severity[8-error] PASSED
tests/test_activation.py::TestDescribe::test_every_contracted_code_has_a_severity[9-error] PASSED
tests/test_activation.py::TestDescribe::test_an_uncontracted_code_is_an_error_not_a_crash PASSED
tests/test_activation.py::TestDescribe::test_the_server_s_own_words_survive_for_a_support_ticket PASSED
tests/test_activation.py::TestDescribe::test_already_activated_names_the_flag_that_would_proceed PASSED
19 passed in 0.31s
```

**Full suite** — `.venv/bin/python -m pytest -q`:

```
........................................................................ [ 62%]
............................................                             [100%]
116 passed in 1.42s
```

(97 baseline + 19 in this file = 116. No regressions.)

### Files changed (this fix)

- `sas_cli/lib/license_watcher.py` — `TIMEOUT_OUTCOME_UNKNOWN` sentinel,
  timeout branch returns it instead of exit 9, `_CODES` entry for it,
  `except FileNotFoundError` widened to `except OSError`.
- `tests/test_activation.py` — two new tests as described above.

### Commit

`49c8105` — `fix(licence): a watcher timeout is not exit 9's safety guarantee`

### Self-review

- Sentinel value `-1` cannot collide with any real watcher exit code (all
  are non-negative per the contract), and the comment states explicitly it
  is sas-cli-side, not part of CH-3.
- `describe()`'s stderr-append behavior (`if detail and not result.ok`)
  still fires for the timeout case, since `TIMEOUT_OUTCOME_UNKNOWN != 0` so
  `ok` is `False`, and stderr carries the "did not answer within Ns"
  detail — consistent with how every other non-zero code surfaces detail.
- Widening to `OSError` does not swallow anything unrelated: `OSError` is
  the same family already implied by "binary is not installed on this
  appliance", and `subprocess.run` only raises it for exec-time failures
  (missing, not executable, `ENOEXEC`, etc.) before a child process exists —
  it is a disjoint failure mode from `TimeoutExpired`, which is caught
  separately and requires a child to have started.
- Verified no other caller in the codebase yet depends on the old exit-9-
  on-timeout behavior (Task 2, the Typer command, has not been implemented
  yet in this worktree), so there is nothing else to update for this change.
- Per the coordinator's note, the related bug found in the watcher itself is
  out of scope for this task and was not touched.

### Concerns

None outstanding. All three review findings are fixed, covering tests exist
and pass, and the full suite is green with no regressions.
