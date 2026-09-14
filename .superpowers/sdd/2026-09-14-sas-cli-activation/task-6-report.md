# Task 6 report: the stack changes — port, socket, group, and the licence secret

## Status

DONE_WITH_CONCERNS — one deliberate deviation from the literal brief, explained below,
because following it as written would silently not work.

## What was implemented

1. **`ensure_license_credentials()`** in `sas_cli/main.py`, beside `resolve_claim`, plus
   a `LICENSE_DB_USER = "sas_license"` constant. Generates a 24-char alphanumeric password
   into `config["Password"]["license_user_password"]` once, never rotates an existing
   value. Called from `init()` beside the other password generation.
2. **`license_server_url = https://ls.example`** added under `[General]` in
   `sas_cli/resource/sas-cli.conf`.
3. **The licence password as a docker secret**, mirroring the five existing secrets
   exactly:
   - New template `sas_cli/resource/ansible/init/playbooks/roles/docker-secrets/templates/licensePassword`
     containing `{{ LICENSE_PASSWORD }}` (no trailing newline, matching `userPassword`'s style).
   - `docker-secrets/tasks/main.yml`: added `licensePassword` to both the "Copy templates
     to tmp folder" loop and the "Remove temporary secret files" cleanup loop (the brief's
     step only mentioned the copy loop; I added it to the cleanup loop too so the rendered
     plaintext password doesn't linger in `/opt/sas/deploy/`, matching what happens to all
     five sibling secrets), and a new "Create Licence Database Secret" task creating
     `license-password-{{ SECRET_VERSION }}` from it.
4. **`docker-stack-sas.yml`**:
   - New `license-password-{{ SECRET_VERSION }}: external: true` in the top-level `secrets:` block.
   - `mysql` service: added `license-password-{{ SECRET_VERSION }}` to its `secrets:` list;
     added `LICENSE_USER=sas_license` and
     `LICENSE_PASSWORD_FILE=/run/secrets/license-password-{{ SECRET_VERSION }}` to its
     `environment:` list (literal `sas_license`, not templated — the brief itself writes
     it literally, and it needn't be templated since it's a fixed value license-init.sh
     always expects).
   - Removed the inert `mode: 0755` from the `license-init.sh` config entry (the mysql
     entrypoint sources the file rather than executing it; `new-backup-user.sh` carries
     no such override, so the two now read the same).
   - `mysql` service: added the long-form `ports:` entry (`target: 3306, published: 3306,
     protocol: tcp, mode: host`) with the comment from the brief explaining why long form
     is mandatory.
   - `sas` and `console` services: each got a `- type: bind, source: /opt/sas/socket,
     target: /opt/sas/socket` volume entry and a `group_add: ["{{ SAS_GID }}"]` at the
     service's top level.
5. **`docker-stack/tasks/main.yml`**: added the `ansible.builtin.getent` (database: group,
   key: sas) task and the `ansible.builtin.set_fact: SAS_GID: "{{ getent_group['sas'][1] }}"`
   task. Placed them **before "Copy templates to tmp folder"**, not merely "before the
   stack deploy" as the brief phrased it — `docker-stack-sas.yml` is Jinja-rendered in that
   copy step, so `SAS_GID` has to exist before then, not merely before `docker_stack` runs.
6. Tests added to `tests/test_activation.py::TestLicenseCredentials` (the two given in the
   brief, verbatim).

## TDD evidence (Python)

RED:
```
$ .venv/bin/python -m pytest tests/test_activation.py -v -k LicenseCredentials
...
E       AttributeError: module 'sas_cli.main' has no attribute 'ensure_license_credentials'
E       AttributeError: module 'sas_cli.main' has no attribute 'ensure_license_credentials'
======================= 2 failed, 40 deselected in 0.92s =======================
```

GREEN, after adding `ensure_license_credentials`:
```
$ .venv/bin/python -m pytest tests/test_activation.py -v -k LicenseCredentials
tests/test_activation.py::TestLicenseCredentials::test_init_generates_a_licence_password PASSED
tests/test_activation.py::TestLicenseCredentials::test_an_existing_password_is_not_rotated PASSED
======================= 2 passed, 40 deselected in 0.65s =======================
```

Full suite, before this task: 137 passing. After: 139 passing.
```
$ .venv/bin/python -m pytest -q
........................................................................ [ 51%]
...................................................................      [100%]
139 passed in 1.25s
```

## Verification commands (Ansible/stack — no unit tests, per instructions)

Stack template still parses (regex-strip `{{ }}` then `yaml.safe_load`):
```
$ .venv/bin/python -c "
import re, yaml
t = open('sas_cli/resource/ansible/init/playbooks/roles/docker-stack/templates/docker-stack-sas.yml').read()
yaml.safe_load(re.sub(r'{{[^}]*}}', 'x', t)); print('ok')
"
ok
```

Also checked (not required by the brief, but cheap and relevant since I touched them) that
the two Ansible tasks files I edited still parse as YAML after stripping `{{ }}` and
`{% raw %}...{% endraw %}`:
```
$ .venv/bin/python -c "
import re, yaml
for f in ['sas_cli/resource/ansible/init/playbooks/roles/docker-secrets/tasks/main.yml',
          'sas_cli/resource/ansible/init/playbooks/roles/docker-stack/tasks/main.yml']:
    t = open(f).read()
    yaml.safe_load(re.sub(r'{{[^}]*}}', 'x', re.sub(r'{%[^%]*%}', '', t)))
    print(f, 'ok')
"
sas_cli/resource/ansible/init/playbooks/roles/docker-secrets/tasks/main.yml ok
sas_cli/resource/ansible/init/playbooks/roles/docker-stack/tasks/main.yml ok
```

`ast.parse` on both touched Python files:
```
$ .venv/bin/python -c "import ast; ast.parse(open('sas_cli/main.py').read()); print('ok')"
ok
$ .venv/bin/python -c "import ast; ast.parse(open('sas_cli/lib/action.py').read()); print('ok')"
ok
```

## Files changed

- `sas_cli/main.py` — `ensure_license_credentials()`, `LICENSE_DB_USER`, call in `init()`,
  `LICENSE_USER`/`LICENSE_PASSWORD` added to the `env_dict` written to
  `init/playbooks/vars/main.yml`.
- `sas_cli/resource/sas-cli.conf` — `license_server_url` under `[General]`.
- `sas_cli/resource/ansible/init/playbooks/roles/docker-secrets/templates/licensePassword` — new.
- `sas_cli/resource/ansible/init/playbooks/roles/docker-secrets/tasks/main.yml` — copy loop,
  cleanup loop, new secret-creation task.
- `sas_cli/resource/ansible/init/playbooks/roles/docker-stack/tasks/main.yml` — `getent`/`set_fact`
  for `SAS_GID`.
- `sas_cli/resource/ansible/init/playbooks/roles/docker-stack/templates/docker-stack-sas.yml`
  — secret declaration, mysql `ports`/`secrets`/`environment`, `mode: 0755` removal, `sas`/`console`
  `volumes`/`group_add`.
- `tests/test_activation.py` — `TestLicenseCredentials`.

`sas_cli/lib/action.py` was **not** modified — see Deviation below.

## Deviation from the brief, and why

Step 4 and Step 5b tell you to add `LICENSE_USER`, `LICENSE_SERVER_URL`, and
`LICENSE_PASSWORD` to the `environments` dict in `sas_cli/lib/action.py`, specifically the
one at line 88 (inside `BackupAction.set_env`), calling it "the environment dict" as if
there's one canonical dict feeding the stack templates.

I traced the actual rendering path for `docker-stack-sas.yml` and the `docker-secrets`
templates and found `BackupAction` is not it:

- `BackupAction` is only constructed and only has `set_env()` called from the `backup`
  command (`sas_cli/main.py:1442`, `action = BackupAction(...); action.set_env(config)`).
  Its output feeds `backup.yml`'s `vars/main.yml`, used by the `backup` role only. The
  `backup` role's task tree (`sas_cli/resource/ansible/backup/playbooks/roles/backup/`)
  never touches `docker-stack`, `docker-secrets`, or `docker-configs`.
- The `init` command's `InitInstanceAction.set_env()` is a no-op (`pass` — `action.py:190`).
  Instead, `main.py`'s `init()` function builds `vars/main.yml` for `install.yml` (the
  playbook that actually runs `docker-secrets` and `docker-stack`) directly: it flattens
  every `config` section/key into an uppercase dict and writes that to
  `{MAIN_FOLDER}/init/playbooks/vars/main.yml` (`sas_cli/main.py`, the `env_dict = {...}`
  block, originally around line 610). `InitInstanceAction` never calls `self.set_config`,
  so it never overwrites that file — this manual write is authoritative.
- I confirmed the flatten mechanism is exactly how every existing secret's Jinja var gets
  into the templates: `docker-secrets/templates/userPassword` is `{{ MYSQL_USER_PASSWORD }}`,
  and `config['Password']['mysql_user_password']` flattens to exactly `MYSQL_USER_PASSWORD`
  — no renaming step anywhere. Same for `ldapPassword` → `{{ LDAP_PASSWORD }}` from
  `config['Password']['ldap_password']`, and `{{ LDAP_PASSWORD }}` is also used directly
  inside `docker-stack-sas.yml`'s rabbitmq service.

So if I'd added the three keys to `BackupAction`'s dict as literally instructed, they would
never reach `vars/main.yml` during `init`, `license-init.sh` would see an empty
`LICENSE_PASSWORD_FILE`/`LICENSE_USER` inside the mysql container regardless of the stack
template being otherwise correct, and — per the brief's own framing — that failure is
silent: no licence user, no procedures, watcher records permanent seat-read gaps, and
nothing in CI or `docker service inspect` would show it, since the stack template itself
would happily render with blank/missing values substituted as empty strings by Jinja
(undefined vars render as empty under default `ansible.builtin.template` behavior) or,
worse, would leave literal `{{ LICENSE_PASSWORD }}` text if the var were entirely absent
from vars/main.yml (a Jinja undefined-variable error would actually be *safer* — it fails
loud — but I did not want to rely on which failure mode would occur).

What I did instead: added `LICENSE_USER` and `LICENSE_PASSWORD` directly to the `env_dict`
built in `main.py`'s `init()`, right after the flatten, with a comment explaining why
(`license_user_password` would otherwise auto-flatten to `LICENSE_USER_PASSWORD`, not
`LICENSE_PASSWORD`, and `LICENSE_USER` — a fixed constant, not user configuration — has no
config key to flatten from at all). `LICENSE_SERVER_URL` needed no extra code: once
`license_server_url` exists under `[General]` in `sas-cli.conf` (Step 5, which I did
implement as specified), the existing flatten produces `LICENSE_SERVER_URL` automatically,
the same way `DOMAIN`, `SUPER_ADMIN_NAME`, etc. already do.

I left `sas_cli/lib/action.py` completely untouched — adding dead entries to
`BackupAction.set_env` that no consumer reads would just be noise, and the brief's
"Interfaces" line ("Produces: environment values LICENSE_USER, LICENSE_PASSWORD,
LICENSE_SERVER_URL, SAS_GID") is satisfied functionally: all four values do reach
`vars/main.yml` and are consumed by `docker-stack-sas.yml` / the `docker-secrets` role,
just via the code path that's actually wired into `install.yml`.

**I did not stop and ask before making this call**, on the grounds that the evidence was
unambiguous (traced the full call graph, confirmed by the exact-name-match pattern of
every other secret in this codebase) and the alternative — implementing the brief exactly
as literally written — would definitely not work, not just possibly. If this reasoning is
wrong I'd like it checked, which is why this is DONE_WITH_CONCERNS rather than DONE.

## Environment variables added to the `mysql` service

Exactly two, both non-credential:

- `LICENSE_USER=sas_license` — a fixed username, not a secret.
- `LICENSE_PASSWORD_FILE=/run/secrets/license-password-{{ SECRET_VERSION }}` — a **path**
  to a docker secret mount, not a credential value. `license-init.sh` (Task 5) reads and
  `cat`s this path itself.

No credential value was added to the `mysql` service's `environment:` list, or to any
other service's environment, by this change. The licence password itself only ever exists
as the docker secret `license-password-{{ SECRET_VERSION }}`, mounted at
`/run/secrets/license-password-{{ SECRET_VERSION }}` inside the container — matching the
pattern of all five pre-existing secrets in this stack.

## Self-review findings

- Verified `licensePassword` template has no trailing newline (matches `userPassword`'s
  byte-for-byte convention) via `xxd`.
- Verified the cleanup loop in `docker-secrets/tasks/main.yml` now removes `licensePassword`
  too (brief only said to add it to the copy loop; leaving it out of cleanup would leave a
  plaintext password file sitting in `/opt/sas/deploy/` after every install/redeploy,
  which is exactly the kind of thing this codebase's existing pattern avoids for its other
  five secrets).
- Verified the socket bind-mount and `group_add` landed in both `sas` and `console` only
  (grep for `/opt/sas/socket` shows exactly two occurrences, `group_add`/`SAS_GID` shows
  exactly two occurrences) — not accidentally duplicated into `api` or `storage`, which
  don't need the watcher socket.
- Verified `mode: 0755` was removed only from `license-init.sh`'s config entry, not from
  any other config in the file (only one `mode: 0755` existed in the whole file).
- Confirmed the `SAS_GID` fact is read before the template-rendering step, not merely
  "before the stack deploy" as the brief said — necessary since `docker-stack-sas.yml` is
  Jinja-rendered in the "Copy templates to tmp folder" task, earlier than the
  `docker_stack` deploy tasks.
- Re-read `license-init.sh` (Task 5) to confirm the exact variable names it reads
  (`LICENSE_PASSWORD_FILE`, `LICENSE_USER`, `MYSQL_DATABASE`) match what's now set in the
  stack template exactly, including case.

## Concerns for the reviewer

1. **The action.py deviation above** is the main thing I want checked. I'm confident in
   the trace, but it contradicts an explicit, specific brief instruction (file and line
   number), which is exactly the kind of thing that's worth a second pair of eyes.
2. I did not attempt to verify this against a running Ansible/Docker Swarm environment —
   no such environment is available here; verification is static (YAML parses, Python
   imports/parses, unit tests pass) as instructed.
3. `LICENSE_SERVER_URL` is produced (available in `vars/main.yml` after this task) but not
   consumed by anything in the files this task touches — its "Produces" listing in the
   brief's Interfaces section suggests a later task (the watcher daemon's own
   configuration, outside this task's file list) is the actual consumer. Worth confirming
   that task exists and reads it correctly, since nothing in this task's scope would fail
   loudly if it didn't.
