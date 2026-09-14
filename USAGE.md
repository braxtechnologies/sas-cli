# `sas-cli`

The SAS Management CLI

**Usage**:

```console
$ sas-cli [OPTIONS] COMMAND [ARGS]...
```

**Options**:

* `--help`: Show this message and exit.

**Commands**:

* `backup`: SAS backup features are used to back up...
* `cleanup`: Cleanup SAS Instance dangling images,...
* `flush`: Flush an instance from previous SAS...
* `init`: SAS Initialization.
* `install`: Install an additional service integrated with SAS.
* `password`: The "change password" feature provides...
* `restore`: Restore from the backup file feature...
* `ssl`: This command offers functionality to...
* `status`: Get the SAS docker service current state.
* `uninstall`: Remove an extra SAS service from your server.
* `version`: Print version information and quit

> The `migrate` command also exists but is hidden (`hidden=True`); it is invoked automatically by `init` when an upgrade is detected. See [`sas-cli migrate`](#sas-cli-migrate-hidden) below for the out-of-band invocation.

## `sas-cli backup`

SAS backup features are used to back up and store all the necessary data and configuration values
to restore an SAS server on a different host in case of server corruption.

**Usage**:

```console
$ sas-cli backup [OPTIONS]
```

**Options**:

* `--path PATH`: An existing, writable directory where the backup archive will be written.  [required]
* `--help`: Show this message and exit.

## `sas-cli cleanup`

Cleanup SAS Instance dangling images, logs, unused containers, networks, anonymous volumes.

**Usage**:

```console
$ sas-cli cleanup [OPTIONS]
```

**Options**:

* `--help`: Show this message and exit.

## `sas-cli flush`

Flush an instance from a previous SAS installation. Prompts for an interactive confirmation before running.

**Usage**:

```console
$ sas-cli flush [OPTIONS]
```

**Options**:

* `--help`: Show this message and exit.

## `sas-cli init`

SAS Initialization. **Fully interactive — takes no command-line options.**

Prompts for: SAS Domain name, SAS Admin username (email), SAS Admin password (with confirmation), and SAS Registry Subscription Key. Each value is validated; the command will re-prompt on invalid input.

The Subscription Key is optional and selects the edition. Supplying one deploys the licensed edition, pulling images from the private `sas` registry project. Leaving it empty deploys the free edition, which stores no registry credentials and pulls the base images anonymously from the public `sas-public` project; the six optional services published only to the private project (`openfire`, `kamailio`, `grafana`, `homer`, `ntp`, `dnscrypt`) are then unavailable. See [installation](/docs/user-guide/deployment/installation.md).

If SAS is already installed, `init` detects this and offers to **upgrade** (delegates to `migrate`) when the bundled version is newer, or to **redeploy** (delegates to `flush` + clean install) otherwise.

**Usage**:

```console
$ sas-cli init [OPTIONS]
```

**Options**:

* `--help`: Show this message and exit.

## `sas-cli install`

Install an additional service integrated with SAS.

**Usage**:

```console
$ sas-cli install [OPTIONS]
```

**Options**:

* `--service [openfire|kamailio|portainer|grafana|homer|ntp|dnscrypt]`: Optional Service to install.  [required]
* `--help`: Show this message and exit.

## `sas-cli password`

The "change password" feature provides users with the ability to update their existing passwords easily and securely. Validates the new password against the standard SAS password rules.

**Usage**:

```console
$ sas-cli password [OPTIONS] NAME
```

**Arguments**:

* `NAME`: Your SAS Admin user name (email).  [required]

**Options**:

* `--password TEXT`: The new password. Prompted (with confirmation) if not supplied on the command line.  [required]
* `--help`: Show this message and exit.

## `sas-cli restore`

Restore from the backup file feature allows the simple restoration of your SAS backup in only a few steps. With user-friendly prompts and an intuitive interface, this functionality ensures a hassle-free process, getting your system up and running swiftly after any unexpected events or data mishaps.

**Usage**:

```console
$ sas-cli restore [OPTIONS]
```

**Options**:

* `--file PATH`: Path to the `sas_backup_*.tar.gz` archive. Must exist and be readable.
* `--help`: Show this message and exit.

## `sas-cli ssl`

This command offers functionality to generate self-signed keys, request LetsEncrypt certificates using the HTTP challenge, renew existing certificates, and check the status of the current certificates.

**Usage**:

```console
$ sas-cli ssl [OPTIONS]
```

**Options**:

* `--action [request|renew|status|generate]`: Generate, request or renew your SAS Let's Encrypt certificates.  [required]
* `--help`: Show this message and exit.

## `sas-cli status`

Get the SAS docker service current state.

**Usage**:

```console
$ sas-cli status [OPTIONS]
```

**Options**:

* `--service TEXT`: Name of any Docker service running on the host (e.g. `sas_sas`, `proxy_proxy`, `sas_console`, `openfire_openfire`, …).  [required]
* `--help`: Show this message and exit.

## `sas-cli uninstall`

Remove an extra SAS service from your server. Refuses to run if the service is not currently enabled, and asks for an interactive confirmation before proceeding.

**Usage**:

```console
$ sas-cli uninstall [OPTIONS]
```

**Options**:

* `--service [openfire|kamailio|portainer|grafana|homer|ntp|dnscrypt]`: Optional Service to un-install.  [required]
* `--help`: Show this message and exit.

## `sas-cli version`

Print version information for SAS, Python, Docker, and every enabled optional service. Also notifies if a newer SAS version is bundled with the CLI.

**Usage**:

```console
$ sas-cli version [OPTIONS]
```

**Options**:

* `--help`: Show this message and exit.

## `sas-cli license`

Activate this appliance against the license server, or report its state.

**Usage**:

```console
$ sas-cli license --action=activate --code ABCD-1234-EFGH-5678-JKMC
$ sas-cli license --action=activate --key-file /tmp/license.key
$ sas-cli license --action=activate            # prompts, input hidden
$ sas-cli license --action=status
```

**Options**:

* `--action [activate|status]`: Activate this appliance's license, or show its current state.  [required]
* `--code TEXT`: License code. Prompted for if neither `--code` nor `--key-file` is given.
* `--key-file PATH`: Path to a `.key` license file on this host.
* `--force`: Replace an existing activation, which re-binds the licence to this instance and ends the previous binding.
* `--help`: Show this message and exit.

The domain is taken from this appliance's configuration; it is never typed.

Activation is performed by the license watcher, which holds this appliance's instance key. On failure, the outcome depends on how the connection failed. If the watcher reports that the license server could not be reached, nothing was activated and no claim was consumed — retrying is safe. If sas-cli's own timeout elapsed instead, the watcher was stopped mid-exchange and the outcome is unknown: the claim may or may not have been consumed. In that case, do not retry blindly. Run `sas-cli license --action=status` first to determine what actually happened.

## `sas-cli migrate` *(hidden)*

Run migrations for SAS version. Hidden from `--help` because it is usually invoked automatically by `init` when an upgrade is detected. Pass `--external` to apply a migration folder delivered out-of-band by support.

**Usage**:

```console
$ sas-cli migrate [OPTIONS]
```

**Options**:

* `--path PATH`: Folder containing the migration playbooks. Must contain `sas-cli.conf` and `playbooks/migrate.yml`.
* `--external / --no-external`: Set when applying a migration delivered out-of-band.  [default: no-external]
* `--help`: Show this message and exit.
