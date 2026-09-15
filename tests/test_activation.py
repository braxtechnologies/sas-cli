"""Driving the licence watcher.

sas-cli never speaks CH-3. It runs /usr/local/bin/license-checker and reports
what came back, so the whole of this module's job is: build an argument list,
run it, and turn an exit code into something an operator can act on.
"""
import configparser
import subprocess

import pytest
import typer

from sas_cli import main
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
        (0, "info"), (1, "error"), (2, "error"), (3, "warning"), (4, "error"),
        (5, "warning"), (6, "error"), (7, "error"), (8, "error"), (9, "error"),
    ])
    def test_every_contracted_code_has_a_severity(self, code, severity):
        assert lw.describe(lw.WatcherResult(code, "", ""))[0] == severity

    def test_no_instance_credential_names_the_activate_action(self):
        """Exit 3: not activated yet is an ordinary state, not a crash --
        tell the operator exactly what fixes it."""
        _, message = lw.describe(lw.WatcherResult(3, "", ""))
        assert "--action=activate" in message

    def test_an_unreadable_entitlement_cache_is_reported(self):
        _, message = lw.describe(lw.WatcherResult(4, "", ""))
        assert "entitlement cache" in message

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


@pytest.fixture
def config(monkeypatch, tmp_path):
    parser = configparser.ConfigParser()
    parser.read_dict({"General": {"domain": "mdm.example.com"}})
    monkeypatch.setattr(main, "config", parser)
    monkeypatch.setattr(main, "verification_for_an_upgrade", lambda: None)

    # license() reads MAIN_CONFIG_FILE itself, like every other command does
    # after verification_for_an_upgrade(). Point that read at a real file
    # carrying the same domain so the in-memory config survives the read.
    config_file = tmp_path / "sas-cli.conf"
    with open(config_file, "w") as f:
        parser.write(f)
    monkeypatch.setattr(main, "MAIN_CONFIG_FILE", str(config_file))

    return parser


class TestResolveClaim:
    def test_code_is_used_as_given(self):
        assert main.resolve_claim("ABCD-1234", None) == "ABCD-1234"

    def test_key_file_path_is_used_as_given(self):
        assert main.resolve_claim(None, "/tmp/license.key") == "/tmp/license.key"

    def test_both_is_a_usage_error(self):
        with pytest.raises(typer.BadParameter):
            main.resolve_claim("ABCD-1234", "/tmp/license.key")

    def test_neither_prompts_with_hidden_input(self, mocker):
        """An unredeemed claim is a bearer secret, like the Subscription Key
        prompt at main.py:410."""
        prompt = mocker.patch.object(main.typer, "prompt", return_value="TYPED-CODE")
        assert main.resolve_claim(None, None) == "TYPED-CODE"
        assert prompt.call_args.kwargs["hide_input"] is True


class TestLicenseCommand:
    @pytest.fixture(autouse=True)
    def no_real_systemctl(self, mocker):
        """Every test in this class that activates successfully would
        otherwise reach license_watcher.start_service()'s real
        `systemctl start` subprocess call. Default it to a clean success;
        tests that care about start_service's own behaviour override this."""
        return mocker.patch.object(lw, "start_service", return_value=(True, ""))

    def test_activate_takes_the_domain_from_config_not_the_operator(self, config, mocker):
        activate = mocker.patch.object(lw, "activate", return_value=lw.WatcherResult(0, "", ""))
        main.license(action=main.LicenseAction.activate, code="ABCD", key_file=None, force=False)
        assert activate.call_args.args[1] == "mdm.example.com"

    def test_success_prints_the_watcher_stdout_verbatim(self, config, mocker, capsys):
        """The pending_verification challenge is a DNS TXT value. Reformatting
        it is how it acquires a stray space and stops matching."""
        challenge = "_ls-challenge.mdm.example.com TXT abc123=="
        mocker.patch.object(lw, "activate",
                            return_value=lw.WatcherResult(0, challenge, ""))
        main.license(action=main.LicenseAction.activate, code="ABCD", key_file=None, force=False)
        assert challenge in capsys.readouterr().out

    def test_a_refusal_is_reported_at_its_severity(self, config, mocker):
        error = mocker.patch.object(main.notifier, "error")
        mocker.patch.object(lw, "activate", return_value=lw.WatcherResult(8, "", "claim_not_found"))
        main.license(action=main.LicenseAction.activate, code="ABCD", key_file=None, force=False)
        assert error.called
        assert "claim_not_found" in error.call_args.args[0]

    def test_already_activated_warns_rather_than_errors(self, config, mocker):
        warning = mocker.patch.object(main.notifier, "warning")
        mocker.patch.object(lw, "activate", return_value=lw.WatcherResult(5, "", ""))
        main.license(action=main.LicenseAction.activate, code="ABCD", key_file=None, force=False)
        assert warning.called

    def test_a_missing_binary_says_so_plainly(self, config, mocker):
        error = mocker.patch.object(main.notifier, "error")
        mocker.patch.object(lw, "activate", side_effect=lw.WatcherNotInstalled("absent"))
        main.license(action=main.LicenseAction.activate, code="ABCD", key_file=None, force=False)
        assert error.called

    def test_status_prints_the_watcher_json(self, config, mocker, capsys):
        mocker.patch.object(lw, "status",
                            return_value=lw.WatcherResult(0, '{"never_activated": true}', ""))
        main.license(action=main.LicenseAction.status, code=None, key_file=None, force=False)
        assert "never_activated" in capsys.readouterr().out

    def test_an_unconfigured_domain_refuses_to_activate(self, monkeypatch, tmp_path, mocker):
        """The packaged config ships with an empty domain. Activating before
        `init` must not hand the watcher an empty string."""
        parser = configparser.ConfigParser()
        parser.read_dict({"General": {"domain": ""}})
        monkeypatch.setattr(main, "config", parser)
        monkeypatch.setattr(main, "verification_for_an_upgrade", lambda: None)
        config_file = tmp_path / "sas-cli.conf"
        with open(config_file, "w") as f:
            parser.write(f)
        monkeypatch.setattr(main, "MAIN_CONFIG_FILE", str(config_file))

        activate = mocker.patch.object(lw, "activate")
        error = mocker.patch.object(main.notifier, "error")
        main.license(action=main.LicenseAction.activate, code="ABCD", key_file=None, force=False)
        assert not activate.called
        assert error.called

    def test_a_successful_activation_starts_the_watcher(self, config, mocker):
        """install-license-watcher enables the unit but never starts it, and
        this command's `activate later` path has no reboot coming to start
        it for us -- see license_watcher.SERVICE_UNIT's comment."""
        start_service = mocker.patch.object(lw, "start_service", return_value=(True, ""))
        mocker.patch.object(lw, "activate", return_value=lw.WatcherResult(0, "", ""))
        main.license(action=main.LicenseAction.activate, code="ABCD", key_file=None, force=False)
        assert start_service.called

    def test_a_failed_activation_does_not_attempt_to_start_anything(self, mocker, config):
        start_service = mocker.patch.object(lw, "start_service")
        mocker.patch.object(lw, "activate", return_value=lw.WatcherResult(8, "", "claim_not_found"))
        mocker.patch.object(main.notifier, "error")
        main.license(action=main.LicenseAction.activate, code="ABCD", key_file=None, force=False)
        assert not start_service.called

    def test_status_does_not_attempt_to_start_anything(self, mocker, config):
        start_service = mocker.patch.object(lw, "start_service")
        mocker.patch.object(lw, "status", return_value=lw.WatcherResult(0, "{}", ""))
        main.license(action=main.LicenseAction.status, code=None, key_file=None, force=False)
        assert not start_service.called

    def test_a_failing_start_is_reported_but_does_not_raise(self, mocker, config):
        """The activation itself already succeeded against the license
        server; re-running it would consume another claim. A start failure
        must be visible to the operator, not fatal to the command."""
        mocker.patch.object(lw, "start_service", return_value=(False, "unit not found"))
        mocker.patch.object(lw, "activate", return_value=lw.WatcherResult(0, "", ""))
        warning = mocker.patch.object(main.notifier, "warning")
        main.license(action=main.LicenseAction.activate, code="ABCD", key_file=None, force=False)  # must not raise
        assert any("unit not found" in call.args[0] for call in warning.call_args_list)
        assert any(lw.SERVICE_UNIT in call.args[0] for call in warning.call_args_list)


class TestClaimSecrecy:
    def test_the_claim_reaches_no_notifier_call(self, config, mocker):
        """The one test in this file that protects a secret rather than a
        behaviour. A claim in a log line is a claim in a support bundle."""
        claim = "SECRET-CLAIM-VALUE"
        mocker.patch.object(lw, "activate", return_value=lw.WatcherResult(8, "", "claim_not_found"))
        calls = []
        for level in ("info", "warning", "error"):
            mocker.patch.object(main.notifier, level,
                                side_effect=lambda m, _c=calls: _c.append(m))
        main.license(action=main.LicenseAction.activate, code=claim, key_file=None, force=False)
        assert not any(claim in message for message in calls)

    def test_the_claim_is_never_written_to_the_config(self, config, mocker):
        mocker.patch.object(lw, "activate", return_value=lw.WatcherResult(0, "", ""))
        main.license(action=main.LicenseAction.activate, code="SECRET-CLAIM-VALUE",
                     key_file=None, force=False)
        rendered = {s: dict(config[s]) for s in config.sections()}
        assert "SECRET-CLAIM-VALUE" not in str(rendered)


class TestInitActivation:
    def test_an_empty_prompt_skips_activation_entirely(self, mocker):
        """Installing without a licence is a supported state, not an error."""
        mocker.patch.object(main.typer, "prompt", return_value="")
        activate = mocker.patch.object(lw, "activate")
        main.activate_during_init("mdm.example.com")
        assert not activate.called

    def test_a_failed_activation_does_not_raise(self, mocker):
        """init must complete. Activation is a network call to a third party;
        an install that half-fails on it leaves a state nobody can describe."""
        mocker.patch.object(main.typer, "prompt", return_value="ABCD")
        mocker.patch.object(lw, "activate", return_value=lw.WatcherResult(9, "", "unreachable"))
        mocker.patch.object(main.notifier, "error")
        main.activate_during_init("mdm.example.com")  # must not raise

    def test_a_failed_activation_reassures_and_defers_the_next_step_to_describe(self, mocker):
        """The specific next step lives in describe()'s message, printed just
        before this. Duplicating exit-code knowledge here previously told the
        operator to retry unconditionally -- wrong for codes describe() gives
        a different instruction for (5: needs --force, timeout: do not retry
        blindly)."""
        mocker.patch.object(main.typer, "prompt", return_value="ABCD")
        mocker.patch.object(lw, "activate", return_value=lw.WatcherResult(9, "", "unreachable"))
        warning = mocker.patch.object(main.notifier, "warning")
        error = mocker.patch.object(main.notifier, "error")
        main.activate_during_init("mdm.example.com")
        assert any("installation itself succeeded" in call.args[0]
                   for call in warning.call_args_list)
        assert not any("sas-cli license" in call.args[0]
                       for call in warning.call_args_list)
        # describe() returns "error" severity here, but activate_during_init
        # must never call notifier.error() (it aborts). The message is
        # reported at warning level instead.
        severity, message = lw.describe(lw.WatcherResult(9, "", "unreachable"))
        assert severity == "error"
        assert not error.called
        assert any(message in call.args[0] for call in warning.call_args_list)

    def test_a_timeout_is_not_told_to_retry(self, mocker):
        """describe() deliberately tells the operator not to retry blindly on
        a timeout. The generic retry line this function used to append would
        have contradicted that."""
        mocker.patch.object(main.typer, "prompt", return_value="ABCD")
        mocker.patch.object(lw, "activate",
                            return_value=lw.WatcherResult(lw.TIMEOUT_OUTCOME_UNKNOWN, "", ""))
        warning = mocker.patch.object(main.notifier, "warning")
        error = mocker.patch.object(main.notifier, "error")
        main.activate_during_init("mdm.example.com")
        assert not any("Retry activation" in call.args[0] for call in warning.call_args_list)
        # Routed through warning, not error, so init never aborts on this.
        assert not error.called
        assert any("Do not retry blindly" in call.args[0] for call in warning.call_args_list)

    def test_an_aborted_prompt_is_treated_as_no_licence_supplied(self, mocker):
        """On an unattended install (stdin closed/redirected from /dev/null),
        typer.prompt raises typer.Abort on EOF/^C. init has already succeeded
        by this point; letting Abort propagate would skip the success
        message and the reboot entirely for a deployment that fully
        succeeded."""
        mocker.patch.object(main.typer, "prompt", side_effect=typer.Abort)
        activate = mocker.patch.object(lw, "activate")
        info = mocker.patch.object(main.notifier, "info")
        main.activate_during_init("mdm.example.com")  # must not raise
        assert not activate.called
        assert info.called

    def test_an_eof_on_the_prompt_is_also_treated_as_no_licence_supplied(self, mocker):
        mocker.patch.object(main.typer, "prompt", side_effect=EOFError)
        activate = mocker.patch.object(lw, "activate")
        info = mocker.patch.object(main.notifier, "info")
        main.activate_during_init("mdm.example.com")  # must not raise
        assert not activate.called
        assert info.called

    def test_a_missing_binary_does_not_stop_the_install_either(self, mocker):
        mocker.patch.object(main.typer, "prompt", return_value="ABCD")
        mocker.patch.object(lw, "activate", side_effect=lw.WatcherNotInstalled("absent"))
        mocker.patch.object(main.notifier, "error")
        main.activate_during_init("mdm.example.com")  # must not raise

    def test_a_failing_result_does_not_abort_with_a_real_notifier(self, mocker):
        """The regression this fix targets: every other test in this class
        mocks main.notifier.error, so it can never raise typer.Abort even if
        the code under test calls it. Exercise the real Notifier so a
        reintroduced notifier.error() call on this path is actually caught."""
        from sas_cli.lib.notifier import Notifier
        real_notifier = Notifier(need_to_print=False)
        mocker.patch.object(main, "notifier", real_notifier)
        mocker.patch.object(main.typer, "prompt", return_value="ABCD")
        mocker.patch.object(lw, "activate", return_value=lw.WatcherResult(9, "", "unreachable"))
        main.activate_during_init("mdm.example.com")  # must not raise typer.Abort
        assert real_notifier.abort is False

    def test_the_claim_typed_at_init_reaches_no_notifier_call(self, mocker):
        claim = "SECRET-CLAIM-VALUE"
        mocker.patch.object(main.typer, "prompt", return_value=claim)
        mocker.patch.object(lw, "activate", return_value=lw.WatcherResult(8, "", "claim_not_found"))
        calls = []
        for level in ("info", "warning", "error"):
            mocker.patch.object(main.notifier, level,
                                side_effect=lambda m, _c=calls: _c.append(m))
        main.activate_during_init("mdm.example.com")
        assert not any(claim in message for message in calls)


class TestLicenseCredentials:
    def test_init_generates_a_licence_password(self, monkeypatch):
        parser = configparser.ConfigParser()
        parser.read_dict({"Password": {}})
        monkeypatch.setattr(main, "config", parser)
        main.ensure_license_credentials()
        assert len(parser["Password"]["license_user_password"]) == 24

    def test_an_existing_password_is_not_rotated(self, monkeypatch):
        """Rotating it on re-run would leave /etc/sas/mysql.password and the
        database user disagreeing, and the watcher unable to read seats."""
        parser = configparser.ConfigParser()
        parser.read_dict({"Password": {"license_user_password": "already-set"}})
        monkeypatch.setattr(main, "config", parser)
        main.ensure_license_credentials()
        assert parser["Password"]["license_user_password"] == "already-set"
