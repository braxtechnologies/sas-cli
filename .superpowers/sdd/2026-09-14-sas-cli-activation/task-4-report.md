# Task 4 report: Ansible role that installs the license watcher

## What was implemented

Created `sas_cli/resource/ansible/init/playbooks/roles/install-license-watcher/`:

- `files/sas-license-watcher.service` — copied verbatim from
  `/home/cherkashalex/Projects/sas/license/license-watcher/packaging/sas-license-watcher.service`.
  `ExecStart=/usr/local/bin/license-checker` confirmed.
- `files/sas.license.watcher.conf` — rsyslog routing rule, exactly as the brief specifies:
  `if $programname == 'SAS-LICENSE-WATCHER' then /var/log/sas/license/watcher.log`
- `files/README.md` — explains the binary is not committed, why, and how a release build supplies it.
- `templates/watcher.conf.j2` — watcher config template, exactly as the brief specifies.
- `tasks/main.yml` — the 10 tasks from the brief verbatim (log dir, state dir 0700, socket dir 0750
  root:sas, binary install, password file 0600 with `no_log: true`, config template 0640 root:sas,
  rsyslog config + symlink + restart, unit install, enable-not-start).

Modified:
- `sas_cli/resource/ansible/init/playbooks/install.yml` — added the `Install the license watcher`
  play between `Deploy Stacks` and `LetsEncrypt Certificates`, with `vars_files: [vars/main.yml]`.
- `.gitignore` — added
  `sas_cli/resource/ansible/init/playbooks/roles/install-license-watcher/files/license-checker`.
- `scripts/build.sh` — added the `WATCHER_BINARY` executable-file check before `poetry build`,
  exiting 1 with the brief's exact message if the binary is absent.

No binary was created, copied, or committed anywhere in this repo.

## MYSQL_DATABASE — playbook variable availability (explicitly requested)

**Not available.** Confirmed by reading `sas_cli/main.py` (~line 611-631): `vars/main.yml` is
built by flattening every key/value across `config`'s sections (`General`, `Docker-Registry`,
`Docker`, `Network`, `Password`, `Additional`) uppercased, plus two manually-added keys
(`LICENSE_USER`, `LICENSE_PASSWORD`). `MYSQL_DATABASE` is never `config.set(...)` anywhere in the
codebase — it appears only as the literal `MYSQL_DATABASE=sas_db_jWA3` inside the docker-stack
Jinja template
(`sas_cli/resource/ansible/init/playbooks/roles/docker-stack/templates/docker-stack-sas.yml:120`,
also literal `sas_db_jWA3` at lines 244 and 531). `sas_cli/resource/ansible/init/playbooks/vars/main.yml`
in this worktree is a 0-byte placeholder (generated at `init` runtime, not checked in).

I implemented `watcher.conf.j2` exactly as the brief specified, referencing `{{ MYSQL_DATABASE }}`,
per the instruction to implement exactly what the brief specifies and to report the gap rather than
invent a value. **As written, running the `install-license-watcher` role today will fail Ansible's
undefined-variable check on the `Write the watcher configuration` task**, because no upstream task
in this repo ever populates `MYSQL_DATABASE` into `vars/main.yml`. This needs either: (a) a
`config.set('Additional', 'mysql_database', 'sas_db_jWA3')` (or equivalent) added to `main.py`
alongside the `LICENSE_USER`/`LICENSE_PASSWORD` block so it flattens into `vars/main.yml`, or (b)
the docker-stack template's literal `sas_db_jWA3` promoted to a shared variable both templates
consume. That decision/fix is outside this task's file list and is flagged here rather than guessed
at.

## rsyslog program name vs. what the daemon opens with

Confirmed by reading `/home/cherkashalex/Projects/sas/license/license-watcher/lib/runner.py:83`:

```python
syslog.openlog("SAS-LICENSE-WATCHER")
```

This matches the rsyslog rule installed by this task exactly (`$programname == 'SAS-LICENSE-WATCHER'`).
No mismatch.

## Verification commands run (real output)

```
$ .venv/bin/python -c "
import configparser, re
t = open('sas_cli/resource/ansible/init/playbooks/roles/install-license-watcher/templates/watcher.conf.j2').read()
values = {'LICENSE_SERVER_URL': 'https://ls.example', 'LICENSE_USER': 'sas_license', 'MYSQL_DATABASE': 'sas_db_jWA3'}
for k, v in values.items():
    t = t.replace('{{ ' + k + ' }}', v)
assert '{{' not in t, 'unsubstituted placeholder remains: ' + t
c = configparser.ConfigParser(); c.read_string(t)
assert c['mysql']['user'] == 'sas_license'
assert c['watcher']['socket_path'] == '/opt/sas/socket/watcher.sock'
print('ok')
"
ok

$ .venv/bin/python -c "import yaml,sys; [yaml.safe_load(open(p)) for p in ['sas_cli/resource/ansible/init/playbooks/install.yml','sas_cli/resource/ansible/init/playbooks/roles/install-license-watcher/tasks/main.yml']]; print('ok')"
ok

$ .venv/bin/python -m pytest -q
........................................................................ [ 51%]
...................................................................      [100%]
139 passed in 2.59s
```

## Files changed

- `sas_cli/resource/ansible/init/playbooks/roles/install-license-watcher/files/README.md` (new)
- `sas_cli/resource/ansible/init/playbooks/roles/install-license-watcher/files/sas-license-watcher.service` (new)
- `sas_cli/resource/ansible/init/playbooks/roles/install-license-watcher/files/sas.license.watcher.conf` (new)
- `sas_cli/resource/ansible/init/playbooks/roles/install-license-watcher/tasks/main.yml` (new)
- `sas_cli/resource/ansible/init/playbooks/roles/install-license-watcher/templates/watcher.conf.j2` (new)
- `sas_cli/resource/ansible/init/playbooks/install.yml` (modified)
- `.gitignore` (modified)
- `scripts/build.sh` (modified)

`license-checker` binary itself: not created, not committed, git-ignored per Step 1.

## Self-review findings

- Verified `git check-ignore -v` confirms the added `.gitignore` line matches the binary's
  exact path.
- Verified `files/` directory contains no `license-checker` file before committing.
- Confirmed the rsyslog program name matches `syslog.openlog` in the actual watcher source
  (see section above) rather than trusting the brief's assertion blindly.
- Confirmed `MYSQL_DATABASE` is genuinely absent from `vars/main.yml`'s generation path by
  reading `sas_cli/main.py`, not just grepping for the string.
- All role task content, the config template, and the rsyslog rule were transcribed verbatim
  from the brief with no deviation — this task's own verification steps explicitly check that
  correspondence (Step 6 asserts specific placeholder names and rendered values).
- `install.yml` placement verified by diff: new play sits between `Deploy Stacks` and
  `LetsEncrypt Certificates` as required, and inherits `vars_files: vars/main.yml` like its
  siblings.
- Full test suite re-run after commit: still 139 passed, 0 failed.

## Concerns

1. **Blocking gap, not caused by this task but exposed by it:** `watcher.conf.j2` references
   `{{ MYSQL_DATABASE }}`, which no code path populates into `vars/main.yml`. The role as
   committed will error on an undefined Jinja variable the first time `install.yml` actually
   runs this play, until a prior task (in `main.py` or the docker-stack templating) starts
   supplying it. This is not something I could fix within this task's file list without
   guessing a mechanism the brief didn't specify (e.g., whether `MYSQL_DATABASE` should be a
   fixed literal matching the docker-stack template's `sas_db_jWA3`, or a properly generated
   variable). Flagging for whoever owns that wiring.
2. Minor, non-blocking: the reference `sas.update.watcher.conf` rsyslog file (used by a sibling
   role) additionally contains a `& stop` directive to prevent double-logging to the default
   syslog target; the brief's literal content for `sas.license.watcher.conf` omits it. I
   implemented the brief's literal content as given rather than adding `& stop`, since the task
   says to implement exactly what the brief specifies. Worth confirming with whoever owns the
   design doc whether that omission is intentional.

## Fix round (post-review, commit 78de7bd)

The coordinator verified both concerns raised above and requested two fixes.

### Fix 1: supply `MYSQL_DATABASE`

Added, in `sas_cli/main.py` beside `LICENSE_DB_USER`:

```python
LICENSE_DB_USER = "sas_license"

# The appliance's database name. Hardcoded here because there is no single
# source for it: docker-stack-sas.yml carries the same literal three times
# (MYSQL_DATABASE, MYSQL_DB, DB_NAME) and sas.env a fourth (SAS_DB_NAME).
# Those four and this one must agree; changing the database name means
# changing all five.
SAS_DATABASE_NAME = "sas_db_jWA3"
```

And in `init()`, beside the `LICENSE_USER` entry:

```python
    env_dict["LICENSE_USER"] = LICENSE_DB_USER
    env_dict["MYSQL_DATABASE"] = SAS_DATABASE_NAME
```

The stack template's four existing literals (`MYSQL_DATABASE`, `MYSQL_DB`, `DB_NAME` in
`docker-stack-sas.yml`, `SAS_DB_NAME` in `sas.env`) were left untouched, as instructed —
rewiring them to read from a shared variable is a separate, reviewable, behaviour-neutral
change, not part of this fix.

### Fix 2: `& stop` in the rsyslog rule

`sas_cli/resource/ansible/init/playbooks/roles/install-license-watcher/files/sas.license.watcher.conf`
now reads:

```
if $programname == 'SAS-LICENSE-WATCHER' then /var/log/sas/license/watcher.log
& stop
```

matching the sibling `sas.update.watcher.conf` pattern, so matched lines no longer fall
through to the default rules and duplicate into `/var/log/syslog`.

### Re-verification (real output)

```
$ .venv/bin/python -c "
import configparser
t = open('sas_cli/resource/ansible/init/playbooks/roles/install-license-watcher/templates/watcher.conf.j2').read()
values = {'LICENSE_SERVER_URL': 'https://ls.example', 'LICENSE_USER': 'sas_license', 'MYSQL_DATABASE': 'sas_db_jWA3'}
for k, v in values.items():
    t = t.replace('{{ ' + k + ' }}', v)
assert '{{' not in t, 'unsubstituted placeholder remains: ' + t
c = configparser.ConfigParser(); c.read_string(t)
assert c['mysql']['user'] == 'sas_license'
assert c['mysql']['database'] == 'sas_db_jWA3'
assert c['watcher']['socket_path'] == '/opt/sas/socket/watcher.sock'
print('ok')
"
ok

$ .venv/bin/python -c "import yaml,sys; [yaml.safe_load(open(p)) for p in ['sas_cli/resource/ansible/init/playbooks/install.yml','sas_cli/resource/ansible/init/playbooks/roles/install-license-watcher/tasks/main.yml']]; print('ok')"
ok

$ .venv/bin/python -m pytest -q
........................................................................ [ 51%]
...................................................................      [100%]
139 passed in 2.62s
```

139 passed, unchanged from before the fix round.

### Commit

`78de7bd fix(ls-job): supply MYSQL_DATABASE, and stop double-logging the watcher`
— 2 files changed (`sas_cli/main.py`, `sas.license.watcher.conf`), 9 insertions, 0 deletions.

Both concerns from the original report are now resolved; no new concerns identified.
