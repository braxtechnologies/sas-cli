---
title: Pre-push review fixes — licence-activation branch
type: research
status: active
project: sas-cli
created: 2026-09-15
updated: 2026-09-15
---

# Pre-push review fixes

Branch `feat/licence-activation`, worktree `/tmp/claude-1000/sas-cli-act`, starting commit
`fd85588`. This note records what changed to clear the blocking pre-push findings.

## Critical — IPv4-only firewall rule

`sas-mysql-firewall.sh` (both copies) now installs a second rule via `ip6tables`
(`! -s ::1/128 -j DROP` mirroring the v4 `! -s 127.0.0.0/8 -j DROP`), guarded by:

```bash
if command -v ip6tables >/dev/null 2>&1 && [ -e /proc/net/if_inet6 ]; then
  ...
else
  echo "sas-mysql-firewall: ip6tables unavailable or IPv6 disabled on this host -- skipping the IPv6 leg (IPv4 rule still applied)" >&2
fi
```

Absence of the `ip6tables` binary or of `/proc/net/if_inet6` (IPv6 disabled in the
kernel) is not fatal — the script does not `set -e` its way into failing the unit over a
missing v6 stack, it just skips that leg and keeps the v4 rule.

The script's comment block now carries an explicit `UNVERIFIED on a real appliance` note
for the v6 leg, mirroring the v4 `DOCKER-USER`-vs-`INPUT` evidence paragraph, and names the
check that would confirm it: `ss -lntpn | grep 'docker-proxy.*:::3306\|:::3306'` on an
IPv6-capable appliance after `docker stack deploy`, followed by the same
connect-with-rule / connect-without-rule test used for the v4 evidence.

`install-firewall/tasks/main.yml` gained a `Ensure iptables is installed` package task
(state: present) right after `Remove ufw`, so a host missing the package does not abort
`init` — on Debian/Ubuntu this package also provides the `ip6tables` binary.

## Important — boot race and silent lock failure

`sas-mysql-firewall.service` (both copies) now has:

```
Before=docker.service
Wants=docker.service
```

so systemd orders the rule-install before dockerd can republish 3306, instead of racing
it in parallel under the previous `After=network.target` / no relation to `docker.service`.

Every `iptables`/`ip6tables` invocation in the script now takes `-w 10`, so a lock
contended by dockerd rewriting its own chains at boot waits up to 10s instead of the unit
immediately hitting exit 4 ("Another app is currently holding the xtables lock").

Failure visibility: added `Restart=on-failure` / `RestartSec=5` to the unit, not
`OnFailure=`. Reasoning: the realistic failure mode here (xtables lock contention at
boot) is transient and self-resolving within seconds — `Restart=on-failure` gives the
unit a cheap, fast self-heal without a second unit to build and maintain. `OnFailure=`
would need a target unit (e.g. an alerting/logging unit) that does not exist anywhere in
this repo; introducing one for a single, already-narrow failure mode was judged more
machinery than the problem warrants.

**What an operator sees if it keeps failing:** systemd's default start-limit
(`StartLimitIntervalSec=10s`, `StartLimitBurst=5`, unchanged from systemd defaults since
the unit does not override them) means repeated failures exhaust the retry budget within
seconds. At that point the unit enters `failed` state permanently (until manually
reset/restarted) rather than retrying forever. `systemctl status sas-mysql-firewall`
shows `Active: failed (Result: start-limit-hit)`; `systemctl --failed` lists it;
`journalctl -u sas-mysql-firewall` shows the repeated `ExecStart` failures (e.g. the
iptables/ip6tables error text) leading up to the start-limit hit. This is a durable,
inspectable signal instead of the previous silent `RemainAfterExit=yes` "success" state
sitting on top of a port that was never actually restricted.

## Loopback range fix (minor)

`! -s 127.0.0.1/32` → `! -s 127.0.0.0/8` in the v4 rule (both copies), so a loopback
client on e.g. `127.0.0.2` is no longer dropped. `::1/128` was already correct for v6 and
is used as-is for the new v6 rule.

## `no_log` eating the guard's diagnostic (Important)

`sas_cli/resource/ansible/migrate/3.14.0/playbooks/roles/migrate/tasks/main.yml`, task
`LICENSE - Create the licence database user and stored procedures`:

- Both guard branches inside the `docker exec ... <<'INNER'` heredoc now `exit 1` after
  their `echo ... >&2`, instead of falling through to an implicit `exit 0`.
- The task itself now sets `register: license_user_creation` and `failed_when: false` (it
  still keeps `no_log: "{{ not sas_debug_mode | default(false) }}"` for credential
  safety — the SQL text embeds the licence username/procedure bodies).
- A new, plain (no `no_log`) follow-up task —
  `LICENSE - Fail loudly if the licence user/procedure guard tripped` — reads
  `license_user_creation.rc` / `.stderr` and calls `ansible.builtin.fail` with the
  captured stderr as the message when `rc != 0`.

This works because Ansible's `no_log` suppresses only the *log display* of the task that
carries it — the registered variable itself still holds the real (non-redacted) rc and
stderr, which the next, non-`no_log` task can read and surface. Previously both guard
branches ended in an implicit `exit 0`, so the task always reported `ok`, `migrate`
printed success, and `sas_version` advanced to 3.14.0 with no licence user ever created
and no record of why. Now: the inner script fails non-zero, the outer shell (`set -e`)
and the task's own rc propagate it, and the follow-up task turns that into a fatal,
visible `ansible.builtin.fail` naming exactly which guard branch tripped (missing
`${SAS_DB_PREFIX}account` table, or unreadable licence-password secret file) — so the
migrate run fails instead of silently completing.

## Minors

- Loopback fix: see above.
- `install-firewall/tasks/main.yml`: added `Ensure iptables is installed` package task.
- Both `docker service ps -f 'name=sas_mysql.1' sas_mysql -q --no-trunc | head -n1`
  invocations in `migrate/3.14.0/playbooks/roles/migrate/tasks/main.yml` (the
  mysql-readiness wait, and the licence-user-creation task) now add
  `--filter desired-state=running`, so a shut-down historical task left behind by the
  `docker service update` calls earlier in the same file can't be picked instead of the
  live one.
- `tests/test_license_sql_consistency.py` module docstring corrected: it no longer claims
  the SAS_DB_PREFIX bug would have been caught by this invariant. The compared block
  (`BLOCK_START`..`BLOCK_END`, i.e. `CREATE USER IF NOT EXISTS` through
  `FLUSH PRIVILEGES;`) excludes the variable-assignment plumbing where that bug actually
  lived; the docstring now says explicitly what the test does and does not guard. The test
  logic itself (assertions, extraction bounds) is unchanged.

## Verification

**`bash -n` both script copies:**
```
$ bash -n sas_cli/resource/ansible/init/playbooks/roles/install-firewall/files/sas-mysql-firewall.sh && echo OK1
OK1
$ bash -n sas_cli/resource/ansible/migrate/3.14.0/playbooks/files/sas-mysql-firewall.sh && echo OK2
OK2
```

**YAML-parse the tasks files** (both `install-firewall/tasks/main.yml` and
`migrate/3.14.0/playbooks/roles/migrate/tasks/main.yml`) via `yaml.safe_load` — both
parsed cleanly.

**Both `.service` unit files** parsed cleanly as INI (`configparser`) and
`systemd-analyze verify` accepted the unit syntax (its only complaint was that
`/usr/local/bin/sas-mysql-firewall.sh` doesn't exist at that path in this sandbox, which
is expected — the ansible `copy` task installs it there on a real appliance).

**Both firewall file copies confirmed byte-identical after the edit** (this is the
required proof, both diffs below are empty — exit 0, no output):

```
$ diff sas_cli/resource/ansible/init/playbooks/roles/install-firewall/files/sas-mysql-firewall.sh \
       sas_cli/resource/ansible/migrate/3.14.0/playbooks/files/sas-mysql-firewall.sh
$ echo $?
0
$ diff sas_cli/resource/ansible/init/playbooks/roles/install-firewall/files/sas-mysql-firewall.service \
       sas_cli/resource/ansible/migrate/3.14.0/playbooks/files/sas-mysql-firewall.service
$ echo $?
0
```

**Full suite before committing:**
```
$ .venv/bin/python -m pytest -q
156 passed in 26.26s
```

## Not touched

`license-init.sh` and the fresh-install database path were left untouched, as directed —
a separate finding about that path is with the human partner for a decision.
