

from ui.alerts import AlertOverlay
from ui.dialogs import LogDialog


class TestAlertOverlay:
    def test_alert_overlay_creation(self, qapp):
        overlay = AlertOverlay()
        assert overlay is not None

    def test_alert_overlay_show_hide(self, qapp):
        overlay = AlertOverlay()
        overlay.say("Test Alert")
        assert overlay.showing is True
        assert overlay.message == "Test Alert"
        overlay.hide_alert()
        assert overlay.showing is False


class TestLogDialog:
    def test_log_dialog_creation(self, qapp):
        dialog = LogDialog("Test Logs", "Log line 1\nLog line 2")
        assert dialog is not None
        # Verify the log label contains the expected text
        assert "Log line 1" in dialog._log_label.text()
        assert "Log line 2" in dialog._log_label.text()
