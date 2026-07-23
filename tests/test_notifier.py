import pytest
import typer

from sas_cli.lib.notifier import Notifier, NotificationType


class TestNotifier:
    def _silent(self):
        return Notifier(need_to_print=False)

    def test_error_raises_abort(self):
        with pytest.raises(typer.Abort):
            self._silent().error("something failed")

    def test_exception_raises_abort(self):
        with pytest.raises(typer.Abort):
            self._silent().exception("critical failure")

    def test_warning_does_not_abort(self):
        self._silent().warning("just a warning")

    def test_info_does_not_abort(self):
        self._silent().info("informational message")

    def test_success_does_not_abort(self):
        self._silent().success("all good")

    def test_ok_does_not_abort(self):
        self._silent().ok("ok message")

    def test_debug_does_not_abort(self):
        self._silent().debug("debug message")

    def test_notify_returns_message_when_not_printing(self):
        n = self._silent()
        n.set_message("hello")
        n.set_type(NotificationType.INFO)
        result = n.notify()
        assert result is not None
        assert "hello" in result

    def test_message_contains_type_label(self):
        n = self._silent()
        n.set_message("test")
        n.set_type(NotificationType.WARNING)
        result = n.notify()
        assert "WARNING" in result

    def test_message_contains_timestamp(self):
        n = self._silent()
        n.set_message("test")
        n.set_type(NotificationType.INFO)
        result = n.notify()
        # timestamp format: 2026-04-24 12:00:00
        import re
        assert re.search(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", result)

    def test_get_type_label_error(self):
        n = self._silent()
        n.set_type(NotificationType.ERROR)
        assert n.get_type_label() == "ERROR"

    def test_get_type_label_info(self):
        n = self._silent()
        n.set_type(NotificationType.INFO)
        assert n.get_type_label() == "INFO"

    def test_set_abort_false_does_not_raise(self):
        n = self._silent()
        n.set_message("test")
        n.set_type(NotificationType.INFO)
        n.set_abort(False)
        n.notify()

    def test_abort_resets_needed(self):
        # After error() aborts, creating a fresh Notifier should not carry state
        n1 = self._silent()
        with pytest.raises(typer.Abort):
            n1.error("fail")
        n2 = self._silent()
        n2.info("should be fine")  # no exception
