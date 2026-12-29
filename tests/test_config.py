"""The settings file."""
import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from config import ConfigManager


@pytest.fixture
def config_file(tmp_path):
    """Create a test config file."""
    config_path = tmp_path / "test_config.json"
    test_config = {
        "test_key": "val",
        "nested": {"key": "nested_val"}
    }
    with open(config_path, "w") as f:
        json.dump(test_config, f)
    return str(config_path)


class TestConfigManager:
    def test_load_and_get(self, config_file):
        ConfigManager.reset_instance()
        cm = ConfigManager(config_file)
        assert cm.get("test_key") == "val"
        assert cm.get_nested("nested", "key") == "nested_val"
        assert cm.get("missing", "default") == "default"

    def test_get_nested_default(self, config_file):
        ConfigManager.reset_instance()
        cm = ConfigManager(config_file)
        assert cm.get_nested("nonexistent", "path", default="fallback") == "fallback"

    def test_set_nested(self, config_file):
        ConfigManager.reset_instance()
        cm = ConfigManager(config_file)
        cm.set_nested("new_section", "new_key", value="new_value")
        assert cm.get_nested("new_section", "new_key") == "new_value"

    def test_save(self, config_file):
        ConfigManager.reset_instance()
        cm = ConfigManager(config_file)
        cm.set_nested("saved_key", value="saved_value")
        result = cm.save()
        assert result is True

        # Verify by reading file
        with open(config_file) as f:
            saved_config = json.load(f)
        assert saved_config.get("saved_key") == "saved_value"

    def test_missing_config_file(self, tmp_path):
        ConfigManager.reset_instance()
        missing_path = str(tmp_path / "missing.json")
        cm = ConfigManager(missing_path)
        # Should use empty config as default
        assert cm.get("any_key", "default") == "default"


def test_a_file_that_cannot_be_read_gives_the_usual_values(tmp_path):
    broken = tmp_path / "broken.json"
    broken.write_text("{ invalid json }")
    for path in (broken, tmp_path / "missing.json"):
        ConfigManager.reset_instance()
        assert ConfigManager(str(path)).get('any', 'usual') == 'usual'


def test_every_thread_gets_the_same_one():
    with ThreadPoolExecutor(10) as pool:
        assert len(set(pool.map(lambda _: id(ConfigManager()), range(50)))) == 1


def test_threads_do_not_lose_each_others_values():
    config = ConfigManager()
    with ThreadPoolExecutor(5) as pool:
        list(pool.map(lambda n: config.set_nested('many', str(n), value=n), range(200)))
    assert config.get('many') == {str(n): n for n in range(200)}
