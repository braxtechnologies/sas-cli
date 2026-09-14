### Task 2: The `license` command

**Files:**
- Modify: `sas_cli/main.py` — add `LicenseAction` beside `SslAction` (`sas_cli/main.py:114`), add the command after `ssl` (`sas_cli/main.py:1086-1131`)
- Test: `tests/test_activation.py`

**Interfaces:**
- Consumes: `license_watcher.activate`, `license_watcher.status`, `license_watcher.describe`, `license_watcher.WatcherNotInstalled`, `license_watcher.WatcherResult`.
- Produces: `LicenseAction(str, Enum)` with members `activate` and `status`; `main.license(action, code, key_file, force)`; `main.resolve_claim(code: str | None, key_file: str | None) -> str`.

- [ ] **Step 1: Write the failing tests**

```python
import configparser

import pytest
import typer

from sas_cli import main
from sas_cli.lib import license_watcher as lw


@pytest.fixture
def config(monkeypatch):
    parser = configparser.ConfigParser()
    parser.read_dict({"General": {"domain": "mdm.example.com"}})
    monkeypatch.setattr(main, "config", parser)
    monkeypatch.setattr(main, "verification_for_an_upgrade", lambda: None)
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
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_activation.py -v -k "ResolveClaim or LicenseCommand or ClaimSecrecy"`
Expected: FAIL — `AttributeError: module 'sas_cli.main' has no attribute 'resolve_claim'`

- [ ] **Step 3: Add the enum**

Add immediately after `class SslAction(str, Enum):` and its members (`sas_cli/main.py:114-118`):

```python
class LicenseAction(str, Enum):
    activate = "activate"
    status = "status"
```

- [ ] **Step 4: Add `resolve_claim` beside the other helpers**

Place it after `get_public_ip` (`sas_cli/main.py:291`), before `init`:

```python
def resolve_claim(code: str | None, key_file: str | None) -> str:
    """The claim, from a flag or a prompt. Never stored, never logged.

    One value goes to the watcher whichever form it arrived in: the watcher's
    `activate` takes a code or a path in the same positional slot and tells them
    apart by shape (a compact JWS is a key file, anything else is a code).
    """
    if code and key_file:
        raise typer.BadParameter(
            _("Use either --code or --key-file, not both.")
        )
    if code:
        return code
    if key_file:
        return key_file
    return typer.prompt(
        _("SAS License code or path to a .key file"),
        hide_input=True,
    )
```

- [ ] **Step 5: Add the command after `ssl`**

Insert after the `ssl` function ends (`sas_cli/main.py:1131`):

```python
@sas.command()
def license(
        action: Annotated[
            LicenseAction,
            typer.Option(
                case_sensitive=False,
                help=_("Activate this appliance's license, or show its current state."),
            ),
        ],
        code: Annotated[
            str | None,
            typer.Option(help=_("License code. Prompted for if neither option is given.")),
        ] = None,
        key_file: Annotated[
            str | None,
            typer.Option(help=_("Path to a .key license file on this host.")),
        ] = None,
        force: Annotated[
            bool,
            typer.Option(help=_("Replace an existing activation.")),
        ] = False,
):
    """
    Activate this appliance against the license server, or report its state.

    Activation is performed by the license watcher, which holds this instance's
    key; sas-cli collects the claim and reports the outcome. The domain is taken
    from this appliance's configuration and is never typed.
    """
    verification_for_an_upgrade()
    config.read(MAIN_CONFIG_FILE)

    try:
        match action:
            case LicenseAction.status:
                result = license_watcher.status()
            case _:
                claim = resolve_claim(code, key_file)
                result = license_watcher.activate(
                    claim, config["General"]["domain"], force=force
                )
    except license_watcher.WatcherNotInstalled as exc:
        notifier.error(
            _("The license watcher is not installed on this appliance ({detail}).")
            .format(detail=exc)
        )
        return

    if result.stdout:
        console.print(result.stdout, markup=False, highlight=False)

    severity, message = license_watcher.describe(result)
    getattr(notifier, severity)(message)
```

- [ ] **Step 6: Add the import**

Add to the import block beside the other `sas_cli.lib` imports (`sas_cli/main.py:59-64`):

```python
from sas_cli.lib import license_watcher
```

- [ ] **Step 7: Run the tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_activation.py -v`
Expected: PASS, all tests.

- [ ] **Step 8: Check the command renders**

Run:
```bash
.venv/bin/python -c "
from typer.testing import CliRunner
from sas_cli.main import sas
r = CliRunner().invoke(sas, ['license', '--help'])
print(r.exit_code); print(r.output)
"
```
Expected: exit 0, and the options `--action`, `--code`, `--key-file`, `--force` listed. No traceback.
(There is no `sas-cli` console script inside `.venv`; drive the Typer app in-process.)

- [ ] **Step 9: Commit**

```bash
git add sas_cli/main.py tests/test_activation.py
git commit -m "feat(licence): sas-cli license --action=activate|status"
```

---

