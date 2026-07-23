from unittest.mock import MagicMock, patch

import pytest

from sas_cli.lib.ansible_cli import PlaybookRunner
from sas_cli.lib.notifier import Notifier


def make_runner():
    notifier = Notifier(need_to_print=False)
    return PlaybookRunner(notifier, lambda x: x)


def make_action(tmp_path):
    action = MagicMock()
    action.dir = str(tmp_path)
    action.playbook = "test.yml"
    return action


class TestPlaybookRunner:
    def test_run_returns_true_on_rc_zero(self, tmp_path):
        runner = make_runner()
        action = make_action(tmp_path)
        mock_result = MagicMock()
        mock_result.rc = 0

        with patch("ansible_runner.run", return_value=mock_result):
            assert runner.run(action) is True

    def test_run_returns_false_on_nonzero_rc(self, tmp_path):
        runner = make_runner()
        action = make_action(tmp_path)
        mock_result = MagicMock()
        mock_result.rc = 1

        with patch("ansible_runner.run", return_value=mock_result):
            assert runner.run(action) is False

    def test_clean_config_called_on_success(self, tmp_path):
        runner = make_runner()
        action = make_action(tmp_path)
        mock_result = MagicMock()
        mock_result.rc = 0

        with patch("ansible_runner.run", return_value=mock_result):
            runner.run(action)

        action.clean_config.assert_called_once()

    def test_clean_config_called_on_failure(self, tmp_path):
        runner = make_runner()
        action = make_action(tmp_path)
        mock_result = MagicMock()
        mock_result.rc = 2

        with patch("ansible_runner.run", return_value=mock_result):
            runner.run(action)

        action.clean_config.assert_called_once()

    def test_artifacts_handler_ignores_missing_dir(self, tmp_path):
        runner = make_runner()
        # should not raise even if the directory doesn't exist
        runner.artifacts_handler(str(tmp_path / "nonexistent"))

    def test_artifacts_handler_removes_existing_dir(self, tmp_path):
        runner = make_runner()
        artifacts = tmp_path / "artifacts"
        artifacts.mkdir()
        (artifacts / "dummy.txt").write_text("data")

        runner.artifacts_handler(str(artifacts))

        assert not artifacts.exists()

    def test_status_handler_logs_unknown_status(self, tmp_path):
        runner = make_runner()
        mock_config = MagicMock()
        mock_config.playbook = "test.yml"
        # should not raise for an unknown status
        runner.status_handler({"status": "running"}, mock_config)

    def test_status_handler_successful_is_silent(self, tmp_path):
        runner = make_runner()
        mock_config = MagicMock()
        mock_config.playbook = "test.yml"
        # "successful" status should produce no output and no abort
        runner.status_handler({"status": "successful"}, mock_config)
