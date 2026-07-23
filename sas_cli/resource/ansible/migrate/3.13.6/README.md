# Changelog

## v3.13.6 — LCC → SAS rename

This release renames the product from **LCC** to **SAS** on
existing instances.

### What the migration changes on an instance

- **OS user/group**: ensures a `sas` user and group and re-owns the migrated trees.
- **Filesystem** (inode-preserving `mv` + backward-compat `lcc → sas` symlink):
  `/opt/lcc → /opt/sas`, `/var/log/lcc → /var/log/sas`, `/etc/lcc → /etc/sas`.
  Running containers keep their bind mounts, so services are **not** stopped for the move.
- **SSL symlinks**: `/etc/ssl/{letsencrypt,selfsigned}` repointed to `/opt/sas/ssl/...`.
- **Config**: `/etc/sas/sas-cli.conf` created from the existing config (with an
  `lcc-cli.conf → sas-cli.conf` compat symlink); `[General] sas_version = 3.13.6`,
  `registry_domain = registry.braxtech.net`, `registry_project = sas`,
  `sas_code_version = release-3.13.6`; legacy `lcc_version` key dropped.
- **CLI**: installs the renamed `sas-cli` into `/usr/local/lib/sas`
  (compat symlink `/usr/local/lib/lcc → /usr/local/lib/sas`).
- **Updater**: installs `/usr/local/bin/sas-update-watcher` +
  `sas.update.watcher.service` + `sas.update.watcher.conf`, enables the new unit,
  disables and removes the old `lcc.update.watcher` artifacts. Logs move to
  `/var/log/sas/updater/sasUpdater.log`.
- **Registry repoint** (see below): repoints every service to
  `registry.braxtech.net/sas`.

Docker **service/stack** names are unchanged — they were already `sas_*`, `proxy_*`,
`grafana_*`, `openfire_*`, `voip_*`, `homer_*`, `logs_*`, `updater_*`, `portainer_*`.