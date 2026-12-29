"""
What comes from the internet, each source at its own pace, with the last good answer kept.
"""

import logging
import time
from collections.abc import Callable
from typing import Any

from config import ConfigManager
from logic.coins import coins
from logic.external import InfoManager, place_of

logger = logging.getLogger(__name__)

# Seconds between two downloads; the config section 'throttle' can say otherwise, as in 'weather_seconds'
PACE = {'weather': 1800, 'news': 600, 'crypto': 300, 'crypto_news': 300, 'fx': 3600, 'public_ip': 300}
RETRY_SECONDS = 60           # After a failed download
COIN_HISTORY_SECONDS, FX_HISTORY_SECONDS = 3600, 7200
COIN_HISTORY_DAYS, FX_HISTORY_DAYS = 1, 180


class ExternalDataService:
    """fetch_all() downloads what is due and may take long; the rest answers at once, from what is there."""

    def __init__(self, info_mgr: InfoManager, public_ip: Callable[[], str | None], config: ConfigManager | None = None,
                 clock=time.time):
        """public_ip: asks for the address the internet sees; None when nobody answers."""
        self._config, self._clock = config or ConfigManager(), clock
        self._asked: dict[str, float] = {}         # When each source was last asked
        self._failed: set[str] = set()             # And which of them didn't answer
        self._answers: dict[str, Any] = {}
        self.updated_at: dict[str, float] = {}     # When each source last answered: pages say how old it is
        self._about: dict[str, Any] = {}           # What each source was last asked about, as people can change that
        self._coin_history = info_mgr.get_crypto_history
        self._sources: dict[str, Callable] = {
            'weather': info_mgr.get_weather, 'news': info_mgr.get_news, 'crypto': info_mgr.get_crypto_prices,
            'crypto_news': info_mgr.get_crypto_news, 'fx': info_mgr.get_fx_rates, 'public_ip': public_ip,
            'fx_history': lambda: info_mgr.get_fx_history(FX_HISTORY_DAYS),
        }

    def _pace(self, source: str) -> int:
        if source in PACE:
            return self._config.get_nested('throttle', f'{source}_seconds') or PACE[source]
        return FX_HISTORY_SECONDS if source == 'fx_history' else COIN_HISTORY_SECONDS

    def _subject(self, source: str) -> Any:
        """What people chose to follow there: another choice is asked about at once."""
        if source == 'weather':
            place = place_of(self._config)
            return place and (*place, self._config.get_nested('location', 'units') or 'metric')
        if source == 'crypto':
            return coins(self._config.get_nested('crypto', 'coins'))
        return self._config.get_nested('news', 'feeds') or None if source == 'news' else None

    def _all(self) -> dict[str, Callable]:
        histories = {f'{coin}_history': lambda coin=coin: self._coin_history(coin, COIN_HISTORY_DAYS) for coin in self._subject('crypto')}
        return {**self._sources, **histories}

    def due(self, source: str) -> bool:
        """Whether it is time to ask this source again; sooner after a failure, and at once when people chose something else."""
        if source == 'weather' and not self._subject(source):
            return False            # Nobody said where
        if source not in self._asked or self._about[source] != self._subject(source):
            return True
        pace = self._pace(source)
        return self._clock() - self._asked[source] >= (min(RETRY_SECONDS, pace) if source in self._failed else pace)

    def refresh(self, source: str):
        """Ask a source. A failed or empty answer leaves the one before."""
        subject = self._subject(source)
        if source in self._asked and self._about[source] != subject:
            self._answers.pop(source, None)         # Never the weather of the place before
            self.updated_at.pop(source, None)
        self._about[source] = subject
        try:
            answer = self._all()[source]()
        except Exception as e:      # One that changed its answer must not stop the others
            logger.error(f"Error fetching {source}: {e}")
            answer = None
        self._asked[source] = self._clock()
        if answer:
            self._answers[source], self.updated_at[source] = answer, self._clock()
            self._failed.discard(source)
        else:
            self._failed.add(source)

    def fetch_all(self):
        """Download whatever is due."""
        for source in self._all():
            if self.due(source):
                self.refresh(source)

    def get(self, source: str, default: Any = None) -> Any:
        """The last good answer, without asking for a new one."""
        return self._answers.get(source, default)
