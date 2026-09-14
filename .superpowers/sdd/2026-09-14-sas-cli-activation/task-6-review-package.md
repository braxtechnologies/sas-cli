## Commits
d7eef01 feat(licence): publish the db port, mount the socket, carry the credentials

## Stat
 sas_cli/main.py                                    | 31 ++++++++++++++++++++++
 .../playbooks/roles/docker-secrets/tasks/main.yml  |  9 +++++++
 .../roles/docker-secrets/templates/licensePassword |  1 +
 .../playbooks/roles/docker-stack/tasks/main.yml    |  9 +++++++
 .../docker-stack/templates/docker-stack-sas.yml    | 24 ++++++++++++++++-
 sas_cli/resource/sas-cli.conf                      |  1 +
 tests/test_activation.py                           | 18 +++++++++++++
 7 files changed, 92 insertions(+), 1 deletion(-)

## Diff
diff --git a/sas_cli/main.py b/sas_cli/main.py
index 3838d0a..d28a30b 100644
--- a/sas_cli/main.py
+++ b/sas_cli/main.py
@@ -300,20 +300,42 @@ def get_public_ip(domain_name) -> str:
         resolver_result = dns.resolver.resolve(domain_name)
         for ip in resolver_result:
             public_ip = ip.to_text()
             break
     except (dns.resolver.LifetimeTimeout, DNSException):
         pass
 
     return public_ip
 
 
+LICENSE_DB_USER = "sas_license"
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
 def resolve_claim(code: str | None, key_file: str | None) -> str:
     """The claim, from a flag or a prompt. Never stored, never logged.
 
     One value goes to the watcher whichever form it arrived in: the watcher's
     `activate` takes a code or a path in the same positional slot and tells them
     apart by shape (a compact JWS is a key file, anything else is a code).
     """
     if code and key_file:
         raise typer.BadParameter(
             _("Use either --code or --key-file, not both.")
@@ -565,38 +587,47 @@ def init():
 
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
index fc6655c..aa53752 100755
--- a/sas_cli/resource/ansible/init/playbooks/roles/docker-stack/templates/docker-stack-sas.yml
+++ b/sas_cli/resource/ansible/init/playbooks/roles/docker-stack/templates/docker-stack-sas.yml
@@ -24,20 +24,22 @@ secrets:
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
@@ -86,36 +88,46 @@ services:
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
       - source: license-init.sh-{{ SAS_VERSION }}
         target: /docker-entrypoint-initdb.d/license-init.sh
-        mode: 0755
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
@@ -399,22 +411,27 @@ services:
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
@@ -473,22 +490,27 @@ services:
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
diff --git a/tests/test_activation.py b/tests/test_activation.py
index af7082b..a0a65f0 100644
--- a/tests/test_activation.py
+++ b/tests/test_activation.py
@@ -313,10 +313,28 @@ class TestInitActivation:
     def test_the_claim_typed_at_init_reaches_no_notifier_call(self, mocker):
         claim = "SECRET-CLAIM-VALUE"
         mocker.patch.object(main.typer, "prompt", return_value=claim)
         mocker.patch.object(lw, "activate", return_value=lw.WatcherResult(8, "", "claim_not_found"))
         calls = []
         for level in ("info", "warning", "error"):
             mocker.patch.object(main.notifier, level,
                                 side_effect=lambda m, _c=calls: _c.append(m))
         main.activate_during_init("mdm.example.com")
         assert not any(claim in message for message in calls)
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
