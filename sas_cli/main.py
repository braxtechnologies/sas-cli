import configparser
import datetime
import gettext
import os
import pwd
import secrets
import re
import shutil
import socket
import ssl as ssl_checker
import string
import sys
import tarfile
import time
from enum import Enum
from pathlib import Path

import certifi
import dns.resolver
import docker
import typer
import validators
import yaml
from basicauth import decode, DecodeError
from dns.exception import DNSException
from docker.errors import APIError
from packaging.version import parse
from pluck import pluck
from rich.console import Console
from rich.table import Table
from typing_extensions import Annotated

from sas_cli.lib.action import (
    BackupAction,
    ChangePasswordAction,
    GenerateSelfSignedAction,
    NtpAction,
    HomerAction,
    RestoreAction,
    CleanUpAction,
    GrafanaAction,
    KamailioAction,
    PortainerAction,
    OpenfireAction,
    InitInstanceAction,
    FlushInstanceAction,
    DnsCryptAction,
    RunMigrationAction,
    RequestLetsEncryptAction,
    RenewLetsEncryptAction,
    OpenfireUninstallAction,
    PortainerUninstallAction,
    GrafanaUninstallAction,
    HomerUninstallAction,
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
from sas_cli.lib import license_watcher

notifier = Notifier()

os.environ["_TYPER_STANDARD_TRACEBACK"] = "1"

sas = typer.Typer(help="The SAS Management CLI", add_completion=False, pretty_exceptions_show_locals=False,
                  pretty_exceptions_enable=False)
console = Console()
config = configparser.ConfigParser()

SAS_CONFIG = "/etc/sas/sas-cli.conf"
APP_NAME = "sas-cli"
# Fallback for instances whose /etc/sas/sas-cli.conf predates registry_project_public.
DEFAULT_PUBLIC_REGISTRY_PROJECT = "sas-public"

# Matches sas_cli/resource/sas-cli.conf's [General] license_server_url. Used
# as the migrate-path fallback below -- see that call site's comment.
DEFAULT_LICENSE_SERVER_URL = "https://portal.vigile.io"
SAS_RESTORE_FOLDER = "/opt/sas/tmp"
APP_DIR = os.path.dirname(os.path.abspath(__file__))
TRANSLATION_DIR = APP_DIR + "/resource/locales"
MAIN_FOLDER = APP_DIR + "/resource/ansible"

translate = gettext.translation('main', localedir=TRANSLATION_DIR, languages=['en'])
translate.install()
_ = translate.gettext

docker_client = Docker(MAIN_FOLDER, config=config)
notifier = Notifier()
runner = PlaybookRunner(notifier, _)


class OptionalSasApplication(str, Enum):
    openfire = "openfire"
    kamailio = "kamailio"
    portainer = "portainer"
    grafana = "grafana"
    homer = "homer"
    ntp = "ntp"
    dnscrypt = "dnscrypt"


# Optional services whose images are published only to the private registry project.
LICENSED_SERVICES = frozenset({
    OptionalSasApplication.openfire,
    OptionalSasApplication.kamailio,
    OptionalSasApplication.grafana,
    OptionalSasApplication.homer,
    OptionalSasApplication.ntp,
    OptionalSasApplication.dnscrypt,
})


class SslAction(str, Enum):
    request = "request"
    renew = "renew"
    status = "status"
    generate = "generate"


class LicenseAction(str, Enum):
    activate = "activate"
    status = "status"


def verification_for_an_upgrade():
    config.read(APP_DIR + "/resource/sas-cli.conf")
    sas_cli_version = config["General"]["sas_version"]
    config.read(MAIN_CONFIG_FILE)
    installed_version = config["General"]["sas_version"]

    if parse(installed_version) < parse(sas_cli_version):
        notifier.info(
            _("The new version of the SAS update v. {sas_cli_version} is available for your system. "
              "Please run the 'migrate' command to apply it.")
            .format(sas_cli_version=sas_cli_version)
        )


def get_public_registry_project() -> str:
    """The registry project holding the anonymously pullable base images."""
    return config.get(
        "Docker-Registry",
        "registry_project_public",
        fallback=DEFAULT_PUBLIC_REGISTRY_PROJECT,
    )


def is_licensed() -> bool:
    """True when this instance was deployed with a Subscription Key.

    NOT product entitlement, despite the name. This is about the Docker registry
    and which image project this appliance may pull from. Product licensing lives
    in the license watcher and is reached through `sas-cli license`.

    The stored registry user is the marker: `init` only writes it when a key was
    supplied, and it is what grants access to the private image project.
    """
    return config.get("Docker-Registry", "registry_user", fallback="") != ""


def get_main_config(default_config_path) -> str | Path:
    path = Path(SAS_CONFIG)

    if path.is_file() and path:
        return path.absolute()

    return default_config_path


MAIN_CONFIG_FILE = get_main_config(APP_DIR + "/resource/sas-cli.conf")


def save_config(path):
    """
    Write config to disk atomically: write to a temp file beside the target,
    then replace — so a crash mid-write never leaves a corrupt config.
    """
    tmp_path = str(path) + ".tmp"
    with open(tmp_path, "w") as configfile:
        config.write(configfile)
    os.replace(tmp_path, path)


def set_service_status(service_name, service_status):
    """
    Mark service as active|inactive in sas-cli configuration file
    """
    config.read(MAIN_CONFIG_FILE)

    config["Services"][service_name] = service_status

    save_config(MAIN_CONFIG_FILE)


def verify_ssl_certificate(hostname):
    context = ssl_checker.create_default_context(cafile=certifi.where())

    with socket.create_connection((hostname, 443)) as sock:
        with context.wrap_socket(sock, server_hostname=hostname) as s_sock:
            s_sock.do_handshake()
            s_sock.getpeercert()
            notifier.success(_("Certificate is valid"))


def get_random_password(length, is_strong=False) -> str:
    """
    Generate a "random, password looking" string :)

    In strong mode the first character is always alphanumeric — `#`, `@`,
    and `-` are YAML- or shell-special at the start of a value and would
    corrupt Ansible vars or be misread as a CLI flag. Mid-string they are
    safe. Users can change to any password later via the SAS console UI.
    """
    base_characters = string.ascii_letters + string.digits

    if not is_strong:
        return "".join(secrets.choice(base_characters) for _ in range(length))

    full_characters = base_characters + "#@-"

    while True:
        first = secrets.choice(base_characters)
        rest = "".join(secrets.choice(full_characters) for _ in range(length - 1))
        result_str = first + rest
        if validate_password(result_str):
            return result_str


def is_installed() -> bool:
    sas_folder_exists = False
    sas_service_exists = docker_client.is_service_exists("sas_sas")
    sas_proxy_service_exists = docker_client.is_service_exists("proxy_proxy")

    if os.path.exists("/opt/sas/sas/code") and any(os.scandir("/opt/sas/sas/code")):
        sas_folder_exists = True

    return sas_folder_exists and sas_service_exists and sas_proxy_service_exists


def get_owner_username() -> str:
    """
    Get current OS user uid from unix password DB with pwd lib
    """
    return pwd.getpwuid(os.getuid())[0]


def put_to_config(file_name, configuration):
    """
    Modify content in configuration file
    """

    with open(f"{MAIN_FOLDER}/{file_name}", "w") as env_file:
        env_file.write(configuration)


def validate_password(password_string):
    """
    Password rules:
       - Has minimum 8 characters in length.
       - The first character must be alphanumeric (A-Z, a-z, 0-9).
       - At least one uppercase English letter.
       - At least one lowercase English letter.
       - At least one digit.
       - At least one special character: # @ -
       - No characters outside [A-Za-z0-9#@-].

    The character set and the leading-character constraint are intentionally
    restricted to values that are safe to write into unquoted Ansible YAML
    vars and into shell-interpolated playbook tasks: `#`, `@`, and `-` are
    YAML- or shell-special at the start of a value but harmless mid-string.
    Users can change to any password after first login via the SAS console UI.
    """
    password_pattern = r"^(?=.*[A-Z])(?=.*[a-z])(?=.*[0-9])(?=.*[#@-])[A-Za-z0-9][A-Za-z0-9#@-]{7,}$"

    match = re.match(password_pattern, password_string)

    return bool(match)


def get_local_ip() -> str:
    """
    Get the current server IP with a socket connection to 1.1.1.1.
    In case of exception, it will return default 127.0.0.1
    """
    client_socket = None
    try:
        client_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        client_socket.connect(("1.1.1.1", 1))
        local_ip = client_socket.getsockname()[0]
    except (socket.error, Exception):
        local_ip = "127.0.0.1"
    finally:
        if client_socket is not None:
            client_socket.close()

    return local_ip


def get_public_ip(domain_name) -> str:
    public_ip = ''
    try:
        resolver_result = dns.resolver.resolve(domain_name)
        for ip in resolver_result:
            public_ip = ip.to_text()
            break
    except (dns.resolver.LifetimeTimeout, DNSException):
        pass

    return public_ip


LICENSE_DB_USER = "sas_license"

# The appliance's database name. Hardcoded here because there is no single
# source for it: docker-stack-sas.yml carries the same literal three times
# (MYSQL_DATABASE, MYSQL_DB, DB_NAME) and sas.env a fourth (SAS_DB_NAME).
# Those four and this one must agree; changing the database name means
# changing all five.
SAS_DATABASE_NAME = "sas_db_jWA3"

# Default value for SAS_DB_PREFIX on a brand-new appliance. This is a
# default, not an override: if config['Additional']['sas_db_prefix'] is
# already set (by `restore`, which reads it from an old appliance's backup,
# or by a running sas_console service on a pre-activation appliance being
# migrated), that value wins and this constant is never consulted.
#
# Source of truth: the SAS web image's entrypoint,
# build/provision/web/source/apache2-foreground in the sibling `sas` repo,
# does `SAS_DB_PREFIX=${SAS_DB_PREFIX:-"sp_"}` and exports it. Nothing in
# sas-cli's stack template or sas.env overrides that, so "sp_" is what the
# application actually runs with. sas-cli's own restore path (see below)
# independently defaults to the same value.
SAS_DB_PREFIX_DEFAULT = "sp_"


def apply_sas_db_prefix_default(cfg: configparser.ConfigParser) -> None:
    """Ensure cfg['Additional']['sas_db_prefix'] holds a value.

    Called from both `init()` and `migrate()`. Never overwrites a value
    that is already present -- it may have been set by `restore` (reading
    an old appliance's backup) or, on a pre-activation appliance being
    migrated, by a value already read from the running sas_console service.
    Only fills the gap with SAS_DB_PREFIX_DEFAULT when the key is absent.
    """
    if not cfg.has_section("Additional"):
        cfg.add_section("Additional")
    if not cfg.has_option("Additional", "sas_db_prefix"):
        cfg.set("Additional", "sas_db_prefix", SAS_DB_PREFIX_DEFAULT)


def ensure_license_credentials() -> None:
    """Generate the licence database password once, and never rotate it.

    Rotating on a re-run would leave /etc/sas/mysql.password and the database
    user disagreeing, and the watcher reading no seats at all — which the design
    turns into a gap rather than a zero, so it would fail quietly.
    """
    if not config.has_section("Password"):
        config.add_section("Password")
    if not config.get("Password", "license_user_password", fallback=""):
        # is_strong=False deliberately: this value is interpolated into
        # `IDENTIFIED BY '...'` in the LICENSE - Create the licence database
        # user and stored procedures task (install-license-watcher role), and
        # the strong alphabet adds `#`, `@` and `-`. None of those break
        # single-quoted SQL today, but the moment anyone adds a quote to that
        # alphabet this becomes an injection into the appliance's own
        # database bootstrap. Alphanumeric, 24 characters, ~143 bits — there
        # is nothing to buy here.
        config["Password"]["license_user_password"] = get_random_password(24)


def resolve_claim(code: str | None, key_file: str | None) -> str:
    """The claim, from a flag or a prompt. Never stored, never logged.

    One value goes to the watcher whichever form it arrived in: the watcher's
    `activate` takes a code or a path in the same positional slot and tells them
    apart by shape (a compact JWS is a key file, anything else is a code).
    """
    if code and key_file:
        raise typer.BadParameter(
            _("Use either --code or --key-file, not both.")
        )
    if code:
        return code
    if key_file:
        return key_file
    return typer.prompt(
        _("SAS License code or path to a .key file"),
        hide_input=True,
    )


def activate_during_init(domain: str) -> None:
    """Offer activation at the end of `init`. Never fails the install.

    Activation is a call to a third party across a network. An install that
    half-fails on it leaves an appliance in a state nobody can describe, whereas
    one that completes and asks for a second command is ordinary operations.
    """
    # init has already succeeded by this point: there is nothing left to abort.
    # On an unattended install (stdin closed or redirected from /dev/null, the
    # normal case for provisioning automation) typer.prompt turns EOF/^C into
    # typer.Abort. Letting that propagate would skip the success message, the
    # reboot confirmation and the reboot itself for a deployment that fully
    # succeeded — worse than just treating a non-interactive run as "no
    # licence supplied". The reboot confirmation right after this call gives
    # an interactive operator their own chance to decline anyway.
    try:
        claim = typer.prompt(
            _("SAS License code or .key path (empty = activate later)"),
            default="",
            show_default=False,
            hide_input=True,
        )
    except (typer.Abort, EOFError):
        claim = ""

    if claim == "":
        notifier.info(
            _("No license supplied. Activate later with: "
              "sas-cli license --action=activate")
        )
        return

    # Note: unlike the `license` command below, nothing here ever calls
    # notifier.error(). Notifier.error() sets abort and notify() then raises
    # typer.Abort(), which would propagate out of activate_during_init(), out
    # of init(), and exit the whole install — skipping the success message,
    # the reboot confirmation and the reboot itself for a deployment that
    # otherwise fully succeeded. A failed activation must never fail init
    # (spec: 2026-09-14 activation design, §3). Report failures at warning
    # level instead, which does not abort. Do not "fix" this back to
    # notifier.error() — that is the bug this comment exists to prevent.
    try:
        result = license_watcher.activate(claim, domain)
    except license_watcher.WatcherNotInstalled as exc:
        notifier.warning(
            _("The license watcher is not installed ({detail}); nothing was activated.")
            .format(detail=exc)
        )
        return

    if result.stdout:
        console.print(result.stdout, markup=False, highlight=False)

    severity, message = license_watcher.describe(result)
    if severity == "error":
        notifier.warning(message)
    else:
        getattr(notifier, severity)(message)

    if not result.ok:
        notifier.warning(_("The installation itself succeeded."))


@sas.command()
def init():
    """
    SAS Initialization.
    """
    console.print(startup_table)
    console.print(license_table)

    config.read(MAIN_CONFIG_FILE)

    if is_installed():
        current_version = config["General"]["sas_version"]
        config.read(APP_DIR + "/resource/sas-cli.conf")
        notifier.info(
            _("Seems like you've already deployed SAS on this instance.")
        )
        notifier.info(f"Your installed version is {current_version}.")
        notifier.info(
            _("The version, you want to install is {config}.").format(config=config['General']['sas_version'])
        )

        if parse(current_version) < parse(config["General"]["sas_version"]):
            typer.confirm(
                _("Do you want to upgrade SAS services on your instance?"), abort=True
            )
            migrate(external=False)
            sys.exit(0)
        else:
            config.read(MAIN_CONFIG_FILE)
            notifier.info(
                _("Please be careful, redeploy process will erase data from your previous installation. "
                  "We suggest you to make backup file with your sas-cli before redeployment.")
            )
            typer.confirm(_("Do you want to redeploy an instance?"), abort=True)

            action = FlushInstanceAction(MAIN_FOLDER)
            action.set_env(config)

            if runner.run(action):
                notifier.info(_("The 'Flush SAS' task has been completed successfully"))
                config.read(APP_DIR + "/resource/sas-cli.conf")
            else:
                notifier.error(
                    _("The 'Flush SAS' task has been failed. Please review the highlighted deployment issues. "
                      "If you can't resolve them, please contact us.")
                )

    while True:
        sas_domain_name = typer.prompt("SAS Domain name")

        if not validators.domain(sas_domain_name):
            notifier.warning(
                _("Can't validate domain name '{sas_domain_name}'. Please provide a valid domain name.")
                .format(sas_domain_name=sas_domain_name)
            )
        else:
            break

    while True:
        sas_admin_username = typer.prompt(
            "SAS Admin username (Email)",
            default=f"admin@{sas_domain_name}",
            show_default=True
        )

        if not validators.email(sas_admin_username):
            notifier.warning(
                _("SAS Admin username is wrong. Please provide valid email-based account.")
            )
        else:
            break

    while True:
        sas_admin_password = typer.prompt(
            "SAS Admin password",
            default=get_random_password(24, True),
            show_default=True,
            confirmation_prompt=True,
            hide_input=True
        )

        if not validate_password(sas_admin_password):
            notifier.warning(
                _("SAS Admin password has wrong structure. Please provide a valid password.\n"
                  " Password rules:\n"
                  "   - Has minimum 8 characters in length.\n"
                  "   - First character must be alphanumeric (A-Z, a-z, 0-9).\n"
                  "   - At least one uppercase English letter.\n"
                  "   - At least one lowercase English letter.\n"
                  "   - At least one digit.\n"
                  "   - At least one of these special characters: # @ -\n"
                  "   - Allowed characters only: A-Z, a-z, 0-9, # @ -\n"
                  " You can change to any password later via the SAS console UI.\n"
                  )
            )
        else:
            break

    notifier.info(
        _("A Subscription Key unlocks the private image project and the optional services. "
          "Leave it empty to deploy the free edition, which pulls the base images "
          "anonymously from '{public_project}' and installs no optional service.")
        .format(public_project=get_public_registry_project())
    )

    while True:
        sas_registry_subscription_key = typer.prompt(
            "SAS Registry Subscription Key (empty = free edition)",
            default="",
            show_default=False,
            hide_input=True,
        )

        sas_registry_username = ""
        sas_registry_password = ""

        # An empty key selects the free edition: no registry credentials are stored, so
        # nothing logs into the registry and the public project is used instead.
        if sas_registry_subscription_key == "":
            break

        try:
            basic_sas_registry_subscription_key = "Basic " + sas_registry_subscription_key
            sas_registry_username, sas_registry_password = decode(
                basic_sas_registry_subscription_key
            )
            break
        except DecodeError:
            notifier.warning(
                _("SAS Registry Subscription key is wrong. Please provide valid Base64 username:password key")
            )

    local_ip = get_local_ip()
    sas_domain_ip = get_public_ip(sas_domain_name)

    if sas_domain_ip == '':
        sas_domain_ip = local_ip
        notifier.warning(
            _("Can't resolve {sas_domain_name} - timeout. Local IP will be used for provision.")
            .format(sas_domain_name=sas_domain_name)
        )

    # print deployment info and ask for confirmation
    table = Table(
        title=f"SAS v.{config['General']['sas_version']}",
        show_header=True,
        header_style="bold magenta",
    )
    table.add_column("Domain name")
    table.add_column("Admin username")
    table.add_column("Admin password")
    table.add_column("Edition")
    table.add_column("Registry project")
    table.add_column("Subscription Key")

    if sas_registry_subscription_key == "":
        sas_registry_project = get_public_registry_project()
        sas_edition = _("free")
        sas_registry_key_cell = "-"
    else:
        sas_registry_project = config["Docker-Registry"]["registry_project"]
        sas_edition = _("licensed")
        sas_registry_key_cell = sas_registry_subscription_key

    table.add_row(
        f"{sas_domain_name}",
        f"{sas_admin_username}",
        f"{sas_admin_password}",
        f"{sas_edition}",
        f"{config['Docker-Registry']['registry_domain']}/{sas_registry_project}",
        f"{sas_registry_key_cell}",
    )
    console.print(table)

    typer.confirm(_("Are you sure you want to continue?"), abort=True)

    config["General"]["domain"] = sas_domain_name
    config["General"]["super_admin_name"] = sas_admin_username
    config["Docker-Registry"]["registry_user"] = sas_registry_username
    config["Docker-Registry"]["registry_project"] = sas_registry_project
    config["Docker"]["docker_user"] = get_owner_username()
    config["Network"]["local_ip"] = local_ip
    config["Network"]["public_ip"] = sas_domain_ip

    if not config.has_section("Password"):
        config.add_section("Password")

    config["Password"]["registry_password"] = sas_registry_password
    config["Password"]["ldap_password"] = get_random_password(24)
    config["Password"]["password"] = sas_admin_password
    config["Password"]["mysql_root_password"] = get_random_password(24)
    config["Password"]["sas_instance_encryption_key"] = get_random_password(24)
    config["Password"]["mysql_user_password"] = get_random_password(24)
    ensure_license_credentials()

    try:
        config.add_section('Additional')
    except configparser.DuplicateSectionError:
        pass

    config.set('Additional', 'secret_version', config["General"]["sas_version"])

    # SAS_DB_PREFIX: a fresh appliance has no already-running sas_console
    # service to read this from (unlike the openfire/password-change/restore
    # paths), so fall back to SAS_DB_PREFIX_DEFAULT -- see that constant's
    # comment for why "sp_" is the correct default rather than an invented
    # one. apply_sas_db_prefix_default() only fills the gap when the key is
    # absent, matching the migrate() side of this fix.
    apply_sas_db_prefix_default(config)

    if not os.path.exists("/etc/sas/"):
        os.mkdir("/etc/sas/")

    save_config(MAIN_CONFIG_FILE)

    env_dict = {
        name.upper(): value
        for section_name in config.sections()
        for name, value in config.items(section_name)
    }
    # Renamed rather than left to auto-flatten: config stores this under
    # `license_user_password` (see ensure_license_credentials's docstring for
    # why), which would flatten to LICENSE_USER_PASSWORD -- not the LICENSE_USER
    # / LICENSE_PASSWORD names the docker-secrets and docker-stack templates
    # read. LICENSE_SERVER_URL needs no such entry: it flattens automatically
    # from config['General']['license_server_url'].
    env_dict["LICENSE_USER"] = LICENSE_DB_USER
    env_dict["MYSQL_DATABASE"] = SAS_DATABASE_NAME
    env_dict["LICENSE_PASSWORD"] = config["Password"]["license_user_password"]
    # SAS_DB_PREFIX is now always set in config['Additional'] by this point
    # (defaulted above if absent), so it always flattens through into
    # env_dict via the dict comprehension above. This branch stays as a
    # defensive no-op / documentation of that invariant: docker-stack-sas.yml's
    # template must still tolerate SAS_DB_PREFIX being absent (Jinja
    # `default('')` rather than a bare reference), because migrate() (see
    # below) may still be run against an old rendered vars file that predates
    # this fix; the install-license-watcher role's database task then refuses
    # loudly instead of creating procedures against nonexistent tables.
    if config.has_option("Additional", "sas_db_prefix"):
        env_dict["SAS_DB_PREFIX"] = config["Additional"]["sas_db_prefix"]
    with open(f"{MAIN_FOLDER}/init/playbooks/vars/main.yml", "w") as env_file:
        yaml.safe_dump(
            env_dict,
            env_file,
            default_flow_style=False,
            allow_unicode=True,
            sort_keys=False,
        )

    action = InitInstanceAction(MAIN_FOLDER)
    is_success = runner.run(action)

    # need to clean passwords from the configuration file
    config.remove_section("Password")
    config.remove_section("Additional")

    # if the public IP was changed
    public_ip = get_public_ip(sas_domain_name)
    if sas_domain_ip != public_ip:
        config["Network"]["public_ip"] = public_ip

    save_config(MAIN_CONFIG_FILE)
    save_config(SAS_CONFIG)

    if is_success:
        activate_during_init(config["General"]["domain"])

        notifier.success(
            _("You are almost ready to go. We need to reboot your server now. "
              "After reboot please go to 'https://{sas_domain_name}/' and continue setup your SAS "
              "instance with your Device, Applications and OS.")
            .format(sas_domain_name=sas_domain_name)
        )

        typer.confirm(
            _("Are you sure you want to reboot your system in 1 min?"), abort=True
        )
        time.sleep(60)
        os.system("shutdown -r 0")
    else:
        notifier.error(
            _("Please review the highlighted deployment issues. If you can't resolve them, please contact us.")
        )


@sas.command()
def version():
    """
    Print version information and quit
    """
    verification_for_an_upgrade()
    config.read(MAIN_CONFIG_FILE)

    try:
        client = docker.from_env()
        docker_version = client.version()
        docker_version = docker_version.get('Version')
    except APIError:
        docker_version = "-"

    table = Table(
        title=f"SAS version v.{config['General']['sas_version']}",
        show_header=False,
        header_style="bold magenta",
    )

    table.add_column("Application")
    table.add_column("Version")
    table.add_row("SAS", config["General"]["sas_version"])
    table.add_row("Python", sys.version)
    table.add_row("Docker", docker_version)
    table.add_section()
    table.add_row("Configuration File", f"{MAIN_CONFIG_FILE}")
    table.add_row("Installation Folder", f"{APP_DIR}")
    table.add_row("Data Folder", "/opt/sas/")
    table.add_section()

    for service in config["Services"]:
        if config["Services"][service] == "true":
            service = service.replace("_enabled", "")
            service_version = "Enabled"
            if config.has_option("Version", service + "_version"):
                service_version = (
                    config["Version"][service + "_version"]
                    .replace("-alpine", "")
                    .replace("release-", "")
                )

            table.add_row(service.capitalize(), service_version)

    console.print(table)


@sas.command()
def cleanup():
    """
    Cleanup SAS Instance dangling images, logs, unused containers, networks, anonymous volumes
    """
    verification_for_an_upgrade()

    action = CleanUpAction(MAIN_FOLDER)
    if runner.run(action):
        notifier.success(_("The 'Cleanup' task has been completed successfully"))
    else:
        notifier.error(
            _("The 'Cleanup' task has been failed. Please review the highlighted deployment issues. "
              "If you can't resolve them, please contact us.")
        )


@sas.command()
def flush():
    """
    Flush an instance from previous SAS installation
    """
    notifier.info(
        _("Please be careful, flush process will erase data from your previous installation. "
          "We suggest you to make backup file with your sas-cli before redeployment")
    )

    typer.confirm(_("Do you want to continue?"), abort=True)

    config.read(MAIN_CONFIG_FILE)

    action = FlushInstanceAction(MAIN_FOLDER)
    action.set_env(config)

    if runner.run(action):
        notifier.success(_("The 'Flush' task has been completed successfully"))
    else:
        notifier.error(
            _("The 'Flush' task has been failed. Please review the highlighted deployment issues. "
              "If you can't resolve them, please contact us.")
        )


@sas.command()
def status(
        service: Annotated[
            str,
            typer.Option(
                help=_("Name of the Docker service to inspect (e.g. sas_sas, proxy_proxy).")
            ),
        ]
):
    """
    Get the SAS docker service current state.
    """
    verification_for_an_upgrade()
    client = docker.from_env()
    docker_services = client.services.list()
    docker_services_names = pluck(docker_services, "name")

    try:
        docker_services_names.index(service)
    except ValueError:
        notifier.error(
            _("There is no '{service}' docker service in your system").format(service=service)
        )

    service_object = client.services.list(filters={"name": service})

    if len(service_object) == 1:

        table = Table(
            title=f"'{service}' service tasks",
            show_header=True,
            header_style="bold magenta",
        )

        table.add_column("Updated", style="cyan", no_wrap=True)
        table.add_column("State", style="magenta")
        table.add_column("Message", style="green")
        table.add_column("Error", style="red")

        for task in service_object[0].tasks():
            error_message = "-"
            if "Err" in task["Status"]:
                error_message = task["Status"]["Err"]
            table.add_row(
                task["UpdatedAt"],
                task["Status"]["State"],
                task["Status"]["Message"],
                error_message,
            )

        console.print(table)
    else:
        notifier.error(
            _("There is no '{service}' docker service in your system").format(service=service)
        )


@sas.command()
def install(
        service: Annotated[
            OptionalSasApplication,
            typer.Option(case_sensitive=False, help="Optional Service to install"),
        ],
):
    """
    This command provides the capability to install additional services integrated with SAS.
    """
    installation_status = False

    verification_for_an_upgrade()

    config.read(MAIN_CONFIG_FILE)
    if service in LICENSED_SERVICES and not is_licensed():
        # These services' images exist only in the private project, which a free instance
        # has no credentials for. Fail here rather than midway through the deploy on an
        # image pull the operator cannot interpret.
        notifier.error(
            _("The '{service}' service is not available on the free edition: its images are "
              "published only to the private registry project and this instance was deployed "
              "without a Subscription Key. Redeploy with a key to enable it.")
            .format(service=service.value)
        )
        raise typer.Exit(code=1)

    match service:
        case "openfire":
            config.read(MAIN_CONFIG_FILE)

            if config["Services"]["openfire_enabled"] == "true":
                typer.confirm(
                    _("Seems like you already have {service} installed. Do you want to reinstall it?")
                    .format(service="an Openfire Server"),
                    abort=True,
                )

            super_admin_name = config["General"]["super_admin_name"].replace("@", "\\\\\\\\40")

            secret_version = docker_client.get_secret_version(
                'sas_console',
                'secure-admin-password',
                config["General"]["sas_version"]
            )

            root_password = docker_client.get_secret(f"root-password-{secret_version}")

            user_password = docker_client.get_secret(f"user-password-{secret_version}")

            try:
                config.add_section('Additional')
            except configparser.DuplicateSectionError:
                pass

            config.set('Additional', 'super_admin_name', super_admin_name)
            config.set('Additional', 'root_password', root_password)
            config.set('Additional', 'user_password', user_password)

            db_prefix = "sp_"

            try:
                sas_environments = docker_client.get_service_env("sas_console")
                db_prefix = sas_environments['SAS_DB_PREFIX']
            except KeyError:
                pass

            config.set('Additional', 'sas_db_prefix', db_prefix)

            config.set(
                'Additional',
                'secret_version',
                secret_version
            )

            action = OpenfireAction(MAIN_FOLDER)
            action.set_env(config)

            if runner.run(action):
                installation_status = True
                set_service_status("openfire_enabled", "true")
                notifier.success(
                    _("The Openfire Server installation process has been completed successfully.")
                )

        case "kamailio":
            config.read(MAIN_CONFIG_FILE)

            if config["Services"]["kamailio_enabled"] == "true":
                typer.confirm(
                    _("Seems like you already have {service} installed. Do you want to reinstall it?")
                    .format(service="a Kamailio Server"),
                    abort=True,
                )

            try:
                config.add_section('Password')
            except configparser.DuplicateSectionError:
                pass

            config.set('Password', 'random_password', get_random_password(24))

            try:
                config.add_section('Additional')
            except configparser.DuplicateSectionError:
                pass

            config.set(
                'Additional',
                'secret_version',
                docker_client.get_secret_version(
                    'sas_console',
                    'secure-admin-password',
                    config["General"]["sas_version"]
                )
            )

            action = KamailioAction(MAIN_FOLDER)
            action.set_env(config)

            if runner.run(action):
                installation_status = True
                set_service_status("kamailio_enabled", "true")
                notifier.success(
                    _("The Kamailio Server installation process has been completed successfully.")
                )

        case "portainer":
            config.read(MAIN_CONFIG_FILE)

            if config["Services"]["portainer_enabled"] == "true":
                typer.confirm(
                    _("Seems like you already have {service} installed. Do you want to reinstall it?")
                    .format(service="a Portainer UI"),
                    abort=True,
                )

            proxy_config = docker_client.get_proxy_config()

            if proxy_config is False:
                notifier.error(
                    _("Problem with getting current configuration for your SAS proxy. "
                      "Please check that proxy_proxy service exists and has mounted configuration file.")
                )
            else:
                put_to_config(
                    "install/portainer/playbooks/templates/haproxy.cfg",
                    proxy_config["data"],
                )

                try:
                    config.add_section('Proxy-Config')
                except configparser.DuplicateSectionError:
                    pass

                config.set('Proxy-Config', 'name', proxy_config["name"])

                try:
                    config.add_section('Additional')
                except configparser.DuplicateSectionError:
                    pass

                config.set(
                    'Additional',
                    'secret_version',
                    docker_client.get_secret_version(
                        'sas_console',
                        'secure-admin-password',
                        config["General"]["sas_version"]
                    )
                )

                action = PortainerAction(MAIN_FOLDER)
                action.set_env(config)

                if runner.run(action):
                    set_service_status("portainer_enabled", "true")

                    notifier.info(
                        _("Waiting for the provisioning of the settings to be completed...")
                    )

                    secret_version = docker_client.get_secret_version(
                        'sas_console',
                        'secure-admin-password',
                        config["General"]["sas_version"]
                    )

                    portainer_password = docker_client.get_secret(
                        f"secure-admin-password-{secret_version}"
                    )

                    ldap_password = docker_client.get_secret(
                        f"ldap-password-{secret_version}"
                    )

                    time.sleep(10)

                    notifier.info(
                        _("Waiting for the Portainer UI to become available. "
                          "This can take a few minutes...")
                    )

                    portainer_connection = Portainer(
                        ip=config["Network"]["local_ip"],
                        user_name="admin",
                        user_password=portainer_password,
                    )

                    if not portainer_connection.is_connected():
                        notifier.warning(
                            _("Could not reach the Portainer UI at {ip}:{port} to finish "
                              "the post-installation setup. The service may still be starting. "
                              "Please check that it is up and re-run the installation.")
                            .format(ip=config["Network"]["local_ip"], port=Portainer.port)
                        )
                    elif not portainer_connection.add_ldap(ldap_password):
                        notifier.info(
                            _("Problem with Portainer post-installation task. "
                              "Please check you Portainer Ldap configuration.")
                        )
                    else:
                        portainer_connection.add_portainer_user(
                            config["General"]["super_admin_name"]
                        )

                    installation_status = True
                    notifier.success(
                        _("The Portainer UI installation process has been completed successfully.")
                    )

        case "grafana":
            config.read(MAIN_CONFIG_FILE)

            if config["Services"]["grafana_enabled"] == "true":
                typer.confirm(
                    _("Seems like you already have {service} installed. Do you want to reinstall it?")
                    .format(service="a Grafana UI"),
                    abort=True,
                )

            proxy_config = docker_client.get_proxy_config()

            if proxy_config is False:
                pass
            else:
                put_to_config(
                    "install/grafana/playbooks/templates/haproxy.cfg",
                    proxy_config["data"],
                )

                try:
                    config.add_section('Proxy-Config')
                except configparser.DuplicateSectionError:
                    pass

                config.set('Proxy-Config', 'name', proxy_config["name"])

                try:
                    config.add_section('Additional')
                except configparser.DuplicateSectionError:
                    pass

                config.set(
                    'Additional',
                    'secret_version',
                    docker_client.get_secret_version(
                        'sas_console',
                        'secure-admin-password',
                        config["General"]["sas_version"]
                    )
                )

                action = GrafanaAction(MAIN_FOLDER)
                action.set_env(config)

                if runner.run(action):
                    installation_status = True
                    set_service_status("grafana_enabled", "true")
                    notifier.success(
                        _("The Grafana UI installation process has been completed successfully.")
                    )

        case "homer":
            config.read(MAIN_CONFIG_FILE)

            if config["Services"]["homer_enabled"] == "true":
                typer.confirm(
                    _("Seems like you already have {service} installed. Do you want to reinstall it?")
                    .format(service="a Homer UI"),
                    abort=True,
                )

            proxy_config = docker_client.get_proxy_config()

            if proxy_config is False:
                notifier.error(
                    _("Problem with getting current configuration for your SAS proxy. "
                      "Please check that proxy_proxy service exists and has mounted configuration file.")
                )
            else:
                put_to_config(
                    "install/homer/playbooks/templates/haproxy.cfg",
                    proxy_config["data"],
                )

                try:
                    config.add_section('Proxy-Config')
                except configparser.DuplicateSectionError:
                    pass
                config.set('Proxy-Config', 'name', proxy_config["name"])

                try:
                    config.add_section('Additional')
                except configparser.DuplicateSectionError:
                    pass

                config.set(
                    'Additional',
                    'secret_version',
                    docker_client.get_secret_version(
                        'sas_console',
                        'secure-admin-password',
                        config["General"]["sas_version"]
                    )
                )

                action = HomerAction(MAIN_FOLDER)
                action.set_env(config)
                if runner.run(action):
                    installation_status = True
                    set_service_status("homer_enabled", "true")
                    notifier.success(
                        _("The Homer UI installation process has been completed successfully.")
                    )

        case "dnscrypt":
            config.read(MAIN_CONFIG_FILE)

            if config["Services"]["dnscrypt_enabled"] == "true":
                typer.confirm(
                    _("Seems like you already have {service} installed. Do you want to reinstall it?")
                    .format(service="a DNS Crypt"),
                    abort=True,
                )

            action = DnsCryptAction(MAIN_FOLDER)
            action.set_env(config)

            if runner.run(action):
                installation_status = True
                set_service_status("dnscrypt_enabled", "true")
                notifier.success(
                    _("The DNS Crypt installation process has been completed successfully.")
                )

        case "ntp":
            config.read(MAIN_CONFIG_FILE)

            if config["Services"]["ntp_enabled"] == "true":
                typer.confirm(
                    _("Seems like you already have {service} installed. Do you want to reinstall it?")
                    .format(service="a NTP Server"),
                    abort=True,
                )

            action = NtpAction(MAIN_FOLDER)
            action.set_env(config)

            if runner.run(action):
                installation_status = True
                set_service_status("ntp_enabled", "true")
                notifier.success(
                    _("The NTP Server installation process has been completed successfully.")
                )

    return installation_status


@sas.command()
def ssl(
        action: Annotated[
            SslAction,
            typer.Option(
                case_sensitive=False,
                help=_("Generate,request or renew your SAS Let'sEncrypt certificates."),
            ),
        ]
):
    """
    This command offers functionality to generate self-signed keys, request LetsEncrypt certificates
    using the HTTP challenge, renew existing certificates, and check the status of the current certificates.
    """
    verification_for_an_upgrade()
    config.read(MAIN_CONFIG_FILE)

    match action:
        case "request":
            action = RequestLetsEncryptAction(MAIN_FOLDER)
            action.set_env(config)
            is_success = runner.run(action)

            if is_success:
                public_ip = get_public_ip(config["General"]["domain"])
                if public_ip != config["Network"]["public_ip"]:
                    config["Network"]["public_ip"] = public_ip
                    save_config(MAIN_CONFIG_FILE)
        case "renew":
            action = RenewLetsEncryptAction(MAIN_FOLDER)
            action.set_env(config)
            is_success = runner.run(action)
        case "status":
            verify_ssl_certificate(config["General"]["domain"])
            is_success = True
        case _:


            action = GenerateSelfSignedAction(MAIN_FOLDER)
            action.set_env(config)
            is_success = runner.run(action)

    if is_success:
        notifier.info(_("Success"))
    else:
        notifier.error(_("Error"))


@sas.command()
def license(
        action: Annotated[
            LicenseAction,
            typer.Option(
                case_sensitive=False,
                help=_("Activate this appliance's license, or show its current state."),
            ),
        ],
        code: Annotated[
            str | None,
            typer.Option(help=_("License code. Prompted for if neither option is given.")),
        ] = None,
        key_file: Annotated[
            str | None,
            typer.Option(help=_("Path to a .key license file on this host.")),
        ] = None,
        force: Annotated[
            bool,
            typer.Option(help=_("Replace an existing activation.")),
        ] = False,
):
    """
    Activate this appliance against the license server, or report its state.

    Activation is performed by the license watcher, which holds this instance's
    key; sas-cli collects the claim and reports the outcome. The domain is taken
    from this appliance's configuration and is never typed.
    """
    verification_for_an_upgrade()
    config.read(MAIN_CONFIG_FILE)

    try:
        match action:
            case LicenseAction.status:
                result = license_watcher.status()
            case _:
                domain = config["General"].get("domain", "")
                if not domain:
                    notifier.error(
                        _("This appliance has no configured domain. Run "
                          "'sas-cli init' first, then activate.")
                    )
                    return
                claim = resolve_claim(code, key_file)
                result = license_watcher.activate(
                    claim, domain, force=force
                )
    except license_watcher.WatcherNotInstalled as exc:
        notifier.error(
            _("The license watcher is not installed on this appliance ({detail}).")
            .format(detail=exc)
        )
        return

    if result.stdout:
        console.print(result.stdout, markup=False, highlight=False)

    if action != LicenseAction.status and result.ok:
        # install-license-watcher enables the unit but does not start it
        # (see that role's tasks/main.yml). On `init`, a reboot follows
        # immediately and the enabled unit starts there -- but this command
        # is also the documented "activate later" path
        # (`sas-cli license --action=activate` on an already-running
        # appliance), which has no reboot. Without this, a successful
        # activation here left the operator with no running watcher, and no
        # telemetry, until whatever next unrelated reboot happened.
        # A start failure must not fail this command: the activation itself
        # already succeeded against the license server, and re-running it
        # would consume another claim.
        started, start_detail = license_watcher.start_service()
        if not started:
            notifier.warning(
                _("License activated, but the '{unit}' service could not be started "
                  "automatically ({detail}). Start it by hand: systemctl start {unit}.")
                .format(unit=license_watcher.SERVICE_UNIT, detail=start_detail)
            )

    severity, message = license_watcher.describe(result)
    getattr(notifier, severity)(message)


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
    """

    while True:
        if not validate_password(password):
            notifier.warning(
                _("SAS Admin password has wrong structure. Please provide a valid password.\n"
                  " Password rules:\n"
                  "   - Has minimum 8 characters in length.\n"
                  "   - First character must be alphanumeric (A-Z, a-z, 0-9).\n"
                  "   - At least one uppercase English letter.\n"
                  "   - At least one lowercase English letter.\n"
                  "   - At least one digit.\n"
                  "   - At least one of these special characters: # @ -\n"
                  "   - Allowed characters only: A-Z, a-z, 0-9, # @ -\n"
                  " You can change to any password later via the SAS console UI.\n"
                  )
            )

            password = typer.prompt(
                "Password",
                default=get_random_password(24, True),
                show_default=True,
                confirmation_prompt=True,
                hide_input=True
            )
        else:
            break

    action = ChangePasswordAction(MAIN_FOLDER)

    db_prefix = "sp_"

    try:
        sas_environments = docker_client.get_service_env("sas_console")
        db_prefix = sas_environments['SAS_DB_PREFIX']
    except KeyError:
        pass

    action.set_env({"name": name, "password": password, "sas_db_prefix": db_prefix})

    if runner.run(action):
        notifier.info(
            _("The password for user '{name}' has been changed successfully").format(name=name))
    else:
        notifier.error(
            _("The 'password change' task has been failed. Please review the highlighted deployment issues. "
              "If you can't resolve them, please contact us.")
        )


@sas.command()
def backup(
        path: Annotated[
            Path,
            typer.Option(
                exists=True,
                dir_okay=True,
                writable=True,
                resolve_path=True,
                help=_("The PATH to the folder where the backup file will be stored."),
            ),
        ]
):
    """
    SAS backup features are used to back up and store all the necessary data and configuration values
    to restore an SAS server on a different host in case of server corruption.
    """
    verification_for_an_upgrade()
    if path is None:
        notifier.error(
            _("Wrong PATH. Please provide a valid PATH to the folder for creating a backup.")
        )
    elif path.is_file():
        notifier.error(
            _("Wrong PATH. Provided PATH is a file. Please provide a valid PATH to the folder for creating a backup.")
        )
    elif not path.exists():
        notifier.error(
            _("The PATH doesn't exist. Please provide a valid PATH to the folder for creating a backup.")
        )
    else:
        notifier.info(
            _("Creating SAS backup file in directory '{path}'").format(path=path))

    current_date = datetime.datetime.now()
    backup_name = (
        _("sas_backup_{version}_{c_date}_{random}.tar.gz")
        .format(version=config['General']['sas_version'], random=get_random_password(6),
                c_date=current_date.strftime('%Y-%m-%d'))
    )

    registry_password = get_registry_password(
        config["Docker-Registry"]["registry_domain"], Path.home()
    )

    try:
        config.add_section('Additional')
    except configparser.DuplicateSectionError:
        pass

    config.set('Additional', 'registry_password', registry_password)
    config.set('Additional', 'backup_folder', str(path))
    config.set('Additional', 'backup_name', backup_name)
    config.set('Additional', 'config_file', str(MAIN_CONFIG_FILE))

    if config["Services"]["openfire_enabled"] == "true":
        openfire_environments = docker_client.get_service_env("openfire_mysql")

        if openfire_environments:
            secret_version = docker_client.get_secret_version(
                'sas_console',
                'secure-admin-password',
                config["General"]["sas_version"]
            )

            root_password = docker_client.get_secret(
                f"openfire-root-password-{secret_version}"
            )

            user_password = docker_client.get_secret(
                f"openfire-user-password-{secret_version}"
            )

            config.set('Additional', 'openfire_database_name', openfire_environments['MYSQL_DATABASE'])
            config.set('Additional', 'openfire_user_name', openfire_environments['MYSQL_USER'])
            config.set('Additional', 'openfire_user_password', user_password)
            config.set('Additional', 'openfire_root_password', root_password)

    proxy_config = docker_client.get_proxy_config()

    if proxy_config is False:
        pass
    else:
        put_to_config("backup/playbooks/templates/haproxy.cfg", proxy_config["data"])
        config.set('Additional', 'haproxy_cfg', "true")

    passwords = {
        "SECURE_ADMIN_PASSWORD": "secure-admin-password-",
        "ROOT_PASSWORD": "root-password-",
        "LDAP_PASSWORD": "ldap-password-",
        "MASTER_PASSWORD": "master-password-",
        "USER_PASSWORD": "user-password-",
        "SAS_ENCRYPTION_PASSWORD": "sas-encryption-password-",
    }

    secret_version = docker_client.get_secret_version(
        'sas_console',
        'secure-admin-password',
        config["General"]["sas_version"]
    )

    for label in passwords.items():
        secret = docker_client.get_secret(
            f"{label[1]}{secret_version}"
        )
        config.set('Additional', label[0].lower(), secret)

    action = BackupAction(MAIN_FOLDER)
    action.set_env(config)

    if runner.run(action):
        notifier.info(
            _("The backup file had been created successfully. Please copy '{backup_name}' to the new host "
              "and restore it with 'sas-cli restore' function")
            .format(backup_name=backup_name)
        )
    else:
        notifier.error(
            _("The 'backup' task has been failed. Please review the highlighted issues. "
              "If you can't resolve them, please contact us.")
        )


@sas.command()
def restore(
        file: Annotated[
            Path,
            typer.Option(
                help=_("The PATH to your backup file."),
                exists=True,
                file_okay=True,
                readable=True,
                resolve_path=True,
            ),
        ] = None
):
    """
    Restore from the backup file feature allows the simple restoration of your SAS backup in only a few steps.
    With user-friendly prompts and an intuitive interface, this functionality ensures a hassle-free process,
    getting your system up and running swiftly after any unexpected events or data mishaps.
    """
    verification_for_an_upgrade()
    if file is None:
        notifier.error(
            _("File undefined. Please provide a valid PATH to back up the file.")
        )
    elif file.is_dir():
        notifier.error(
            _("The provided file is a directory. Please provide a valid PATH to backup the file.")
        )
    elif not file.exists():
        notifier.error(
            _("The file doesn't exist. Please provide a valid PATH to back up the file.")
        )
    else:
        notifier.info(_("Restoring SAS from the backup file '{file}'").format(file=file))

    if not is_installed():
        notifier.error(
            _("Seems like you don't have any installed version of SAS on your server. "
              "Please install it first with 'sas-cli init' command")
        )

    try:
        if os.path.exists(SAS_RESTORE_FOLDER):
            shutil.rmtree(SAS_RESTORE_FOLDER)

        os.mkdir(SAS_RESTORE_FOLDER)
    except OSError:
        notifier.error(
            _("Can't create a  temporary folder for the sas restore process. "
              "Please check that folder '/opt/sas/tmp' exists and can be writable")
        )

    if not tarfile.is_tarfile(file):
        notifier.error(
            _("The provided file is not a tar.gz archive. Please provide a valid PATH to back up the file.")
        )

    try:
        with tarfile.open(file) as archive:
            safe_extractall(archive, SAS_RESTORE_FOLDER)
    except UnsafeArchiveError:
        notifier.error(
            _("The backup archive contains unsafe file paths that would be written "
              "outside '{folder}' and was rejected. Please provide a trusted backup file.")
            .format(folder=SAS_RESTORE_FOLDER)
        )
    except (OSError, tarfile.ExtractError, tarfile.TarError):
        notifier.error(
            _("Can't extract an archive to '{folder}' directory. "
              "Please check that folder '{folder}' exists and it's writable")
            .format(folder=SAS_RESTORE_FOLDER)
        )

    if not (
            os.path.exists(f"{SAS_RESTORE_FOLDER}/sas-cli.conf")
            or os.path.exists(f"{SAS_RESTORE_FOLDER}/sas/mysql/backup.sql.tar.gz")
            or os.path.exists(f"{SAS_RESTORE_FOLDER}/sas/storage/data.tar.gz")
    ):
        notifier.error(
            _("Wrong backup file structure. "
              "One of required files doesn't exists: sas-cli.conf, sas/mysql/backup.sql.tar.gz "
              "or sas/storage/data.tar.gz. Please provide a valid backup file")
        )

    old_config = configparser.ConfigParser()
    old_config.read(f"{SAS_RESTORE_FOLDER}/sas-cli.conf")

    # installing all required services
    if old_config["Services"]["portainer_enabled"] == "true" and config["Services"]["portainer_enabled"] == "false":
        install(service=OptionalSasApplication("portainer"))

    if old_config["Services"]["openfire_enabled"] == "true" and config["Services"]["openfire_enabled"] == "false":
        install(service=OptionalSasApplication("openfire"))

    if old_config["Services"]["grafana_enabled"] == "true" and config["Services"]["grafana_enabled"] == "false":
        install(service=OptionalSasApplication("grafana"))

    if old_config["Services"]["homer_enabled"] == "true" and config["Services"]["homer_enabled"] == "false":
        install(service=OptionalSasApplication("homer"))

    if old_config["Services"]["kamailio_enabled"] == "true" and config["Services"]["kamailio_enabled"] == "false":
        install(service=OptionalSasApplication("kamailio"))

    if old_config["Services"]["ntp_enabled"] == "true" and config["Services"]["ntp_enabled"] == "false":
        install(service=OptionalSasApplication("ntp"))

    if old_config["Services"]["dnscrypt_enabled"] == "true" and config["Services"]["dnscrypt_enabled"] == "false":
        install(service=OptionalSasApplication("dnscrypt"))

    try:
        config.add_section('Additional')
    except configparser.DuplicateSectionError:
        pass

    config.set('Additional', 'sas_db_prefix', "sp_")
    config.set('Additional', 'backup_folder', SAS_RESTORE_FOLDER)
    config.set(
        'Additional',
        'secret_version',
        docker_client.get_secret_version(
            'sas_console',
            'secure-admin-password',
            config["General"]["sas_version"]
        )
    )

    if old_config["Services"]["openfire_enabled"] == "true":
        config.set('Additional', 'root_password', old_config['Openfire']['root_password'])
        config.set('Additional', 'user_password', old_config['Openfire']['user_password'])
        config.set('Additional', 'database_name', old_config['Openfire']['database_name'])
        config.set('Additional', 'user_name', old_config['Openfire']['user_name'])

    action = RestoreAction(MAIN_FOLDER)
    action.set_env(config)

    if runner.run(action):
        notifier.info(_("Success"))
    else:
        notifier.error(_("Failed"))


@sas.command(hidden=True)
def migrate(
        path: Annotated[
            Path,
            typer.Option(
                help=_("The PATH to the folder with an update. "
                       "It should `contain 'roles' and 'vars' folders, and an 'update.yml' file.")
            ),
        ] = None,
        external: Annotated[
            bool, typer.Option(help="Is this update from an external folder?")
        ] = False,
):
    """
    Run Migrations for SAS version
    """
    config.read(MAIN_CONFIG_FILE)

    if external:
        if path is None:
            notifier.error(
                _("Wrong PATH. Please provide a valid PATH to the folder with an update.")
            )
        elif path.is_file():
            notifier.error(
                _("The provided PATH is a file. Please provide a valid PATH to the folder with an update.")
            )
        elif not path.exists():
            notifier.error(
                _("The provided PATH doesn't exist. Please provide a valid PATH to the folder with an update.")
            )

        if (
                not os.path.exists(f"{path}/playbooks/")
                or not os.path.exists(f"{path}/sas-cli.conf")
                or not os.path.exists(f"{path}/playbooks/migrate.yml")
        ):
            notifier.error(
                _("The provided PATH doesn't have correct migration files. "
                  "Please provide a valid PATH to the folder with an update.")
            )

        old_config = configparser.ConfigParser()
        old_config.read(f"{path}/sas-cli.conf")

        try:
            new_version = old_config["General"]["sas_version"]
            if parse(new_version) > parse(config["General"]["sas_version"]):
                if not os.path.exists(f"{MAIN_FOLDER}/migrate/{new_version}"):
                    shutil.move(
                        path,
                        f"{MAIN_FOLDER}/migrate/"
                    )
                    os.rename(
                        f"{MAIN_FOLDER}/migrate/{path.name}",
                        f"{MAIN_FOLDER}/migrate/{new_version}"
                    )
        except KeyError:
            notifier.error(_("Can't read configuration file for the new migration"))
        except OSError:
            notifier.error(_("Can't move migration files to {folder}/migrate/").format(folder=MAIN_FOLDER))

    config.read(MAIN_CONFIG_FILE)

    # Existing appliances never run `init` again, so this is the only place
    # that ever generates the licence watcher's DB credentials for them.
    # ensure_license_credentials() is idempotent (generates once, never
    # rotates), so this is safe to call on every migrate run, not only the one
    # that happens to install the watcher role.
    ensure_license_credentials()

    # SAS_DB_PREFIX: an appliance upgrading from a release that predates this
    # fix will not have config['Additional']['sas_db_prefix'] at all -- it
    # may not even have the 'Additional' section. apply_sas_db_prefix_default()
    # defaults it the same way `init` does (see SAS_DB_PREFIX_DEFAULT's
    # comment) and never overwrites a value that is already there (e.g. one
    # restore() or a previous migrate() run already set).
    apply_sas_db_prefix_default(config)

    save_config(MAIN_CONFIG_FILE)

    sas_version = config["General"]["sas_version"]

    available_migrations = os.listdir(f"{MAIN_FOLDER}/migrate/")

    available_migrations.sort()

    available_migrations = [
        folder for folder in available_migrations
        if re.match(r'^\d+(\.\d+)+$', folder) and parse(folder) > parse(sas_version)
    ]

    if len(available_migrations) == 0:
        notifier.set_abort(True)
        notifier.warning(_("You have the latest version of SAS on your server."))

    secret_version = docker_client.get_secret_version(
        'sas_console',
        'secure-admin-password',
        config["General"]["sas_version"]
    )

    playbook_vars = {
        "MAIN_CONFIG_FILE": MAIN_CONFIG_FILE,
        "MAIN_FOLDER": MAIN_FOLDER,
        "SECRET_VERSION": secret_version
    }
    for section_name in config.sections():
        for name, value in config.items(section_name):
            playbook_vars[name.upper()] = value
    # Same rename `init` applies (see ensure_license_credentials and its call
    # in `init`): config stores this under `license_user_password`, which the
    # loop above flattens to LICENSE_USER_PASSWORD -- not the LICENSE_USER /
    # LICENSE_PASSWORD names the install-license-watcher role's template
    # reads.
    #
    # LICENSE_SERVER_URL does NOT flatten automatically here, despite this
    # comment previously claiming it does: that only happens if `config` has
    # read the packaged resource/sas-cli.conf, which sets it under [General].
    # migrate() reads only MAIN_CONFIG_FILE -- an existing appliance's own
    # config -- and an appliance upgrading from a pre-activation release
    # (e.g. 3.13.5) has no license_server_url key there at all. Left
    # unhandled, the play fails on AnsibleUndefinedVariable and migrate()
    # deletes the migration directory in the except branch below, making the
    # failure unretryable. Set it explicitly with the same fallback the
    # packaged config ships.
    playbook_vars["LICENSE_USER"] = LICENSE_DB_USER
    playbook_vars["MYSQL_DATABASE"] = SAS_DATABASE_NAME
    playbook_vars["LICENSE_PASSWORD"] = config["Password"]["license_user_password"]
    playbook_vars["LICENSE_SERVER_URL"] = config.get(
        "General", "license_server_url", fallback=DEFAULT_LICENSE_SERVER_URL
    )
    # SAS_DB_PREFIX is defaulted into config['Additional'] earlier in this
    # function (see the block right after ensure_license_credentials()), so
    # it is always known by this point; the loop over config.sections()
    # above already flattened it into playbook_vars. This check stays as a
    # defensive no-op, matching the equivalent block in init().
    if config.has_option("Additional", "sas_db_prefix"):
        playbook_vars["SAS_DB_PREFIX"] = config["Additional"]["sas_db_prefix"]

    for migration in available_migrations:
        action = RunMigrationAction(MAIN_FOLDER)
        action.set_base_dir(f"{MAIN_FOLDER}/migrate/{migration}/playbooks")

        old_config = configparser.ConfigParser()
        old_config.read(f"{MAIN_FOLDER}/migrate/{migration}/sas-cli.conf")

        for section_name in old_config.sections():
            for name, value in old_config.items(section_name):
                playbook_vars[name.upper()] = value

        playbook_vars_string = yaml.safe_dump(
            playbook_vars,
            default_flow_style=False,
            allow_unicode=True,
            sort_keys=False,
        )

        action.set_config(playbook_vars_string)

        if runner.run(action):
            notifier.info(
                _("Your SAS instance was successfully updated to version {migration}").format(migration=migration)
            )
            config.read(MAIN_CONFIG_FILE)
            config["General"]["sas_version"] = migration
            save_config(MAIN_CONFIG_FILE)
        else:
            shutil.rmtree(f"{MAIN_FOLDER}/migrate/{migration}")
            notifier.error(
                _("The {migration} version update failed. Please review the highlighted deployment issues. "
                  "If you can't resolve them, please contact us.")
                .format(migration=migration)
            )


@sas.command()
def uninstall(
        service: Annotated[
            OptionalSasApplication,
            typer.Option(case_sensitive=False, help="Optional Service to un-install"),
        ],
):
    """
    This command provides the capability to remove extra SAS services from your server.
    """
    process_status = False

    verification_for_an_upgrade()

    config.read(MAIN_CONFIG_FILE)

    if config["Services"][f"{service.value}_enabled"] == "true":
        typer.confirm(
            _("Do you want to uninstall continue?"),
            abort=True,
        )
    else:
        notifier.error(_("The service is not installed"))

    action = None

    match service:
        case "openfire":
            action = OpenfireUninstallAction(MAIN_FOLDER)
        case "kamailio":
            action = KamailioUninstallAction(MAIN_FOLDER)
        case "portainer":
            action = PortainerUninstallAction(MAIN_FOLDER)
        case "grafana":
            action = GrafanaUninstallAction(MAIN_FOLDER)
        case "homer":
            action = HomerUninstallAction(MAIN_FOLDER)
        case "dnscrypt":
            action = DnsCryptUninstallAction(MAIN_FOLDER)
        case "ntp":
            action = NtpUninstallAction(MAIN_FOLDER)
        case _:
            notifier.error(
                _("Service name '{service}' is invalid").format(service=service.value)
            )

    if action is not None:
        action.set_env(config)

        if runner.run(action):
            process_status = True
            set_service_status(f"{service.value}_enabled", "false")
            notifier.success(
                _("Service has been uninstalled successfully.")
            )

    return process_status


if __name__ == "__main__":
    sas()
