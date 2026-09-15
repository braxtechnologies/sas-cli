# Final pre-push blockers — fix report

Branch `feat/licence-activation`, worktree `/tmp/claude-1000/sas-cli-act`.

## C1 — firewall unit retry storm / boot starvation

**Fix 1 — non-fatal v6 leg.** `sas-mysql-firewall.sh`'s IPv6 rule insert
(`ip6tables -w 10 -I INPUT ...`) is now itself the condition of an `if !`, so
a failure there cannot `set -e`-abort the script (previously it was a bare
statement inside the `then` branch of the existence-check `if`, which *can*
abort under `set -e`). On insert failure it now warns on stderr and the
script still exits 0, because the v4 rule (the load-bearing one) has already
been applied by that point.

**Fix 2 — durable failure state.** Added `StartLimitIntervalSec=60` to
`[Unit]` in `sas-mysql-firewall.service`. With the default
`StartLimitBurst=5` and `RestartSec=5`, 5 failures inside 60s now trip
systemd's start-limit and move the unit to `failed`.

**What an operator now sees if the unit fails repeatedly:** after 5 failed
starts within 60 seconds (5 × RestartSec=5 ≈ 25s of restart delay plus
ExecStart time), the unit stops respawning and shows as `failed` in
`systemctl status sas-mysql-firewall` and in `systemctl --failed`, instead of
sitting invisibly in `activating (auto-restart)` forever. Because the retry
loop now terminates, it also stops competing with `docker.service`'s own
start job (both units still only order via `Before=`, not `Requires=` — see
I4 below).

## C2 — licence watcher moved after Validate

`init/playbooks/install.yml` play order, before → after:

Before: `Deploy Stacks` → **`Install the license watcher`** →
`LetsEncrypt Certificates` → `Validate deployment`

After: `Deploy Stacks` → `LetsEncrypt Certificates` → `Validate deployment`
→ **`Install the license watcher`**

Confirmed by reading the file: `LetsEncrypt Certificates`
(`letsencrypt-init` role) and `Validate deployment` (`validate` role) contain
no reference to `license`/`watcher` anywhere in their tasks
(`grep -in "license\|watcher"` on both `tasks/main.yml` files returned
nothing), so neither depends on the watcher role having already run. A
licence-schema timeout in the watcher role can therefore no longer take the
TLS certificate or deployment validation down with it. `activate_during_init()`
still runs after the whole playbook regardless, so nothing is lost, and the
watcher role now benefits from `validate`'s forced console update, Docker
restart and 3-minute settle before it polls for the schema. Updated the
stale `install.yml:87` / `install.yml:129` line references inside
`install-license-watcher/tasks/main.yml`'s header comment to the new line
numbers (82 / 149) and added a comment block on the relocated play itself
explaining the new position.

## I1 — mysql-readiness wait resized for fresh installs

`install-license-watcher/tasks/main.yml`, "LICENSE - Wait for mysql to
accept connections": `retries: 30, delay: 2` (~60s) → `retries: 90, delay: 2`
(~180s / 3 minutes). Added `failed_when: false` and a new
"LICENSE - Fail loudly if sas_mysql never accepted connections" task naming
`sas_mysql` and the 180s/90×2s wait, matching the treatment the schema poll
already had, instead of exhausting with a raw `docker exec` error.

## I2 — no raw stderr in the failure path

Chose: **emit only the first line** of `license_user_creation.stderr` in the
"LICENSE - Fail loudly if the licence user/procedure guard tripped" task
(`.split('\n')[0]` in the Jinja expression), rather than stripping
`IDENTIFIED BY` lines. Reason: both guard branches' own diagnostics
(`echo ... >&2; exit 1`) are single-line and password-free, so truncating to
the first line loses nothing from the branches this task exists to surface,
while bounding what a (potentially multi-line, statement-quoting) MariaDB
syntax error could expose — a line-matching strip on `IDENTIFIED BY` would
still let a differently-worded multi-line MariaDB error leak other lines,
whereas first-line truncation is a hard bound regardless of wording.

## I3 — v6-leg comment precision

Header comment in both `sas-mysql-firewall.sh` copies now names the two
distinct survived failure modes explicitly: (1) `ip6tables` absent or
`/proc/net/if_inet6` absent → leg skipped cleanly; (2) `ip6tables` present
and IPv6 looks enabled but the insert itself fails (e.g. kernel missing
`ip6_tables`/`nf_tables` support) → caught by the new inner `if !` and only
warns, does not abort.

## I4 — residual risk documented

One paragraph added to `sas-mysql-firewall.sh`'s header (near the `-w 10`
paragraph) and mirrored as a comment in `sas-mysql-firewall.service`'s
`[Unit]` section: `Before=docker.service` is ordering only, not a
dependency — if the script fails at boot, Docker still starts and still
publishes 3306 on every interface, unprotected, until `Restart=on-failure`
succeeds or an operator intervenes. States explicitly that a hard
`Requires=` is deliberately not used because it would refuse to boot Docker
(and the whole SAS stack) over a firewall-script failure.

## M1 — dropped `Wants=docker.service`

Removed from both `sas-mysql-firewall.service` copies. `Before=docker.service`
alone gives the ordering; `Wants=` only added a weak start request that, on
the init path, fires before `install-docker` has even installed Docker
(`install-firewall` runs before `install-docker` in `install.yml`), logging
"Unit docker.service not found" for no benefit.

## M2 — stale present-tense reference

`tests/test_sas_db_prefix.py` docstring: `"(see license-init.sh's
table-existence check)"` → `"(see the now-removed license-init.sh's
table-existence check)"`.

## M3 — schema poll bound marked as assumption

`install-license-watcher/tasks/main.yml`'s "LICENSE - Wait for the licence
schema table to exist" comment now reads:

> ASSUMPTION: the bound below (60 retries x 10s = 10 minutes) is a judgement
> call sized to comfortably cover a slow first-boot schema migration, not a
> measurement of an actual worst-case appliance. What would replace it: the
> observed wall-clock time for `php /var/www/shell migrate
> --interactive=0` to complete on the slowest supported appliance
> hardware/disk, taken from a real timed install.

## Verification

```
$ diff init/.../sas-mysql-firewall.sh migrate/3.14.0/.../sas-mysql-firewall.sh; echo $?
0
$ diff init/.../sas-mysql-firewall.service migrate/3.14.0/.../sas-mysql-firewall.service; echo $?
0
$ bash -n init/.../sas-mysql-firewall.sh && echo OK
OK
$ bash -n migrate/3.14.0/.../sas-mysql-firewall.sh && echo OK
OK
$ python3 -c "yaml.safe_load(open('install.yml'))"   # OK
$ python3 -c "yaml.safe_load(open('install-license-watcher/tasks/main.yml'))"   # OK
$ python3 -c "configparser...read('sas-mysql-firewall.service')"  # both copies parse, StartLimitIntervalSec=60 present, no Wants=
$ .venv/bin/python -m pytest -q
152 passed in 6.36s
```

Both firewall-role copies (`init/playbooks/roles/install-firewall/files/`
and `migrate/3.14.0/playbooks/files/`) are confirmed byte-identical after
all edits (`diff` exit code 0 on both files).
