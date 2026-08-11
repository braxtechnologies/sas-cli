from unittest.mock import MagicMock, patch

import requests

from sas_cli.lib.portainer import Portainer


def make_response(status_code=200, payload=None):
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = payload if payload is not None else {}
    return resp


class TestRequest:
    def test_returns_false_on_timeout_instead_of_raising(self):
        portainer = Portainer.__new__(Portainer)
        portainer.timeout = 1.0
        portainer.ip = "127.0.0.1"
        portainer.headers = {}

        with patch(
            "sas_cli.lib.portainer.requests.request",
            side_effect=requests.exceptions.ReadTimeout("timed out"),
        ):
            assert portainer.request("auth", {}, "POST") is False

    def test_returns_false_on_connection_error(self):
        portainer = Portainer.__new__(Portainer)
        portainer.timeout = 1.0
        portainer.ip = "127.0.0.1"
        portainer.headers = {}

        with patch(
            "sas_cli.lib.portainer.requests.request",
            side_effect=requests.exceptions.ConnectionError("refused"),
        ):
            assert portainer.request("endpoints", {}, "GET") is False


class TestConnect:
    def test_not_connected_when_portainer_never_answers(self):
        with patch(
            "sas_cli.lib.portainer.requests.request",
            side_effect=requests.exceptions.ReadTimeout("timed out"),
        ), patch("sas_cli.lib.portainer.time.sleep") as sleep:
            portainer = Portainer("127.0.0.1", "admin", "secret", retries=3, retry_delay=5.0)

        assert portainer.is_connected() is False
        assert sleep.call_count == 2

    def test_retries_until_portainer_is_up(self):
        responses = [
            requests.exceptions.ReadTimeout("timed out"),
            make_response(payload={"jwt": "token"}),
            make_response(payload=[{"Id": 1}]),
        ]

        with patch(
            "sas_cli.lib.portainer.requests.request", side_effect=responses
        ), patch("sas_cli.lib.portainer.time.sleep"):
            portainer = Portainer("127.0.0.1", "admin", "secret", retries=3, retry_delay=5.0)

        assert portainer.is_connected() is True
        assert portainer.jwt == "token"
        assert portainer.entrypoint == 1
