### Task 3: The `init` prompt

**Files:**
- Modify: `sas_cli/main.py` — inside `init`, after the stack deployment completes
- Test: `tests/test_activation.py`

**Interfaces:**
- Consumes: `main.resolve_claim`, `license_watcher.activate`, `license_watcher.describe`.
- Produces: `main.activate_during_init(domain: str) -> None`.

- [ ] **Step 1: Write the failing tests**

```python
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

    def test_a_failed_activation_names_the_command_to_retry_with(self, mocker):
        mocker.patch.object(main.typer, "prompt", return_value="ABCD")
        mocker.patch.object(lw, "activate", return_value=lw.WatcherResult(9, "", "unreachable"))
        warning = mocker.patch.object(main.notifier, "warning")
        mocker.patch.object(main.notifier, "error")
        main.activate_during_init("mdm.example.com")
        assert any("sas-cli license" in call.args[0] for call in warning.call_args_list)

    def test_a_missing_binary_does_not_stop_the_install_either(self, mocker):
        mocker.patch.object(main.typer, "prompt", return_value="ABCD")
        mocker.patch.object(lw, "activate", side_effect=lw.WatcherNotInstalled("absent"))
        mocker.patch.object(main.notifier, "error")
        main.activate_during_init("mdm.example.com")  # must not raise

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
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_activation.py -v -k InitActivation`
Expected: FAIL — `AttributeError: module 'sas_cli.main' has no attribute 'activate_during_init'`

- [ ] **Step 3: Write the function**

Place it directly after `resolve_claim`:

```python
def activate_during_init(domain: str) -> None:
    """Offer activation at the end of `init`. Never fails the install.

    Activation is a call to a third party across a network. An install that
    half-fails on it leaves an appliance in a state nobody can describe, whereas
    one that completes and asks for a second command is ordinary operations.
    """
    claim = typer.prompt(
        _("SAS License code or .key path (empty = activate later)"),
        default="",
        show_default=False,
        hide_input=True,
    )

    if claim == "":
        notifier.info(
            _("No license supplied. Activate later with: "
              "sas-cli license --action=activate")
        )
        return

    try:
        result = license_watcher.activate(claim, domain)
    except license_watcher.WatcherNotInstalled as exc:
        notifier.error(
            _("The license watcher is not installed ({detail}); nothing was activated.")
            .format(detail=exc)
        )
        return

    if result.stdout:
        console.print(result.stdout, markup=False, highlight=False)

    severity, message = license_watcher.describe(result)
    getattr(notifier, severity)(message)

    if not result.ok:
        notifier.warning(
            _("The installation itself succeeded. Retry activation with: "
              "sas-cli license --action=activate")
        )
```

- [ ] **Step 4: Call it from `init`**

At the end of `init`, after the deployment succeeds and before the final success
message, add:

```python
    activate_during_init(config["General"]["domain"])
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_activation.py -v`
Expected: PASS.

- [ ] **Step 6: Run the whole suite**

Run: `.venv/bin/python -m pytest -q`
Expected: PASS, no new failures in the existing files.

- [ ] **Step 7: Commit**

```bash
git add sas_cli/main.py tests/test_activation.py
git commit -m "feat(licence): offer activation at the end of init"
```

---

