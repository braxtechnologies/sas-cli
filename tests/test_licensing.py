"""Free vs licensed edition selection.

`init` treats an empty Subscription Key as a request for the free edition: it stores no
registry user, resolves registry_project to the public project, and the install command
refuses the services whose images are published only to the private project.
"""
import configparser

import pytest

from sas_cli import main
from sas_cli.main import OptionalSasApplication


@pytest.fixture
def config(monkeypatch):
    """A fresh ConfigParser standing in for main's module-level global."""
    parser = configparser.ConfigParser()
    monkeypatch.setattr(main, "config", parser)
    return parser


class TestGetPublicRegistryProject:
    def test_reads_configured_value(self, config):
        config.read_dict({"Docker-Registry": {"registry_project_public": "sas-open"}})
        assert main.get_public_registry_project() == "sas-open"

    def test_falls_back_when_key_missing(self, config):
        """Instances installed before registry_project_public existed."""
        config.read_dict({"Docker-Registry": {"registry_project": "sas"}})
        assert main.get_public_registry_project() == "sas-public"

    def test_falls_back_when_section_missing(self, config):
        assert main.get_public_registry_project() == "sas-public"


class TestIsLicensed:
    def test_licensed_when_registry_user_stored(self, config):
        config.read_dict({"Docker-Registry": {"registry_user": "robot$sas"}})
        assert main.is_licensed() is True

    def test_free_when_registry_user_empty(self, config):
        config.read_dict({"Docker-Registry": {"registry_user": ""}})
        assert main.is_licensed() is False

    def test_free_when_key_missing(self, config):
        config.read_dict({"Docker-Registry": {"registry_project": "sas-public"}})
        assert main.is_licensed() is False

    def test_free_when_section_missing(self, config):
        assert main.is_licensed() is False


class TestLicensedServices:
    def test_covers_services_needing_the_private_project(self):
        assert {s.value for s in main.LICENSED_SERVICES} == {
            "openfire",
            "kamailio",
            "grafana",
            "homer",
            "ntp",
            "dnscrypt",
        }

    def test_portainer_stays_available(self):
        """portainer's own images come from Docker Hub; its only private-project
        reference is dcs, which the public project carries for the free path anyway."""
        assert OptionalSasApplication.portainer not in main.LICENSED_SERVICES

    def test_gate_covers_all_but_portainer(self):
        """With wazuh and zabbix removed, portainer is the only ungated service."""
        assert set(OptionalSasApplication) - main.LICENSED_SERVICES == {
            OptionalSasApplication.portainer
        }
