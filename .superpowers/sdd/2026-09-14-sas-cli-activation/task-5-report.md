# Task 5 report — the licence database user and procedures

## What was implemented

Exactly the three edits the brief specified, script content copied verbatim:

1. **Created** `sas_cli/resource/ansible/init/playbooks/roles/docker-configs/templates/sas/license-init.sh`
   (mode 0755), verbatim from the brief: creates `sas_license` via
   `CREATE USER IF NOT EXISTS`, then `DROP PROCEDURE IF EXISTS` / `CREATE PROCEDURE`
   for `get_usage_snapshot`, `set_license_identity`, `update_license`, then
   `GRANT EXECUTE` on exactly those three procedures (no table grants) and
   `FLUSH PRIVILEGES`.
2. **Modified** `docker-configs/tasks/main.yml`: added `- sas/license-init.sh` to
   the end of the `loop:` of the "Copy templates to tmp folder" task (after
   `logs/filebeat.yml`, matching the brief's "currently ending" instruction).
3. **Modified** `docker-stack/templates/docker-stack-sas.yml`: added, in the
   `mysql` service's `configs:` list, right after the `new-backup-user.sh` entry:
   ```yaml
         - source: license-init.sh-{{ SAS_VERSION }}
           target: /docker-entrypoint-initdb.d/license-init.sh
           mode: 0755
   ```

No Python touched.

## Verification — actual output

```
$ bash -n sas_cli/resource/ansible/init/playbooks/roles/docker-configs/templates/sas/license-init.sh
$ echo $?
0
```
(no output, exit 0 — as expected by the brief)

```
$ .venv/bin/python -c "
import re, yaml
t = open('sas_cli/resource/ansible/init/playbooks/roles/docker-stack/templates/docker-stack-sas.yml').read()
yaml.safe_load(re.sub(r'{{[^}]*}}', 'x', t)); print('ok')
"
ok
```

```
$ .venv/bin/python -m pytest -q
........................................................................ [ 52%]
.................................................................        [100%]
137 passed in 1.16s
```
137/137 — unchanged from the stated baseline, confirming this task did not
touch anything the Python suite exercises.

## Files changed

- `sas_cli/resource/ansible/init/playbooks/roles/docker-configs/tasks/main.yml` (+1 line)
- `sas_cli/resource/ansible/init/playbooks/roles/docker-configs/templates/sas/license-init.sh` (new, 87 lines, mode 0755)
- `sas_cli/resource/ansible/init/playbooks/roles/docker-stack/templates/docker-stack-sas.yml` (+3 lines)

Commit: `67127a8` "feat(licence): create the licence db user and its three procedures"

## Self-review

**The `${LICENSE_PASSWORD}` / `${MYSQL_DATABASE}` quoting, checked as asked.**

The heredoc terminator is unquoted (`<<SQL`, not `<<'SQL'`), which is
deliberate and necessary — it's the only way `${LICENSE_USER}`,
`${LICENSE_PASSWORD}`, `${MYSQL_DATABASE}` and `${SAS_DB_PREFIX}` get expanded
by the shell before the body reaches `mysql`. The consequence of an unquoted
heredoc is that the shell also treats backtick as command substitution and
backslash as an escape character inside the body. I grepped the file for any
backtick not preceded by a backslash — none exist; every one of the identifier
quotes around `` `lastSyncDate` ``, `` `deviceUid` ``, `` `status` ``, and the
backtick-quoted database name in the three `GRANT` lines is written as `` \` ``,
which the shell strips to a literal backtick rather than attempting command
substitution on the enclosed text. That's correct and required — without the
backslashes, e.g. `` `lastSyncDate` `` would be parsed as "run the command
`lastSyncDate`" and the heredoc body would break long before reaching mysql.

`${LICENSE_PASSWORD}` lands inside single-quoted SQL (`IDENTIFIED BY
'${LICENSE_PASSWORD}'`) with no escaping of its own — if that value ever
contained a single quote it would break out of the SQL string. Task 6's brief
(read for context) generates this password with `is_strong=False` specifically
so the alphabet stays alphanumeric, and documents that exact risk in a comment.
I did not add defensive quoting here because (a) the brief says to use the
script verbatim, matching an installed appliance's Yii migration byte-for-byte
enforcement is explicitly the point, and (b) the actual fix — never widening
the password alphabet past alphanumeric — lives in task 6, not here. Flagging
it rather than silently changing the SQL, as instructed.

`${SAS_DB_PREFIX}` is interpolated unquoted directly against table names
(`FROM ${SAS_DB_PREFIX}account`, etc.) with no surrounding quotes at all, which
is correct for a SQL identifier prefix — it has to be, since it's meant to be
empty on a stock install and a literal prefix string otherwise, exactly as
`new-backup-user.sh`-style scripts and the other playbooks that reference
`SAS_DB_PREFIX` (restore, password, openfire) do it elsewhere in this repo.

**Verdict: the quoting in the brief is correct as written.** I made no changes
to it.

## Concern for the reviewer/controller

The brief's `Files:` list scopes this task to exactly three edits, and the
`docker-configs/tasks/main.yml` edit is explicitly bounded to "lines 14-27,
add to the template loop." I followed that scope exactly. But the existing
convention in that same file (visible immediately below the edited loop) is
that every templated file also gets:

1. A top-level `configs:` entry in `docker-stack-sas.yml`
   (`license-init.sh-{{ SAS_VERSION }}: external: true`) — every other config
   referenced in the `mysql`/other services' `configs:` lists has one; without
   it `docker stack deploy` would reference an undefined config.
2. A `community.docker.docker_config` registration task in `main.yml`
   ("Create config for SAS - license-init.sh"), which is what actually
   creates the named Docker config from the rendered template on the host —
   without it the config the mysql service tries to mount never gets created.
3. An entry in the "Remove temporary config files" cleanup loop at the end of
   `main.yml`.

None of these three are in the brief's `Files:`/edit list, and I did not add
them — the brief says to use its edits verbatim, and I did not want to expand
scope on my own judgement past what was asked, especially since this task's
own verification (`bash -n`, a YAML parse of the stack template) can't
exercise a live `docker stack deploy` and wouldn't have caught the gap either
way. But as written, after task 5 and task 6 are both done, `sas-cli` would
try to mount an external Docker config (`license-init.sh-{{ SAS_VERSION }}`)
that nothing in this pipeline ever creates, and the `mysql` service would fail
to deploy. Surfacing this now rather than letting it surface at deploy time —
worth confirming with the plan owner whether items 1-3 belong in a later task
(none of task 6-8's briefs mention them) or were simply missed when task 5 was
scoped.

---

## Fix round 1 — the three missing pieces, at dd0cd9e

The controller verified all three gaps against `new-backup-user.sh`'s wiring
and asked for them to be added, following the existing entries exactly.

1. **`docker-stack-sas.yml`** — added to the top-level `configs:` block,
   right after `new-backup-user.sh-{{ SAS_VERSION }}` (keeping it beside its
   sibling init script rather than at the end):
   ```yaml
     license-init.sh-{{ SAS_VERSION }}:
       external: true
   ```
2. **`docker-configs/tasks/main.yml`** — added the registration task
   immediately after "Create config for SAS - new-backup-user.sh", same
   shape as every other entry:
   ```yaml
   - name: Create config for SAS - license-init.sh
     community.docker.docker_config:
       name: "license-init.sh-{{ SAS_VERSION }}"
       data_src: /opt/sas/deploy/sas/license-init.sh
       state: present
     when: "'license-init.sh-' + SAS_VERSION not in existing_configs.stdout_lines"
   ```
3. **`docker-configs/tasks/main.yml`** — added `- sas/license-init.sh` to the
   "Remove temporary config files" loop. This one is not just tidiness — see
   the mode/owner finding below for what it would actually have left behind.

### Verification, re-run

```
$ bash -n sas_cli/resource/ansible/init/playbooks/roles/docker-configs/templates/sas/license-init.sh
$ echo $?
0
```

```
$ .venv/bin/python -c "
import re, yaml
t = open('sas_cli/resource/ansible/init/playbooks/roles/docker-stack/templates/docker-stack-sas.yml').read()
yaml.safe_load(re.sub(r'{{[^}]*}}', 'x', t)); print('ok')
"
ok
```

```
$ .venv/bin/python -m pytest -q
........................................................................ [ 52%]
.................................................................        [100%]
137 passed in 1.15s
```

137/137, still unchanged.

Commit: `dd0cd9e` "fix(licence): register and clean up the license-init.sh docker config"

### The mode/owner question — findings, not yet acted on

Asked to check, not fix: what mode and owner does `license-init.sh` land
with in `/opt/sas/deploy/sas/` between render and removal, and is it
acceptable that this is the one file in that loop carrying the licence
password.

**Mode/owner:** the "Copy templates to tmp folder" task applies the same
`owner: sas`, `group: sas`, `mode: '0644'` to every item in its loop, with no
per-item override. `license-init.sh` gets exactly that: `-rw-r--r--`,
`sas:sas`. World-readable — any local account, not just `sas` or root, can
read it for however long the play takes to reach the removal task.

**But — checked the premise, and the file does not actually carry the
password.** `ansible.builtin.template` only substitutes Jinja2 delimiters
(`{{ ... }}` / `{% ... %}`). `license-init.sh`'s `${LICENSE_USER}`,
`${LICENSE_PASSWORD}`, `${MYSQL_DATABASE}`, `${SAS_DB_PREFIX}` are bash
parameter expansions (`$` + optional `{}`), not Jinja syntax, so Ansible's
template engine passes them through unchanged — the rendered file on disk
contains the literal six characters `${LICENSE_PASSWORD}`, not a password
value. The actual secret is only ever resolved by bash inside the mysql
container at first start, reading the `LICENSE_PASSWORD` environment variable
that task 6 adds to the `mysql` service's `environment:` list. This is the
identical pattern `new-backup-user.sh` already uses for `$MYSQL_PASSWORD` —
I compared the two files directly and confirmed neither one is Jinja-templated
for its secret reference. `sas.environment`, by contrast, *is* Jinja-templated
(`{{ DOMAIN }}`, `{{ LOCAL_IP }}`) but those are non-secret values, so there is
no existing precedent in this loop for a file that gets an actual secret value
baked in at Ansible-render time.

So: **the coordinator's stated premise ("the rendered file carries the
licence database password") does not hold for this script as written** — I
want to flag that correction explicitly rather than silently agree with it.
What the world-readable window does expose is the script's logic: the
database username `sas_license`, the three procedure bodies, and the fact
that a `LICENSE_PASSWORD` env var is consulted — schema/architecture
disclosure, not a credential value. That is a lower bar than "the password
sitting in a world-readable file," though `sas_license`'s existence and its
exact grant surface is still something an unprivileged local user has no
business reading, and the window is real: it exists from the moment the
"Copy templates to tmp folder" task runs until "Remove temporary config
files" runs later in the same play, which on a normal `ansible-playbook`
run is seconds, but is exactly the window that was previously unbounded
(the file was never removed at all) before this fix round added it to the
cleanup loop.

**My reading:** 0644/`sas:sas` matches the convention for every other file in
that loop, is not a regression relative to `new-backup-user.sh`, and does not
leak the licence password's value because the password is never written into
the file by Ansible. I would not consider it worth tightening on its own —
the exposure is schema/architecture information, in a script that is about to
become a world-readable-ish Docker config in the swarm anyway (Docker configs,
unlike Docker secrets, are not access-restricted at the container level the
way secrets are), for a few seconds during deploy. If the controller wants
belt-and-suspenders anyway, `mode: '0600'` (or `0640` with `owner: root`)
scoped to just this one item in the loop, matching how `MYSQL_ROOT_PASSWORD`
and `MYSQL_PASSWORD` are handled via `_FILE`-indirected Docker secrets rather
than plain env vars — would be the more consistent target, but that is a
task 6 concern (how `LICENSE_PASSWORD` reaches the container at all), not
something to bolt onto this file's Ansible-side permissions alone. Leaving
mode/owner unchanged per instruction.


---

## Fix round 2 — sourced not executed, and the password travels as a docker secret

The controller found two further defects in its own original brief while
following up on the mode/owner finding: (1) the mariadb entrypoint *sources*
`*.sh` files in `/docker-entrypoint-initdb.d` rather than exec'ing them, so
`set -e` leaks into the entrypoint's own shell and the script must use the
entrypoint's `mysql_note`/`docker_process_sql` helpers rather than invoking
`mysql` directly; (2) `LICENSE_PASSWORD` must travel as a docker secret
(`*_FILE` path), matching every other credential in this stack, not as a
plaintext stack-file environment value.

### What changed

`license-init.sh` was rewritten to mirror `new-backup-user.sh`'s shape:

- Dropped `set -e`.
- Dropped the direct `mysql -u root -p"$(cat "$MYSQL_ROOT_PASSWORD_FILE")" ...`
  invocation in favor of `docker_process_sql --database="$MYSQL_DATABASE" <<SQL`.
- Added `mysql_note "Creating '$LICENSE_USER' user..."` before the guarded block.
- Added the guard `if [ -n "$LICENSE_USER" ] && [ -n "$LICENSE_PASSWORD" ] &&
  [ -n "$MYSQL_DATABASE" ]; then ... else mysql_note "You do not set
  LICENSE_USER and LICENSE_PASSWORD_FILE for your deployment."; fi`, matching
  the sibling's structure and its "readable note instead of an empty-password
  user" intent.
- Added, ahead of the guard: `LICENSE_PASSWORD` is now populated from
  `LICENSE_PASSWORD_FILE` — `if [ -n "$LICENSE_PASSWORD_FILE" ] && [ -r
  "$LICENSE_PASSWORD_FILE" ]; then LICENSE_PASSWORD="$(cat
  "$LICENSE_PASSWORD_FILE")"; fi` — so a missing or unreadable file leaves
  `LICENSE_PASSWORD` empty, which the guard below then routes to the else
  branch instead of creating a user with an empty password. No stderr noise
  from a failed `cat` on a not-yet-existing file, since the `-r` test comes
  first.
- **Kept byte-identical**, as instructed: the three `DROP PROCEDURE IF
  EXISTS`, the `DELIMITER dddd` / procedure bodies / `DELIMITER ;` handling,
  and the three `GRANT EXECUTE ... TO '${LICENSE_USER}'@'%'` statements plus
  `FLUSH PRIVILEGES`. Diffed the procedure bodies against the previous commit
  to confirm no incidental changes crept in — none did.

Left `docker-stack-sas.yml`'s `configs:` entry for `license-init.sh` with
`mode: 0755` unchanged. Now that the file is known to be sourced rather than
executed, the execute bit serves no purpose — `new-backup-user.sh`'s own
entry carries no `mode:` override at all — but the controller's message
didn't ask for that file to be touched in this round, and a stray execute bit
on a sourced file is inert, so I left it rather than expanding scope again on
my own judgement. Flagging it here in case the controller wants it dropped
for consistency when task 6 next touches this file.

### Depends on Task 6

This script now assumes environment shape that does not exist yet in this
worktree — task 6 is what will actually supply it:

- `LICENSE_USER` — a plain environment value (already anticipated by task 5's
  original scope).
- `LICENSE_PASSWORD_FILE` — a path to a mounted docker secret, to be created
  as `license-password-{{ SECRET_VERSION }}`, declared in the stack's
  top-level `secrets:` block, and mounted + referenced on the `mysql`
  service. Until task 6 lands, `LICENSE_PASSWORD_FILE` is unset on any
  deployed stack, so this script currently always takes the guard's else
  branch and only logs "You do not set LICENSE_USER and LICENSE_PASSWORD_FILE
  for your deployment." — no user or procedures get created. That is
  correct/expected for this task in isolation; task 6 is the one that makes
  the guard's true branch reachable.

Per the controller's explicit instruction, this task did **not** create the
secret, touch the `mysql` service's `environment:` block, or add anything to
the stack's `secrets:` list — that is task 6's territory (it already owns
`docker-secrets/tasks/main.yml`'s parallel template-loop/registration/cleanup
pattern for `rootPassword`, `userPassword`, etc., which a `licensePassword`
entry there would follow).

### Verification, re-run

```
$ bash -n sas_cli/resource/ansible/init/playbooks/roles/docker-configs/templates/sas/license-init.sh
$ echo $?
0
```

```
$ .venv/bin/python -c "
import re, yaml
t = open('sas_cli/resource/ansible/init/playbooks/roles/docker-stack/templates/docker-stack-sas.yml').read()
yaml.safe_load(re.sub(r'{{[^}]*}}', 'x', t)); print('ok')
"
ok
```

```
$ .venv/bin/python -m pytest -q
........................................................................ [ 52%]
.................................................................        [100%]
137 passed in 1.19s
```

137/137, still unchanged.

Commit: `4f52845` "fix(licence): the entrypoint sources this script, so behave like it's sourced"
