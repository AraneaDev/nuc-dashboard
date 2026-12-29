"""
The last ten minutes of every figure, for the live charts, and the prices of the last day.

After a restart the charts begin with what the database still has.
"""

import logging
from collections import deque

from database import DatabaseManager
from logic.coins import USUAL

logger = logging.getLogger(__name__)

HISTORY_LENGTH = 300             # Points: ten minutes, at one every two seconds
STORED_SAMPLE_CYCLES = 15        # Metrics reach the database every this many cycles (DataWorker's EVERY_30_S)
RATE = 'eurusd_history'
CRYPTO_HOURS, RATE_HOURS = 25, 300


class HistoryManager:
    """Rolling series, by the names the pages know them by. Only the worker's thread uses it."""

    def __init__(self, db: DatabaseManager | None = None, length: int = HISTORY_LENGTH,
                 coins: tuple[str, ...] = USUAL):
        self._length = length
        flat = ('cpu_history', 'ram_history', 'net_upload_history', 'net_download_history', RATE)
        self._series = {name: self._filled([0.0] * length) for name in flat}
        self._series['temp_history'] = self._filled([[0.0]] * length)      # Every core's temperature
        self._coins: dict[str, deque] = {}       # Prices by coin; followed as soon as someone chooses another one
        self._db = db
        self._bytes: tuple[int, int, float] | None = None     # Sent, received and when, at the last look
        self._session_start = (0, 0)
        if db:
            self._load(db)
        self.follow(coins)

    def _filled(self, values) -> deque:
        return deque(values, maxlen=self._length)

    def _load(self, db: DatabaseManager):
        # Stored samples are 30 s apart but live ones 2 s, so stretch the last
        # few to keep the charts' "10 min ago" caption true after a restart
        stored = db.get_recent_metrics(-(-self._length // STORED_SAMPLE_CYCLES))
        for name, key, missing in (('cpu_history', 'cpu', 0.0), ('ram_history', 'ram', 0.0), ('temp_history', 'temps', [0.0]),
                                   ('net_upload_history', 'upload', 0.0), ('net_download_history', 'download', 0.0)):
            if stored:
                self._series[name] = self._filled(sample[key] or missing for sample in stored for _ in range(STORED_SAMPLE_CYCLES))
        rates = db.get_fx_history('EUR/USD', RATE_HOURS)
        if rates:
            self._series[RATE] = self._filled(rates)
        logger.info(f"Loaded {len(stored)} samples of the server and {len(rates)} rates")

    def follow(self, coins: tuple[str, ...]):
        """Keep the prices of these coins and forget the others. New ones begin with what the database has."""
        for coin in coins:
            if coin not in self._coins:
                self._coins[coin] = self._filled(self._db.get_crypto_history(coin, CRYPTO_HOURS) if self._db else [])
        self._coins = {coin: self._coins[coin] for coin in coins}

    def add_system_metrics(self, cpu: float, ram_percent: float, temps: list[float], upload: float, download: float):
        """One sample. Traffic is in bytes per second."""
        for name, value in (('cpu_history', cpu), ('ram_history', ram_percent), ('temp_history', temps),
                            ('net_upload_history', upload), ('net_download_history', download)):
            self._series[name].append(value)

    def add_price(self, coin: str, price: float):
        """One of the coins it follows."""
        self._coins[coin].append(price)

    def add_rate(self, rate: float):
        """What a euro is worth in dollars."""
        self._series[RATE].append(rate)

    def prices(self, coin: str) -> list[float]:
        """Oldest first."""
        return list(self._coins.get(coin, ()))

    def network_speeds(self, sent: int, received: int, now: float) -> tuple[float, float]:
        """Bytes per second up and down since the last look, from the counters of the network cards."""
        if self._bytes is None:
            self._session_start = (sent, received)
        before_sent, before_received, then = self._bytes or (sent, received, now)
        self._bytes = (sent, received, now)
        # Counters start over when a card does
        if now <= then or sent < before_sent or received < before_received:
            return 0.0, 0.0
        return (sent - before_sent) / (now - then), (received - before_received) / (now - then)

    def session_totals(self) -> dict[str, int]:
        """Bytes since the dashboard started."""
        sent, received, _ = self._bytes or (0, 0, 0)
        return {'upload': max(0, sent - self._session_start[0]), 'download': max(0, received - self._session_start[1])}

    def snapshot(self) -> dict:
        """Every series as a list, oldest first."""
        return {name: list(values) for name, values in self._series.items()}
