#!/bin/bash
# Creates the licence database user and the three procedures the licence watcher
# calls. Runs once, at first container start, from /docker-entrypoint-initdb.d.
#
# An installed appliance gets the same procedures from the sas repository's Yii
# migration m260914_120000. Both paths must produce the same definitions; each
# DROPs before CREATEing so the later one simply wins.
#
# The user gets EXECUTE on exactly these three procedures and no table
# privileges at all. That is what makes the watcher's "no own SQL" rule
# structural rather than a convention it could quietly break.
#
# The mariadb entrypoint SOURCES this file (like its sibling new-backup-user.sh)
# rather than executing it -- hence no `set -e` here, which would otherwise leak
# into the entrypoint's own shell and abort the rest of initialisation on any
# later unrelated non-zero return, and hence mysql_note/docker_process_sql,
# which are entrypoint functions this file does not define.
#
# CROSS-FILE INVARIANT: an already-running mariadb container does NOT re-run
# /docker-entrypoint-initdb.d on restart, so `sas-cli migrate` cannot rely on
# this file to create the user/procedures on an appliance that was already
# deployed -- it re-creates them itself, once, via `docker exec` into the
# live mysql container. That second copy lives in
# sas_cli/resource/ansible/migrate/3.13.6/playbooks/roles/migrate/tasks/main.yml
# (the "LICENSE - Create the licence database user and stored procedures"
# task). The SQL block there (CREATE USER through FLUSH PRIVILEGES) MUST
# stay byte-identical to the SQL block below -- two copies of the same SQL
# in different languages is exactly how the SAS_DB_PREFIX default-value bug
# happened in the first place (see sas_cli/main.py's SAS_DB_PREFIX_DEFAULT).
# tests/test_license_sql_consistency.py fails the build if they drift apart.

if [ -n "$LICENSE_PASSWORD_FILE" ] && [ -r "$LICENSE_PASSWORD_FILE" ]; then
  LICENSE_PASSWORD="$(cat "$LICENSE_PASSWORD_FILE")"
fi

if [ -n "$LICENSE_USER" ] && [ -n "$LICENSE_PASSWORD" ] && [ -n "$MYSQL_DATABASE" ]; then
  # SAS_DB_PREFIX may be unset/empty (there is no known-correct default for
  # it -- see sas_cli/main.py's init()/migrate()), and the heredoc below is
  # unquoted, so a wrong or missing prefix silently expands to a table name
  # that does not exist. CREATE PROCEDURE does not validate the tables it
  # references, so that would succeed here and only fail hours later, at the
  # first get_usage_snapshot call, with ER_NO_SUCH_TABLE. Check the account
  # table exists first and refuse loudly instead of creating anything.
  account_table="${SAS_DB_PREFIX}account"
  account_table_exists="$(docker_process_sql --database="$MYSQL_DATABASE" \
    --skip-column-names -e "SHOW TABLES LIKE '${account_table}'" 2>/dev/null)"

  if [ -z "$account_table_exists" ]; then
    mysql_note "License user/procedures NOT created: table '${account_table}' does not exist in database '${MYSQL_DATABASE}' (SAS_DB_PREFIX='${SAS_DB_PREFIX}'). Check SAS_DB_PREFIX and re-run."
  else
    mysql_note "Creating '$LICENSE_USER' user..."
    docker_process_sql --database="$MYSQL_DATABASE" <<SQL
CREATE USER IF NOT EXISTS '${LICENSE_USER}'@'%' IDENTIFIED BY '${LICENSE_PASSWORD}';

DROP PROCEDURE IF EXISTS get_usage_snapshot;
DROP PROCEDURE IF EXISTS update_license;
DROP PROCEDURE IF EXISTS set_license_identity;

DELIMITER dddd

CREATE PROCEDURE get_usage_snapshot(IN p_window_days INT)
BEGIN
    SELECT
        COUNT(*) AS enrolled,
        COALESCE(SUM(\`lastSyncDate\` >  DATE_SUB(NOW(), INTERVAL p_window_days DAY)), 0) AS active_in_window,
        COALESCE(SUM(\`lastSyncDate\` <= DATE_SUB(NOW(), INTERVAL p_window_days DAY)), 0) AS idle
    FROM ${SAS_DB_PREFIX}account
    WHERE \`lastSyncDate\` IS NOT NULL
    AND \`deviceUid\` != ''
    AND \`status\` != 0;
END dddd

CREATE PROCEDURE set_license_identity(IN p_licenseId VARCHAR(255))
BEGIN
    DELETE FROM ${SAS_DB_PREFIX}eav_settings WHERE entity = 19 AND attribute = 'licenseId';
    INSERT INTO ${SAS_DB_PREFIX}eav_settings (entity, attribute, value) VALUES
        (19, 'licenseId', p_licenseId);
END dddd

CREATE PROCEDURE update_license(
    IN p_licenseExpirationDate VARCHAR(255),
    IN p_licenseAccounts VARCHAR(255),
    IN p_licenseStatus VARCHAR(255),
    IN p_licenseLabel VARCHAR(255),
    IN p_licenseSupport VARCHAR(255),
    IN p_licenseSupportEndDate VARCHAR(255)
)
BEGIN
    DELETE FROM ${SAS_DB_PREFIX}eav_settings WHERE entity = 19 AND attribute IN
        ('licenseExpirationDate','licenseAccounts','licenseStatus','licenseLabel',
         'licenseLastValidationDate','licenseSupport','licenseSupportEndDate');

    INSERT INTO ${SAS_DB_PREFIX}eav_settings (entity, attribute, value) VALUES
        (19, 'licenseStatus', p_licenseStatus),
        (19, 'licenseLastValidationDate', NOW()),
        (19, 'licenseLabel', p_licenseLabel);

    IF p_licenseExpirationDate <> 'NULL' THEN
        INSERT INTO ${SAS_DB_PREFIX}eav_settings (entity, attribute, value) VALUES
            (19, 'licenseExpirationDate', p_licenseExpirationDate);
    END IF;

    IF p_licenseAccounts <> 'NULL' THEN
        INSERT INTO ${SAS_DB_PREFIX}eav_settings (entity, attribute, value) VALUES
            (19, 'licenseAccounts', p_licenseAccounts);
    END IF;

    IF p_licenseSupportEndDate <> 'NULL' THEN
        INSERT INTO ${SAS_DB_PREFIX}eav_settings (entity, attribute, value) VALUES
            (19, 'licenseSupportEndDate', p_licenseSupportEndDate);
    END IF;

    IF p_licenseSupport <> 'NULL' THEN
        INSERT INTO ${SAS_DB_PREFIX}eav_settings (entity, attribute, value) VALUES
            (19, 'licenseSupport', p_licenseSupport);
    END IF;
END dddd

DELIMITER ;

GRANT EXECUTE ON PROCEDURE \`${MYSQL_DATABASE}\`.get_usage_snapshot TO '${LICENSE_USER}'@'%';
GRANT EXECUTE ON PROCEDURE \`${MYSQL_DATABASE}\`.update_license TO '${LICENSE_USER}'@'%';
GRANT EXECUTE ON PROCEDURE \`${MYSQL_DATABASE}\`.set_license_identity TO '${LICENSE_USER}'@'%';
FLUSH PRIVILEGES;
SQL
  fi
else
  mysql_note "You do not set LICENSE_USER and LICENSE_PASSWORD_FILE for your deployment."
fi

# This file is SOURCED by the mariadb entrypoint (see the header comment), so
# without this, LICENSE_PASSWORD stays set in the entrypoint's own shell for
# the rest of initdb -- readable by every script sourced after this one.
unset LICENSE_PASSWORD
