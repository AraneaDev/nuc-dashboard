import json
import os
import tempfile

from config import ConfigManager
from ui.dialogs import SettingsDialog


class TestSettingsDialog:
    def test_dialog_creation(self, qapp):
        """SettingsDialog should be creatable."""
        ConfigManager.reset_instance()
        config = ConfigManager()
        dialog = SettingsDialog(config)
        assert dialog is not None

    def test_dialog_has_tabs(self, qapp):
        """Dialog should have Alerts, Display, Assistant, Refresh, Data, Radio, Phones and Lock tabs."""
        ConfigManager.reset_instance()
        config = ConfigManager()
        dialog = SettingsDialog(config)
        assert dialog.tabs.count() == 8
        assert dialog.tabs.tabText(0) == "Alerts"
        assert dialog.tabs.tabText(1) == "Display"
        assert dialog.tabs.tabText(2) == "Assistant"
        assert dialog.tabs.tabText(3) == "Refresh"


class TestOpeningAtOnce:
    """On the screen only the first tab is there from the start; the others come once the sheet stands still."""

    def test_the_other_tabs_come_later(self, qapp, tmp_path):
        ConfigManager.reset_instance()
        config = ConfigManager(str(tmp_path / "config.json"))
        dialog, whole = SettingsDialog(config, later=True), SettingsDialog(config)
        names = [dialog.tabs.tabText(i) for i in range(dialog.tabs.count())]
        assert names == [whole.tabs.tabText(i) for i in range(whole.tabs.count())]
        assert not hasattr(dialog, 'feeds_edit') and not dialog.save.isEnabled()
        dialog.tabs.setCurrentIndex(3)
        dialog.complete()
        assert dialog._entered() == dialog._loaded and sorted(map(str, dialog._loaded)) == sorted(map(str, whole._loaded))
        assert not dialog.save.isEnabled()
        assert dialog.tabs.count() == 8 and dialog.tabs._stack.currentIndex() == 3

    def test_looking_at_another_tab_is_no_change(self, qapp, tmp_path):
        """It asked to save changes nobody had made."""
        ConfigManager.reset_instance()
        dialog = SettingsDialog(ConfigManager(str(tmp_path / "config.json")))
        for i in range(dialog.tabs.count()):
            dialog.tabs.setCurrentIndex(i)
            assert dialog._entered() == dialog._loaded

    def test_a_change_before_that_still_counts(self, qapp, tmp_path):
        ConfigManager.reset_instance()
        config = ConfigManager(str(tmp_path / "config.json"))
        dialog = SettingsDialog(config, later=True)
        dialog.cpu_slider.setValue(71)
        dialog.complete()
        assert dialog.cpu_slider.value() == 71 and dialog.save.isEnabled()
        dialog.save_settings()
        assert config.get_nested('alerts', 'cpu_threshold') == 71


class TestAlertThresholdSliders:
    def test_cpu_slider_range(self, qapp):
        """CPU slider should have range 50-100."""
        ConfigManager.reset_instance()
        config = ConfigManager()
        dialog = SettingsDialog(config)
        assert dialog.cpu_slider.minimum() == 50
        assert dialog.cpu_slider.maximum() == 100

    def test_ram_slider_range(self, qapp):
        """RAM slider should have range 50-100."""
        ConfigManager.reset_instance()
        config = ConfigManager()
        dialog = SettingsDialog(config)
        assert dialog.ram_slider.minimum() == 50
        assert dialog.ram_slider.maximum() == 100

    def test_disk_slider_range(self, qapp):
        """Disk slider should have range 50-100."""
        ConfigManager.reset_instance()
        config = ConfigManager()
        dialog = SettingsDialog(config)
        assert dialog.disk_slider.minimum() == 50
        assert dialog.disk_slider.maximum() == 100

    def test_slider_default_values(self, qapp):
        """Sliders should have sensible defaults."""
        ConfigManager.reset_instance()
        config = ConfigManager()
        dialog = SettingsDialog(config)
        # Defaults from config or fallback
        assert dialog.cpu_slider.value() >= 50
        assert dialog.ram_slider.value() >= 50
        assert dialog.disk_slider.value() >= 50


class TestSettingsSave:
    def test_save_creates_config_file(self, qapp):
        """Saving settings should create/update config file."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
            f.write('{}')
            temp_path = f.name

        try:
            ConfigManager.reset_instance()
            config = ConfigManager(temp_path)
            dialog = SettingsDialog(config)

            # Change a value
            dialog.cpu_slider.setValue(85)
            dialog.save_settings()

            # Verify file was updated
            with open(temp_path) as f:
                saved = json.load(f)
            assert saved.get('alerts', {}).get('cpu_threshold') == 85
        finally:
            os.unlink(temp_path)

    def test_load_existing_settings(self, qapp):
        """Dialog should load existing settings from config."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
            json.dump({
                'alerts': {'cpu_threshold': 75, 'ram_threshold': 80, 'disk_threshold': 85},
                'display': {'rotation_interval': 120}
            }, f)
            temp_path = f.name

        try:
            ConfigManager.reset_instance()
            config = ConfigManager(temp_path)
            dialog = SettingsDialog(config)

            assert dialog.cpu_slider.value() == 75
            assert dialog.ram_slider.value() == 80
            assert dialog.disk_slider.value() == 85
            assert dialog.rotation_spin.value() == 120
        finally:
            os.unlink(temp_path)


class TestDataSourcesTab:
    def test_feeds_edit_exists(self, qapp):
        """News feeds editor should exist."""
        ConfigManager.reset_instance()
        config = ConfigManager()
        dialog = SettingsDialog(config)
        assert hasattr(dialog, 'feeds_edit')

    def test_crypto_edit_exists(self, qapp):
        """Crypto coins editor should exist."""
        ConfigManager.reset_instance()
        config = ConfigManager()
        dialog = SettingsDialog(config)
        assert hasattr(dialog, 'crypto_edit')

    def test_another_place_counts_after_saving(self, qapp):
        """The place comes from a sheet that finds it by name."""
        config = ConfigManager()
        dialog = SettingsDialog(config, find_place=lambda: {'name': "Oslo", 'where': "Norway", 'latitude': 59.91, 'longitude': 10.75})
        assert dialog.place_button.text() == "Utrecht" and not dialog.save.isEnabled()
        dialog.place_button.click()
        assert dialog.place_button.text() == "Oslo" and dialog.save.isEnabled()
        assert config.get_nested('location', 'name') == "Utrecht"
        dialog.save_settings()
        assert config.get('location') == {'name': "Oslo", 'latitude': 59.91, 'longitude': 10.75, 'units': 'metric'}

    def test_save_feeds(self, qapp):
        """Feeds are saved as written; lines without an address are dropped."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
            f.write('{}')
            temp_path = f.name

        try:
            ConfigManager.reset_instance()
            config = ConfigManager(temp_path)
            dialog = SettingsDialog(config)

            assert "BBC" in dialog.feeds_edit.toPlainText()
            dialog.feeds_edit.setPlainText("tech One http://example.com/feed1\nnonsense\nhttp://example.com/feed2")
            dialog.save_settings()

            with open(temp_path) as f:
                saved = json.load(f)
            assert saved['news']['feeds'] == ["tech One http://example.com/feed1", "http://example.com/feed2"]
        finally:
            os.unlink(temp_path)


class TestDisplaySettings:
    def test_rotation_spinbox_range(self, qapp):
        """Rotation interval spinbox should have appropriate range."""
        ConfigManager.reset_instance()
        config = ConfigManager()
        dialog = SettingsDialog(config)
        assert dialog.rotation_spin.minimum() == 10
        assert dialog.rotation_spin.maximum() == 300

    def test_rotation_default_value(self, qapp):
        """Rotation interval should default to 60 seconds."""
        ConfigManager.reset_instance()
        config = ConfigManager()
        dialog = SettingsDialog(config)
        assert dialog.rotation_spin.value() == 60
        # A touch holds the page for an hour
        assert (dialog.story_spin.value(), dialog.hold_spin.value()) == (30, 60)
        dialog.save_settings()
        assert config.get('display') == {
            'rotation_interval': 60, 'story_seconds': 30, 'hold_minutes': 60}
        assert config.get_nested('throttle', 'news_seconds') == 600


class TestSettingsSignal:
    def test_settings_saved_signal(self, qapp, qtbot):
        """settings_saved signal should be emitted on save."""
        ConfigManager.reset_instance()
        config = ConfigManager()
        dialog = SettingsDialog(config)

        with qtbot.waitSignal(dialog.settings_saved, timeout=1000):
            dialog.save_settings()


def test_everything_warns_at_the_same_limit(qapp):
    """Also when nobody chose one: the widget of the server once turned amber at 90% memory, and nothing else did."""
    from options import OPTIONS, is_over
    from ui.board.home import figure_values
    from ui.board.widgets import StatusPart
    assert is_over(None, 'ram', OPTIONS['alerts.ram_threshold'].usual) and not is_over({'ram_threshold': 97}, 'ram', 96)
    for percent, tone in ((92, None), (95, 'warn')):
        data = {'cpu': 1, 'ram': {'percent': percent}}
        part = StatusPart(600, True)
        part.fill(data)
        assert figure_values(data, {})['ram'][1] == tone and (part.ram.value.property('tone') or None) == tone
