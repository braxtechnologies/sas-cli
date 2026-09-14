## Commits
31ffc94 feat(licence): offer activation at the end of init

## Stat
 sas_cli/main.py          | 45 +++++++++++++++++++++++++++++++++++++++++++++
 tests/test_activation.py | 42 ++++++++++++++++++++++++++++++++++++++++++
 2 files changed, 87 insertions(+)

## Diff
diff --git a/sas_cli/main.py b/sas_cli/main.py
index 6c85001..420732c 100644
--- a/sas_cli/main.py
+++ b/sas_cli/main.py
@@ -321,20 +321,63 @@ def resolve_claim(code: str | None, key_file: str | None) -> str:
     if code:
         return code
     if key_file:
         return key_file
     return typer.prompt(
         _("SAS License code or path to a .key file"),
         hide_input=True,
     )
 
 
+def activate_during_init(domain: str) -> None:
+    """Offer activation at the end of `init`. Never fails the install.
+
+    Activation is a call to a third party across a network. An install that
+    half-fails on it leaves an appliance in a state nobody can describe, whereas
+    one that completes and asks for a second command is ordinary operations.
+    """
+    claim = typer.prompt(
+        _("SAS License code or .key path (empty = activate later)"),
+        default="",
+        show_default=False,
+        hide_input=True,
+    )
+
+    if claim == "":
+        notifier.info(
+            _("No license supplied. Activate later with: "
+              "sas-cli license --action=activate")
+        )
+        return
+
+    try:
+        result = license_watcher.activate(claim, domain)
+    except license_watcher.WatcherNotInstalled as exc:
+        notifier.error(
+            _("The license watcher is not installed ({detail}); nothing was activated.")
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
+    if not result.ok:
+        notifier.warning(
+            _("The installation itself succeeded. Retry activation with: "
+              "sas-cli license --action=activate")
+        )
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
 
@@ -557,20 +600,22 @@ def init():
 
     # if the public IP was changed
     public_ip = get_public_ip(sas_domain_name)
     if sas_domain_ip != public_ip:
         config["Network"]["public_ip"] = public_ip
 
     save_config(MAIN_CONFIG_FILE)
     save_config(SAS_CONFIG)
 
     if is_success:
+        activate_during_init(config["General"]["domain"])
+
         notifier.success(
             _("You are almost ready to go. We need to reboot your server now. "
               "After reboot please go to 'https://{sas_domain_name}/' and continue setup your SAS "
               "instance with your Device, Applications and OS.")
             .format(sas_domain_name=sas_domain_name)
         )
 
         typer.confirm(
             _("Are you sure you want to reboot your system in 1 min?"), abort=True
         )
diff --git a/tests/test_activation.py b/tests/test_activation.py
index 807fc47..f2a33d7 100644
--- a/tests/test_activation.py
+++ b/tests/test_activation.py
@@ -227,10 +227,52 @@ class TestClaimSecrecy:
                                 side_effect=lambda m, _c=calls: _c.append(m))
         main.license(action=main.LicenseAction.activate, code=claim, key_file=None, force=False)
         assert not any(claim in message for message in calls)
 
     def test_the_claim_is_never_written_to_the_config(self, config, mocker):
         mocker.patch.object(lw, "activate", return_value=lw.WatcherResult(0, "", ""))
         main.license(action=main.LicenseAction.activate, code="SECRET-CLAIM-VALUE",
                      key_file=None, force=False)
         rendered = {s: dict(config[s]) for s in config.sections()}
         assert "SECRET-CLAIM-VALUE" not in str(rendered)
+
+
+class TestInitActivation:
+    def test_an_empty_prompt_skips_activation_entirely(self, mocker):
+        """Installing without a licence is a supported state, not an error."""
+        mocker.patch.object(main.typer, "prompt", return_value="")
+        activate = mocker.patch.object(lw, "activate")
+        main.activate_during_init("mdm.example.com")
+        assert not activate.called
+
+    def test_a_failed_activation_does_not_raise(self, mocker):
+        """init must complete. Activation is a network call to a third party;
+        an install that half-fails on it leaves a state nobody can describe."""
+        mocker.patch.object(main.typer, "prompt", return_value="ABCD")
+        mocker.patch.object(lw, "activate", return_value=lw.WatcherResult(9, "", "unreachable"))
+        mocker.patch.object(main.notifier, "error")
+        main.activate_during_init("mdm.example.com")  # must not raise
+
+    def test_a_failed_activation_names_the_command_to_retry_with(self, mocker):
+        mocker.patch.object(main.typer, "prompt", return_value="ABCD")
+        mocker.patch.object(lw, "activate", return_value=lw.WatcherResult(9, "", "unreachable"))
+        warning = mocker.patch.object(main.notifier, "warning")
+        mocker.patch.object(main.notifier, "error")
+        main.activate_during_init("mdm.example.com")
+        assert any("sas-cli license" in call.args[0] for call in warning.call_args_list)
+
+    def test_a_missing_binary_does_not_stop_the_install_either(self, mocker):
+        mocker.patch.object(main.typer, "prompt", return_value="ABCD")
+        mocker.patch.object(lw, "activate", side_effect=lw.WatcherNotInstalled("absent"))
+        mocker.patch.object(main.notifier, "error")
+        main.activate_during_init("mdm.example.com")  # must not raise
+
+    def test_the_claim_typed_at_init_reaches_no_notifier_call(self, mocker):
+        claim = "SECRET-CLAIM-VALUE"
+        mocker.patch.object(main.typer, "prompt", return_value=claim)
+        mocker.patch.object(lw, "activate", return_value=lw.WatcherResult(8, "", "claim_not_found"))
+        calls = []
+        for level in ("info", "warning", "error"):
+            mocker.patch.object(main.notifier, level,
+                                side_effect=lambda m, _c=calls: _c.append(m))
+        main.activate_during_init("mdm.example.com")
+        assert not any(claim in message for message in calls)
