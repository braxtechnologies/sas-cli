### Task 1: The watcher wrapper

**Files:**
- Create: `sas_cli/lib/license_watcher.py`
- Test: `tests/test_activation.py`

**Interfaces:**
- Consumes: nothing from earlier tasks.
- Produces: `WATCHER_BINARY: str`, `WatcherResult(exit_code: int, stdout: str, stderr: str)` with property `ok: bool`, `WatcherNotInstalled(Exception)`, `run_watcher(args: list[str], binary: str = WATCHER_BINARY) -> WatcherResult`, `activate(claim: str, domain: str, force: bool = False, binary: str = WATCHER_BINARY) -> WatcherResult`, `status(binary: str = WATCHER_BINARY) -> WatcherResult`, `describe(result: WatcherResult) -> tuple[str, str]` returning `(severity, message)` where severity is one of `"info"`, `"warning"`, `"error"`.

- [ ] **Step 1: Write the failing tests**

```python
"""Driving the licence watcher.

sas-cli never speaks CH-3. It runs /usr/local/bin/license-checker and reports
what came back, so the whole of this module's job is: build an argument list,
run it, and turn an exit code into something an operator can act on.
"""
import subprocess

import pytest

from sas_cli.lib import license_watcher as lw


class TestArgumentBuilding:
    def test_activate_passes_claim_then_domain(self, mocker):
        run = mocker.patch.object(lw, "run_watcher", return_value=lw.WatcherResult(0, "", ""))
        lw.activate("ABCD-1234-EFGH-5678-JKMC", "mdm.example.com")
        assert run.call_args[0][0] == [
            "activate", "ABCD-1234-EFGH-5678-JKMC", "mdm.example.com"
        ]

    def test_force_is_appended_only_when_asked(self, mocker):
        run = mocker.patch.object(lw, "run_watcher", return_value=lw.WatcherResult(0, "", ""))
        lw.activate("ABCD", "mdm.example.com", force=True)
        assert run.call_args[0][0][-1] == "--force"

    def test_status_takes_no_arguments(self, mocker):
        run = mocker.patch.object(lw, "run_watcher", return_value=lw.WatcherResult(0, "", ""))
        lw.status()
        assert run.call_args[0][0] == ["status"]


class TestRunning:
    def test_a_missing_binary_is_its_own_error(self, tmp_path):
        """The deployment role did not run. That is a different problem from
        every exit code, and the operator needs to be told which."""
        with pytest.raises(lw.WatcherNotInstalled):
            lw.run_watcher(["status"], binary=str(tmp_path / "nope"))

    def test_output_and_exit_code_are_captured(self, tmp_path):
        fake = tmp_path / "license-checker"
        fake.write_text("#!/bin/sh\necho out\necho err >&2\nexit 5\n")
        fake.chmod(0o755)
        result = lw.run_watcher(["activate", "x", "y"], binary=str(fake))
        assert result.exit_code == 5
        assert result.stdout.strip() == "out"
        assert result.stderr.strip() == "err"
        assert result.ok is False

    def test_the_claim_is_never_placed_in_the_environment(self, tmp_path, mocker):
        """Environment variables leak into `ps` output and child processes. The
        claim travels as an argument to one child and nowhere else."""
        fake = tmp_path / "license-checker"
        fake.write_text("#!/bin/sh\nexit 0\n")
        fake.chmod(0o755)
        spy = mocker.spy(subprocess, "run")
        lw.activate("SECRET-CLAIM-VALUE", "mdm.example.com", binary=str(fake))
        passed_env = spy.call_args.kwargs.get("env")
        assert passed_env is None or not any(
            "SECRET-CLAIM-VALUE" in v for v in passed_env.values()
        )


class TestDescribe:
    @pytest.mark.parametrize("code,severity", [
        (0, "info"), (1, "error"), (2, "error"), (5, "warning"),
        (6, "error"), (7, "error"), (8, "error"), (9, "error"),
    ])
    def test_every_contracted_code_has_a_severity(self, code, severity):
        assert lw.describe(lw.WatcherResult(code, "", ""))[0] == severity

    def test_an_uncontracted_code_is_an_error_not_a_crash(self):
        """A watcher newer than this CLI can exit with a code this table has
        never heard of. Report it; do not raise KeyError at the operator."""
        severity, message = lw.describe(lw.WatcherResult(42, "", "boom"))
        assert severity == "error"
        assert "42" in message

    def test_the_server_s_own_words_survive_for_a_support_ticket(self):
        """Exit 8 carries a machine code and a request_id on stderr. Those two
        are what a support ticket is answered from; summarising them loses the
        only facts that identify the request."""
        stderr = "error: the licence server refused this activation.\nclaim_not_found: no (request_id=abc123)\n"
        _, message = lw.describe(lw.WatcherResult(8, "", stderr))
        assert "claim_not_found" in message
        assert "abc123" in message

    def test_already_activated_names_the_flag_that_would_proceed(self):
        _, message = lw.describe(lw.WatcherResult(5, "", ""))
        assert "--force" in message
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_activation.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'sas_cli.lib.license_watcher'`

- [ ] **Step 3: Write the implementation**

```python
"""Drive the licence watcher binary.

sas-cli never speaks CH-3 (see the design doc §2): redeeming a claim needs the
instance private key, the watcher holds it for the life of the appliance, and a
second component that could mint an instance identity is a second component that
could leak one. So this module builds an argument list, runs one child process,
and turns its exit code into something an operator can act on.
"""
import subprocess
from dataclasses import dataclass

WATCHER_BINARY = "/usr/local/bin/license-checker"

# Seconds. Activation is one HTTPS request with the watcher's own retries around
# it; a minute is generous. Without a timeout a wedged network turns `sas-cli
# init` into a process that never returns and cannot be explained.
TIMEOUT_SECONDS = 60


class WatcherNotInstalled(Exception):
    """The binary is absent. The deployment role did not run, or ran wrong."""


@dataclass(frozen=True)
class WatcherResult:
    exit_code: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.exit_code == 0


def run_watcher(args: list[str], binary: str = WATCHER_BINARY) -> WatcherResult:
    try:
        completed = subprocess.run(
            [binary, *args],
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
            check=False,
        )
    except FileNotFoundError as exc:
        raise WatcherNotInstalled(
            f"{binary} is not installed on this appliance"
        ) from exc
    except subprocess.TimeoutExpired:
        return WatcherResult(9, "", f"{binary} did not answer within {TIMEOUT_SECONDS}s")

    return WatcherResult(completed.returncode, completed.stdout, completed.stderr)


def activate(claim: str, domain: str, force: bool = False,
             binary: str = WATCHER_BINARY) -> WatcherResult:
    args = ["activate", claim, domain]
    if force:
        args.append("--force")
    return run_watcher(args, binary=binary)


def status(binary: str = WATCHER_BINARY) -> WatcherResult:
    return run_watcher(["status"], binary=binary)


# The watcher's documented exit codes (sas-license-watcher main.py @ 3dc1b8b).
# Severity picks the notifier method; the message says what to do next, because
# an exit code an operator cannot act on is a number on a screen.
_CODES: dict[int, tuple[str, str]] = {
    0: ("info", "License activated."),
    1: ("error", "The watcher has no usable configuration at /etc/sas/watcher.conf. "
                 "This appliance was not fully deployed; re-run the installation."),
    2: ("error", "sas-cli invoked the watcher incorrectly. This is a defect in sas-cli."),
    5: ("warning", "This appliance is already activated. Re-activating replaces the "
                   "existing binding; pass --force if that is what you want."),
    6: ("error", "The first entitlement token was refused. This is a trust-anchor or "
                 "clock problem on this appliance, not a problem with the license."),
    7: ("error", "The license claim cannot be used by this appliance."),
    8: ("error", "The license server refused this activation."),
    9: ("error", "The license server could not be reached. Nothing was activated and "
                 "no claim was consumed, so it is safe to try again."),
}


def describe(result: WatcherResult) -> tuple[str, str]:
    severity, message = _CODES.get(
        result.exit_code,
        ("error", f"The watcher exited with an unrecognised code {result.exit_code}. "
                  f"This sas-cli is likely older than the watcher installed here."),
    )
    # The watcher's own stderr carries the facts a support ticket is answered
    # from -- the machine code and the request_id on exit 8, the claim's specific
    # complaint on 7. Summarising them away loses the only identifying detail.
    detail = result.stderr.strip()
    if detail and not result.ok:
        message = f"{message}\n{detail}"
    return severity, message
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_activation.py -v`
Expected: PASS, 12 tests.

- [ ] **Step 5: Commit**

```bash
git add sas_cli/lib/license_watcher.py tests/test_activation.py
git commit -m "feat(licence): drive the watcher binary from sas-cli"
```

---

