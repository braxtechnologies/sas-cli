## Commits
073a807 docs(licence): document the license command
fb4f83b feat(licence): install the watcher on upgraded appliances too
78de7bd fix(ls-job): supply MYSQL_DATABASE, and stop double-logging the watcher
a9a8a90 feat(licence): install the watcher, its config and its unit
d7eef01 feat(licence): publish the db port, mount the socket, carry the credentials
8fad80d fix(licence): don't announce a user we are about to decline to create
4f52845 fix(licence): the entrypoint sources this script, so behave like it's sourced
dd0cd9e fix(licence): register and clean up the license-init.sh docker config
67127a8 feat(licence): create the licence db user and its three procedures
f91d2f9 fix(licence): don't let a non-interactive prompt abort a succeeded init
31ffc94 feat(licence): offer activation at the end of init
4e769ac fix(licence): read config in license(), refuse activation with no domain
d61995e feat(licence): sas-cli license --action=activate|status
49c8105 fix(licence): a watcher timeout is not exit 9's safety guarantee
681e5e1 feat(licence): drive the watcher binary from sas-cli

## Stat
 .gitignore                                         |   3 +-
 USAGE.md                                           |  25 ++
 sas_cli/lib/license_watcher.py                     | 118 +++++++
 sas_cli/main.py                                    | 202 ++++++++++++
 .../resource/ansible/init/playbooks/install.yml    |   7 +
 .../playbooks/roles/docker-configs/tasks/main.yml  |   9 +
 .../docker-configs/templates/sas/license-init.sh   | 101 ++++++
 .../playbooks/roles/docker-secrets/tasks/main.yml  |   9 +
 .../roles/docker-secrets/templates/licensePassword |   1 +
 .../playbooks/roles/docker-stack/tasks/main.yml    |   9 +
 .../docker-stack/templates/docker-stack-sas.yml    |  27 ++
 .../roles/install-license-watcher/files/README.md  |  12 +
 .../files/sas-license-watcher.service              |  41 +++
 .../files/sas.license.watcher.conf                 |   2 +
 .../roles/install-license-watcher/tasks/main.yml   |  90 ++++++
 .../templates/watcher.conf.j2                      |  19 ++
 .../ansible/migrate/3.13.6/playbooks/migrate.yml   |  31 ++
 sas_cli/resource/sas-cli.conf                      |   1 +
 scripts/build.sh                                   |  10 +
 tests/test_activation.py                           | 340 +++++++++++++++++++++
 20 files changed, 1056 insertions(+), 1 deletion(-)

## Diff
diff --git a/.gitignore b/.gitignore
index 8bb7fc4..90cee42 100644
--- a/.gitignore
+++ b/.gitignore
@@ -1,10 +1,11 @@
 !.gitignore
 
 .idea
 tmp
 dist/*
 poetry.lock
 **/__pycache__
 .pytest_cache
 .venv
-docs/*
\ No newline at end of file
+docs/*
+sas_cli/resource/ansible/init/playbooks/roles/install-license-watcher/files/license-checker
\ No newline at end of file
diff --git a/USAGE.md b/USAGE.md
index 9a14554..eb455a0 100644
--- a/USAGE.md
+++ b/USAGE.md
@@ -193,20 +193,45 @@ Print version information for SAS, Python, Docker, and every enabled optional se
 **Usage**:
 
 ```console
 $ sas-cli version [OPTIONS]
 ```
 
 **Options**:
 
 * `--help`: Show this message and exit.
 
+## `sas-cli license`
+
+Activate this appliance against the license server, or report its state.
+
+**Usage**:
+
+```console
+$ sas-cli license --action=activate --code ABCD-1234-EFGH-5678-JKMC
+$ sas-cli license --action=activate --key-file /tmp/license.key
+$ sas-cli license --action=activate            # prompts, input hidden
+$ sas-cli license --action=status
+```
+
+**Options**:
+
+* `--action [activate|status]`: Activate this appliance's license, or show its current state.  [required]
+* `--code TEXT`: License code. Prompted for if neither `--code` nor `--key-file` is given.
+* `--key-file PATH`: Path to a `.key` license file on this host.
+* `--force`: Replace an existing activation, which re-binds the licence to this instance and ends the previous binding.
+* `--help`: Show this message and exit.
+
+The domain is taken from this appliance's configuration; it is never typed.
+
+Activation is performed by the license watcher, which holds this appliance's instance key. On failure, the outcome depends on how the connection failed. If the watcher reports that the license server could not be reached, nothing was activated and no claim was consumed — retrying is safe. If sas-cli's own timeout elapsed instead, the watcher was stopped mid-exchange and the outcome is unknown: the claim may or may not have been consumed. In that case, do not retry blindly. Run `sas-cli license --action=status` first to determine what actually happened.
+
 ## `sas-cli migrate` *(hidden)*
 
 Run migrations for SAS version. Hidden from `--help` because it is usually invoked automatically by `init` when an upgrade is detected. Pass `--external` to apply a migration folder delivered out-of-band by support.
 
 **Usage**:
 
 ```console
 $ sas-cli migrate [OPTIONS]
 ```
 
diff --git a/sas_cli/lib/license_watcher.py b/sas_cli/lib/license_watcher.py
new file mode 100644
index 0000000..8451e59
--- /dev/null
+++ b/sas_cli/lib/license_watcher.py
@@ -0,0 +1,118 @@
+"""Drive the licence watcher binary.
+
+sas-cli never speaks CH-3 (see the design doc §2): redeeming a claim needs the
+instance private key, the watcher holds it for the life of the appliance, and a
+second component that could mint an instance identity is a second component that
+could leak one. So this module builds an argument list, runs one child process,
+and turns its exit code into something an operator can act on.
+"""
+import subprocess
+from dataclasses import dataclass
+
+WATCHER_BINARY = "/usr/local/bin/license-checker"
+
+# Seconds. Activation is one HTTPS request with the watcher's own retries around
+# it; a minute is generous. Without a timeout a wedged network turns `sas-cli
+# init` into a process that never returns and cannot be explained.
+TIMEOUT_SECONDS = 60
+
+# A sas-cli-side signal, not one of the watcher's own exit codes (see the
+# CH-3 contract: 0/1/2/5/6/7/8/9). A `subprocess.run(timeout=...)` expiry
+# kills the watcher wherever it had gotten to in its own exchange with the
+# licence server -- unlike exit 9, it does NOT mean the claim was never sent.
+# It must never be treated as, or reported as, exit 9's "safe to retry".
+TIMEOUT_OUTCOME_UNKNOWN = -1
+
+
+class WatcherNotInstalled(Exception):
+    """The binary is absent. The deployment role did not run, or ran wrong."""
+
+
+@dataclass(frozen=True)
+class WatcherResult:
+    exit_code: int
+    stdout: str
+    stderr: str
+
+    @property
+    def ok(self) -> bool:
+        return self.exit_code == 0
+
+
+def run_watcher(args: list[str], binary: str = WATCHER_BINARY) -> WatcherResult:
+    try:
+        completed = subprocess.run(
+            [binary, *args],
+            capture_output=True,
+            text=True,
+            timeout=TIMEOUT_SECONDS,
+            check=False,
+        )
+    except OSError as exc:
+        # Covers a missing binary (FileNotFoundError) and one that exists but
+        # cannot be run (PermissionError, and friends) -- both mean the
+        # deployment role did not run, or ran wrong, and neither is an exit
+        # code the caller can interpret.
+        raise WatcherNotInstalled(
+            f"{binary} is not installed or not runnable on this appliance: {exc}"
+        ) from exc
+    except subprocess.TimeoutExpired:
+        return WatcherResult(
+            TIMEOUT_OUTCOME_UNKNOWN, "",
+            f"{binary} did not answer within {TIMEOUT_SECONDS}s"
+        )
+
+    return WatcherResult(completed.returncode, completed.stdout, completed.stderr)
+
+
+def activate(claim: str, domain: str, force: bool = False,
+             binary: str = WATCHER_BINARY) -> WatcherResult:
+    args = ["activate", claim, domain]
+    if force:
+        args.append("--force")
+    return run_watcher(args, binary=binary)
+
+
+def status(binary: str = WATCHER_BINARY) -> WatcherResult:
+    return run_watcher(["status"], binary=binary)
+
+
+# The watcher's documented exit codes (sas-license-watcher main.py @ 3dc1b8b).
+# Severity picks the notifier method; the message says what to do next, because
+# an exit code an operator cannot act on is a number on a screen.
+_CODES: dict[int, tuple[str, str]] = {
+    0: ("info", "License activated."),
+    1: ("error", "The watcher has no usable configuration at /etc/sas/watcher.conf. "
+                 "This appliance was not fully deployed; re-run the installation."),
+    2: ("error", "sas-cli invoked the watcher incorrectly. This is a defect in sas-cli."),
+    5: ("warning", "This appliance is already activated. Re-activating replaces the "
+                   "existing binding; pass --force if that is what you want."),
+    6: ("error", "The first entitlement token was refused. This is a trust-anchor or "
+                 "clock problem on this appliance, not a problem with the license."),
+    7: ("error", "The license claim cannot be used by this appliance."),
+    8: ("error", "The license server refused this activation."),
+    9: ("error", "The license server could not be reached. Nothing was activated and "
+                 "no claim was consumed, so it is safe to try again."),
+    TIMEOUT_OUTCOME_UNKNOWN: (
+        "error",
+        "sas-cli's own timeout elapsed while waiting for the watcher. The outcome is "
+        "unknown -- the claim may or may not already have been consumed by the license "
+        "server. Do not retry blindly; run `sas-cli license --action=status` to find "
+        "out what happened before doing anything else.",
+    ),
+}
+
+
+def describe(result: WatcherResult) -> tuple[str, str]:
+    severity, message = _CODES.get(
+        result.exit_code,
+        ("error", f"The watcher exited with an unrecognised code {result.exit_code}. "
+                  f"This sas-cli is likely older than the watcher installed here."),
+    )
+    # The watcher's own stderr carries the facts a support ticket is answered
+    # from -- the machine code and the request_id on exit 8, the claim's specific
+    # complaint on 7. Summarising them away loses the only identifying detail.
+    detail = result.stderr.strip()
+    if detail and not result.ok:
+        message = f"{message}\n{detail}"
+    return severity, message
diff --git a/sas_cli/main.py b/sas_cli/main.py
index 88d2850..a9bcc1a 100644
--- a/sas_cli/main.py
+++ b/sas_cli/main.py
@@ -55,20 +55,21 @@ from sas_cli.lib.action import (
     DnsCryptUninstallAction,
     NtpUninstallAction,
     KamailioUninstallAction
 )
 from sas_cli.lib.ansible_cli import PlaybookRunner
 from sas_cli.lib.archive import UnsafeArchiveError, safe_extractall
 from sas_cli.lib.docker_cli import Docker, get_registry_password
 from sas_cli.lib.sas_information import (license_table, startup_table)
 from sas_cli.lib.notifier import Notifier
 from sas_cli.lib.portainer import Portainer
+from sas_cli.lib import license_watcher
 
 notifier = Notifier()
 
 os.environ["_TYPER_STANDARD_TRACEBACK"] = "1"
 
 sas = typer.Typer(help="The SAS Management CLI", add_completion=False, pretty_exceptions_show_locals=False,
                   pretty_exceptions_enable=False)
 console = Console()
 config = configparser.ConfigParser()
 
@@ -111,20 +112,25 @@ LICENSED_SERVICES = frozenset({
 })
 
 
 class SslAction(str, Enum):
     request = "request"
     renew = "renew"
     status = "status"
     generate = "generate"
 
 
+class LicenseAction(str, Enum):
+    activate = "activate"
+    status = "status"
+
+
 def verification_for_an_upgrade():
     config.read(APP_DIR + "/resource/sas-cli.conf")
     sas_cli_version = config["General"]["sas_version"]
     config.read(MAIN_CONFIG_FILE)
     installed_version = config["General"]["sas_version"]
 
     if parse(installed_version) < parse(sas_cli_version):
         notifier.info(
             _("The new version of the SAS update v. {sas_cli_version} is available for your system. "
               "Please run the 'migrate' command to apply it.")
@@ -137,20 +143,24 @@ def get_public_registry_project() -> str:
     return config.get(
         "Docker-Registry",
         "registry_project_public",
         fallback=DEFAULT_PUBLIC_REGISTRY_PROJECT,
     )
 
 
 def is_licensed() -> bool:
     """True when this instance was deployed with a Subscription Key.
 
+    NOT product entitlement, despite the name. This is about the Docker registry
+    and which image project this appliance may pull from. Product licensing lives
+    in the license watcher and is reached through `sas-cli license`.
+
     The stored registry user is the marker: `init` only writes it when a key was
     supplied, and it is what grants access to the private image project.
     """
     return config.get("Docker-Registry", "registry_user", fallback="") != ""
 
 
 def get_main_config(default_config_path) -> str | Path:
     path = Path(SAS_CONFIG)
 
     if path.is_file() and path:
@@ -294,20 +304,121 @@ def get_public_ip(domain_name) -> str:
         resolver_result = dns.resolver.resolve(domain_name)
         for ip in resolver_result:
             public_ip = ip.to_text()
             break
     except (dns.resolver.LifetimeTimeout, DNSException):
         pass
 
     return public_ip
 
 
+LICENSE_DB_USER = "sas_license"
+
+# The appliance's database name. Hardcoded here because there is no single
+# source for it: docker-stack-sas.yml carries the same literal three times
+# (MYSQL_DATABASE, MYSQL_DB, DB_NAME) and sas.env a fourth (SAS_DB_NAME).
+# Those four and this one must agree; changing the database name means
+# changing all five.
+SAS_DATABASE_NAME = "sas_db_jWA3"
+
+
+def ensure_license_credentials() -> None:
+    """Generate the licence database password once, and never rotate it.
+
+    Rotating on a re-run would leave /etc/sas/mysql.password and the database
+    user disagreeing, and the watcher reading no seats at all — which the design
+    turns into a gap rather than a zero, so it would fail quietly.
+    """
+    if not config.has_section("Password"):
+        config.add_section("Password")
+    if not config.get("Password", "license_user_password", fallback=""):
+        # is_strong=False deliberately: this value is interpolated into
+        # `IDENTIFIED BY '...'` in license-init.sh, and the strong alphabet adds
+        # `#`, `@` and `-`. None of those break single-quoted SQL today, but the
+        # moment anyone adds a quote to that alphabet this becomes an injection
+        # into the appliance's own database bootstrap. Alphanumeric, 24
+        # characters, ~143 bits — there is nothing to buy here.
+        config["Password"]["license_user_password"] = get_random_password(24)
+
+
+def resolve_claim(code: str | None, key_file: str | None) -> str:
+    """The claim, from a flag or a prompt. Never stored, never logged.
+
+    One value goes to the watcher whichever form it arrived in: the watcher's
+    `activate` takes a code or a path in the same positional slot and tells them
+    apart by shape (a compact JWS is a key file, anything else is a code).
+    """
+    if code and key_file:
+        raise typer.BadParameter(
+            _("Use either --code or --key-file, not both.")
+        )
+    if code:
+        return code
+    if key_file:
+        return key_file
+    return typer.prompt(
+        _("SAS License code or path to a .key file"),
+        hide_input=True,
+    )
+
+
+def activate_during_init(domain: str) -> None:
+    """Offer activation at the end of `init`. Never fails the install.
+
+    Activation is a call to a third party across a network. An install that
+    half-fails on it leaves an appliance in a state nobody can describe, whereas
+    one that completes and asks for a second command is ordinary operations.
+    """
+    # init has already succeeded by this point: there is nothing left to abort.
+    # On an unattended install (stdin closed or redirected from /dev/null, the
+    # normal case for provisioning automation) typer.prompt turns EOF/^C into
+    # typer.Abort. Letting that propagate would skip the success message, the
+    # reboot confirmation and the reboot itself for a deployment that fully
+    # succeeded — worse than just treating a non-interactive run as "no
+    # licence supplied". The reboot confirmation right after this call gives
+    # an interactive operator their own chance to decline anyway.
+    try:
+        claim = typer.prompt(
+            _("SAS License code or .key path (empty = activate later)"),
+            default="",
+            show_default=False,
+            hide_input=True,
+        )
+    except (typer.Abort, EOFError):
+        claim = ""
+
+    if claim == "":
+        notifier.info(
+            _("No license supplied. Activate later with: "
+              "sas-cli license --action=activate")
+        )
+        return
+
+    try:
+        result = license_watcher.activate(claim, domain)
+    except license_watcher.WatcherNotInstalled as exc:
+        notifier.error(
+            _("The license watcher is not installed ({detail}); nothing was activated.")
+            .format(detail=exc)
+        )
+        return
+
+    if result.stdout:
+        console.print(result.stdout, markup=False, highlight=False)
+
+    severity, message = license_watcher.describe(result)
+    getattr(notifier, severity)(message)
+
+    if not result.ok:
+        notifier.warning(_("The installation itself succeeded."))
+
+
 @sas.command()
 def init():
     """
     SAS Initialization.
     """
     console.print(startup_table)
     console.print(license_table)
 
     config.read(MAIN_CONFIG_FILE)
 
@@ -487,38 +598,48 @@ def init():
 
     if not config.has_section("Password"):
         config.add_section("Password")
 
     config["Password"]["registry_password"] = sas_registry_password
     config["Password"]["ldap_password"] = get_random_password(24)
     config["Password"]["password"] = sas_admin_password
     config["Password"]["mysql_root_password"] = get_random_password(24)
     config["Password"]["sas_instance_encryption_key"] = get_random_password(24)
     config["Password"]["mysql_user_password"] = get_random_password(24)
+    ensure_license_credentials()
 
     try:
         config.add_section('Additional')
     except configparser.DuplicateSectionError:
         pass
 
     config.set('Additional', 'secret_version', config["General"]["sas_version"])
 
     if not os.path.exists("/etc/sas/"):
         os.mkdir("/etc/sas/")
 
     save_config(MAIN_CONFIG_FILE)
 
     env_dict = {
         name.upper(): value
         for section_name in config.sections()
         for name, value in config.items(section_name)
     }
+    # Renamed rather than left to auto-flatten: config stores this under
+    # `license_user_password` (see ensure_license_credentials's docstring for
+    # why), which would flatten to LICENSE_USER_PASSWORD -- not the LICENSE_USER
+    # / LICENSE_PASSWORD names the docker-secrets and docker-stack templates
+    # read. LICENSE_SERVER_URL needs no such entry: it flattens automatically
+    # from config['General']['license_server_url'].
+    env_dict["LICENSE_USER"] = LICENSE_DB_USER
+    env_dict["MYSQL_DATABASE"] = SAS_DATABASE_NAME
+    env_dict["LICENSE_PASSWORD"] = config["Password"]["license_user_password"]
     with open(f"{MAIN_FOLDER}/init/playbooks/vars/main.yml", "w") as env_file:
         yaml.safe_dump(
             env_dict,
             env_file,
             default_flow_style=False,
             allow_unicode=True,
             sort_keys=False,
         )
 
     action = InitInstanceAction(MAIN_FOLDER)
@@ -530,20 +651,22 @@ def init():
 
     # if the public IP was changed
     public_ip = get_public_ip(sas_domain_name)
     if sas_domain_ip != public_ip:
         config["Network"]["public_ip"] = public_ip
 
     save_config(MAIN_CONFIG_FILE)
     save_config(SAS_CONFIG)
 
     if is_success:
+        activate_during_init(config["General"]["domain"])
+
         notifier.success(
             _("You are almost ready to go. We need to reboot your server now. "
               "After reboot please go to 'https://{sas_domain_name}/' and continue setup your SAS "
               "instance with your Device, Applications and OS.")
             .format(sas_domain_name=sas_domain_name)
         )
 
         typer.confirm(
             _("Are you sure you want to reboot your system in 1 min?"), abort=True
         )
@@ -1123,20 +1246,82 @@ def ssl(
             action = GenerateSelfSignedAction(MAIN_FOLDER)
             action.set_env(config)
             is_success = runner.run(action)
 
     if is_success:
         notifier.info(_("Success"))
     else:
         notifier.error(_("Error"))
 
 
+@sas.command()
+def license(
+        action: Annotated[
+            LicenseAction,
+            typer.Option(
+                case_sensitive=False,
+                help=_("Activate this appliance's license, or show its current state."),
+            ),
+        ],
+        code: Annotated[
+            str | None,
+            typer.Option(help=_("License code. Prompted for if neither option is given.")),
+        ] = None,
+        key_file: Annotated[
+            str | None,
+            typer.Option(help=_("Path to a .key license file on this host.")),
+        ] = None,
+        force: Annotated[
+            bool,
+            typer.Option(help=_("Replace an existing activation.")),
+        ] = False,
+):
+    """
+    Activate this appliance against the license server, or report its state.
+
+    Activation is performed by the license watcher, which holds this instance's
+    key; sas-cli collects the claim and reports the outcome. The domain is taken
+    from this appliance's configuration and is never typed.
+    """
+    verification_for_an_upgrade()
+    config.read(MAIN_CONFIG_FILE)
+
+    try:
+        match action:
+            case LicenseAction.status:
+                result = license_watcher.status()
+            case _:
+                domain = config["General"].get("domain", "")
+                if not domain:
+                    notifier.error(
+                        _("This appliance has no configured domain. Run "
+                          "'sas-cli init' first, then activate.")
+                    )
+                    return
+                claim = resolve_claim(code, key_file)
+                result = license_watcher.activate(
+                    claim, domain, force=force
+                )
+    except license_watcher.WatcherNotInstalled as exc:
+        notifier.error(
+            _("The license watcher is not installed on this appliance ({detail}).")
+            .format(detail=exc)
+        )
+        return
+
+    if result.stdout:
+        console.print(result.stdout, markup=False, highlight=False)
+
+    severity, message = license_watcher.describe(result)
+    getattr(notifier, severity)(message)
+
+
 @sas.command()
 def password(
         name: Annotated[str, typer.Argument(help=_("Your SAS Admin User Name"))],
         password: Annotated[
             str, typer.Option(prompt=True, confirmation_prompt=True, hide_input=True)
         ],
 ):
     """
     The "change password" feature provides users with the ability to update
     their existing passwords easily and securely.
@@ -1510,20 +1695,28 @@ def migrate(
                         f"{MAIN_FOLDER}/migrate/{path.name}",
                         f"{MAIN_FOLDER}/migrate/{new_version}"
                     )
         except KeyError:
             notifier.error(_("Can't read configuration file for the new migration"))
         except OSError:
             notifier.error(_("Can't move migration files to {folder}/migrate/").format(folder=MAIN_FOLDER))
 
     config.read(MAIN_CONFIG_FILE)
 
+    # Existing appliances never run `init` again, so this is the only place
+    # that ever generates the licence watcher's DB credentials for them.
+    # ensure_license_credentials() is idempotent (generates once, never
+    # rotates), so this is safe to call on every migrate run, not only the one
+    # that happens to install the watcher role.
+    ensure_license_credentials()
+    save_config(MAIN_CONFIG_FILE)
+
     sas_version = config["General"]["sas_version"]
 
     available_migrations = os.listdir(f"{MAIN_FOLDER}/migrate/")
 
     available_migrations.sort()
 
     available_migrations = [
         folder for folder in available_migrations
         if re.match(r'^\d+(\.\d+)+$', folder) and parse(folder) > parse(sas_version)
     ]
@@ -1539,20 +1732,29 @@ def migrate(
     )
 
     playbook_vars = {
         "MAIN_CONFIG_FILE": MAIN_CONFIG_FILE,
         "MAIN_FOLDER": MAIN_FOLDER,
         "SECRET_VERSION": secret_version
     }
     for section_name in config.sections():
         for name, value in config.items(section_name):
             playbook_vars[name.upper()] = value
+    # Same rename `init` applies (see ensure_license_credentials and its call
+    # in `init`): config stores this under `license_user_password`, which the
+    # loop above flattens to LICENSE_USER_PASSWORD -- not the LICENSE_USER /
+    # LICENSE_PASSWORD names the install-license-watcher role's template
+    # reads. LICENSE_SERVER_URL needs no such entry: it flattens automatically
+    # from config['General']['license_server_url'].
+    playbook_vars["LICENSE_USER"] = LICENSE_DB_USER
+    playbook_vars["MYSQL_DATABASE"] = SAS_DATABASE_NAME
+    playbook_vars["LICENSE_PASSWORD"] = config["Password"]["license_user_password"]
 
     for migration in available_migrations:
         action = RunMigrationAction(MAIN_FOLDER)
         action.set_base_dir(f"{MAIN_FOLDER}/migrate/{migration}/playbooks")
 
         old_config = configparser.ConfigParser()
         old_config.read(f"{MAIN_FOLDER}/migrate/{migration}/sas-cli.conf")
 
         for section_name in old_config.sections():
             for name, value in old_config.items(section_name):
diff --git a/sas_cli/resource/ansible/init/playbooks/install.yml b/sas_cli/resource/ansible/init/playbooks/install.yml
index 09bef1b..c64f2c7 100644
--- a/sas_cli/resource/ansible/init/playbooks/install.yml
+++ b/sas_cli/resource/ansible/init/playbooks/install.yml
@@ -114,20 +114,27 @@
   roles:
     - generate-ssl
 
 - name: Deploy Stacks
   hosts: local
   vars_files:
     - vars/main.yml
   roles:
     - docker-stack
 
+- name: Install the license watcher
+  hosts: local
+  vars_files:
+    - vars/main.yml
+  roles:
+    - install-license-watcher
+
 - name: LetsEncrypt Certificates
   hosts: local
   vars_files:
     - vars/main.yml
   roles:
     - letsencrypt-init
 
 - name: Validate deployment
   hosts: local
   vars_files:
diff --git a/sas_cli/resource/ansible/init/playbooks/roles/docker-configs/tasks/main.yml b/sas_cli/resource/ansible/init/playbooks/roles/docker-configs/tasks/main.yml
index 8e8a09b..efd906d 100644
--- a/sas_cli/resource/ansible/init/playbooks/roles/docker-configs/tasks/main.yml
+++ b/sas_cli/resource/ansible/init/playbooks/roles/docker-configs/tasks/main.yml
@@ -18,20 +18,21 @@
     owner: sas
     group: sas
     mode: '0644'
   loop:
     - sas/mysql.cnf
     - sas/new-backup-user.sh
     - haproxy/haproxy.cfg
     - sas/sas.environment
     - rabbitmq/preset.json
     - logs/filebeat.yml
+    - sas/license-init.sh
 
 - name: List existing Docker configs
   ansible.builtin.shell: "docker config ls --format {% raw %}'{{.Name}}'{% endraw %}"
   register: existing_configs
   changed_when: false
 
 - name: Create config for SAS Mysql
   community.docker.docker_config:
     name: "mysql-sas.cnf-{{ SAS_VERSION }}"
     data_src: /opt/sas/deploy/sas/mysql.cnf
@@ -45,20 +46,27 @@
     state: present
   when: "'filebeat.xml-' + SAS_VERSION not in existing_configs.stdout_lines"
 
 - name: Create config for SAS - new-backup-user.sh
   community.docker.docker_config:
     name: "new-backup-user.sh-{{ SAS_VERSION }}"
     data_src: /opt/sas/deploy/sas/new-backup-user.sh
     state: present
   when: "'new-backup-user.sh-' + SAS_VERSION not in existing_configs.stdout_lines"
 
+- name: Create config for SAS - license-init.sh
+  community.docker.docker_config:
+    name: "license-init.sh-{{ SAS_VERSION }}"
+    data_src: /opt/sas/deploy/sas/license-init.sh
+    state: present
+  when: "'license-init.sh-' + SAS_VERSION not in existing_configs.stdout_lines"
+
 - name: Create config for HAProxy - haproxy.cfg
   community.docker.docker_config:
     name: "haproxy.cfg-{{ SAS_VERSION }}"
     data_src: /opt/sas/deploy/haproxy/haproxy.cfg
     state: present
   when: "'haproxy.cfg-' + SAS_VERSION not in existing_configs.stdout_lines"
 
 - name: Create SAS environment config for initial deployment
   community.docker.docker_config:
     name: "sas.environment-{{ SAS_VERSION }}"
@@ -69,20 +77,21 @@
 - name: Remove temporary config files
   ansible.builtin.file:
     path: "/opt/sas/deploy/{{ item }}"
     state: absent
   loop:
     - sas/mysql.cnf
     - sas/new-backup-user.sh
     - haproxy/haproxy.cfg
     - sas/sas.environment
     - logs/filebeat.yml
+    - sas/license-init.sh
 
 - name: Remove tmp directories
   file:
     path: "/opt/sas/deploy/{{ item }}"
     state: absent
   loop:
     - sas
     - haproxy
     - rabbitmq
     - logs
diff --git a/sas_cli/resource/ansible/init/playbooks/roles/docker-configs/templates/sas/license-init.sh b/sas_cli/resource/ansible/init/playbooks/roles/docker-configs/templates/sas/license-init.sh
new file mode 100755
index 0000000..d443236
--- /dev/null
+++ b/sas_cli/resource/ansible/init/playbooks/roles/docker-configs/templates/sas/license-init.sh
@@ -0,0 +1,101 @@
+#!/bin/bash
+# Creates the licence database user and the three procedures the licence watcher
+# calls. Runs once, at first container start, from /docker-entrypoint-initdb.d.
+#
+# An installed appliance gets the same procedures from the sas repository's Yii
+# migration m260914_120000. Both paths must produce the same definitions; each
+# DROPs before CREATEing so the later one simply wins.
+#
+# The user gets EXECUTE on exactly these three procedures and no table
+# privileges at all. That is what makes the watcher's "no own SQL" rule
+# structural rather than a convention it could quietly break.
+#
+# The mariadb entrypoint SOURCES this file (like its sibling new-backup-user.sh)
+# rather than executing it -- hence no `set -e` here, which would otherwise leak
+# into the entrypoint's own shell and abort the rest of initialisation on any
+# later unrelated non-zero return, and hence mysql_note/docker_process_sql,
+# which are entrypoint functions this file does not define.
+
+if [ -n "$LICENSE_PASSWORD_FILE" ] && [ -r "$LICENSE_PASSWORD_FILE" ]; then
+  LICENSE_PASSWORD="$(cat "$LICENSE_PASSWORD_FILE")"
+fi
+
+if [ -n "$LICENSE_USER" ] && [ -n "$LICENSE_PASSWORD" ] && [ -n "$MYSQL_DATABASE" ]; then
+  mysql_note "Creating '$LICENSE_USER' user..."
+  docker_process_sql --database="$MYSQL_DATABASE" <<SQL
+CREATE USER IF NOT EXISTS '${LICENSE_USER}'@'%' IDENTIFIED BY '${LICENSE_PASSWORD}';
+
+DROP PROCEDURE IF EXISTS get_usage_snapshot;
+DROP PROCEDURE IF EXISTS update_license;
+DROP PROCEDURE IF EXISTS set_license_identity;
+
+DELIMITER dddd
+
+CREATE PROCEDURE get_usage_snapshot(IN p_window_days INT)
+BEGIN
+    SELECT
+        COUNT(*) AS enrolled,
+        COALESCE(SUM(\`lastSyncDate\` >  DATE_SUB(NOW(), INTERVAL p_window_days DAY)), 0) AS active_in_window,
+        COALESCE(SUM(\`lastSyncDate\` <= DATE_SUB(NOW(), INTERVAL p_window_days DAY)), 0) AS idle
+    FROM ${SAS_DB_PREFIX}account
+    WHERE \`lastSyncDate\` IS NOT NULL
+    AND \`deviceUid\` != ''
+    AND \`status\` != 0;
+END dddd
+
+CREATE PROCEDURE set_license_identity(IN p_licenseId VARCHAR(255))
+BEGIN
+    DELETE FROM ${SAS_DB_PREFIX}eav_settings WHERE entity = 19 AND attribute = 'licenseId';
+    INSERT INTO ${SAS_DB_PREFIX}eav_settings (entity, attribute, value) VALUES
+        (19, 'licenseId', p_licenseId);
+END dddd
+
+CREATE PROCEDURE update_license(
+    IN p_licenseExpirationDate VARCHAR(255),
+    IN p_licenseAccounts VARCHAR(255),
+    IN p_licenseStatus VARCHAR(255),
+    IN p_licenseLabel VARCHAR(255),
+    IN p_licenseSupport VARCHAR(255),
+    IN p_licenseSupportEndDate VARCHAR(255)
+)
+BEGIN
+    DELETE FROM ${SAS_DB_PREFIX}eav_settings WHERE entity = 19 AND attribute IN
+        ('licenseExpirationDate','licenseAccounts','licenseStatus','licenseLabel',
+         'licenseLastValidationDate','licenseSupport','licenseSupportEndDate');
+
+    INSERT INTO ${SAS_DB_PREFIX}eav_settings (entity, attribute, value) VALUES
+        (19, 'licenseStatus', p_licenseStatus),
+        (19, 'licenseLastValidationDate', NOW()),
+        (19, 'licenseLabel', p_licenseLabel);
+
+    IF p_licenseExpirationDate <> 'NULL' THEN
+        INSERT INTO ${SAS_DB_PREFIX}eav_settings (entity, attribute, value) VALUES
+            (19, 'licenseExpirationDate', p_licenseExpirationDate);
+    END IF;
+
+    IF p_licenseAccounts <> 'NULL' THEN
+        INSERT INTO ${SAS_DB_PREFIX}eav_settings (entity, attribute, value) VALUES
+            (19, 'licenseAccounts', p_licenseAccounts);
+    END IF;
+
+    IF p_licenseSupportEndDate <> 'NULL' THEN
+        INSERT INTO ${SAS_DB_PREFIX}eav_settings (entity, attribute, value) VALUES
+            (19, 'licenseSupportEndDate', p_licenseSupportEndDate);
+    END IF;
+
+    IF p_licenseSupport <> 'NULL' THEN
+        INSERT INTO ${SAS_DB_PREFIX}eav_settings (entity, attribute, value) VALUES
+            (19, 'licenseSupport', p_licenseSupport);
+    END IF;
+END dddd
+
+DELIMITER ;
+
+GRANT EXECUTE ON PROCEDURE \`${MYSQL_DATABASE}\`.get_usage_snapshot TO '${LICENSE_USER}'@'%';
+GRANT EXECUTE ON PROCEDURE \`${MYSQL_DATABASE}\`.update_license TO '${LICENSE_USER}'@'%';
+GRANT EXECUTE ON PROCEDURE \`${MYSQL_DATABASE}\`.set_license_identity TO '${LICENSE_USER}'@'%';
+FLUSH PRIVILEGES;
+SQL
+else
+  mysql_note "You do not set LICENSE_USER and LICENSE_PASSWORD_FILE for your deployment."
+fi
diff --git a/sas_cli/resource/ansible/init/playbooks/roles/docker-secrets/tasks/main.yml b/sas_cli/resource/ansible/init/playbooks/roles/docker-secrets/tasks/main.yml
index 722040e..c5b6c54 100644
--- a/sas_cli/resource/ansible/init/playbooks/roles/docker-secrets/tasks/main.yml
+++ b/sas_cli/resource/ansible/init/playbooks/roles/docker-secrets/tasks/main.yml
@@ -5,20 +5,21 @@
     owner: sas
     group: sas
     mode: '0644'
   loop:
     - rootPassword
     - masterPassword
     - ldapPassword
     - sasEncryptionKey
     - userPassword
     - clusterPassword
+    - licensePassword
   no_log: "{{ not sas_debug_mode | default(false) }}"
 
 - name: List existing Docker secrets
   ansible.builtin.shell: "docker secret ls --format {% raw %}'{{.Name}}'{% endraw %}"
   register: existing_secrets
   changed_when: false
 
 - name: Create Global Admin Secret
   community.docker.docker_secret:
     name: "secure-admin-password-{{ SECRET_VERSION }}"
@@ -26,20 +27,27 @@
     state: present
   when: "'secure-admin-password-' + SECRET_VERSION not in existing_secrets.stdout_lines"
 
 - name: Create Global Mysql User Secret
   community.docker.docker_secret:
     name: "user-password-{{ SECRET_VERSION }}"
     data_src: /opt/sas/deploy/userPassword
     state: present
   when: "'user-password-' + SECRET_VERSION not in existing_secrets.stdout_lines"
 
+- name: Create Licence Database Secret
+  community.docker.docker_secret:
+    name: "license-password-{{ SECRET_VERSION }}"
+    data_src: /opt/sas/deploy/licensePassword
+    state: present
+  when: "'license-password-' + SECRET_VERSION not in existing_secrets.stdout_lines"
+
 - name: Create SAS Encryption Secret
   community.docker.docker_secret:
     name: "sas-encryption-password-{{ SECRET_VERSION }}"
     data_src: /opt/sas/deploy/sasEncryptionKey
     state: present
   when: "'sas-encryption-password-' + SECRET_VERSION not in existing_secrets.stdout_lines"
 
 - name: Create Ldap Admin Secret
   community.docker.docker_secret:
     name: "ldap-password-{{ SECRET_VERSION }}"
@@ -65,10 +73,11 @@
   ansible.builtin.file:
     path: "/opt/sas/deploy/{{ item }}"
     state: absent
   loop:
     - rootPassword
     - masterPassword
     - ldapPassword
     - sasEncryptionKey
     - userPassword
     - clusterPassword
+    - licensePassword
diff --git a/sas_cli/resource/ansible/init/playbooks/roles/docker-secrets/templates/licensePassword b/sas_cli/resource/ansible/init/playbooks/roles/docker-secrets/templates/licensePassword
new file mode 100644
index 0000000..050bb27
--- /dev/null
+++ b/sas_cli/resource/ansible/init/playbooks/roles/docker-secrets/templates/licensePassword
@@ -0,0 +1 @@
+{{ LICENSE_PASSWORD }}
\ No newline at end of file
diff --git a/sas_cli/resource/ansible/init/playbooks/roles/docker-stack/tasks/main.yml b/sas_cli/resource/ansible/init/playbooks/roles/docker-stack/tasks/main.yml
index 04f69e7..83f58e6 100644
--- a/sas_cli/resource/ansible/init/playbooks/roles/docker-stack/tasks/main.yml
+++ b/sas_cli/resource/ansible/init/playbooks/roles/docker-stack/tasks/main.yml
@@ -1,10 +1,19 @@
+- name: Read the sas group id
+  ansible.builtin.getent:
+    database: group
+    key: sas
+
+- name: Expose the sas group id to the stack template
+  ansible.builtin.set_fact:
+    SAS_GID: "{{ getent_group['sas'][1] }}"
+
 - name: Copy templates to tmp folder
   ansible.builtin.template:
     src: "{{ item }}"
     dest: "/opt/sas/deploy/{{ item }}"
     owner: sas
     group: sas
     mode: '0644'
   loop:
     - docker-stack-logs.yml
     - docker-stack-proxy.yml
diff --git a/sas_cli/resource/ansible/init/playbooks/roles/docker-stack/templates/docker-stack-sas.yml b/sas_cli/resource/ansible/init/playbooks/roles/docker-stack/templates/docker-stack-sas.yml
index 667793c..aa53752 100755
--- a/sas_cli/resource/ansible/init/playbooks/roles/docker-stack/templates/docker-stack-sas.yml
+++ b/sas_cli/resource/ansible/init/playbooks/roles/docker-stack/templates/docker-stack-sas.yml
@@ -6,36 +6,40 @@ networks:
     attachable: true
 
 volumes:
   coredumps_vol:
 
 configs:
   mysql-sas.cnf-{{ SAS_VERSION }}:
     external: true
   new-backup-user.sh-{{ SAS_VERSION }}:
     external: true
+  license-init.sh-{{ SAS_VERSION }}:
+    external: true
   sas.environment-{{ SAS_VERSION }}:
     external: true
 
 secrets:
   root-password-{{ SECRET_VERSION }}:
     external: true
   user-password-{{ SECRET_VERSION }}:
     external: true
   secure-admin-password-{{ SECRET_VERSION }}:
     external: true
   ldap-password-{{ SECRET_VERSION }}:
     external: true
   sas-encryption-password-{{ SECRET_VERSION }}:
     external: true
   master-password-{{ SECRET_VERSION }}:
     external: true
+  license-password-{{ SECRET_VERSION }}:
+    external: true
 
 services:
   storage:
     image: {{ REGISTRY_DOMAIN }}/{{ REGISTRY_PROJECT }}/storage:{{ SAS_STORAGE_VERSION }}
     networks:
       - secure-admin-network
     environment:
       SAS_DOMAIN: {{ DOMAIN }}
     volumes:
       - type: bind
@@ -84,33 +88,46 @@ services:
       restart_policy:
         condition: none
       placement:
         constraints:
           - node.role == manager
 
   mysql:
     image: mariadb:12.2.2
     networks:
       - secure-admin-network
+    ports:
+      # LONG FORM ONLY. A short-form "127.0.0.1:3306:3306" is published through
+      # the swarm ingress mesh, which ignores the bind address and exposes the
+      # port on every interface -- silently, and the opposite of the intent.
+      - target: 3306
+        published: 3306
+        protocol: tcp
+        mode: host
     secrets:
       - root-password-{{ SECRET_VERSION }}
       - user-password-{{ SECRET_VERSION }}
+      - license-password-{{ SECRET_VERSION }}
     configs:
       - source: mysql-sas.cnf-{{ SAS_VERSION }}
         target: /etc/mysql/conf.d/docker.cnf
       - source: new-backup-user.sh-{{ SAS_VERSION }}
         target: /docker-entrypoint-initdb.d/new-backup-user.sh
+      - source: license-init.sh-{{ SAS_VERSION }}
+        target: /docker-entrypoint-initdb.d/license-init.sh
     environment:
       - MYSQL_ROOT_PASSWORD_FILE=/run/secrets/root-password-{{ SECRET_VERSION }}
       - MYSQL_USER=sas_user_UzQj
       - MYSQL_DATABASE=sas_db_jWA3
       - MYSQL_PASSWORD_FILE=/run/secrets/user-password-{{ SECRET_VERSION }}
+      - LICENSE_USER=sas_license
+      - LICENSE_PASSWORD_FILE=/run/secrets/license-password-{{ SECRET_VERSION }}
     volumes:
       - type: bind
         source: /opt/sas/sas/mysql/
         target: /var/lib/mysql
       - type: bind
         source: /var/log/sas/mysql
         target: /var/log/mysql
     healthcheck:
       test: [ "CMD-SHELL", "MYSQL_PWD=$$(cat /run/secrets/root-password-{{ SECRET_VERSION }}) mariadb-admin ping -h localhost -u root" ]
       interval: 30s
@@ -394,22 +411,27 @@ services:
         target: /var/www/admin/www/assets
       - type: bind
         source: /opt/sas/sas/keys/gpg/
         target: /var/www/.gpg/
       - type: bind
         source: /opt/sas/sas/keys/master/
         target: /opt/sas/pgp/master/
       - type: bind
         source: /opt/sas/updater
         target: /release/process
+      - type: bind
+        source: /opt/sas/socket
+        target: /opt/sas/socket
       - coredumps_vol:/var/log/apache2/dump
       - /var/run/docker.sock:/var/run/docker.sock
+    group_add:
+      - "{{ SAS_GID }}"
     deploy:
       replicas: 1
       mode: replicated
       update_config:
         parallelism: 2
         delay: 10s
         order: start-first
         failure_action: rollback
       placement:
         constraints:
@@ -468,22 +490,27 @@ services:
         target: /var/www/.gpg/
       - type: bind
         source: /etc/ssl/letsencrypt
         target: /etc/ssl/letsencrypt
       - type: bind
         source: /etc/ssl/selfsigned
         target: /etc/ssl/selfsigned
       - type: bind
         source: /opt/sas/sas/keys/master/
         target: /opt/sas/pgp/master/
+      - type: bind
+        source: /opt/sas/socket
+        target: /opt/sas/socket
       - coredumps_vol:/var/log/apache2/dump
       - /var/run/docker.sock:/var/run/docker.sock
+    group_add:
+      - "{{ SAS_GID }}"
     deploy:
       replicas: 1
       mode: replicated
       update_config:
         parallelism: 1
         delay: 10s
         order: start-first
         failure_action: rollback
       placement:
         constraints:
diff --git a/sas_cli/resource/ansible/init/playbooks/roles/install-license-watcher/files/README.md b/sas_cli/resource/ansible/init/playbooks/roles/install-license-watcher/files/README.md
new file mode 100644
index 0000000..f00adb1
--- /dev/null
+++ b/sas_cli/resource/ansible/init/playbooks/roles/install-license-watcher/files/README.md
@@ -0,0 +1,12 @@
+# license-checker is not in this repository
+
+Built by `compile.sh` in `sas-license-watcher`, from a `build.env` naming real
+trust anchors generated by `sas-license-sig`'s `export-anchors`. Place the
+resulting `dist/license-checker` here before building a release wheel.
+
+It is git-ignored on purpose. A binary built in a development tree carries
+throwaway anchors and would refuse every real entitlement token for its whole
+life, with a refusal that looks like an attack rather than a bad build.
+
+Who refreshes this, and from which build, is an open question with no owner —
+see §7 of the design doc.
diff --git a/sas_cli/resource/ansible/init/playbooks/roles/install-license-watcher/files/sas-license-watcher.service b/sas_cli/resource/ansible/init/playbooks/roles/install-license-watcher/files/sas-license-watcher.service
new file mode 100644
index 0000000..3872a3b
--- /dev/null
+++ b/sas_cli/resource/ansible/init/playbooks/roles/install-license-watcher/files/sas-license-watcher.service
@@ -0,0 +1,41 @@
+[Unit]
+Description=SAS licence watcher
+After=network-online.target
+Wants=network-online.target
+
+[Service]
+Type=simple
+ExecStart=/usr/local/bin/license-checker
+Restart=always
+RestartSec=30
+# Exit 3 is "no instance credential; run `activate` first", which is an ordinary
+# state for an appliance installed without a licence -- not a crash. Without
+# this, Restart=always turns every unlicensed install into a restart every
+# thirty seconds, forever. `license-checker activate` starts the unit once the
+# appliance has a credential to run with.
+RestartPreventExitStatus=3
+User=root
+Group=sas
+UMask=0077
+RuntimeDirectory=sas
+StateDirectory=sas
+StateDirectoryMode=0700
+ProtectSystem=strict
+ProtectHome=true
+PrivateTmp=true
+NoNewPrivileges=true
+ReadWritePaths=/var/lib/sas /opt/sas/socket
+
+# The control socket is /opt/sas/socket/watcher.sock, 0660 root:sas, and the
+# daemon creates its parent directory 0750 explicitly -- UMask=0077 above would
+# otherwise make it 0700 and no group member could traverse into it.
+#
+# PACKAGING REQUIREMENT: /opt/sas/socket must be owned root:sas. Group `sas` is
+# what the PHP console's socket client runs as; without that group on the
+# DIRECTORY, the 0750 mode grants it nothing and `status`/`refresh` fail with
+# EACCES before the socket's own 0660 is ever consulted. The installer creates
+# the directory and sets its group; systemd does not manage it, because it is
+# not under /run or /var/lib.
+
+[Install]
+WantedBy=multi-user.target
diff --git a/sas_cli/resource/ansible/init/playbooks/roles/install-license-watcher/files/sas.license.watcher.conf b/sas_cli/resource/ansible/init/playbooks/roles/install-license-watcher/files/sas.license.watcher.conf
new file mode 100644
index 0000000..7c691de
--- /dev/null
+++ b/sas_cli/resource/ansible/init/playbooks/roles/install-license-watcher/files/sas.license.watcher.conf
@@ -0,0 +1,2 @@
+if $programname == 'SAS-LICENSE-WATCHER' then /var/log/sas/license/watcher.log
+& stop
diff --git a/sas_cli/resource/ansible/init/playbooks/roles/install-license-watcher/tasks/main.yml b/sas_cli/resource/ansible/init/playbooks/roles/install-license-watcher/tasks/main.yml
new file mode 100644
index 0000000..d4e6b08
--- /dev/null
+++ b/sas_cli/resource/ansible/init/playbooks/roles/install-license-watcher/tasks/main.yml
@@ -0,0 +1,90 @@
+- name: Create the license watcher log directory
+  ansible.builtin.file:
+    path: /var/log/sas/license
+    state: directory
+    owner: root
+    group: root
+    mode: '0755'
+
+- name: Create the watcher state directory
+  ansible.builtin.file:
+    path: /var/lib/sas
+    state: directory
+    owner: root
+    group: root
+    mode: '0700'
+
+# 0750 root:sas, and the group is load-bearing rather than tidy: the unit runs
+# UMask=0077, and the group on the DIRECTORY is what lets the console traverse
+# to the 0660 socket inside. Without it every status and refresh fails EACCES
+# before the socket's own mode is ever consulted.
+- name: Create the control socket directory
+  ansible.builtin.file:
+    path: /opt/sas/socket
+    state: directory
+    owner: root
+    group: sas
+    mode: '0750'
+
+- name: Install the license watcher binary
+  ansible.builtin.copy:
+    src: license-checker
+    dest: /usr/local/bin/license-checker
+    owner: root
+    group: root
+    mode: '0755'
+
+- name: Write the license database password
+  ansible.builtin.copy:
+    content: "{{ LICENSE_PASSWORD }}"
+    dest: /etc/sas/mysql.password
+    owner: root
+    group: root
+    mode: '0600'
+  no_log: true
+
+- name: Write the watcher configuration
+  ansible.builtin.template:
+    src: watcher.conf.j2
+    dest: /etc/sas/watcher.conf
+    owner: root
+    group: sas
+    mode: '0640'
+
+- name: Install the rsyslog configuration
+  ansible.builtin.copy:
+    src: sas.license.watcher.conf
+    dest: /etc/sas/rsyslog.d/sas.license.watcher.conf
+    owner: root
+    group: root
+    mode: '0644'
+
+- name: Link the rsyslog configuration
+  ansible.builtin.file:
+    src: /etc/sas/rsyslog.d/sas.license.watcher.conf
+    dest: /etc/rsyslog.d/sas.license.watcher.conf
+    state: link
+
+- name: Restart rsyslog
+  ansible.builtin.systemd_service:
+    name: rsyslog
+    state: restarted
+
+- name: Install the systemd unit
+  ansible.builtin.copy:
+    src: sas-license-watcher.service
+    dest: /etc/systemd/system/sas-license-watcher.service
+    owner: root
+    group: root
+    mode: '0644'
+
+# Enabled, not started. An appliance with no instance credential exits 3, and
+# the unit's RestartPreventExitStatus=3 makes that a stop rather than a restart
+# loop -- but starting it here would still log a failure on every unlicensed
+# install. `sas-cli license --action=activate` starts it once there is a
+# credential to run with.
+- name: Enable the license watcher
+  ansible.builtin.systemd_service:
+    name: sas-license-watcher
+    enabled: true
+    daemon_reload: true
diff --git a/sas_cli/resource/ansible/init/playbooks/roles/install-license-watcher/templates/watcher.conf.j2 b/sas_cli/resource/ansible/init/playbooks/roles/install-license-watcher/templates/watcher.conf.j2
new file mode 100644
index 0000000..7cf4006
--- /dev/null
+++ b/sas_cli/resource/ansible/init/playbooks/roles/install-license-watcher/templates/watcher.conf.j2
@@ -0,0 +1,19 @@
+[watcher]
+# Read from control_plane_endpoints in the activation claim; this is the fallback.
+base_url = {{ LICENSE_SERVER_URL }}
+state_dir = /var/lib/sas
+socket_path = /opt/sas/socket/watcher.sock
+# Governing specification §20. Change only with a reason.
+activity_window_days = 30
+snapshot_interval_s = 3600
+refresh_interval_s = 3600
+revocation_interval_s = 900
+buffer_retention_days = 30
+
+[mysql]
+host = 127.0.0.1
+port = 3306
+user = {{ LICENSE_USER }}
+database = {{ MYSQL_DATABASE }}
+# Path to a root-owned 0600 file holding the password. Never the value itself.
+password_file = /etc/sas/mysql.password
diff --git a/sas_cli/resource/ansible/migrate/3.13.6/playbooks/migrate.yml b/sas_cli/resource/ansible/migrate/3.13.6/playbooks/migrate.yml
index 6593a43..fb67183 100644
--- a/sas_cli/resource/ansible/migrate/3.13.6/playbooks/migrate.yml
+++ b/sas_cli/resource/ansible/migrate/3.13.6/playbooks/migrate.yml
@@ -1,13 +1,44 @@
 ---
 - name: SAS release 3.13.6 (LCC -> SAS rename)
   hosts: local
   vars_files:
     - vars/main.yml
   roles:
     - migrate
 
+# Referenced by relative path rather than a symlink into init/playbooks/roles:
+# a symlink there breaks `poetry build` (the backend follows it and fails to
+# resolve the target inside the sdist/wheel root), so the role would be absent
+# from the shipped wheel. A path containing "/" is resolved by Ansible relative
+# to this playbook's directory, not through roles_path, and needs nothing
+# extra in the built package. Verified with `ansible-playbook --syntax-check`
+# against this exact path.
+#
+# An existing MariaDB container does NOT re-run /docker-entrypoint-initdb.d on
+# restart, so Task 5's license-init.sh (the init-time DB bootstrap) never runs
+# here and does not create the sas_license database user or its stored
+# procedures on an upgraded appliance. The `sas` repository's Yii migration
+# `m260914_120000` (common/migrations/m260914_120000_license_watcher_procedures.php,
+# checked 2026-09-14) recreates the three stored procedures on upgrade -- but it
+# contains no CREATE USER / GRANT statement, so it does NOT create the
+# sas_license database user. Nothing else in either repository does either.
+# ensure_license_credentials() (called from `migrate` in main.py) still
+# generates the password and the role below still writes it to
+# /etc/sas/mysql.password, but on an upgraded appliance there is currently no
+# MySQL user for that password to authenticate as: the watcher will fail to
+# connect until a GRANT step is added somewhere (a further Yii migration, or an
+# ansible task here against the running mariadb container). This play only
+# installs the watcher binary, its config and its systemd unit; it does not
+# touch the database, and does not close that gap.
+- name: Install the license watcher
+  hosts: local
+  vars_files:
+    - vars/main.yml
+  roles:
+    - ../../../init/playbooks/roles/install-license-watcher
+
 # Renew Let's Encrypt certificates after the migration finishes so all services
 # restarted above pick up fresh certs served from the new /opt/sas path. The
 # migrate role's final set_fact step exposes CERT_FOLDER / OPENFIRE_ENABLED /
 # KAMAILIO_ENABLED as host facts for this play.
 - import_playbook: ../../../ssl/playbooks/renew.yml
diff --git a/sas_cli/resource/sas-cli.conf b/sas_cli/resource/sas-cli.conf
index 36b2286..fd828e5 100644
--- a/sas_cli/resource/sas-cli.conf
+++ b/sas_cli/resource/sas-cli.conf
@@ -1,14 +1,15 @@
 [General]
 sas_version = 3.13.6
 domain =
 super_admin_name =
+license_server_url = https://ls.example
 
 [Docker]
 docker_user =
 docker_version = 29.4.2
 compose_version = 5.1.3
 primary_dns = 1.1.1.1
 secondary_dns = 1.0.0.1
 
 [Docker-Registry]
 registry_domain = registry.braxtech.net
diff --git a/scripts/build.sh b/scripts/build.sh
index b7f2817..21e6201 100755
--- a/scripts/build.sh
+++ b/scripts/build.sh
@@ -38,20 +38,30 @@ fi
 VERSION=$("$POETRY" version -s)
 WHEEL="sas_cli-${VERSION}-py3-none-any.whl"
 RELEASE="sas-cli.v${VERSION}.tar.gz"
 
 echo "# Building SAS CLI v${VERSION}"
 
 # Start from a clean dist/ so stale artifacts never ship.
 rm -rf dist
 mkdir -p dist
 
+# Refuse to build a wheel that would install an appliance that cannot
+# activate. See the README beside the binary for how to produce it.
+WATCHER_BINARY=sas_cli/resource/ansible/init/playbooks/roles/install-license-watcher/files/license-checker
+if [ ! -x "$WATCHER_BINARY" ]; then
+    echo "build refused: $WATCHER_BINARY is missing." >&2
+    echo "See the README beside it. A wheel without it installs an appliance" >&2
+    echo "that cannot activate, and fails at the customer rather than here." >&2
+    exit 1
+fi
+
 # Build the wheel only (the sdist is not part of the release).
 "$POETRY" build --format wheel
 
 # Sanity-check the wheel install.sh expects actually got produced.
 if [ ! -f "dist/${WHEEL}" ]; then
   echo "Error: expected wheel dist/${WHEEL} was not produced." >&2
   exit 1
 fi
 
 # Package the release tarball: the wheel at the archive root, so that
diff --git a/tests/test_activation.py b/tests/test_activation.py
new file mode 100644
index 0000000..a0a65f0
--- /dev/null
+++ b/tests/test_activation.py
@@ -0,0 +1,340 @@
+"""Driving the licence watcher.
+
+sas-cli never speaks CH-3. It runs /usr/local/bin/license-checker and reports
+what came back, so the whole of this module's job is: build an argument list,
+run it, and turn an exit code into something an operator can act on.
+"""
+import configparser
+import subprocess
+
+import pytest
+import typer
+
+from sas_cli import main
+from sas_cli.lib import license_watcher as lw
+
+
+class TestArgumentBuilding:
+    def test_activate_passes_claim_then_domain(self, mocker):
+        run = mocker.patch.object(lw, "run_watcher", return_value=lw.WatcherResult(0, "", ""))
+        lw.activate("ABCD-1234-EFGH-5678-JKMC", "mdm.example.com")
+        assert run.call_args[0][0] == [
+            "activate", "ABCD-1234-EFGH-5678-JKMC", "mdm.example.com"
+        ]
+
+    def test_force_is_appended_only_when_asked(self, mocker):
+        run = mocker.patch.object(lw, "run_watcher", return_value=lw.WatcherResult(0, "", ""))
+        lw.activate("ABCD", "mdm.example.com", force=True)
+        assert run.call_args[0][0][-1] == "--force"
+
+    def test_status_takes_no_arguments(self, mocker):
+        run = mocker.patch.object(lw, "run_watcher", return_value=lw.WatcherResult(0, "", ""))
+        lw.status()
+        assert run.call_args[0][0] == ["status"]
+
+
+class TestRunning:
+    def test_a_missing_binary_is_its_own_error(self, tmp_path):
+        """The deployment role did not run. That is a different problem from
+        every exit code, and the operator needs to be told which."""
+        with pytest.raises(lw.WatcherNotInstalled):
+            lw.run_watcher(["status"], binary=str(tmp_path / "nope"))
+
+    def test_output_and_exit_code_are_captured(self, tmp_path):
+        fake = tmp_path / "license-checker"
+        fake.write_text("#!/bin/sh\necho out\necho err >&2\nexit 5\n")
+        fake.chmod(0o755)
+        result = lw.run_watcher(["activate", "x", "y"], binary=str(fake))
+        assert result.exit_code == 5
+        assert result.stdout.strip() == "out"
+        assert result.stderr.strip() == "err"
+        assert result.ok is False
+
+    def test_the_claim_is_never_placed_in_the_environment(self, tmp_path, mocker):
+        """Environment variables leak into `ps` output and child processes. The
+        claim travels as an argument to one child and nowhere else."""
+        fake = tmp_path / "license-checker"
+        fake.write_text("#!/bin/sh\nexit 0\n")
+        fake.chmod(0o755)
+        spy = mocker.spy(subprocess, "run")
+        lw.activate("SECRET-CLAIM-VALUE", "mdm.example.com", binary=str(fake))
+        passed_env = spy.call_args.kwargs.get("env")
+        assert passed_env is None or not any(
+            "SECRET-CLAIM-VALUE" in v for v in passed_env.values()
+        )
+
+    def test_a_non_executable_binary_is_also_not_installed(self, tmp_path):
+        """FileNotFoundError is not the only way a broken deployment shows up.
+        A binary that exists but lacks +x is just as much 'the role ran
+        wrong', and just as unreadable as an exit code."""
+        fake = tmp_path / "license-checker"
+        fake.write_text("#!/bin/sh\nexit 0\n")
+        fake.chmod(0o644)
+        with pytest.raises(lw.WatcherNotInstalled):
+            lw.run_watcher(["status"], binary=str(fake))
+
+    def test_a_timeout_reports_unknown_outcome_not_safety(self, tmp_path, mocker):
+        """A `subprocess.run(timeout=...)` expiry kills the watcher wherever it
+        had gotten to in its own exchange with the licence server. The claim
+        is single-use, so this must never be told to the operator as exit
+        9's 'safe to try again' -- that can cost them their claim."""
+        fake = tmp_path / "license-checker"
+        fake.write_text("#!/bin/sh\nsleep 5\n")
+        fake.chmod(0o755)
+        mocker.patch.object(lw, "TIMEOUT_SECONDS", 0.2)
+        result = lw.run_watcher(["status"], binary=str(fake))
+        assert result.exit_code == lw.TIMEOUT_OUTCOME_UNKNOWN
+        severity, message = lw.describe(result)
+        assert severity == "error"
+        assert "safe to try again" not in message
+        assert "--action=status" in message
+
+
+class TestDescribe:
+    @pytest.mark.parametrize("code,severity", [
+        (0, "info"), (1, "error"), (2, "error"), (5, "warning"),
+        (6, "error"), (7, "error"), (8, "error"), (9, "error"),
+    ])
+    def test_every_contracted_code_has_a_severity(self, code, severity):
+        assert lw.describe(lw.WatcherResult(code, "", ""))[0] == severity
+
+    def test_an_uncontracted_code_is_an_error_not_a_crash(self):
+        """A watcher newer than this CLI can exit with a code this table has
+        never heard of. Report it; do not raise KeyError at the operator."""
+        severity, message = lw.describe(lw.WatcherResult(42, "", "boom"))
+        assert severity == "error"
+        assert "42" in message
+
+    def test_the_server_s_own_words_survive_for_a_support_ticket(self):
+        """Exit 8 carries a machine code and a request_id on stderr. Those two
+        are what a support ticket is answered from; summarising them loses the
+        only facts that identify the request."""
+        stderr = "error: the licence server refused this activation.\nclaim_not_found: no (request_id=abc123)\n"
+        _, message = lw.describe(lw.WatcherResult(8, "", stderr))
+        assert "claim_not_found" in message
+        assert "abc123" in message
+
+    def test_already_activated_names_the_flag_that_would_proceed(self):
+        _, message = lw.describe(lw.WatcherResult(5, "", ""))
+        assert "--force" in message
+
+
+@pytest.fixture
+def config(monkeypatch, tmp_path):
+    parser = configparser.ConfigParser()
+    parser.read_dict({"General": {"domain": "mdm.example.com"}})
+    monkeypatch.setattr(main, "config", parser)
+    monkeypatch.setattr(main, "verification_for_an_upgrade", lambda: None)
+
+    # license() reads MAIN_CONFIG_FILE itself, like every other command does
+    # after verification_for_an_upgrade(). Point that read at a real file
+    # carrying the same domain so the in-memory config survives the read.
+    config_file = tmp_path / "sas-cli.conf"
+    with open(config_file, "w") as f:
+        parser.write(f)
+    monkeypatch.setattr(main, "MAIN_CONFIG_FILE", str(config_file))
+
+    return parser
+
+
+class TestResolveClaim:
+    def test_code_is_used_as_given(self):
+        assert main.resolve_claim("ABCD-1234", None) == "ABCD-1234"
+
+    def test_key_file_path_is_used_as_given(self):
+        assert main.resolve_claim(None, "/tmp/license.key") == "/tmp/license.key"
+
+    def test_both_is_a_usage_error(self):
+        with pytest.raises(typer.BadParameter):
+            main.resolve_claim("ABCD-1234", "/tmp/license.key")
+
+    def test_neither_prompts_with_hidden_input(self, mocker):
+        """An unredeemed claim is a bearer secret, like the Subscription Key
+        prompt at main.py:410."""
+        prompt = mocker.patch.object(main.typer, "prompt", return_value="TYPED-CODE")
+        assert main.resolve_claim(None, None) == "TYPED-CODE"
+        assert prompt.call_args.kwargs["hide_input"] is True
+
+
+class TestLicenseCommand:
+    def test_activate_takes_the_domain_from_config_not_the_operator(self, config, mocker):
+        activate = mocker.patch.object(lw, "activate", return_value=lw.WatcherResult(0, "", ""))
+        main.license(action=main.LicenseAction.activate, code="ABCD", key_file=None, force=False)
+        assert activate.call_args.args[1] == "mdm.example.com"
+
+    def test_success_prints_the_watcher_stdout_verbatim(self, config, mocker, capsys):
+        """The pending_verification challenge is a DNS TXT value. Reformatting
+        it is how it acquires a stray space and stops matching."""
+        challenge = "_ls-challenge.mdm.example.com TXT abc123=="
+        mocker.patch.object(lw, "activate",
+                            return_value=lw.WatcherResult(0, challenge, ""))
+        main.license(action=main.LicenseAction.activate, code="ABCD", key_file=None, force=False)
+        assert challenge in capsys.readouterr().out
+
+    def test_a_refusal_is_reported_at_its_severity(self, config, mocker):
+        error = mocker.patch.object(main.notifier, "error")
+        mocker.patch.object(lw, "activate", return_value=lw.WatcherResult(8, "", "claim_not_found"))
+        main.license(action=main.LicenseAction.activate, code="ABCD", key_file=None, force=False)
+        assert error.called
+        assert "claim_not_found" in error.call_args.args[0]
+
+    def test_already_activated_warns_rather_than_errors(self, config, mocker):
+        warning = mocker.patch.object(main.notifier, "warning")
+        mocker.patch.object(lw, "activate", return_value=lw.WatcherResult(5, "", ""))
+        main.license(action=main.LicenseAction.activate, code="ABCD", key_file=None, force=False)
+        assert warning.called
+
+    def test_a_missing_binary_says_so_plainly(self, config, mocker):
+        error = mocker.patch.object(main.notifier, "error")
+        mocker.patch.object(lw, "activate", side_effect=lw.WatcherNotInstalled("absent"))
+        main.license(action=main.LicenseAction.activate, code="ABCD", key_file=None, force=False)
+        assert error.called
+
+    def test_status_prints_the_watcher_json(self, config, mocker, capsys):
+        mocker.patch.object(lw, "status",
+                            return_value=lw.WatcherResult(0, '{"never_activated": true}', ""))
+        main.license(action=main.LicenseAction.status, code=None, key_file=None, force=False)
+        assert "never_activated" in capsys.readouterr().out
+
+    def test_an_unconfigured_domain_refuses_to_activate(self, monkeypatch, tmp_path, mocker):
+        """The packaged config ships with an empty domain. Activating before
+        `init` must not hand the watcher an empty string."""
+        parser = configparser.ConfigParser()
+        parser.read_dict({"General": {"domain": ""}})
+        monkeypatch.setattr(main, "config", parser)
+        monkeypatch.setattr(main, "verification_for_an_upgrade", lambda: None)
+        config_file = tmp_path / "sas-cli.conf"
+        with open(config_file, "w") as f:
+            parser.write(f)
+        monkeypatch.setattr(main, "MAIN_CONFIG_FILE", str(config_file))
+
+        activate = mocker.patch.object(lw, "activate")
+        error = mocker.patch.object(main.notifier, "error")
+        main.license(action=main.LicenseAction.activate, code="ABCD", key_file=None, force=False)
+        assert not activate.called
+        assert error.called
+
+
+class TestClaimSecrecy:
+    def test_the_claim_reaches_no_notifier_call(self, config, mocker):
+        """The one test in this file that protects a secret rather than a
+        behaviour. A claim in a log line is a claim in a support bundle."""
+        claim = "SECRET-CLAIM-VALUE"
+        mocker.patch.object(lw, "activate", return_value=lw.WatcherResult(8, "", "claim_not_found"))
+        calls = []
+        for level in ("info", "warning", "error"):
+            mocker.patch.object(main.notifier, level,
+                                side_effect=lambda m, _c=calls: _c.append(m))
+        main.license(action=main.LicenseAction.activate, code=claim, key_file=None, force=False)
+        assert not any(claim in message for message in calls)
+
+    def test_the_claim_is_never_written_to_the_config(self, config, mocker):
+        mocker.patch.object(lw, "activate", return_value=lw.WatcherResult(0, "", ""))
+        main.license(action=main.LicenseAction.activate, code="SECRET-CLAIM-VALUE",
+                     key_file=None, force=False)
+        rendered = {s: dict(config[s]) for s in config.sections()}
+        assert "SECRET-CLAIM-VALUE" not in str(rendered)
+
+
+class TestInitActivation:
+    def test_an_empty_prompt_skips_activation_entirely(self, mocker):
+        """Installing without a licence is a supported state, not an error."""
+        mocker.patch.object(main.typer, "prompt", return_value="")
+        activate = mocker.patch.object(lw, "activate")
+        main.activate_during_init("mdm.example.com")
+        assert not activate.called
+
+    def test_a_failed_activation_does_not_raise(self, mocker):
+        """init must complete. Activation is a network call to a third party;
+        an install that half-fails on it leaves a state nobody can describe."""
+        mocker.patch.object(main.typer, "prompt", return_value="ABCD")
+        mocker.patch.object(lw, "activate", return_value=lw.WatcherResult(9, "", "unreachable"))
+        mocker.patch.object(main.notifier, "error")
+        main.activate_during_init("mdm.example.com")  # must not raise
+
+    def test_a_failed_activation_reassures_and_defers_the_next_step_to_describe(self, mocker):
+        """The specific next step lives in describe()'s message, printed just
+        before this. Duplicating exit-code knowledge here previously told the
+        operator to retry unconditionally -- wrong for codes describe() gives
+        a different instruction for (5: needs --force, timeout: do not retry
+        blindly)."""
+        mocker.patch.object(main.typer, "prompt", return_value="ABCD")
+        mocker.patch.object(lw, "activate", return_value=lw.WatcherResult(9, "", "unreachable"))
+        warning = mocker.patch.object(main.notifier, "warning")
+        error = mocker.patch.object(main.notifier, "error")
+        main.activate_during_init("mdm.example.com")
+        assert any("installation itself succeeded" in call.args[0]
+                   for call in warning.call_args_list)
+        assert not any("sas-cli license" in call.args[0]
+                       for call in warning.call_args_list)
+        severity, message = lw.describe(lw.WatcherResult(9, "", "unreachable"))
+        assert any(message in call.args[0] for call in error.call_args_list)
+
+    def test_a_timeout_is_not_told_to_retry(self, mocker):
+        """describe() deliberately tells the operator not to retry blindly on
+        a timeout. The generic retry line this function used to append would
+        have contradicted that."""
+        mocker.patch.object(main.typer, "prompt", return_value="ABCD")
+        mocker.patch.object(lw, "activate",
+                            return_value=lw.WatcherResult(lw.TIMEOUT_OUTCOME_UNKNOWN, "", ""))
+        warning = mocker.patch.object(main.notifier, "warning")
+        error = mocker.patch.object(main.notifier, "error")
+        main.activate_during_init("mdm.example.com")
+        assert not any("Retry activation" in call.args[0] for call in warning.call_args_list)
+        assert any("Do not retry blindly" in call.args[0] for call in error.call_args_list)
+
+    def test_an_aborted_prompt_is_treated_as_no_licence_supplied(self, mocker):
+        """On an unattended install (stdin closed/redirected from /dev/null),
+        typer.prompt raises typer.Abort on EOF/^C. init has already succeeded
+        by this point; letting Abort propagate would skip the success
+        message and the reboot entirely for a deployment that fully
+        succeeded."""
+        mocker.patch.object(main.typer, "prompt", side_effect=typer.Abort)
+        activate = mocker.patch.object(lw, "activate")
+        info = mocker.patch.object(main.notifier, "info")
+        main.activate_during_init("mdm.example.com")  # must not raise
+        assert not activate.called
+        assert info.called
+
+    def test_an_eof_on_the_prompt_is_also_treated_as_no_licence_supplied(self, mocker):
+        mocker.patch.object(main.typer, "prompt", side_effect=EOFError)
+        activate = mocker.patch.object(lw, "activate")
+        info = mocker.patch.object(main.notifier, "info")
+        main.activate_during_init("mdm.example.com")  # must not raise
+        assert not activate.called
+        assert info.called
+
+    def test_a_missing_binary_does_not_stop_the_install_either(self, mocker):
+        mocker.patch.object(main.typer, "prompt", return_value="ABCD")
+        mocker.patch.object(lw, "activate", side_effect=lw.WatcherNotInstalled("absent"))
+        mocker.patch.object(main.notifier, "error")
+        main.activate_during_init("mdm.example.com")  # must not raise
+
+    def test_the_claim_typed_at_init_reaches_no_notifier_call(self, mocker):
+        claim = "SECRET-CLAIM-VALUE"
+        mocker.patch.object(main.typer, "prompt", return_value=claim)
+        mocker.patch.object(lw, "activate", return_value=lw.WatcherResult(8, "", "claim_not_found"))
+        calls = []
+        for level in ("info", "warning", "error"):
+            mocker.patch.object(main.notifier, level,
+                                side_effect=lambda m, _c=calls: _c.append(m))
+        main.activate_during_init("mdm.example.com")
+        assert not any(claim in message for message in calls)
+
+
+class TestLicenseCredentials:
+    def test_init_generates_a_licence_password(self, monkeypatch):
+        parser = configparser.ConfigParser()
+        parser.read_dict({"Password": {}})
+        monkeypatch.setattr(main, "config", parser)
+        main.ensure_license_credentials()
+        assert len(parser["Password"]["license_user_password"]) == 24
+
+    def test_an_existing_password_is_not_rotated(self, monkeypatch):
+        """Rotating it on re-run would leave /etc/sas/mysql.password and the
+        database user disagreeing, and the watcher unable to read seats."""
+        parser = configparser.ConfigParser()
+        parser.read_dict({"Password": {"license_user_password": "already-set"}})
+        monkeypatch.setattr(main, "config", parser)
+        main.ensure_license_credentials()
+        assert parser["Password"]["license_user_password"] == "already-set"
