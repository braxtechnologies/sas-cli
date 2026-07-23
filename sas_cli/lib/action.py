from typing import Any

import yaml


class Action:

    def __init__(self, base_folder: str) -> None:
        self.playbook = "main.yml"
        self.dir: str | None = None
        self.set_base_dir(base_folder)

    def clean_config(self) -> None:
        """
        Cleaning Ansible var file after running playbook

        NOTE: it won't remove the file itself, only empty it
        """

        self.write_to_config("")

    def set_config(self, configuration: str | dict) -> None:

        if not isinstance(configuration, str):
            configuration = yaml.safe_dump(
                configuration,
                default_flow_style=False,
                allow_unicode=True,
                sort_keys=False,
            )

        self.write_to_config(configuration)

    def set_base_dir(self, exec_dir: str) -> None:
        self.dir = exec_dir

    def write_to_config(self, configuration: str) -> None:
        """
        Modify content in configuration file
        """

        with open(f"{self.dir}/vars/main.yml", "w") as env_file:
            env_file.write(configuration)


class BackupAction(Action):

    def __init__(self, base_folder: str) -> None:
        super().__init__(base_folder)
        self.dir += "/backup/playbooks"
        self.playbook = "backup.yml"

    def set_env(self, config: Any) -> None:
        environments = {
            "OPENFIRE_ENABLED": config['Services']['openfire_enabled'],
            "KAMAILIO_ENABLED": config['Services']['kamailio_enabled'],
            "PORTAINER_ENABLED": config['Services']['portainer_enabled'],
            "GRAFANA_ENABLED": config['Services']['grafana_enabled'],
            "HOMER_ENABLED": config['Services']['homer_enabled'],
            "WAZUH_ENABLED": config['Services']['wazuh_enabled'],
            "DNSCRYPT_ENABLED": config['Services']['dnscrypt_enabled'],
            "NTP_ENABLED": config['Services']['ntp_enabled'],
            "ZABBIX_ENABLED": config['Services']['zabbix_enabled'],
            "SAS_VERSION": config['General']['sas_version'],
            "DOMAIN": config['General']['domain'],
            "SUPER_ADMIN_NAME": config['General']['super_admin_name'],
            "REGISTRY_DOMAIN": config['Docker-Registry']['registry_domain'],
            "REGISTRY_PROJECT": config['Docker-Registry']['registry_project'],
            "REGISTRY_PASSWORD": config['Additional']["registry_password"],
            "OPENFIRE_VERSION": config['Version']['openfire_version'],
            "KAMAILIO_VERSION": config['Version']['kamailio_version'],
            "PORTAINER_VERSION": config['Version']['portainer_version'],
            "MEMCACHED_VERSION": config['Version']['memcached_version'],
            "PROXY_VERSION": config['Version']['proxy_version'],
            "SAS_VERSION": config['Version']['sas_version'],
            "ZABBIX_VERSION": config['Version']['zabbix_version'],
            "SAS_STORAGE_VERSION": config['Version']['sas_storage_version'],
            "LSC_VERSION": config['Version']['lsc_version'],
            "SAS_SERVER_VERSION": config['Version']['sas_server_version'],
            "SAS_CODE_VERSION": config['Version']['sas_code_version'],
            "OPENLDAP_VERSION": config['Version']['openldap_version'],
            "HEPLIFY_VERSION": config['Version']['heplify_version'],
            "HOMER_VERSION": config['Version']['homer_version'],
            "KAMAILIO_DATABASE_VERSION": config['Version']['kamailio_database_version'],
            "ALERTMANAGER_VERSION": config['Version']['alertmanager_version'],
            "GRAFANA_VERSION": config['Version']['grafana_version'],
            "NODE_EXPORTER_VERSION": config['Version']['node_exporter_version'],
            "PROMETHEUS_VERSION": config['Version']['prometheus_version'],
            "BACKUP_FOLDER": config['Additional']['backup_folder'],
            "BACKUP_NAME": config['Additional']['backup_name'],
            "MAIN_CONFIG_FILE": config['Additional']['config_file']
        }

        if config["Services"]["openfire_enabled"] == "true":
            environments['OPENFIRE_DATABASE_NAME'] = config['Additional']["openfire_database_name"]
            environments['OPENFIRE_USER_NAME'] = config['Additional']["openfire_user_name"]
            environments['OPENFIRE_USER_PASSWORD'] = config['Additional']["openfire_user_password"]
            environments['OPENFIRE_ROOT_PASSWORD'] = config['Additional']["openfire_root_password"]

        if config.has_option('Additional', 'haproxy_cfg'):
            environments['HAPROXY_CFG'] = config['Additional']["haproxy_cfg"]

        environments['SECURE_ADMIN_PASSWORD'] = config['Additional']["secure_admin_password"]
        environments['ROOT_PASSWORD'] = config['Additional']["root_password"]
        environments['LDAP_PASSWORD'] = config['Additional']["ldap_password"]
        environments['MASTER_PASSWORD'] = config['Additional']["master_password"]
        environments['USER_PASSWORD'] = config['Additional']["user_password"]
        environments['SAS_ENCRYPTION_PASSWORD'] = config['Additional']["sas_encryption_password"]

        self.set_config(environments)


class RestoreAction(Action):

    def __init__(self, base_folder: str) -> None:
        super().__init__(base_folder)
        self.dir += "/restore/playbooks"
        self.playbook = "restore.yml"

    def set_env(self, config: Any) -> None:
        environments = {
            "BACKUP_FOLDER": config['Additional']['backup_folder'],
            "SAS_VERSION": config['General']['sas_version'],
            "SECRET_VERSION": config['Additional']['secret_version'],
            "LOCAL_IP": config['Network']['local_ip'],
            "OPENFIRE_ENABLED": config['Services']['openfire_enabled'],
            "DOMAIN": config['General']['domain'],
            "KAMAILIO_ENABLED": config['Services']['kamailio_enabled'],
            "WAZUH_ENABLED": config['Services']['wazuh_enabled'],
            "ZABBIX_ENABLED": config['Services']['zabbix_enabled'],
            "SAS_DB_PREFIX": config['Additional']['sas_db_prefix']
        }

        if config["Services"]["openfire_enabled"] == "true":
            environments['OPENFIRE_DATABASE_NAME'] = config['Additional']["database_name"]
            environments['OPENFIRE_USER_NAME'] = config['Additional']["user_name"]
            environments['OPENFIRE_USER_PASSWORD'] = config['Additional']["user_password"]
            environments['OPENFIRE_ROOT_PASSWORD'] = config['Additional']["root_password"]

        self.set_config(environments)


class RunMigrationAction(Action):

    def __init__(self, base_folder: str) -> None:
        super().__init__(base_folder)
        self.dir += "/migrate/"
        self.playbook = "migrate.yml"

    def set_env(self, config: Any) -> None:
        pass


class ChangePasswordAction(Action):

    def __init__(self, base_folder: str) -> None:
        super().__init__(base_folder)
        self.dir += "/password/playbooks"
        self.playbook = "change.yml"

    def set_env(self, config: dict) -> None:
        self.set_config({
            "USERNAME": config["name"],
            "SAS_DB_PREFIX": config['sas_db_prefix'],
            "PASSWORD": config["password"]
        })


class FlushInstanceAction(Action):

    def __init__(self, base_folder: str) -> None:
        super().__init__(base_folder)
        self.dir += "/flush/playbooks"
        self.playbook = "clean.yml"

    def set_env(self, config: Any) -> None:
        self.set_config({
            "OPENFIRE_ENABLED": config['Services']['openfire_enabled'],
            "KAMAILIO_ENABLED": config['Services']['kamailio_enabled'],
            "PORTAINER_ENABLED": config['Services']['portainer_enabled'],
            "GRAFANA_ENABLED": config['Services']['grafana_enabled'],
            "HOMER_ENABLED": config['Services']['homer_enabled'],
            "WAZUH_ENABLED": config['Services']['wazuh_enabled'],
            "DNSCRYPT_ENABLED": config['Services']['dnscrypt_enabled'],
            "NTP_ENABLED": config['Services']['ntp_enabled'],
            "ZABBIX_ENABLED": config['Services']['zabbix_enabled']
        })


class InitInstanceAction(Action):

    def __init__(self, base_folder: str) -> None:
        super().__init__(base_folder)
        self.dir += "/init/playbooks"
        self.playbook = "install.yml"

    def set_env(self, config: Any) -> None:
        pass


class CleanUpAction(Action):

    def __init__(self, base_folder: str) -> None:
        super().__init__(base_folder)
        self.dir += "/cleanup/playbooks"
        self.playbook = "cleanup.yml"

    def set_env(self, config: Any) -> None:
        pass


class WazuhUninstallAction(Action):

    def __init__(self, base_folder: str) -> None:
        super().__init__(base_folder)
        self.dir += "/uninstall/wazuh/playbooks"
        self.playbook = "uninstall.yml"

    def set_env(self, config: Any) -> None:
        self.set_config({
            "WAZUH_ENABLED": config['Services']['wazuh_enabled']
        })


class WazuhAction(Action):

    def __init__(self, base_folder: str) -> None:
        super().__init__(base_folder)
        self.dir += "/install/wazuh/playbooks"
        self.playbook = "install.yml"

    def set_env(self, config: dict) -> None:
        self.set_config({
            "WAZUH_SERVER": config["wazuh_server"],
            "WAZUH_PASSWORD": config["wazuh_password"],
            "WAZUH_AGENT_NAME": config["domain"]
        })


class OpenfireUninstallAction(Action):

    def __init__(self, base_folder: str) -> None:
        super().__init__(base_folder)
        self.dir += "/uninstall/openfire/playbooks"
        self.playbook = "uninstall.yml"

    def set_env(self, config: Any) -> None:
        self.set_config({
            "OPENFIRE_ENABLED": config['Services']['openfire_enabled']
        })


class OpenfireAction(Action):

    def __init__(self, base_folder: str) -> None:
        super().__init__(base_folder)
        self.dir += "/install/openfire/playbooks"
        self.playbook = "install.yml"

    def set_env(self, config: Any) -> None:
        self.set_config({
            "REGISTRY_DOMAIN": config['Docker-Registry']['registry_domain'],
            "REGISTRY_PROJECT": config['Docker-Registry']['registry_project'],
            "SAS_VERSION": config['General']['sas_version'],
            "SECRET_VERSION": config['Additional']['secret_version'],
            "DOMAIN": config['General']['domain'],
            "SUPER_ADMIN_NAME": config['General']['super_admin_name'],
            "OPENFIRE_VERSION": config['Version']['openfire_version'],
            "MYSQL_USER_PASSWORD": config['Additional']['user_password'],
            "MYSQL_ROOT_PASSWORD": config['Additional']['root_password'],
            "LOCAL_IP": config['Network']['local_ip'],
            "PUBLIC_IP": config['Network']['public_ip'],
            "SUPER_ADMIN_NAME_ENCODED": config['Additional']['super_admin_name'],
            "SAS_DB_PREFIX": config['Additional']['sas_db_prefix']
        })


class KamailioUninstallAction(Action):

    def __init__(self, base_folder: str) -> None:
        super().__init__(base_folder)
        self.dir += "/uninstall/kamailio/playbooks"
        self.playbook = "uninstall.yml"

    def set_env(self, config: Any) -> None:
        self.set_config({
            "KAMAILIO_ENABLED": config['Services']['kamailio_enabled']
        })


class KamailioAction(Action):

    def __init__(self, base_folder: str) -> None:
        super().__init__(base_folder)
        self.dir += "/install/kamailio/playbooks"
        self.playbook = "install.yml"

    def set_env(self, config: Any) -> None:
        self.set_config({
            "REGISTRY_DOMAIN": config['Docker-Registry']['registry_domain'],
            "REGISTRY_PROJECT": config['Docker-Registry']['registry_project'],
            "SAS_VERSION": config['General']['sas_version'],
            "SECRET_VERSION": config['Additional']['secret_version'],
            "DOMAIN": config['General']['domain'],
            "LOCAL_IP": config['Network']['local_ip'],
            "PUBLIC_IP": config['Network']['public_ip'],
            "KAMAILIO_VERSION": config['Version']['kamailio_version'],
            "PASSWORD": config['Password']['random_password'],
            "KAMAILIO_DATABASE_VERSION": config['Version']['kamailio_database_version']
        })


class PortainerUninstallAction(Action):

    def __init__(self, base_folder: str) -> None:
        super().__init__(base_folder)
        self.dir += "/uninstall/portainer/playbooks"
        self.playbook = "uninstall.yml"

    def set_env(self, config: Any) -> None:
        self.set_config({
            "PORTAINER_ENABLED": config['Services']['portainer_enabled']
        })


class PortainerAction(Action):

    def __init__(self, base_folder: str) -> None:
        super().__init__(base_folder)
        self.dir += "/install/portainer/playbooks"
        self.playbook = "install.yml"

    def set_env(self, config: Any) -> None:
        self.set_config({
            "SAS_VERSION": config['General']['sas_version'],
            "SECRET_VERSION": config['Additional']['secret_version'],
            "DOMAIN": config['General']['domain'],
            "REGISTRY_DOMAIN": config['Docker-Registry']['registry_domain'],
            "REGISTRY_PROJECT": config['Docker-Registry']['registry_project'],
            "PORTAINER_VERSION": config['Version']['portainer_version'],
            "PREVIOUS_CONFIG": config['Proxy-Config']['name']
        })


class GrafanaUninstallAction(Action):

    def __init__(self, base_folder: str) -> None:
        super().__init__(base_folder)
        self.dir += "/uninstall/grafana/playbooks"
        self.playbook = "uninstall.yml"

    def set_env(self, config: Any) -> None:
        self.set_config({
            "GRAFANA_ENABLED": config['Services']['grafana_enabled']
        })


class GrafanaAction(Action):

    def __init__(self, base_folder: str) -> None:
        super().__init__(base_folder)
        self.dir += "/install/grafana/playbooks"
        self.playbook = "install.yml"

    def set_env(self, config: Any) -> None:
        self.set_config({
            "REGISTRY_DOMAIN": config['Docker-Registry']['registry_domain'],
            "REGISTRY_PROJECT": config['Docker-Registry']['registry_project'],
            "SAS_VERSION": config['General']['sas_version'],
            "SECRET_VERSION": config['Additional']['secret_version'],
            "DOMAIN": config['General']['domain'],
            "LOCAL_IP": config['Network']['local_ip'],
            "ALERTMANAGER_VERSION": config['Version']['alertmanager_version'],
            "NODE_EXPORTER_VERSION": config['Version']['node_exporter_version'],
            "GRAFANA_VERSION": config['Version']['grafana_version'],
            "PROMETHEUS_VERSION": config['Version']['prometheus_version'],
            "SUPER_ADMIN_NAME": config['General']['super_admin_name'],
            "PREVIOUS_CONFIG": config['Proxy-Config']['name']
        })


class HomerUninstallAction(Action):
    def __init__(self, base_folder: str) -> None:
        super().__init__(base_folder)
        self.dir += "/uninstall/homer/playbooks"
        self.playbook = "uninstall.yml"

    def set_env(self, config: Any) -> None:
        self.set_config({
            "HOMER_ENABLED": config['Services']['homer_enabled']
        })


class HomerAction(Action):

    def __init__(self, base_folder: str) -> None:
        super().__init__(base_folder)
        self.dir += "/install/homer/playbooks"
        self.playbook = "install.yml"

    def set_env(self, config: Any) -> None:
        self.set_config({
            "SAS_VERSION": config['General']['sas_version'],
            "SECRET_VERSION": config['Additional']['secret_version'],
            "DOMAIN": config['General']['domain'],
            "REGISTRY_DOMAIN": config['Docker-Registry']['registry_domain'],
            "REGISTRY_PROJECT": config['Docker-Registry']['registry_project'],
            "PREVIOUS_CONFIG": config['Proxy-Config']["name"],
            "LOCAL_IP": config['Network']['local_ip'],
            "HEPLIFY_VERSION": config['Version']['heplify_version'],
            "HOMER_VERSION": config['Version']['homer_version'],
            "SUPER_ADMIN_NAME": config['General']['super_admin_name'],
            "KAMAILIO_ENABLED": config['Services']['kamailio_enabled']
        })


class ZabbixUninstallAction(Action):
    def __init__(self, base_folder: str) -> None:
        super().__init__(base_folder)
        self.dir += "/uninstall/zabbix/playbooks"
        self.playbook = "uninstall.yml"

    def set_env(self, config: Any) -> None:
        self.set_config({
            "ZABBIX_ENABLED": config['Services']['zabbix_enabled']
        })


class ZabbixAction(Action):

    def __init__(self, base_folder: str) -> None:
        super().__init__(base_folder)
        self.dir += "/install/zabbix/playbooks"
        self.playbook = "install.yml"

    def set_env(self, config: Any) -> None:
        self.set_config({
            "DOMAIN": config['General']['domain'],
            "PUBLIC_IP": config['Network']['public_ip'],
            "ZABBIX_VERSION": config['Version']['zabbix_version'],
            "SUPER_ADMIN_NAME": config['General']['super_admin_name'],
            "DISTRIBUTION_VERSION": config['Distro']['version']
        })


class DnsCryptUninstallAction(Action):

    def __init__(self, base_folder: str) -> None:
        super().__init__(base_folder)
        self.dir += "/uninstall/dnscrypt/playbooks"
        self.playbook = "uninstall.yml"

    def set_env(self, config: Any) -> None:
        self.set_config({
            "DNSCRYPT_ENABLED": config['Services']['dnscrypt_enabled']
        })


class DnsCryptAction(Action):

    def __init__(self, base_folder: str) -> None:
        super().__init__(base_folder)
        self.dir += "/install/dnscrypt/playbooks"
        self.playbook = "install.yml"

    def set_env(self, config: Any) -> None:
        self.set_config({
            "SAS_VERSION": config['General']['sas_version'],
            "REGISTRY_DOMAIN": config['Docker-Registry']['registry_domain'],
            "REGISTRY_PROJECT": config['Docker-Registry']['registry_project']
        })


class NtpUninstallAction(Action):

    def __init__(self, base_folder: str) -> None:
        super().__init__(base_folder)
        self.dir += "/uninstall/ntp/playbooks"
        self.playbook = "uninstall.yml"

    def set_env(self, config: Any) -> None:
        self.set_config({
            "NTP_ENABLED": config['Services']['ntp_enabled']
        })


class NtpAction(Action):

    def __init__(self, base_folder: str) -> None:
        super().__init__(base_folder)
        self.dir += "/install/ntp/playbooks"
        self.playbook = "install.yml"

    def set_env(self, config: Any) -> None:
        self.set_config({
            "REGISTRY_DOMAIN": config['Docker-Registry']['registry_domain'],
            "REGISTRY_PROJECT": config['Docker-Registry']['registry_project']
        })


class RequestLetsEncryptAction(Action):

    def __init__(self, base_folder: str) -> None:
        super().__init__(base_folder)
        self.dir += "/ssl/playbooks"
        self.playbook = "request.yml"

    def set_env(self, config: Any) -> None:
        self.set_config({
            "DOMAIN": config['General']['domain'],
            "OPENFIRE_ENABLED": config['Services']['openfire_enabled'],
            "KAMAILIO_ENABLED": config['Services']['kamailio_enabled'],
            "CERT_FOLDER": "/opt/sas/ssl/letsencrypt"
        })


class RenewLetsEncryptAction(Action):

    def __init__(self, base_folder: str) -> None:
        super().__init__(base_folder)
        self.dir += "/ssl/playbooks"
        self.playbook = "renew.yml"

    def set_env(self, config: Any) -> None:
        self.set_config({
            "OPENFIRE_ENABLED": config["Services"]["openfire_enabled"],
            "KAMAILIO_ENABLED": config["Services"]["kamailio_enabled"],
            "CERT_FOLDER": "/opt/sas/ssl/letsencrypt"
        })


class GenerateSelfSignedAction(Action):

    def __init__(self, base_folder: str) -> None:
        super().__init__(base_folder)
        self.dir += "/ssl/playbooks"
        self.playbook = "generate.yml"

    def set_env(self, config: Any) -> None:
        self.set_config({
            "DOMAIN": config['General']['domain']
        })
