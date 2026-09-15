# Changelog

## v3.14.0 — Licence activation

This migration brings the licence-activation stack changes to appliances
that were already running before `docker-stack-sas.yml` gained them, and
installs the licence watcher.

Originally written against the `3.13.6` (LCC → SAS rename) migration on the
assumption that 3.13.6 had not yet shipped. It has, so this work was moved
into its own `3.14.0` directory: `migrate` only runs a directory whose
version is strictly greater than the appliance's installed `sas_version`,
and an appliance already on 3.13.6 would otherwise never receive it.

### What the migration changes on an instance

- **`sas_mysql`**: publishes `3306` (host mode, mitigated by a host iptables
  rule — see `playbooks/files/sas-mysql-firewall.sh` — restricting it to
  loopback), attaches the `license-password-<SECRET_VERSION>` secret and the
  `LICENSE_USER` / `LICENSE_PASSWORD_FILE` / `SAS_DB_PREFIX` env vars.
- **`sas_sas` / `sas_console`**: mounts `/opt/sas/socket` and adds the `sas`
  group so the licence watcher's control socket is reachable.
- **Licence database**: creates the `sas_license` MySQL user and the
  `get_usage_snapshot` / `set_license_identity` / `update_license` stored
  procedures directly against the live database, via the
  `install-license-watcher` role's `docker exec` tasks. This is now the only
  mechanism that creates them, on both the fresh-install and upgrade paths —
  the earlier `docker-entrypoint-initdb.d` fresh-install bootstrap script has
  been removed: it ran at MariaDB's first container start, before the SAS
  application had created `${SAS_DB_PREFIX}account`, so its guard always
  refused and it never created anything.
- **Licence watcher**: installs the watcher binary, its config and its
  systemd unit via the `init/playbooks/roles/install-license-watcher` role.
- **Firewall**: installs `/usr/local/bin/sas-mysql-firewall.sh` and the
  `sas-mysql-firewall.service` unit that re-applies it on every boot.

### Config

`sas-cli.conf` carries `sas_version = 3.14.0` (both `[General]` and
`[Version]`) and the production `license_server_url =
https://portal.vigile.io`. `migrate` layers this over the appliance's
existing config.
