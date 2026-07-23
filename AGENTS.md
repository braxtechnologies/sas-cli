# AGENTS.md — SAS-CLI Codebase Overview for AI Agents

## Project Purpose

**SAS-CLI** is a Python-based CLI tool for managing **SAS (Secure Administration System)** server deployments. It allows system administrators to initialize SAS instances, install/uninstall optional integrated services, manage SSL certificates, perform backup/restore, run version migrations, and handle Docker-based infrastructure — all orchestrated via Ansible playbooks.

- **Repository**: https://github.com/braxtechnologies/sas-cli
- **License**: Apache 2.0
- **CLI entry point**: `sas-cli` → `sas_cli.main:sas`
- **Python**: 3.10+
- **Build tool**: Poetry 2.3.4

---

## Directory Structure

```
sas-cli/
├── sas_cli/
│   ├── main.py                        # All CLI commands (~1600 lines)
│   ├── lib/
│   │   ├── action.py                  # Action base class + 25 subclasses (Ansible wrappers)
│   │   ├── ansible_cli.py             # PlaybookRunner (wraps ansible-runner)
│   │   ├── docker_cli.py              # Docker SDK client (services, secrets)
│   │   ├── notifier.py                # Rich-formatted console output
│   │   ├── portainer.py               # Portainer HTTP API client
│   │   └── sas_information.py         # Version/license display tables
│   └── resource/
│       ├── sas-cli.conf               # Default config template (INI format)
│       ├── locales/
│       │   ├── en/LC_MESSAGES/        # English .po/.mo
│       │   ├── fr/LC_MESSAGES/        # French .po/.mo
│       │   └── es/LC_MESSAGES/        # Spanish .po/.mo
│       └── ansible/                   # All Ansible playbooks
│           ├── init/                  # SAS deployment
│           ├── install/{service}/     # Optional service installers
│           ├── uninstall/{service}/   # Service removal
│           ├── backup/
│           ├── restore/
│           ├── migrate/{version}/     # Version migration playbooks
│           ├── ssl/
│           ├── password/
│           ├── cleanup/
│           └── flush/
├── pyproject.toml
├── requirements.txt                   # Only: poetry==2.3.4
├── VERSION                            # Single-line CLI version string
├── USAGE.md                           # Full CLI usage documentation
└── dist/                              # Build artifacts (wheel, sdist, tarball)
```

---

## CLI Commands

All commands are defined in `sas_cli/main.py` using `typer.Typer()`.

| Command | Description |
|---------|-------------|
| `init` | Full SAS deployment: prompts for domain, credentials, registry key; validates inputs; runs Ansible; reboots |
| `version` | Shows CLI version, SAS version, Docker version, enabled services, config path |
| `install --service SERVICE` | Installs an optional service (wazuh, openfire, kamailio, portainer, grafana, homer, zabbix, ntp, dnscrypt) |
| `uninstall --service SERVICE` | Removes an optional service |
| `ssl --action ACTION` | Manage SSL certs: `request` (Let's Encrypt), `renew`, `status`, `generate` (self-signed) |
| `backup --path PATH` | Creates a timestamped `sas_backup_*.tar.gz` in the given directory |
| `restore --file PATH` | Restores from a backup archive |
| `password NAME` | Changes admin password (validated against complexity rules) |
| `cleanup` | Removes dangling Docker resources |
| `flush` | Destructively resets the SAS instance |
| `migrate --path PATH` | Runs sequential version migrations (hidden command) |

**Optional services enum** (`OptionalSasApplication`): `openfire`, `wazuh`, `kamailio`, `portainer`, `grafana`, `homer`, `zabbix`, `ntp`, `dnscrypt`

---

## Architecture Patterns

### Action Pattern
All Ansible operations are modeled as `Action` subclasses (`lib/action.py`):

```python
class SomeAction(Action):
    def __init__(self, base_folder):
        super().__init__(base_folder)
        self.dir = "ansible/some_operation"

    def set_env(self, config):
        # populate self.env dict from config
        pass

    def set_config(self, configuration):
        # write vars/main.yml for Ansible
        pass
```

`PlaybookRunner.run(action)` writes vars, executes the playbook via `ansible-runner`, and streams output. Never modify Ansible playbooks without understanding the vars contract in the corresponding `Action` subclass.

### Configuration (INI)
Runtime config lives at `/etc/sas/sas-cli.conf` (fallback: `sas_cli/resource/sas-cli.conf`).

Key sections:
- `[General]` — `sas_version`, `domain`, `super_admin_name`
- `[Docker]` — Docker/Compose versions, DNS settings
- `[Docker-Registry]` — Registry credentials
- `[Version]` — Pinned versions for all 27 services/components
- `[Services]` — Boolean flags: `{service}_enabled = true|false`
- `[Network]` — `local_ip`, `public_ip`

Config is modified at runtime via `configparser` and written back to disk. Passwords are stored in a temporary `[Password]` section that is explicitly removed before persistence.

### Docker Secrets
Credentials are retrieved via Docker's secrets API using `docker_cli.py`. They are never logged and are cleared after use.

### Internationalization
All user-facing strings are wrapped in `_("message")` using GNU gettext:

```python
translate = gettext.translation('main', localedir=TRANSLATION_DIR, languages=['en'])
_ = translate.gettext
```

Translation files live in `sas_cli/resource/locales/{lang}/LC_MESSAGES/`. When adding new user-visible strings, always wrap them in `_()` and add entries to all `.po` files, then recompile with `msgfmt`.

---

## Key Dependencies

| Library | Purpose |
|---------|---------|
| `typer` | CLI framework |
| `ansible-runner` | Execute Ansible playbooks |
| `docker` | Docker SDK — service/secret management |
| `requests` | HTTP client (Portainer API) |
| `dnspython` | DNS resolution for domain validation |
| `validators` | Email/domain validation |
| `configparser` | INI config file parsing |
| `packaging` | Version comparison for migrations |
| `distro` | Linux distribution detection |
| `basicauth` | Base64 auth decoding |
| `orjson` | Fast JSON serialization |
| `python-gettext` | i18n translation |

---

## Versioning

- **CLI version**: `pyproject.toml` → `version` field and `VERSION` file (keep in sync)
- **SAS server version**: `sas-cli.conf` → `[General] sas_version`
- **Migration versions**: `sas_cli/resource/ansible/migrate/{version}/` — each folder is a migration step
- Version comparison uses `packaging.version.parse()`

When bumping the CLI version, update both `pyproject.toml` and `VERSION`.

---

## Adding a New CLI Command

1. Define an `Action` subclass in `lib/action.py` pointing to the new playbook directory.
2. Create the Ansible playbook under `sas_cli/resource/ansible/{operation}/`.
3. Add the command function in `main.py` using `@sas.command()`.
4. Wrap all user-facing strings in `_()`.
5. Add translations for the new strings to all `.po` files and recompile `.mo` files.

---

## Adding a New Optional Service

1. Create `install/` and `uninstall/` playbook directories under `sas_cli/resource/ansible/install/{service}/` and `uninstall/{service}/`.
2. Add `InstallServiceAction` and `UninstallServiceAction` subclasses in `lib/action.py`.
3. Add the service to `OptionalSasApplication` enum in `main.py`.
4. Add version pin entries to `sas-cli.conf` under `[Version]`.
5. Add `{service}_enabled = false` to `[Services]` in `sas-cli.conf`.
6. Handle the install/uninstall cases in the `install` and `uninstall` command branches.

---

## Translation Workflow

```bash
# Extract strings from source
pygettext3 -d main -o sas_cli/resource/locales/en/LC_MESSAGES/main.po \
  sas_cli/main.py sas_cli/lib/ansible_cli.py

# Edit .po files for each language (en, fr, es)
# Then compile each:
msgfmt -o sas_cli/resource/locales/{lang}/LC_MESSAGES/main.mo \
       sas_cli/resource/locales/{lang}/LC_MESSAGES/main.po
```

---

## Testing

There is no automated test suite. Testing is manual and requires:
- A Linux system with Docker running
- Ansible installed
- A valid `sas-cli.conf`

Before making changes to playbook logic or the `Action` classes, verify behavior manually with `sas-cli <command>` against a test instance.

---

## What to Avoid

- **Do not** modify `[Password]` config section persistence — passwords must be cleared before writing config to disk.
- **Do not** add new user-facing strings without wrapping them in `_()` and updating all locale files.
- **Do not** skip the `set_service_status()` call when adding install/uninstall logic — it gates idempotency checks.
- **Do not** change Ansible playbook variable names without updating the corresponding `Action.set_config()` method.
- **Do not** use `packaging = "^23.2"` caret syntax — the dependency is pinned to `>=23.2` to avoid false upper-bound conflicts.
