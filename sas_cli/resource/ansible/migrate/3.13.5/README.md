# Changelog

## v3.13.5

### Server

#### Improvements

- Portainer upgraded to 2.41.0-alpine
- Grafana stack upgraded to release-3.13.5 (grafana, prometheus, alertmanager, node-exporter, dockerd-exporter, caddy)
- HAProxy edge proxy (proxy_proxy) upgraded to release-3.13.5
- Updater stack (updater_ssl, updater_logs) upgraded to release-3.13.5
- Openfire server upgraded to release-3.13.5; openfire_backup image upgraded to mysql-backup:release-3.13.5-copy
- Full sas stack upgraded to release-3.13.5: sas_storage, sas_code, sas_rabbitmq, sas_memcached, sas_lsc, sas_ldap, sas_api, sas_sas, sas_console, sas_backup (mysql-backup:release-3.13.5). api/sas/console are stop-then-restart cycled around the code and image swap (existing pattern).
- VoIP stack upgraded to release-3.13.5: voip_kamailio upgraded; voip_pg_primary and voip_pg_backup replaced with upstream `postgres:18.3-alpine3.23` (dropped the custom postgresql/postgresql-dump registry images). The stack is stopped and redeployed from the new template; initdb runs `kamailio.sql` clean. **No pre-migration database data is preserved** — the legacy cluster directory is moved to `/opt/sas/voip/postgresql.legacy.bak` as a manual safety net (delete after verification). Gated on KAMAILIO_ENABLED.
- Homer stack upgraded to release-3.13.5: homer_heplify-server, homer_homerweb. Gated on HOMER_ENABLED. (homer_homer-db remains on timescale/timescaledb:latest-pg11 — third-party, not bumped.)
- cAdvisor upgraded to v0.51.0
- MariaDB upgraded from 10.5.23 to 12.2.2 for sas_mysql and openfire_mysql; sas_backup and openfire_backup are restarted pre-flight to capture a fresh dump. Each mysql service now bind-mounts /var/log/sas/{mysql,openfire-mysql} to /var/log/mysql, has a mariadb-admin ping healthcheck, and runs `mariadb-upgrade --force` post-restart to finalize the major-version migration of system tables.
- Elasticsearch and Filebeat upgraded from 7.17.16 to 9.3.2; xpack security disabled to preserve current http/no-auth ingestion. **Existing Elasticsearch data directory (/var/log/sas/elasticsearch) is wiped during migration since 9.x cannot read 7.x indices.**
