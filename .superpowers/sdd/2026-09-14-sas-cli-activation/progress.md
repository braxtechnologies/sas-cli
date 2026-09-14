# SDD ledger — plan: docs/superpowers/plans/2026-09-14-sas-cli-activation.md

Spec: docs/superpowers/specs/2026-09-14-sas-cli-activation-design.md
Worktree: /tmp/claude-1000/sas-cli-act (branch feat/licence-activation, from release-0.1.8)
Tests: `.venv/bin/python -m pytest` (symlinked to the primary tree's venv; poetry env does not exist)
Baseline: 97 passed at 93d2c84

## Pre-flight scan

| Tasks | Shared file / interface | Finding |
|---|---|---|
| 1 -> 2,3 | `license_watcher.{activate,status,describe,WatcherResult,WatcherNotInstalled}` | consistent: field order (exit_code, stdout, stderr) matches every positional construction in tasks 2 and 3 |
| 2 -> 3 | `main.resolve_claim`, `main.notifier`, `main.console` | consistent; task 3 adds `activate_during_init` only |
| 2,3 -> 6 | `main.get_random_password(24)` | verified: returns exactly 24 alphanumeric chars, so task 6's length assertion holds |
| 4 -> 6 | `LICENSE_USER`, `LICENSE_PASSWORD`, `LICENSE_SERVER_URL` | task 4 consumes them; task 6 produces them. ORDERING HAZARD: task 4 renders a template using values task 6 introduces |
| 5 -> 6 | `license-init.sh` vs `docker-stack-sas.yml` | both edit the stack template; task 5 adds the mysql `configs` entry, task 6 the `ports` block — disjoint hunks, same file |
| 6 -> 7 | `main.ensure_license_credentials` | consistent |
| 4 -> 7 | the `install-license-watcher` role | task 7 reuses it by symlink; no duplication |
| all | notifier API | verified: `info`, `warning`, `error` all exist on Notifier |

Task-internal consistency: each task's tests exercise only names that task or an
earlier one defines. No task mandates a test that asserts nothing, and no task
duplicates a logic block verbatim.

## Rulings

- Ruling: no `license-checker` binary is committed, contrary to the plan's original
  Task 4 Step 1 — a dev-tree build carries throwaway trust anchors and would refuse
  every real entitlement token for the life of that installer. The role expects it as
  a release-time artifact; it is git-ignored, a README stands in its place, and
  `scripts/build.sh` refuses to package without it. — Cost if wrong: a release engineer
  must place the binary by hand before building a wheel, and the build tells them so.
- Ruling: `poetry run` replaced with `.venv/bin/python -m` throughout. The plan assumed
  a poetry env; `poetry env info --path` reports none and the tests run from `.venv`.
  — Cost if wrong: none; if a poetry env appears later both invocations work.
- Ruling: Task 2's `--help` check drives the Typer app in-process via `CliRunner`.
  There is no `sas-cli` console script in `.venv`. — Cost if wrong: none, verified.
- Ruling: Task 4's template check substitutes placeholders textually and parses the
  result with `configparser` instead of rendering with jinja2, which is not installed.
  — Cost if wrong: a jinja2 construct more complex than `{{ NAME }}` would slip past;
  the template deliberately uses none.
- Ruling: Task 4 must run AFTER Task 6, because it renders a template using the
  environment values Task 6 introduces. Execution order is 1, 2, 3, 5, 6, 4, 7, 8.
  — Cost if wrong: Task 4's verification step fails on an unsubstituted placeholder
  and is re-run after 6; no code is lost.

## Progress

Task 1: implemented at 681e5e1 "feat(licence): drive the watcher binary from sas-cli".
  Reported 17/17 new, 114/114 full suite (97 baseline + 17). Review dispatched.
  Review: Needs fixes. Important x2 (timeout->exit 9 fabricates "nothing was consumed";
  that branch untested), Minor x1 (PermissionError not mapped to WatcherNotInstalled).

  Ruling: the reviewer is right and the defect is MINE — the plan's Step 3 code mandated
  it. A subprocess timeout kills the watcher mid-CH-3; sas-cli cannot know whether the
  claim was redeemed, so it must not reuse exit 9's "nothing was consumed, safe to retry".
  Fix: a distinct CLI-side sentinel TIMEOUT_OUTCOME_UNKNOWN = -1, whose message tells the
  operator to run `--action=status` before retrying. Fold the PermissionError minor in.
  — Cost if wrong: an operator is told to check status before retrying when retrying would
  in fact have been safe. That is the cheap direction of this error.

  FINDING FOR THE USER (sas-license-watcher, not this repo, not fixable here):
  run_activate ALWAYS calls identity.generate_signing_key() and overwrites the key file
  (lib/runner.py). CH-3 idempotency is keyed on (claim, instance key fingerprint) and the
  openapi contract's stated recovery for a timeout is "simply send it again". With a fresh
  keypair each attempt the fingerprint differs, so the server sees a new natural key and
  CONSUMES ANOTHER ACTIVATION SLOT. The documented recovery path does not work for this
  client. Found only because the reviewer pushed on whether exit 9's guarantee was real.
  Fix round 1 at 49c8105: TIMEOUT_OUTCOME_UNKNOWN = -1 sentinel, its describe() entry
  naming `--action=status`, OSError widened to cover a non-executable binary. 19 new /
  116 full. Controller verified the diff directly: TimeoutExpired is not an OSError
  subclass, so the new catch ordering is correct.
Task 1: complete at 49c8105.

Task 2: implemented at d61995e, DONE_WITH_CONCERNS. 128/128 (116 + 12 new).
  Declared deviation: removed `config.read(MAIN_CONFIG_FILE)` from license() because it
  clobbered the test fixture's in-memory domain. Production code changed to satisfy a
  test double -- the exact pattern worth catching -- so the review was steered at it
  explicitly, plus at what happens when domain is empty (it is empty in the packaged
  sas-cli.conf). Not adjudicated by the controller before the reviewer reports.
  Review: Needs fixes. Important x1 (the deviation), Minor x3.
  Ruling: revert the production change, repair the test fixture instead. The brief WAS
  self-contradictory (Step 1 mocks verification_for_an_upgrade so the in-memory config
  survives; Step 5 re-reads the file and defeats it) -- my defect -- but the remedy belongs
  on the test side: point MAIN_CONFIG_FILE at a temp ini holding the domain. Restoring the
  line keeps license() matching ssl and every other command.
  — Cost if wrong: one redundant idempotent file read per invocation.
  Ruling: also fix the Minor empty-domain gap, though the reviewer noted ssl has the same
  hole and the brief did not mandate a check. Activating before `init` is a plausible first
  action, the refusal is three lines in code we are already editing, and "run sas-cli init
  first" beats letting the watcher reject an empty string.
  — Cost if wrong: an appliance with a deliberately blank domain cannot activate via the
  CLI. No such configuration exists; `init` always writes one.
  Reviewer corrected one of my own assumptions, recorded so it is not repeated: had
  verification_for_an_upgrade stopped reading the config, license() would have raised a
  loud KeyError on an empty module-level ConfigParser, not silently used a wrong domain.
  Fix round 1 at 4e769ac: config.read restored, fixture writes a real ini and repoints
  MAIN_CONFIG_FILE, empty-domain guard added on the activate path only. 129/129.
  Controller verified the diff: the guard runs BEFORE resolve_claim, so an operator with
  no domain is not prompted for a secret and then refused. Better than the ruling asked.
Task 2: complete at 4e769ac.

Task 3: implemented at 31ffc94. 134/134 (129 + 5 new). Call placed inside `if is_success:`
  in init, i.e. the post-deployment success path. Review dispatched, steered at the
  never-fails-init guarantee specifically: whether typer.prompt can raise on EOF during an
  unattended install, and whether anything else escapes into init.
  Review: Needs fixes. CRITICAL x1, Important x1, Minor x1.
  CRITICAL: typer.prompt raises click.Abort on closed/non-tty stdin (Click converts
  EOFError/KeyboardInterrupt). Unguarded, it escapes `if is_success:` and skips the success
  message, the reboot confirmation and the reboot. A fully successful unattended deploy
  would neither report success nor reboot. My defect -- the bare prompt was the brief's code.
  Ruling: catch (typer.Abort, EOFError) and treat it as an empty answer -- skip activation,
  say so, continue. init has already succeeded by then, there is nothing left to abort, and
  the reboot confirmation right afterwards still lets an interactive operator decline.
  — Cost if wrong: an operator who meant Ctrl-C to stop everything instead skips activation
  and is asked about the reboot, which they can still decline. Strictly recoverable.
  Ruling: the generic retry line is dropped rather than made exit-code aware. describe()
  already owns "what to do next" for every code; duplicating that knowledge in main.py is
  how the two disagreed in the first place (it told operators to retry immediately after
  describe() told them NOT to retry blindly on an unknown-outcome timeout).
  — Cost if wrong: the reassurance line is less specific; the specific instruction is still
  printed directly above it.
  Parked Minor: activate_during_init duplicates license()'s dispatch sequence. Declined --
  after the change above they differ, and a shared helper would impose one caller's shape
  on the other.
  Fix round 1 at f91d2f9: try/except (typer.Abort, EOFError) -> claim = "", which reuses
  the existing empty-answer path and its "activate later" guidance; generic retry line
  reduced to the reassurance alone. 137/137. Controller verified the diff.
Task 3: complete at f91d2f9.

Task 5: implemented at 67127a8, DONE_WITH_CONCERNS. bash -n clean, stack parses, 137/137
  unchanged. Implementer confirmed the brief's SQL quoting is correct (unquoted heredoc is
  required for the ${} interpolation; every literal backtick is backslash-escaped).
  ESCALATION, and it was right: the brief adds license-init.sh to the template loop and
  mounts it in the mysql service, but never (a) declares it in the stack's top-level
  `configs:` block as external, (b) creates it with community.docker.docker_config, or
  (c) removes the rendered temp file. Verified all three against how new-backup-user.sh is
  wired (docker-stack-sas.yml:11-14 and 100-101; docker-configs/tasks/main.yml:36-68, 70-80).
  Ruling: add all three. Without (a) and (b) `docker stack deploy` references a config that
  was never created and the deploy fails outright -- my defect would have shipped a broken
  install. (c) is not tidiness: the rendered file carries the licence database password.
  — Cost if wrong: none; this is restoring the repo's existing pattern, not inventing one.
  Also asked the implementer to READ and report, not change, the mode/owner the rendered
  file lands with -- it is the only file in that loop carrying a secret.
  Fix round 1 at dd0cd9e: config declared external, docker_config task added, temp file
  cleaned up. Implementer CORRECTED THE CONTROLLER: the rendered file does not carry the
  password -- ${LICENSE_PASSWORD} is bash syntax and ansible.builtin.template expands only
  Jinja {{ }}, so it passes through unexpanded exactly as new-backup-user.sh's
  $MYSQL_PASSWORD does. The 0644 window exposes schema and logic, not a credential. My
  premise was wrong; recorded so the mode is not "hardened" on a false basis.

  Chasing that correction surfaced two more defects in MY brief:
  Ruling: license-init.sh must drop `set -e` and use the entrypoint's own helpers. The
  MariaDB entrypoint SOURCES *.sh in /docker-entrypoint-initdb.d rather than executing them
  -- which is why the sibling can call mysql_note and docker_process_sql without defining
  them -- so `set -e` does not scope to our script; it persists in the entrypoint's shell
  and any later non-zero anywhere in initialisation aborts the container.
  — Cost if wrong: a failing statement no longer halts our own script; the guard and the
  else branch report it instead, which is the sibling's behaviour.
  Ruling: the licence password travels as a docker secret and arrives as
  LICENSE_PASSWORD_FILE, not as an environment value. My brief had Task 6 passing it
  through the stack environment, which contradicts this project's ADR 0006 and the visible
  pattern at docker-stack-sas.yml:21-31 -- every credential here is an external secret and
  mysql receives MYSQL_PASSWORD_FILE, never MYSQL_PASSWORD. An environment value would be
  readable via `docker service inspect` and would sit in the rendered stack file.
  — Cost if wrong: one more secret to rotate, by the same mechanism as the other five.
  Task 6's scope GROWS accordingly: licensePassword template, license-password-{{
  SECRET_VERSION }} secret, secrets: declaration, mount on mysql, LICENSE_USER and
  LICENSE_PASSWORD_FILE on the mysql service. Its brief must be amended before dispatch.
  Fix round 2 at 4f52845: set -e removed with the reason in a comment, mysql_note /
  docker_process_sql adopted, LICENSE_PASSWORD read from LICENSE_PASSWORD_FILE behind a
  readability guard, else branch mirrors the sibling. 137/137 unchanged.
  Implementer flagged (not changed, correctly): the config entry still carries mode: 0755,
  now inert because the file is sourced rather than executed, and its sibling has no such
  override. Folded into Task 6 as step 5d.
  Task 6 brief AMENDED before dispatch with steps 5b/5c/5d: licensePassword template, the
  license-password-{{ SECRET_VERSION }} secret, its secrets: declaration, the mount on the
  mysql service, LICENSE_USER + LICENSE_PASSWORD_FILE on that service, and the mode removal.
  LICENSE_PASSWORD stays in action.py's env dict but ONLY so the secret template can render
  it to a file; it must not reach the stack template.
  Review: APPROVED. Amendments 1-3 all verified present; quoting, backtick escaping,
  DELIMITER placement, the partial-configuration guard and the three-grant surface all
  check out; procedure bodies byte-identical to the brief's.
  Ruling: fixed the Important log-ordering item myself rather than spending a dispatch
  cycle -- mysql_note fired before the guard, so an unlicensed first boot logged
  "Creating '' user..." then "You do not set LICENSE_USER...". Two-line move, bash -n and
  137/137 verified, committed at 8fad80d and labelled a controller edit in its message so
  the whole-branch review knows whose it is. The sibling has the same flaw; that is a
  reason to fix it there, not to copy it.
  — Cost if wrong: a log line moves. Reviewed content unchanged.
  PARKED FINDING, for the final report and an owner: `CREATE USER IF NOT EXISTS` no-ops if
  sas_license already exists, so rotating the licence secret on an already-initialised
  appliance leaves the database password stale while /etc/sas/mysql.password holds the new
  one. initdb.d only runs on an empty data directory, so this is only reachable via
  rotation -- but the watcher would then fail every seat read, and by design that is a GAP
  not an error, so it would fail silently. No task in this plan owns credential rotation.
Task 5: complete at 8fad80d.

Task 6: implemented at d7eef01, DONE_WITH_CONCERNS. 139/139 (137 + 2).
  DEVIATION, escalated, and the implementer was RIGHT: my brief's Step 4 said to add the
  environment values to sas_cli/lib/action.py:88. Verified myself -- that dict belongs to
  BackupAction and feeds only the `backup` command. InitInstanceAction.set_env is `pass`,
  and init supplies the playbook by flattening the whole config into
  init/playbooks/vars/main.yml (main.py:611). action.py was never on the install path.
  Ruling: accept the deviation as written. LICENSE_USER and LICENSE_PASSWORD are set
  explicitly in env_dict rather than left to auto-flatten, because the config key is
  license_user_password and would flatten to LICENSE_USER_PASSWORD, which is neither name
  the templates read. LICENSE_SERVER_URL does flatten correctly on its own.
  — Cost if wrong: none found; the alternative was code that never executed.
  Note: env_dict already writes every password in the config to vars/main.yml, so the
  licence password is no new exposure there.
  Review: APPROVED, no Critical/Important. Reviewer verified the credential chain link by
  link (template -> copy loop -> docker_secret -> stack secrets: -> mysql secrets: ->
  LICENSE_PASSWORD_FILE path), confirmed no credential value in any environment, the port
  is long-form mode: host, group_add/socket mount on sas and console only, and
  getent_group['sas'][1] is the right index. Implementer again improved on the brief:
  SAS_GID's set_fact placed before the template COPY step (where Jinja renders) rather than
  merely before the stack deploy, which the brief said and which would have left SAS_GID
  undefined at render time.
Task 6: complete at d7eef01.

Task 4: implemented at a9a8a90, DONE_WITH_CONCERNS. Template substitution ok, YAML parses,
  139/139 unchanged. rsyslog program name SAS-LICENSE-WATCHER verified against
  syslog.openlog in lib/runner.py:83 -- matches.
  ESCALATION, right again: {{ MYSQL_DATABASE }} is referenced by watcher.conf.j2 but is not
  a playbook variable. Nothing writes it to vars/main.yml; verified sas_db_jWA3 is a literal
  in four places (docker-stack-sas.yml:120 MYSQL_DATABASE, :244 MYSQL_DB, :531 DB_NAME,
  sas.env:3 SAS_DB_NAME). The role would have failed at run time with an undefined variable.
  Ruling: add a named SAS_DATABASE_NAME constant in main.py and inject it into env_dict,
  with a comment naming the other four literals it must agree with. Leave the stack
  template's literals alone -- rewriting them to use the variable is behaviour-neutral but
  belongs in its own reviewed change, not a fix round.
  — Cost if wrong: a fifth place to change if the database is ever renamed, but the only one
  of the five that is a named constant rather than a bare string.
  Ruling: add `& stop` to the rsyslog rule. My brief omitted it; the sibling
  sas.update.watcher.conf has it. Without it the rule matches, writes our file, then falls
  through to the defaults, so every line is duplicated into /var/log/syslog -- for a daemon
  that logs every duty run, hourly, forever.
  — Cost if wrong: none; it is the sibling's own behaviour.
  Fix round 1 at 78de7bd: SAS_DATABASE_NAME constant + env_dict entry; `& stop` added.
  Substitution check now confirms `database = sas_db_jWA3` end to end. 139/139. Review
  dispatched.
  Housekeeping note: .superpowers/ shows as untracked in this worktree (it is not in this
  repo's .gitignore). Never use `git add -A` here; every task has used explicit paths. The
  workspace is deleted at the end of the run regardless.
  Review: APPROVED, no Critical/Important. One cosmetic Minor (comment cites the four
  literals by variable name rather than file:line -- arguably better, resists line drift).
  Controller verified both of the reviewer's ⚠️ items: SAS_DATABASE_NAME = "sas_db_jWA3"
  does match all four literals, and /etc/sas/rsyslog.d is created by
  create-directories-services (install.yml:87), which runs before install-license-watcher
  (install.yml:129).
Task 4: complete at 78de7bd.

Task 7: implemented at fb4f83b, DONE_WITH_CONCERNS. 139/139; migrate.yml passes a real
  `ansible-playbook --syntax-check` (rc 0).
  Implementer TESTED the symlink risk rather than assuming: `poetry build` errors outright
  trying to resolve it. Used a relative role path instead, verified by syntax-check. My
  brief's suggestion would have shipped a migrate playbook that failed on a customer machine.
  migrate had the same variable-flattening gap init had; LICENSE_USER / LICENSE_PASSWORD /
  MYSQL_DATABASE added explicitly.

  PARKED FINDING, load-bearing, needs an owner. Controller verified it directly.
  On an UPGRADED sas-cli appliance the licence database user is created by nothing.
  - Task 5's license-init.sh only runs from /docker-entrypoint-initdb.d, i.e. once, on an
    empty data directory. An existing container never re-runs it.
  - The sas repo's Yii migration m260914_120000 recreates the three procedures and contains
    no CREATE USER and no GRANT (verified by grep: zero matches).
  So the watcher installs, is enabled, and on activation fails every MySQL connection. Per
  the watcher's own design a failed seat read is a GAP, not an error -- so it fails SILENTLY,
  forever, with no telemetry and no alarm.
  My spec §6 said "Existing installs get the same through the migrate role". That is false
  for the user, and the implementer proved it rather than taking the spec's word.
  Also found: the sas repo's own provisioning script does create a licence user, but names
  it lcc_cli_user_u63Kxf (SAS_LICENSE_USER overridable), not sas_license, and grants it the
  OLD procedure set. That script is not used by sas-cli deployments at all, so the two
  worlds disagree on the user's name as well as its existence.
  Fixing it is a design decision spanning repos -- most likely an Ansible task that
  `docker exec`s into the mysql container and creates the user as root from the secret
  already mounted there, which would serve fresh and upgraded appliances alike and make
  license-init.sh redundant. NOT taken unilaterally; raised to the user.
  Review: APPROVED, no Critical/Important. Reviewer independently counted the relative
  path's directory levels (correct), matched all three variable names against their
  consumers, confirmed the credential/save ordering and the no-rotation guarantee, and
  found the gap comment placed where the next editor of migrate.yml will read it.
  Minor noted: ensure_license_credentials + save_config now run on every migrate, including
  a no-op one. Harmless under the idempotency guard; worth a line in the PR description.
Task 7: complete at fb4f83b.

Task 8 dispatched with an AMENDMENT: the brief's USAGE.md text said "if it reports that the
license server could not be reached, nothing was activated and no claim was consumed --
retrying is safe". True of exit 9, FALSE of TIMEOUT_OUTCOME_UNKNOWN. That is the same
contradiction Task 3's review caught in code; it must not reappear in the documentation.
Task 8: complete at 073a807. USAGE.md verified by the controller to distinguish both
  failure modes (unreachable = safe to retry; sas-cli timeout = outcome unknown, check
  status first).
  Ruling: no task-scoped review dispatched for Task 8. It is a docs-only transcription, the
  single risk in it (the retry contradiction) was the amendment I gave at dispatch, and I
  verified the result directly against the diff. The whole-branch review covers it.
  — Cost if wrong: a prose defect in USAGE.md reaches the final review instead of a task
  review, one stage later.

ALL 8 TASKS COMPLETE. 15 commits, 93d2c84..073a807. Suite 139 passed (97 at branch point).
Whole-branch review dispatched on opus, steered at cross-cutting issues only, with the five
known parked gaps listed as do-not-report.
