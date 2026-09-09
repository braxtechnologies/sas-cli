import configparser
import json
from unittest.mock import MagicMock, patch

import pytest

from sas_cli.lib.docker_cli import Docker, get_registry_password


class TestGetRegistryPassword:
    def test_returns_password_from_config(self, tmp_path):
        # base64("user:pass") = "dXNlcjpwYXNz"
        config = {"auths": {"registry.example.com": {"auth": "dXNlcjpwYXNz"}}}
        docker_dir = tmp_path / ".docker"
        docker_dir.mkdir()
        (docker_dir / "config.json").write_text(json.dumps(config))

        result = get_registry_password("registry.example.com", str(tmp_path))
        assert result == "pass"

    def test_returns_empty_on_missing_file(self, tmp_path):
        result = get_registry_password("registry.example.com", str(tmp_path))
        assert result == ""

    def test_returns_empty_on_missing_registry_key(self, tmp_path):
        config = {"auths": {}}
        docker_dir = tmp_path / ".docker"
        docker_dir.mkdir()
        (docker_dir / "config.json").write_text(json.dumps(config))

        result = get_registry_password("registry.example.com", str(tmp_path))
        assert result == ""

    def test_returns_empty_on_invalid_base64(self, tmp_path):
        config = {"auths": {"registry.example.com": {"auth": "!!!not-base64!!!"}}}
        docker_dir = tmp_path / ".docker"
        docker_dir.mkdir()
        (docker_dir / "config.json").write_text(json.dumps(config))

        result = get_registry_password("registry.example.com", str(tmp_path))
        assert result == ""


class TestDocker:
    def test_client_starts_as_none(self, tmp_path):
        d = Docker(str(tmp_path))
        assert d.client is None

    def test_close_resets_client(self, tmp_path):
        d = Docker(str(tmp_path))
        mock_client = MagicMock()
        d.client = mock_client
        d.close()
        assert d.client is None
        mock_client.close.assert_called_once()

    def test_close_is_safe_when_no_client(self, tmp_path):
        d = Docker(str(tmp_path))
        d.close()  # should not raise

    def test_context_manager_closes_on_exit(self, tmp_path):
        d = Docker(str(tmp_path))
        mock_client = MagicMock()
        d.client = mock_client
        with d:
            pass
        mock_client.close.assert_called_once()
        assert d.client is None

    def test_context_manager_closes_on_exception(self, tmp_path):
        d = Docker(str(tmp_path))
        mock_client = MagicMock()
        d.client = mock_client
        with pytest.raises(ValueError):
            with d:
                raise ValueError("boom")
        mock_client.close.assert_called_once()

    def test_get_secret_returns_empty_when_no_secret(self, tmp_path):
        d = Docker(str(tmp_path))
        mock_client = MagicMock()
        mock_client.secrets.list.return_value = []
        d.client = mock_client

        result = d.get_secret("nonexistent-secret")
        assert result == ""

    def test_get_secret_returns_file_contents(self, tmp_path):
        d = Docker(str(tmp_path))
        mock_client = MagicMock()
        mock_client.secrets.list.return_value = [MagicMock()]
        d.client = mock_client

        secret_file = tmp_path / "tmp" / "secret"

        def fake_service_create(cmd, **kwargs):
            # Simulate the docker service writing the secret file
            secret_file.parent.mkdir(exist_ok=True)
            secret_file.write_text("my-secret-value\n")

        with patch("subprocess.run", side_effect=fake_service_create):
            result = d.get_secret("some-secret")

        assert result == "my-secret-value"

    def test_is_service_exists_returns_false_on_error(self, tmp_path):
        d = Docker(str(tmp_path))
        mock_client = MagicMock()
        mock_client.services.list.side_effect = Exception("Docker unavailable")
        d.client = mock_client

        result = d.is_service_exists("sas_sas")
        assert result is False


class TestDcsImage:
    """The dcs helper image must follow whichever registry project the instance uses:
    a free-edition instance has no credentials for the private one."""

    def _config(self, **values):
        parser = configparser.ConfigParser()
        parser.read_dict({"Docker-Registry": values})
        return parser

    def test_defaults_to_private_project_without_config(self):
        assert Docker("/tmp").dcs_image == "registry.braxtech.net/sas/dcs:latest"

    def test_uses_configured_public_project(self):
        docker = Docker(
            "/tmp",
            config=self._config(
                registry_domain="registry.braxtech.net",
                registry_project="sas-public",
            ),
        )
        assert docker.dcs_image == "registry.braxtech.net/sas-public/dcs:latest"

    def test_uses_configured_private_project(self):
        docker = Docker(
            "/tmp",
            config=self._config(
                registry_domain="registry.example.com", registry_project="sas"
            ),
        )
        assert docker.dcs_image == "registry.example.com/sas/dcs:latest"

    def test_falls_back_when_section_missing(self):
        """An /etc/sas/sas-cli.conf written by an older release must not break."""
        assert (
            Docker("/tmp", config=configparser.ConfigParser()).dcs_image
            == "registry.braxtech.net/sas/dcs:latest"
        )

    def test_tracks_config_reread_between_commands(self):
        parser = self._config(
            registry_domain="registry.braxtech.net", registry_project="sas"
        )
        docker = Docker("/tmp", config=parser)
        assert docker.dcs_image == "registry.braxtech.net/sas/dcs:latest"

        parser["Docker-Registry"]["registry_project"] = "sas-public"
        assert docker.dcs_image == "registry.braxtech.net/sas-public/dcs:latest"
