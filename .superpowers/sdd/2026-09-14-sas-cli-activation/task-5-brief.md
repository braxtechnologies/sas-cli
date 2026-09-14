### Task 5: The licence database user and procedures

**Files:**
- Create: `sas_cli/resource/ansible/init/playbooks/roles/docker-configs/templates/sas/license-init.sh`
- Modify: `sas_cli/resource/ansible/init/playbooks/roles/docker-configs/tasks/main.yml:14-27` (add to the template loop)
- Modify: `sas_cli/resource/ansible/init/playbooks/roles/docker-stack/templates/docker-stack-sas.yml` (mount the config into mysql)

**Interfaces:**
- Consumes: `LICENSE_USER`, `LICENSE_PASSWORD`, `MYSQL_DATABASE` from the environment.
- Produces: `sas_license` with `EXECUTE` on three procedures, and the procedures themselves.

- [ ] **Step 1: Write the init script**

`license-init.sh`, beside `new-backup-user.sh`. The procedure bodies are the
ones in `sas`'s `common/migrations/m260914_120000_license_watcher_procedures.php`
@ `fd3d2bd`; each is preceded by `DROP PROCEDURE IF EXISTS` so whichever of the
two paths runs last wins harmlessly.

```bash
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
set -e

mysql -u root -p"$(cat "$MYSQL_ROOT_PASSWORD_FILE")" "$MYSQL_DATABASE" <<SQL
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
```

`SAS_DB_PREFIX` is empty on a stock install; it is expanded by the shell before
the SQL reaches mysql, exactly as `new-backup-user.sh` does.

- [ ] **Step 2: Add it to the template loop**

In `docker-configs/tasks/main.yml`, add `- sas/license-init.sh` to the `loop:`
of the `Copy templates to tmp folder` task (currently ending
`- logs/filebeat.yml`).

- [ ] **Step 3: Mount it into the mysql service**

In `docker-stack-sas.yml`, in the `mysql` service's `configs:` list, after the
`new-backup-user.sh` entry:

```yaml
      - source: license-init.sh-{{ SAS_VERSION }}
        target: /docker-entrypoint-initdb.d/license-init.sh
        mode: 0755
```

- [ ] **Step 4: Verify the script is valid shell**

Run: `bash -n sas_cli/resource/ansible/init/playbooks/roles/docker-configs/templates/sas/license-init.sh`
Expected: no output, exit 0.

- [ ] **Step 5: Commit**

```bash
git add sas_cli/resource/ansible/init/playbooks/roles/docker-configs sas_cli/resource/ansible/init/playbooks/roles/docker-stack
git commit -m "feat(licence): create the licence db user and its three procedures"
```

---

