## Commits
d61995e feat(licence): sas-cli license --action=activate|status

## Stat
 sas_cli/main.py          | 81 +++++++++++++++++++++++++++++++++++++++++
 tests/test_activation.py | 93 ++++++++++++++++++++++++++++++++++++++++++++++++
 2 files changed, 174 insertions(+)

## Diff
diff --git a/sas_cli/main.py b/sas_cli/main.py
index 88d2850..87b823a 100644
--- a/sas_cli/main.py
+++ b/sas_cli/main.py
@@ -55,20 +55,21 @@ from sas_cli.lib.action import (
     DnsCryptUninstallAction,
     NtpUninstallAction,
     KamailioUninstallAction
 )
 from sas_cli.lib.ansible_cli import PlaybookRunner
 from sas_cli.lib.archive import UnsafeArchiveError, safe_extractall
 from sas_cli.lib.docker_cli import Docker, get_registry_password
 from sas_cli.lib.sas_information import (license_table, startup_table)
 from sas_cli.lib.notifier import Notifier
 from sas_cli.lib.portainer import Portainer
+from sas_cli.lib import license_watcher
 
 notifier = Notifier()
 
 os.environ["_TYPER_STANDARD_TRACEBACK"] = "1"
 
 sas = typer.Typer(help="The SAS Management CLI", add_completion=False, pretty_exceptions_show_locals=False,
                   pretty_exceptions_enable=False)
 console = Console()
 config = configparser.ConfigParser()
 
@@ -111,20 +112,25 @@ LICENSED_SERVICES = frozenset({
 })
 
 
 class SslAction(str, Enum):
     request = "request"
     renew = "renew"
     status = "status"
     generate = "generate"
 
 
+class LicenseAction(str, Enum):
+    activate = "activate"
+    status = "status"
+
+
 def verification_for_an_upgrade():
     config.read(APP_DIR + "/resource/sas-cli.conf")
     sas_cli_version = config["General"]["sas_version"]
     config.read(MAIN_CONFIG_FILE)
     installed_version = config["General"]["sas_version"]
 
     if parse(installed_version) < parse(sas_cli_version):
         notifier.info(
             _("The new version of the SAS update v. {sas_cli_version} is available for your system. "
               "Please run the 'migrate' command to apply it.")
@@ -294,20 +300,41 @@ def get_public_ip(domain_name) -> str:
         resolver_result = dns.resolver.resolve(domain_name)
         for ip in resolver_result:
             public_ip = ip.to_text()
             break
     except (dns.resolver.LifetimeTimeout, DNSException):
         pass
 
     return public_ip
 
 
+def resolve_claim(code: str | None, key_file: str | None) -> str:
+    """The claim, from a flag or a prompt. Never stored, never logged.
+
+    One value goes to the watcher whichever form it arrived in: the watcher's
+    `activate` takes a code or a path in the same positional slot and tells them
+    apart by shape (a compact JWS is a key file, anything else is a code).
+    """
+    if code and key_file:
+        raise typer.BadParameter(
+            _("Use either --code or --key-file, not both.")
+        )
+    if code:
+        return code
+    if key_file:
+        return key_file
+    return typer.prompt(
+        _("SAS License code or path to a .key file"),
+        hide_input=True,
+    )
+
+
 @sas.command()
 def init():
     """
     SAS Initialization.
     """
     console.print(startup_table)
     console.print(license_table)
 
     config.read(MAIN_CONFIG_FILE)
 
@@ -1123,20 +1150,74 @@ def ssl(
             action = GenerateSelfSignedAction(MAIN_FOLDER)
             action.set_env(config)
             is_success = runner.run(action)
 
     if is_success:
         notifier.info(_("Success"))
     else:
         notifier.error(_("Error"))
 
 
+@sas.command()
+def license(
+        action: Annotated[
+            LicenseAction,
+            typer.Option(
+                case_sensitive=False,
+                help=_("Activate this appliance's license, or show its current state."),
+            ),
+        ],
+        code: Annotated[
+            str | None,
+            typer.Option(help=_("License code. Prompted for if neither option is given.")),
+        ] = None,
+        key_file: Annotated[
+            str | None,
+            typer.Option(help=_("Path to a .key license file on this host.")),
+        ] = None,
+        force: Annotated[
+            bool,
+            typer.Option(help=_("Replace an existing activation.")),
+        ] = False,
+):
+    """
+    Activate this appliance against the license server, or report its state.
+
+    Activation is performed by the license watcher, which holds this instance's
+    key; sas-cli collects the claim and reports the outcome. The domain is taken
+    from this appliance's configuration and is never typed.
+    """
+    verification_for_an_upgrade()
+
+    try:
+        match action:
+            case LicenseAction.status:
+                result = license_watcher.status()
+            case _:
+                claim = resolve_claim(code, key_file)
+                result = license_watcher.activate(
+                    claim, config["General"]["domain"], force=force
+                )
+    except license_watcher.WatcherNotInstalled as exc:
+        notifier.error(
+            _("The license watcher is not installed on this appliance ({detail}).")
+            .format(detail=exc)
+        )
+        return
+
+    if result.stdout:
+        console.print(result.stdout, markup=False, highlight=False)
+
+    severity, message = license_watcher.describe(result)
+    getattr(notifier, severity)(message)
+
+
 @sas.command()
 def password(
         name: Annotated[str, typer.Argument(help=_("Your SAS Admin User Name"))],
         password: Annotated[
             str, typer.Option(prompt=True, confirmation_prompt=True, hide_input=True)
         ],
 ):
     """
     The "change password" feature provides users with the ability to update
     their existing passwords easily and securely.
diff --git a/tests/test_activation.py b/tests/test_activation.py
index f4bfa57..cdfb32b 100644
--- a/tests/test_activation.py
+++ b/tests/test_activation.py
@@ -1,20 +1,23 @@
 """Driving the licence watcher.
 
 sas-cli never speaks CH-3. It runs /usr/local/bin/license-checker and reports
 what came back, so the whole of this module's job is: build an argument list,
 run it, and turn an exit code into something an operator can act on.
 """
+import configparser
 import subprocess
 
 import pytest
+import typer
 
+from sas_cli import main
 from sas_cli.lib import license_watcher as lw
 
 
 class TestArgumentBuilding:
     def test_activate_passes_claim_then_domain(self, mocker):
         run = mocker.patch.object(lw, "run_watcher", return_value=lw.WatcherResult(0, "", ""))
         lw.activate("ABCD-1234-EFGH-5678-JKMC", "mdm.example.com")
         assert run.call_args[0][0] == [
             "activate", "ABCD-1234-EFGH-5678-JKMC", "mdm.example.com"
         ]
@@ -107,10 +110,100 @@ class TestDescribe:
         are what a support ticket is answered from; summarising them loses the
         only facts that identify the request."""
         stderr = "error: the licence server refused this activation.\nclaim_not_found: no (request_id=abc123)\n"
         _, message = lw.describe(lw.WatcherResult(8, "", stderr))
         assert "claim_not_found" in message
         assert "abc123" in message
 
     def test_already_activated_names_the_flag_that_would_proceed(self):
         _, message = lw.describe(lw.WatcherResult(5, "", ""))
         assert "--force" in message
+
+
+@pytest.fixture
+def config(monkeypatch):
+    parser = configparser.ConfigParser()
+    parser.read_dict({"General": {"domain": "mdm.example.com"}})
+    monkeypatch.setattr(main, "config", parser)
+    monkeypatch.setattr(main, "verification_for_an_upgrade", lambda: None)
+    return parser
+
+
+class TestResolveClaim:
+    def test_code_is_used_as_given(self):
+        assert main.resolve_claim("ABCD-1234", None) == "ABCD-1234"
+
+    def test_key_file_path_is_used_as_given(self):
+        assert main.resolve_claim(None, "/tmp/license.key") == "/tmp/license.key"
+
+    def test_both_is_a_usage_error(self):
+        with pytest.raises(typer.BadParameter):
+            main.resolve_claim("ABCD-1234", "/tmp/license.key")
+
+    def test_neither_prompts_with_hidden_input(self, mocker):
+        """An unredeemed claim is a bearer secret, like the Subscription Key
+        prompt at main.py:410."""
+        prompt = mocker.patch.object(main.typer, "prompt", return_value="TYPED-CODE")
+        assert main.resolve_claim(None, None) == "TYPED-CODE"
+        assert prompt.call_args.kwargs["hide_input"] is True
+
+
+class TestLicenseCommand:
+    def test_activate_takes_the_domain_from_config_not_the_operator(self, config, mocker):
+        activate = mocker.patch.object(lw, "activate", return_value=lw.WatcherResult(0, "", ""))
+        main.license(action=main.LicenseAction.activate, code="ABCD", key_file=None, force=False)
+        assert activate.call_args.args[1] == "mdm.example.com"
+
+    def test_success_prints_the_watcher_stdout_verbatim(self, config, mocker, capsys):
+        """The pending_verification challenge is a DNS TXT value. Reformatting
+        it is how it acquires a stray space and stops matching."""
+        challenge = "_ls-challenge.mdm.example.com TXT abc123=="
+        mocker.patch.object(lw, "activate",
+                            return_value=lw.WatcherResult(0, challenge, ""))
+        main.license(action=main.LicenseAction.activate, code="ABCD", key_file=None, force=False)
+        assert challenge in capsys.readouterr().out
+
+    def test_a_refusal_is_reported_at_its_severity(self, config, mocker):
+        error = mocker.patch.object(main.notifier, "error")
+        mocker.patch.object(lw, "activate", return_value=lw.WatcherResult(8, "", "claim_not_found"))
+        main.license(action=main.LicenseAction.activate, code="ABCD", key_file=None, force=False)
+        assert error.called
+        assert "claim_not_found" in error.call_args.args[0]
+
+    def test_already_activated_warns_rather_than_errors(self, config, mocker):
+        warning = mocker.patch.object(main.notifier, "warning")
+        mocker.patch.object(lw, "activate", return_value=lw.WatcherResult(5, "", ""))
+        main.license(action=main.LicenseAction.activate, code="ABCD", key_file=None, force=False)
+        assert warning.called
+
+    def test_a_missing_binary_says_so_plainly(self, config, mocker):
+        error = mocker.patch.object(main.notifier, "error")
+        mocker.patch.object(lw, "activate", side_effect=lw.WatcherNotInstalled("absent"))
+        main.license(action=main.LicenseAction.activate, code="ABCD", key_file=None, force=False)
+        assert error.called
+
+    def test_status_prints_the_watcher_json(self, config, mocker, capsys):
+        mocker.patch.object(lw, "status",
+                            return_value=lw.WatcherResult(0, '{"never_activated": true}', ""))
+        main.license(action=main.LicenseAction.status, code=None, key_file=None, force=False)
+        assert "never_activated" in capsys.readouterr().out
+
+
+class TestClaimSecrecy:
+    def test_the_claim_reaches_no_notifier_call(self, config, mocker):
+        """The one test in this file that protects a secret rather than a
+        behaviour. A claim in a log line is a claim in a support bundle."""
+        claim = "SECRET-CLAIM-VALUE"
+        mocker.patch.object(lw, "activate", return_value=lw.WatcherResult(8, "", "claim_not_found"))
+        calls = []
+        for level in ("info", "warning", "error"):
+            mocker.patch.object(main.notifier, level,
+                                side_effect=lambda m, _c=calls: _c.append(m))
+        main.license(action=main.LicenseAction.activate, code=claim, key_file=None, force=False)
+        assert not any(claim in message for message in calls)
+
+    def test_the_claim_is_never_written_to_the_config(self, config, mocker):
+        mocker.patch.object(lw, "activate", return_value=lw.WatcherResult(0, "", ""))
+        main.license(action=main.LicenseAction.activate, code="SECRET-CLAIM-VALUE",
+                     key_file=None, force=False)
+        rendered = {s: dict(config[s]) for s in config.sections()}
+        assert "SECRET-CLAIM-VALUE" not in str(rendered)
