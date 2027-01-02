"""
Alerts: when a figure passes its limit or a service stops.

The limits come from the config section 'alerts' and are read each time, so a change counts at once.
"""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from config import ConfigManager
from options import option, value_of

logger = logging.getLogger(__name__)

# What each figure gives past its limit. ui.alerts turns these into friendlier words.
MESSAGES = {'cpu': "HIGH CPU LOAD: {:.1f}%", 'ram': "HIGH MEMORY: {:.1f}%", 'disk': "DISK FULL: {:.1f}%", 'temp': "HIGH CPU TEMP: {:.1f}C"}


@dataclass(frozen=True)
class AlertRecord:
    """An alert as the screen, the phones and the database get it."""

    message: str
    alert_type: str      # A key of MESSAGES, 'service', 'site' or 'usage'
    timestamp: datetime


class AlertService:
    """Decides what is worth an alert, and doesn't repeat itself too soon."""

    def __init__(self, on_alert: Callable[[AlertRecord], None], config: ConfigManager | None = None, clock=time.time):
        """on_alert: called with each new alert, on the thread that found it."""
        self._on_alert, self._config, self._clock = on_alert, config or ConfigManager(), clock
        self._said: dict[str, float] = {}      # What it was about -> when

    def _limit(self, key: str) -> float:
        """Nobody can choose 0 in the settings; typed into the file it means the usual."""
        return value_of(self._config, f'alerts.{key}') or option(f'alerts.{key}').usual

    def tell(self, alert_type: str, message: str):
        """An alert from someone who already decided that it is worth one."""
        logger.warning(f"Alert: {message}")
        self._on_alert(AlertRecord(message, alert_type, datetime.now()))

    def _tell_once(self, about: str, alert_type: str, message: str):
        """Unless the same was said a short while ago."""
        if about not in self._said or self._clock() - self._said[about] >= self._limit('cooldown_seconds'):
            self._said[about] = self._clock()
            self.tell(alert_type, message)

    def check(self, **figures: float):
        """Percentages, and degrees for temp; the names are those in MESSAGES."""
        for name, value in figures.items():
            if value > self._limit(f'{name}_threshold'):
                self._tell_once(name, name, MESSAGES[name].format(value))

    def check_service(self, service: str, active: bool):
        """One that doesn't run gives an alert."""
        if not active:
            self._tell_once(f"service {service}", 'service', f"SERVICE DOWN: {service.upper()}")
