# Task 3 report: The `init` prompt

## What was implemented

- `sas_cli/main.py`: added `activate_during_init(domain: str) -> None`, placed
  directly after `resolve_claim` as the brief specified. It prompts for a claim
  (empty = skip, `hide_input=True` since it's a bearer secret), calls
  `license_watcher.activate(claim, domain)`, and never raises: a missing binary
  (`WatcherNotInstalled`) and a non-ok `WatcherResult` are both reported via
  `notifier` and swallowed. On a non-ok result it additionally tells the
  operator how to retry (`sas-cli license --action=activate`).
- `sas_cli/main.py`: `init()` now calls `activate_during_init(config["General"]["domain"])`
  at the top of the `if is_success:` block, before `notifier.success(...)`.
- `tests/test_activation.py`: appended `class TestInitActivation` (5 tests) verbatim
  from the brief. No existing test in the file was changed.

## Call-site placement (the specific caution in my brief)

Placed as the **first statement inside `if is_success:`**, i.e.:

```python
if is_success:
    activate_during_init(config["General"]["domain"])

    notifier.success(
        _("You are almost ready to go. We need to reboot your server now. ...")
    )
    typer.confirm(
        _("Are you sure you want to reboot your system in 1 min?"), abort=True
    )
    time.sleep(60)
    os.system("shutdown -r 0")
else:
    notifier.error(...)
```

Reasoning:
- `is_success` is the actual signal that the deployment stack came up
  (`InitInstanceAction` ran via `runner.run(action)`). Gating on it means
  `activate_during_init` never runs on a failed deploy, and never runs on any
  of the earlier `abort=True` prompts or validation loops in `init` (those all
  exit before this point is ever reached).
- It runs *before* `notifier.success(...)` and before the reboot confirmation.
  The reboot confirm uses `typer.confirm(..., abort=True)`, which raises
  `typer.Abort` and terminates the command if the operator declines to reboot
  right now. Placing activation before that confirm guarantees a declined
  reboot can never skip activation — the two prompts are independent of each
  other, which matches "offer activation at the end of a successful install"
  rather than "offer activation only if the operator also agrees to reboot
  immediately."
- This also matches the brief's Step 4 wording literally: "after the
  deployment succeeds and before the final success message."

## TDD evidence

RED:
```
$ .venv/bin/python -m pytest tests/test_activation.py -v -k InitActivation
...
FAILED tests/test_activation.py::TestInitActivation::test_an_empty_prompt_skips_activation_entirely
FAILED tests/test_activation.py::TestInitActivation::test_a_failed_activation_does_not_raise
FAILED tests/test_activation.py::TestInitActivation::test_a_failed_activation_names_the_command_to_retry_with
FAILED tests/test_activation.py::TestInitActivation::test_a_missing_binary_does_not_stop_the_install_either
FAILED tests/test_activation.py::TestInitActivation::test_the_claim_typed_at_init_reaches_no_notifier_call
AttributeError: module 'sas_cli.main' has no attribute 'activate_during_init'
5 failed, 32 deselected in 0.97s
```
Failed for the expected reason (function did not exist yet).

GREEN:
```
$ .venv/bin/python -m pytest tests/test_activation.py -v
...
37 passed in 0.94s
```

Full suite:
```
$ .venv/bin/python -m pytest -q
134 passed in 1.36s
```
(129 pre-existing + 5 new = 134, no regressions.)

## Files changed

- `sas_cli/main.py` — added `activate_during_init`, added call site in `init`.
- `tests/test_activation.py` — added `TestInitActivation` (5 tests, verbatim from brief).

## Self-review

- Checked the guard from Task 2's `license()` (empty-domain refusal) is
  deliberately **not** duplicated here, per the task note — `init` always has
  a real domain by the time `activate_during_init` runs (`sas_domain_name` is
  validated earlier in `init` and written into `config["General"]["domain"]`
  before the deploy).
- `TIMEOUT_OUTCOME_UNKNOWN` needs no special case — confirmed `describe()`
  (from Task 1) already handles it as an ordinary code; `activate_during_init`
  just delegates to `describe()` and dispatches on `severity` via
  `getattr(notifier, severity)`, so it flows through unchanged.
- Claim secrecy: the claim is used only as an argument to
  `license_watcher.activate`; it never appears in a `notifier.*` call, is
  never written to `config`, and never printed. `result.stdout` is printed
  verbatim (this is the watcher's own message, e.g. a DNS TXT challenge, not
  the claim), matching the same pattern already used in `license()`.
  `test_the_claim_typed_at_init_reaches_no_notifier_call` covers this for the
  new function directly.
- A failed activation never raises out of `activate_during_init` — confirmed
  by `test_a_failed_activation_does_not_raise` and
  `test_a_missing_binary_does_not_stop_the_install_either`, and by
  inspection: the only paths that would raise (`WatcherNotInstalled`) are
  caught and turned into an early `return`.
- Two blank lines (PEP 8) correctly present between the new function and
  `@sas.command()\ndef init():` — verified in the diff, no accidental
  double-blank artifact.
- Diff is scoped to exactly the two files named in the brief; no unrelated
  changes.

## Concerns

None. The implementation, tests, and call-site placement all match the brief
and the constraints given (no domain guard, no special-casing of the timeout
sentinel, no secret leakage, never failing `init`).

## Fix report (post-review)

Review found one Critical (defect in the original brief's bare `typer.prompt`
call) and one Important (retry line contradicting `describe()`). Both fixed.

### Critical — prompt could abort a succeeded init

`typer.prompt` re-raises `EOFError`/`KeyboardInterrupt` from a closed/`/dev/null`
stdin as `typer.Abort` (Click's `click.Abort`). Unhandled, that propagated out
of `activate_during_init`, out of the `if is_success:` block in `init`, and
skipped the success message, reboot confirmation, and reboot — for a
deployment that had already fully succeeded. This inverted the "activation
failure never fails init" guarantee.

Fix in `sas_cli/main.py`: wrapped the `typer.prompt` call in
`try: ... except (typer.Abort, EOFError): claim = ""`, with a comment
explaining why the Abort must not be allowed to propagate (init has already
succeeded; nothing left to abort; the reboot confirmation right after gives an
interactive operator their own chance to decline).

### Important — retry line duplicated and contradicted describe()'s exit-code knowledge

The unconditional `"Retry activation with: sas-cli license --action=activate"`
line was wrong for exit 5 (needs `--force`, a plain retry reproduces the same
error) and for `TIMEOUT_OUTCOME_UNKNOWN` (`describe()` deliberately says "Do
not retry blindly; run `sas-cli license --action=status`"). Fixed by dropping
the retry command from that line and keeping only the always-true reassurance:
`notifier.warning(_("The installation itself succeeded."))`. The specific next
step is already in the `describe()` message, printed immediately before via
`getattr(notifier, severity)(message)`.

### Tests added/changed in `tests/test_activation.py::TestInitActivation`

- Replaced `test_a_failed_activation_names_the_command_to_retry_with` (asserted
  the now-removed generic retry line) with
  `test_a_failed_activation_reassures_and_defers_the_next_step_to_describe`:
  asserts the reassurance is present, asserts no `"sas-cli license"` string is
  appended generically, and asserts the exact message `describe()` returns for
  exit 9 was passed to `notifier.error`.
- Added `test_a_timeout_is_not_told_to_retry`: drives
  `WatcherResult(lw.TIMEOUT_OUTCOME_UNKNOWN, "", "")`, asserts no `"Retry
  activation"` text appears in any warning call, and asserts `describe()`'s
  "Do not retry blindly" text reached `notifier.error`.
- Added `test_an_aborted_prompt_is_treated_as_no_licence_supplied`: patches
  `main.typer.prompt` with `side_effect=typer.Abort`, asserts
  `activate_during_init` returns normally, `license_watcher.activate` was never
  called, and `notifier.info` was called.
- Added `test_an_eof_on_the_prompt_is_also_treated_as_no_licence_supplied`:
  same shape with `side_effect=EOFError`.

### Commands and output

```
$ .venv/bin/python -m pytest tests/test_activation.py -v -k InitActivation
...
8 passed, 32 deselected in 0.66s

$ .venv/bin/python -m pytest tests/test_activation.py -v
...
40 passed in 0.88s

$ .venv/bin/python -m pytest -q
137 passed in 1.16s
```

(134 passing before this fix + 3 net new tests in `TestInitActivation`
[5 → 8, one replaced, two added] = 137; no regressions elsewhere.)

### Commit

`f91d2f9` — fix(licence): don't let a non-interactive prompt abort a succeeded init
