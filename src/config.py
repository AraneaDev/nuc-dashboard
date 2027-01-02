"""
config.json: what people chose. One ConfigManager for the whole program, safe to use from any thread.

It is in ~/.nuc-dashboard, so that updating the program never touches it. Without the file everything has its usual value.
"""

import copy
import json
import logging
import os
import shutil
import threading
from typing import Any, Optional

from files import kept

logger = logging.getLogger(__name__)


class ConfigManager:
    """ConfigManager() always gives the same one. Usual values for what isn't in the file are in options.py."""

    _instance: Optional['ConfigManager'] = None
    _config: dict[str, Any] | None = None
    _lock: threading.Lock = threading.Lock()
    _config_path: str | None = None

    def __new__(cls, config_path: str = kept("config.json")) -> 'ConfigManager':
        """config_path only counts the first time."""
        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._config_path = config_path
                cls._instance._load_config(config_path)
            return cls._instance

    def _load_config(self, path: str) -> None:
        self._config = {}
        try:
            with open(path) as f:
                self._config = json.load(f)
        except FileNotFoundError:
            logger.info("Config file %s not found. Using defaults.", path)
        except (json.JSONDecodeError, OSError) as e:
            logger.error("Error loading config: %s", e)

    def get(self, key: str, default: Any = None) -> Any:
        """A whole section, such as 'alerts'."""
        with self._lock:
            return self._config.get(key, default)

    def get_nested(self, *keys: str, default: Any = None) -> Any:
        """One value: get_nested('alerts', 'cpu_threshold')."""
        with self._lock:
            data = self._config
            for k in keys:
                if not isinstance(data, dict):
                    return default
                data = data.get(k)
            return data if data is not None else default

    def set_nested(self, *keys: str, value: Any) -> None:
        """Set one value; sections that aren't there yet are made. Stays in memory until save()."""
        with self._lock:
            if not keys:
                return
            data = self._config
            for k in keys[:-1]:
                data = data.setdefault(k, {})
            data[keys[-1]] = value

    def keep(self, *keys: str, value: Any) -> bool:
        """set_nested() and save() in one."""
        self.set_nested(*keys, value=value)
        return self.save()

    def snapshot(self) -> dict[str, Any]:
        """A copy of everything, to compare with later."""
        with self._lock:
            return copy.deepcopy(self._config)

    def put_back(self, section: str, key: str, value: Any) -> None:
        """Set a value to what it was; None takes the key out."""
        with self._lock:
            values = self._config.setdefault(section, {})
            if value is None:
                values.pop(key, None)
            else:
                values[key] = copy.deepcopy(value)

    def save(self) -> bool:
        """Write everything to the file. False when that didn't work; the old file then stays as it was."""
        with self._lock:
            path = os.path.realpath(self._config_path)
            fresh = f"{path}.new"
            try:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                # Written next to it and then swapped in, so losing power halfway never costs the settings
                with open(fresh, 'w') as f:
                    json.dump(self._config, f, indent=4)
                    f.flush()
                    os.fsync(f.fileno())
                if os.path.exists(path):
                    shutil.copymode(path, fresh)
                os.replace(fresh, path)
                logger.debug("Config saved to %s", self._config_path)
                return True
            except (OSError, TypeError) as e:
                logger.error("Error saving config: %s", e)
                if os.path.exists(fresh):
                    os.remove(fresh)
                return False

    @classmethod
    def reset_instance(cls) -> None:
        """Forget it, so that the next ConfigManager() reads the file again. For tests."""
        with cls._lock:
            cls._instance = None
            cls._config = None
