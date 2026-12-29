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

logger = logging.getLogger(__name__)

# Figure -> (key in the config, usual limit, message). ui.alerts turns the messages into friendlier words.
LIMITS = {
    'cpu': ('cpu_threshold', 90, "HIGH CPU LOAD: {:.1f}%"),
    'ram': ('ram_threshold', 95, "HIGH MEMORY: {:.1f}%"),
    'disk': ('disk_threshold', 90, "DISK FULL: {:.1f}%"),
    'temp': ('temp_threshold', 85, "HIGH CPU TEMP: {:.1f}C"),
}
COOLDOWN_S = 300         # Before the same alert comes again


@dataclass(frozen=True)
class AlertRecord:
    """An alert as the screen, the phones and the database get it."""

    message: str
    alert_type: str      # A key of LIMITS, 'service', 'site' or 'usage'
    timestamp: datetime


class AlertService:
    """Decides what is worth an alert, and doesn't repeat itself too soon."""

    def __init__(self, on_alert: Callable[[AlertRecord], None], config: ConfigManager | None = None, clock=time.time):
        """on_alert: called with each new alert, on the thread that found it."""
        self._on_alert, self._config, self._clock = on_alert, config or ConfigManager(), clock
        self._said: dict[str, float] = {}      # What it was about -> when

    def tell(self, alert_type: str, message: str):
        """An alert from someone who already decided that it is worth one."""
        logger.warning(f"Alert: {message}")
        self._on_alert(AlertRecord(message, alert_type, datetime.now()))

    def _tell_once(self, about: str, alert_type: str, message: str):
        """Unless the same was said a short while ago."""
        wait = self._config.get_nested('alerts', 'cooldown_seconds') or COOLDOWN_S
        if about not in self._said or self._clock() - self._said[about] >= wait:
            self._said[about] = self._clock()
            self.tell(alert_type, message)

    def check(self, **figures: float):
        """Percentages, and degrees for temp; the names are those in LIMITS."""
        for name, value in figures.items():
            key, usual, message = LIMITS[name]
            if value > (self._config.get_nested('alerts', key) or usual):
                self._tell_once(name, name, message.format(value))

    def check_service(self, service: str, active: bool):
        """One that doesn't run gives an alert."""
        if not active:
            self._tell_once(f"service {service}", 'service', f"SERVICE DOWN: {service.upper()}")
