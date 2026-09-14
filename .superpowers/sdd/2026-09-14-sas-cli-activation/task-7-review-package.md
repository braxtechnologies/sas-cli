## Commits
fb4f83b feat(licence): install the watcher on upgraded appliances too

## Stat
 sas_cli/main.py                                    | 17 ++++++++++++
 .../ansible/migrate/3.13.6/playbooks/migrate.yml   | 31 ++++++++++++++++++++++
 2 files changed, 48 insertions(+)

## Diff
diff --git a/sas_cli/main.py b/sas_cli/main.py
index 9f36597..bf36abb 100644
--- a/sas_cli/main.py
+++ b/sas_cli/main.py
@@ -1691,20 +1691,28 @@ def migrate(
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
@@ -1720,20 +1728,29 @@ def migrate(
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
