## Commits
4f52845 fix(licence): the entrypoint sources this script, so behave like it's sourced
dd0cd9e fix(licence): register and clean up the license-init.sh docker config
67127a8 feat(licence): create the licence db user and its three procedures

## Stat
 .../playbooks/roles/docker-configs/tasks/main.yml  |   9 ++
 .../docker-configs/templates/sas/license-init.sh   | 102 +++++++++++++++++++++
 .../docker-stack/templates/docker-stack-sas.yml    |   5 +
 3 files changed, 116 insertions(+)

## Diff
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
index 0000000..3acbdf5
--- /dev/null
+++ b/sas_cli/resource/ansible/init/playbooks/roles/docker-configs/templates/sas/license-init.sh
@@ -0,0 +1,102 @@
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
+mysql_note "Creating '$LICENSE_USER' user..."
+
+if [ -n "$LICENSE_USER" ] && [ -n "$LICENSE_PASSWORD" ] && [ -n "$MYSQL_DATABASE" ]; then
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
diff --git a/sas_cli/resource/ansible/init/playbooks/roles/docker-stack/templates/docker-stack-sas.yml b/sas_cli/resource/ansible/init/playbooks/roles/docker-stack/templates/docker-stack-sas.yml
index 667793c..fc6655c 100755
--- a/sas_cli/resource/ansible/init/playbooks/roles/docker-stack/templates/docker-stack-sas.yml
+++ b/sas_cli/resource/ansible/init/playbooks/roles/docker-stack/templates/docker-stack-sas.yml
@@ -6,20 +6,22 @@ networks:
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
@@ -92,20 +94,23 @@ services:
     networks:
       - secure-admin-network
     secrets:
       - root-password-{{ SECRET_VERSION }}
       - user-password-{{ SECRET_VERSION }}
     configs:
       - source: mysql-sas.cnf-{{ SAS_VERSION }}
         target: /etc/mysql/conf.d/docker.cnf
       - source: new-backup-user.sh-{{ SAS_VERSION }}
         target: /docker-entrypoint-initdb.d/new-backup-user.sh
+      - source: license-init.sh-{{ SAS_VERSION }}
+        target: /docker-entrypoint-initdb.d/license-init.sh
+        mode: 0755
     environment:
       - MYSQL_ROOT_PASSWORD_FILE=/run/secrets/root-password-{{ SECRET_VERSION }}
       - MYSQL_USER=sas_user_UzQj
       - MYSQL_DATABASE=sas_db_jWA3
       - MYSQL_PASSWORD_FILE=/run/secrets/user-password-{{ SECRET_VERSION }}
     volumes:
       - type: bind
         source: /opt/sas/sas/mysql/
         target: /var/lib/mysql
       - type: bind
