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

    def test_a_non_executable_binary_is_also_not_installed(self, tmp_path):
        """FileNotFoundError is not the only way a broken deployment shows up.
        A binary that exists but lacks +x is just as much 'the role ran
        wrong', and just as unreadable as an exit code."""
        fake = tmp_path / "license-checker"
        fake.write_text("#!/bin/sh\nexit 0\n")
        fake.chmod(0o644)
        with pytest.raises(lw.WatcherNotInstalled):
            lw.run_watcher(["status"], binary=str(fake))

    def test_a_timeout_reports_unknown_outcome_not_safety(self, tmp_path, mocker):
        """A `subprocess.run(timeout=...)` expiry kills the watcher wherever it
        had gotten to in its own exchange with the licence server. The claim
        is single-use, so this must never be told to the operator as exit
        9's 'safe to try again' -- that can cost them their claim."""
        fake = tmp_path / "license-checker"
        fake.write_text("#!/bin/sh\nsleep 5\n")
        fake.chmod(0o755)
        mocker.patch.object(lw, "TIMEOUT_SECONDS", 0.2)
        result = lw.run_watcher(["status"], binary=str(fake))
        assert result.exit_code == lw.TIMEOUT_OUTCOME_UNKNOWN
        severity, message = lw.describe(result)
        assert severity == "error"
        assert "safe to try again" not in message
        assert "--action=status" in message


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
