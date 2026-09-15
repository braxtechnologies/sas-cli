# Version move: licence work 3.13.6 -> 3.14.0, and production licence URL

## Why

3.13.6 has already shipped. `migrate` only runs directories whose version is
strictly greater than the appliance's installed `sas_version`, so appliances
already on 3.13.6 would never receive the licence watcher if it stayed in
the 3.13.6 directory. Moved the licence-activation work into its own
`3.14.0` directory.

## What moved

### New directory: `sas_cli/resource/ansible/migrate/3.14.0/`

```
3.14.0/
├── README.md                                  (new)
├── sas-cli.conf                               (mirrors 3.13.6's, sas_version=3.14.0, real license_server_url)
└── playbooks/
    ├── migrate.yml                            (new: "migrate" role play + "Install the license watcher" play)
    ├── vars/main.yml                          (empty, mirrors 3.13.6)
    ├── roles/migrate/tasks/main.yml           (moved licence tasks + short new header comment)
    └── files/
        ├── sas-mysql-firewall.sh              (git mv from 3.13.6)
        └── sas-mysql-firewall.service         (git mv from 3.13.6)
```

`3.14.0/playbooks/roles/migrate/tasks/main.yml` contains exactly the block
that was `3.13.6`'s lines 314-588 (the "Licence watcher stack changes"
comment through the "LICENSE - Create the licence database user and stored
procedures" task), preceded by a new short header comment explaining why
this migration exists as its own version. Every original comment in the
moved block — the `host_ip` Swarm limitation, the DOCKER-USER vs INPUT
firewall evidence, the Yii-migration-has-no-CREATE-USER finding, the
byte-identical-SQL cross-file invariant, the LICENSE_PASSWORD no-Jinja
reasoning — was preserved verbatim, not summarised.

`3.14.0/playbooks/migrate.yml` has two plays:
1. `roles: [migrate]` — runs the moved licence tasks.
2. `Install the license watcher`, `roles: [../../../init/playbooks/roles/install-license-watcher]`
   — moved verbatim from `3.13.6/playbooks/migrate.yml`, comment included.

Relative-path depth check: `migrate/3.14.0/playbooks/` is the same depth as
`migrate/3.13.6/playbooks/` (`migrate/<version>/playbooks/`), so the same
`../../../init/playbooks/roles/install-license-watcher` string resolves
correctly. Verified below with a real syntax-check, not assumed.

3.14.0 deliberately does **not** get: the rename tasks, the DB/OS backup
tasks, `dockerServiceStatus`/`docker.sh`/`needToInstall.sh`/the update
watcher files, the registry-repoint section, or the SSL-renew import play —
none of those are 3.14.0's concern.

### `3.13.6` restored to pre-branch state

- `playbooks/roles/migrate/tasks/main.yml`: removed exactly lines 314-589
  (the licence section plus its trailing blank separator line). 656 lines
  -> 380 lines.
- `playbooks/migrate.yml`: removed the "Install the license watcher" play
  and its comment (lines 9-38), keeping the `migrate` role play and the
  `ssl/playbooks/renew.yml` import.
- `playbooks/files/sas-mysql-firewall.sh` and `.service`: moved to 3.14.0
  via `git mv` (so git shows them as renames).

Proof: `git diff f80d9ed -- sas_cli/resource/ansible/migrate/3.13.6` is
**empty** (0 lines) — see Verification below.

## Production licence URL (step 3)

`sas_cli/resource/sas-cli.conf` `[General]`:
- Removed the `# TODO: placeholder...` comment block.
- `license_server_url = https://ls.example` -> `license_server_url = https://portal.vigile.io`

`sas_cli/resource/ansible/migrate/3.14.0/sas-cli.conf` `[General]` carries
the same `license_server_url = https://portal.vigile.io`.

**Related consistency fix (not explicitly requested, flagging it):**
`sas_cli/main.py`'s `DEFAULT_LICENSE_SERVER_URL` constant is documented in
its own comment as "Matches sas_cli/resource/sas-cli.conf's [General]
license_server_url." It was still `https://ls.example`. Updated it to
`https://portal.vigile.io` to keep that documented invariant true. This
constant is the `migrate()` fallback used only when an appliance's *own*
existing config has no `license_server_url` key at all (e.g. an appliance
upgrading from a pre-activation release); in practice it gets overridden by
`3.14.0/sas-cli.conf`'s own `license_server_url` for any appliance that
receives the 3.14.0 migration, since `main.py`'s migrate loop layers each
migration directory's own `sas-cli.conf` values over `playbook_vars` after
computing the fallback. Flagging in case this was meant to stay a
recognisable placeholder for some other reason.

## SAS version bump (step 4)

`sas_cli/resource/sas-cli.conf`: `sas_version = 3.14.0` in both `[General]`
and `[Version]`. `sas_server_version`, `sas_code_version`, and every other
image-tag key were left untouched (`sas_code_version = release-3.13.6`,
`sas_server_version = release-3.13.5`, etc.).

## Grep for `3.13.6` (step 5)

Ran `grep -rn "3\.13\.6"` across `*.py *.yml *.yaml *.conf *.md *.sh`,
excluding `.git/` and `.superpowers/` (planning history, not code). Full
current list, with disposition:

**Correct history — left as-is:**
- `sas_cli/resource/ansible/migrate/3.13.6/{sas-cli.conf,lcc-cli.conf,README.md,playbooks/migrate.yml,playbooks/roles/migrate/tasks/main.yml}`
  — this *is* the 3.13.6 migration; its own version strings and image tags
  are correct history and are exactly what `git diff f80d9ed` proves
  untouched.
- `sas_cli/resource/sas-cli.conf:34` and
  `sas_cli/resource/ansible/migrate/3.14.0/sas-cli.conf:33` —
  `sas_code_version = release-3.13.6` — this is a real published image tag
  (the LCC->SAS rename code image), explicitly out of scope per the task
  instructions ("Do NOT touch sas_server_version, sas_code_version...").
  3.14.0 doesn't touch code/server images, so mirroring 3.13.6's value here
  is correct, not stale.
- `sas_cli/resource/ansible/migrate/3.14.0/README.md` and
  `.../playbooks/roles/migrate/tasks/main.yml`'s new header comment — these
  mention `3.13.6` only to explain *why* this migration was split out of it.
  Correct, intentional.

**Were assumptions that 3.13.6 was the newest migration — fixed:**
- `sas_cli/resource/ansible/init/playbooks/roles/docker-stack/templates/docker-stack-sas.yml:127`
  — comment pointing at "the migrate role for appliances upgraded to this
  release" named the 3.13.6 path. Now points at 3.14.0 (that's where the
  matching "Publish sas_mysql's 3306" / firewall-install tasks now live).
- `sas_cli/resource/ansible/init/playbooks/roles/install-firewall/files/sas-mysql-firewall.sh:8`
  (the init-path original the migrate-path script was copied from) — same
  stale cross-reference, same fix.
- `sas_cli/resource/ansible/init/playbooks/roles/docker-configs/templates/sas/license-init.sh:24`
  — "That second copy lives in migrate/3.13.6/.../main.yml" — updated to
  3.14.0, since that's the file `tests/test_license_sql_consistency.py` now
  actually compares it against.
- `tests/test_license_sql_consistency.py` — `MIGRATE_TASKS_YML` path,
  docstring, and assertion message all pointed at 3.13.6. Updated to 3.14.0
  (this test would otherwise have started comparing `license-init.sh`
  against 3.13.6's now-unrelated rename-only `main.yml` and either false-pass
  vacuously or fail outright — it in fact failed the extraction regex before
  the fix, since 3.13.6's file no longer contains `CREATE USER IF NOT
  EXISTS`).

## Verification

### YAML parse (all created/changed YAML)
```
$ .venv/bin/python -c "import yaml; [yaml.safe_load(open(f)) for f in [...]]"
sas_cli/resource/ansible/migrate/3.14.0/playbooks/migrate.yml OK <class 'list'>
sas_cli/resource/ansible/migrate/3.14.0/playbooks/roles/migrate/tasks/main.yml OK <class 'list'>
sas_cli/resource/ansible/migrate/3.14.0/playbooks/vars/main.yml OK <class 'NoneType'>
sas_cli/resource/ansible/migrate/3.13.6/playbooks/migrate.yml OK <class 'list'>
sas_cli/resource/ansible/migrate/3.13.6/playbooks/roles/migrate/tasks/main.yml OK <class 'list'>
```

### INI parse (all created/changed conf)
```
sas_cli/resource/sas-cli.conf OK {'sas_version': '3.14.0', ..., 'license_server_url': 'https://portal.vigile.io'}
sas_cli/resource/ansible/migrate/3.14.0/sas-cli.conf OK {'sas_version': '3.14.0', ..., 'license_server_url': 'https://portal.vigile.io'}
sas_cli/resource/ansible/migrate/3.13.6/sas-cli.conf OK {'sas_version': '3.13.6', 'domain': '', 'super_admin_name': ''}
```

### bash -n (moved/changed shell)
```
$ bash -n sas_cli/resource/ansible/migrate/3.14.0/playbooks/files/sas-mysql-firewall.sh   # exit 0
$ bash -n sas_cli/resource/ansible/init/playbooks/roles/install-firewall/files/sas-mysql-firewall.sh   # exit 0
$ bash -n sas_cli/resource/ansible/init/playbooks/roles/docker-configs/templates/sas/license-init.sh   # exit 0
```

### `ansible-playbook --syntax-check`, real relative role path

(Sandbox needed non-blocking stdio cleared first, via a small Python wrapper
— `ansible-playbook` itself was unchanged.)

```
$ cd sas_cli/resource/ansible/migrate/3.14.0/playbooks && ansible-playbook --syntax-check migrate.yml
returncode: 0
playbook: migrate.yml
[WARNING]: provided hosts list is empty, only localhost is available...
[WARNING]: Could not match supplied host pattern, ignoring: local

$ cd sas_cli/resource/ansible/migrate/3.13.6/playbooks && ansible-playbook --syntax-check migrate.yml
returncode: 0
playbook: migrate.yml
[WARNING]: provided hosts list is empty, only localhost is available...
[WARNING]: Could not match supplied host pattern, ignoring: local
```

Both resolve `../../../init/playbooks/roles/install-license-watcher`
cleanly, confirming the relative path works unchanged at the new depth.

### `git diff f80d9ed -- sas_cli/resource/ansible/migrate/3.13.6`

```
$ git diff f80d9ed -- sas_cli/resource/ansible/migrate/3.13.6 | wc -l
0
```

3.13.6 is provably back to its pre-branch state.

### Full test suite

```
$ .venv/bin/python -m pytest -q
........................................................................ [ 46%]
........................................................................ [ 92%]
............                                                             [100%]
156 passed in ~13-26s
```

156 passed, same count as before this change (no drop, none added/removed —
`test_license_sql_consistency.py` was repointed, not rewritten).

## Files touched (final)

```
 M sas_cli/main.py                                                                          (DEFAULT_LICENSE_SERVER_URL)
 M sas_cli/resource/ansible/init/playbooks/roles/docker-configs/templates/sas/license-init.sh (path comment)
 M sas_cli/resource/ansible/init/playbooks/roles/docker-stack/templates/docker-stack-sas.yml  (path comment)
 M sas_cli/resource/ansible/init/playbooks/roles/install-firewall/files/sas-mysql-firewall.sh (path comment)
 M sas_cli/resource/ansible/migrate/3.13.6/playbooks/migrate.yml                              (restored)
 M sas_cli/resource/ansible/migrate/3.13.6/playbooks/roles/migrate/tasks/main.yml             (restored)
 R sas_cli/resource/ansible/migrate/3.13.6/playbooks/files/sas-mysql-firewall.service -> 3.14.0/...
 R sas_cli/resource/ansible/migrate/3.13.6/playbooks/files/sas-mysql-firewall.sh -> 3.14.0/... (path comment updated post-move)
 M sas_cli/resource/sas-cli.conf                                                              (version, license URL)
 M tests/test_license_sql_consistency.py                                                      (repointed to 3.14.0)
?? sas_cli/resource/ansible/migrate/3.14.0/README.md
?? sas_cli/resource/ansible/migrate/3.14.0/playbooks/migrate.yml
?? sas_cli/resource/ansible/migrate/3.14.0/playbooks/roles/migrate/tasks/main.yml
?? sas_cli/resource/ansible/migrate/3.14.0/playbooks/vars/main.yml
?? sas_cli/resource/ansible/migrate/3.14.0/sas-cli.conf
```

(`.superpowers/sdd/2026-09-14-sas-cli-activation/progress.md` and
`gap-fixes-report.md` were already modified/untracked before this session
started — not touched here.)

## Concerns / things to double-check

1. **`DEFAULT_LICENSE_SERVER_URL` in `main.py`** — changed for consistency
   with its own doc comment (see above), even though the task instructions
   named only `sas_cli/resource/sas-cli.conf`. Low risk (it's a fallback
   only, gets overridden by 3.14.0's own conf on the migration path that
   matters), but flagging since it wasn't explicitly requested.
2. **Three additional stale `3.13.6` path references** were found and fixed
   outside the explicitly-named files (`docker-stack-sas.yml`,
   `install-firewall/files/sas-mysql-firewall.sh`, `license-init.sh`) — all
   were comments pointing at the licence SQL/firewall tasks that just moved.
   Fixing them keeps the comments true; not fixing them would have left
   three misleading pointers into a file (`3.13.6/main.yml`) that no longer
   contains what they describe.
3. Nothing else was ambiguous enough to warrant stopping — the licence
   section boundary (lines 314-588) was unambiguous (its own comment block
   header + the next section's own comment header), and no task in it
   serves both the rename and the licence work.
