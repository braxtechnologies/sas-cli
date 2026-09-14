# Task 7 report: Existing appliances (the upgrade path)

## Ruling applied

Used the existing `3.13.6` migrate version directory (per the orchestrator's ruling), not a
new version directory. **This is only correct if 3.13.6 has not already shipped to
customers.** If it has, appliances already migrated to 3.13.6 will never see this change and
a new migrate version directory (e.g. `3.13.7`) is needed instead. I cannot determine 3.13.6's
release state from this repository; this is a release-management decision for someone with
that visibility, not something I guessed at.

## What was implemented

1. **`sas_cli/resource/ansible/migrate/3.13.6/playbooks/migrate.yml`** — added a second play,
   "Install the license watcher", between the existing `migrate` role play (which does the
   stack redeploy) and the `import_playbook` for SSL renewal. It runs the
   `install-license-watcher` role, referenced by a **relative path**, not a symlink (see below).
   Also documents, in a comment above the play, exactly what migrate cannot do for the DB side
   and where the licence user does (not) come from — see "The licence-user gap" below.

2. **`sas_cli/main.py`, `migrate()`** —
   - Calls `ensure_license_credentials()` and `save_config(MAIN_CONFIG_FILE)` right after the
     existing `config.read(MAIN_CONFIG_FILE)`, so an upgraded appliance gets the watcher's DB
     password generated (once, never rotated) exactly like `init` does. This runs on every
     `migrate` invocation, not only the one that happens to carry the watcher role — harmless,
     since the function is idempotent.
   - After the existing loop that flattens `config` into `playbook_vars` (upper-cased keys),
     added the same three explicit overrides `init` uses: `LICENSE_USER`, `MYSQL_DATABASE`,
     `LICENSE_PASSWORD`. These do **not** survive the automatic flatten (the config key is
     `license_user_password`, which flattens to `LICENSE_USER_PASSWORD`, and `LICENSE_USER`/
     `MYSQL_DATABASE` come from Python constants, not config at all) — this is the same
     reasoning documented beside `init`'s equivalent block.

## How `migrate` supplies playbook variables — and whether the role's vars are available

Traced this because the brief flagged it as uncertain. `migrate` does **not** write
`playbooks/vars/main.yml` directly in `main.py`; that file is written by
`RunMigrationAction.set_config()` (`sas_cli/lib/action.py`, inherited from `Action`), called
from the `migrate()` loop as `action.set_config(playbook_vars_string)` for each pending
migration, targeting `{MAIN_FOLDER}/migrate/{migration}/playbooks/vars/main.yml`. On disk in
this repo that file is empty (it's runtime-generated, checked into git as a placeholder).

Before my change, `playbook_vars` was built only by flattening `config.sections()` (and then
each migration's own bundled `sas-cli.conf`) into upper-cased keys — the exact same mechanism
`init` uses for its own `vars/main.yml`, and it has the exact same gap `init` had before Task 4:
`LICENSE_USER`, `MYSQL_DATABASE` and `LICENSE_PASSWORD` are not present under those names.
Without my added three lines, the role would have failed at runtime with an undefined
variable, exactly as it would have in Task 4 before that fix. `LICENSE_SERVER_URL` needed no
special-casing — it flattens automatically from `config['General']['license_server_url']`.

I verified this is not just static reasoning: I ran a real `ansible-playbook --syntax-check`
against the full `migrate.yml` (see Verification below), which parses the role and templates
without error once the three vars are supplied. (The template that consumes them,
`templates/watcher.conf.j2`, and the task that consumes `LICENSE_PASSWORD` directly, both
confirmed to use exactly the four names named in the task brief — grepped and checked.)

## The symlink risk — investigated, not used

Built a real wheel to test the brief's suggested symlink approach before committing to it:

```
ln -sfn ../../../init/playbooks/roles/install-license-watcher \
  sas_cli/resource/ansible/migrate/3.13.6/playbooks/roles/install-license-watcher
.venv/bin/python -m poetry build --format wheel
```

Result: **`poetry build` fails outright** —
```
[Errno 2] No such file or directory: '.../sas_cli/resource/ansible/migrate/init/playbooks/roles/install-license-watcher'
```
Poetry's build backend follows the symlink and tries to resolve it as if the link lived at the
build root, not at its real location, and errors instead of silently skipping it. This is worse
than "silently missing" — it would break every build, not just a customer's migrate run — so it
would have been caught immediately by CI/build, but it confirms a symlink here is a dead end
either way. I removed the symlink and reverted before doing anything else.

**Chose instead:** reference the role in the `roles:` list by a path containing `/`
(`../../../init/playbooks/roles/install-license-watcher`), which Ansible resolves relative to
the playbook's own directory rather than through `roles_path` search. This requires no new file
or link in the package tree at all, so it carries no packaging risk — there's nothing for
`poetry build` to mishandle. Verified with a real `ansible-playbook --syntax-check` (installed
`ansible-core` into `.venv` for this — see Verification) against both a minimal test playbook
and the real `migrate.yml`; both parse and resolve the role successfully (return code 0).

## The licence-user gap — traced, and it is real

The brief states the licence user and procedures "arrive from the `sas` repository's Yii
migration `m260914_120000`." I found and read that file
(`sas/common/migrations/m260914_120000_license_watcher_procedures.php` in the sibling `sas`
checkout at `/home/cherkashalex/Projects/sas`, checked 2026-09-14): it **DROPs and CREATEs the
three stored procedures only**. It contains no `CREATE USER` and no `GRANT` statement anywhere.
I also grepped the whole `sas` and `sas-cli` trees (excluding vendor) for `sas_license` /
`CREATE USER` / `GRANT.*license` and found no other candidate.

So: **the procedures arrive from the Yii migration; the `sas_license` MySQL user does not
arrive from anywhere** on an upgraded appliance. `ensure_license_credentials()` still generates
a password, and the role still writes it to `/etc/sas/mysql.password` and enables the watcher
unit — but there is no MySQL user for that password to authenticate as, so the watcher will
fail to connect on every upgraded appliance until a follow-up (a further Yii migration issuing
`CREATE USER` + the three `GRANT EXECUTE`s, or an Ansible task against the running mariadb
container) closes this gap. I documented this plainly in the comment above the new play in
`migrate.yml` rather than silently assuming the Yii migration covers it, and I am flagging it
here as the main outstanding concern — it is not something this task's stated scope
("Produces: nothing new") authorized me to fix by guessing at SQL against a live database.

## Verification

```
$ cd /tmp/claude-1000/sas-cli-act && .venv/bin/python -m pytest -q
........................................................................ [ 51%]
...................................................................      [100%]
139 passed in 1.19s
```

```
$ .venv/bin/python -c "import yaml; yaml.safe_load(open('sas_cli/resource/ansible/migrate/3.13.6/playbooks/migrate.yml')); print('ok')"
ok
```

```
$ cd sas_cli/resource/ansible/migrate/3.13.6/playbooks && ansible-playbook --syntax-check migrate.yml
playbook: migrate.yml
[WARNING]: provided hosts list is empty, only localhost is available. ...
[WARNING]: Could not match supplied host pattern, ignoring: local
(return code 0)
```
(`ansible-core` + `community.docker`/`ansible.posix` collections were pip/galaxy-installed into
`.venv` solely to run this real syntax-check — they are not part of the project's declared
dependencies and nothing about the commit depends on them being present; `.venv` is untracked.)

```
$ .venv/bin/python -c "import ast; ast.parse(open('sas_cli/main.py').read()); print('main.py parses ok')"
main.py parses ok
```

## Files changed

- `sas_cli/resource/ansible/migrate/3.13.6/playbooks/migrate.yml` — new play installing
  `install-license-watcher` via relative role path, with the DB-provisioning-gap comment.
- `sas_cli/main.py` — `migrate()`: calls `ensure_license_credentials()` + `save_config()`, and
  adds `LICENSE_USER` / `MYSQL_DATABASE` / `LICENSE_PASSWORD` to `playbook_vars`.

## Self-review findings

- Confirmed the new play sits between the `migrate` role play and the `import_playbook` for SSL
  renewal, so host facts set by the `migrate` role's final `set_fact` (`CERT_FOLDER`,
  `OPENFIRE_ENABLED`, `KAMAILIO_ENABLED`) still reach the imported renew play — Ansible facts
  persist across plays for the same host within one playbook run, an intervening play does not
  clear them.
- Confirmed the per-migration loop later in `migrate()` (which overlays each migration's bundled
  `sas-cli.conf` onto the shared `playbook_vars` dict) cannot clobber my three added keys —
  grepped every `sas-cli.conf` under `migrate/*/` and the shipped `sas_cli/resource/sas-cli.conf`
  for a `license` key; none exists.
- Confirmed `ensure_license_credentials()`, `LICENSE_DB_USER`, and `SAS_DATABASE_NAME` are
  already module-level in `main.py` (defined for `init`'s use) — no new imports needed.
- The brief's Step 5 command references `playbooks/install.yml`, which does not exist under
  `migrate/3.13.6` (that name belongs to the `init` playbook tree; migrate's entry point is
  `migrate.yml`). Used `migrate.yml`, the actual file I changed, instead.
- Did not create a new migrate version directory, per the orchestrator's ruling — flagged the
  release-state caveat above.
- Added no Python tests (no behavior change existed to unit-test beyond what the full suite
  already exercises around `config`/`save_config`; the suite still passes at 139).

## Concerns to escalate

1. **Release-state assumption on 3.13.6** — see "Ruling applied" above.
2. **The licence-database-user gap is real and unresolved.** On an upgraded appliance today,
   after this task, the watcher will be installed, enabled, and configured with a generated
   password, but will fail to authenticate to MySQL because no user exists for it. This needs a
   follow-up (most likely a further Yii migration in the `sas` repo, since that's the mechanism
   that already runs the procedure recreation on upgrade) before the upgrade path is actually
   functional end-to-end. I did not attempt to close this myself — it's DB-provisioning work
   outside this task's declared "Produces: nothing new" scope and outside this repo (`sas-cli`)
   for the Yii-migration option.
