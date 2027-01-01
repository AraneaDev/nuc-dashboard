"""
What the dashboard remembers between starts, in SQLite: figures for the charts, prices, alerts and speed tests.

Weather, news and connections are kept too. No page shows those yet; they are there to look back in with sqlite3.
Containers, programs and pings help to find out why something went wrong. Times are in UTC, as SQLite writes them.
Each thread has its own connection and closes it when done. A failed write or read is logged and never stops the dashboard.
"""

import hashlib
import json
import logging
import os
import sqlite3
import threading
from datetime import UTC, date, datetime, timedelta
from typing import Any

from config import ConfigManager
from files import kept
from folders import Measured

logger = logging.getLogger(__name__)

DATABASE_FILE = kept("dashboard.db")
VACUUM_FREE_SHARE = 0.2                 # VACUUM only pays off once this share of the file is free pages
WAL_LIMIT_BYTES = 32 * 1024 * 1024      # The write-ahead log shrinks back to this after each checkpoint

SCHEMA = """
CREATE TABLE IF NOT EXISTS system_metrics (
    id INTEGER PRIMARY KEY, timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
    cpu_percent REAL, ram_percent REAL, disk_percent REAL, temp_cores TEXT, upload_speed REAL, download_speed REAL);
CREATE INDEX IF NOT EXISTS idx_metrics_ts ON system_metrics(timestamp);

CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY, timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
    alert_type TEXT NOT NULL, message TEXT NOT NULL, severity TEXT DEFAULT 'warning');
CREATE INDEX IF NOT EXISTS idx_alerts_ts ON alerts(timestamp);

CREATE TABLE IF NOT EXISTS crypto_prices (
    id INTEGER PRIMARY KEY, timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
    coin_name TEXT NOT NULL, price REAL NOT NULL, change_24h REAL, market_cap REAL);
CREATE INDEX IF NOT EXISTS idx_crypto_ts ON crypto_prices(coin_name, timestamp);

CREATE TABLE IF NOT EXISTS fx_rates (
    id INTEGER PRIMARY KEY, timestamp DATETIME DEFAULT CURRENT_TIMESTAMP, pair TEXT NOT NULL, rate REAL NOT NULL);
CREATE INDEX IF NOT EXISTS idx_fx_ts ON fx_rates(timestamp);

CREATE TABLE IF NOT EXISTS weather_snapshots (
    id INTEGER PRIMARY KEY, timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
    current_temp REAL, weather_code INTEGER, humidity REAL, forecast_json TEXT);

CREATE TABLE IF NOT EXISTS news_articles (
    id INTEGER PRIMARY KEY, article_hash TEXT UNIQUE, source TEXT, title TEXT, summary TEXT, link TEXT,
    fetched_at DATETIME DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS idx_news_fetched_at ON news_articles(fetched_at);

CREATE TABLE IF NOT EXISTS speedtest_results (
    id INTEGER PRIMARY KEY, timestamp DATETIME DEFAULT CURRENT_TIMESTAMP, download_mbps REAL, upload_mbps REAL, ping_ms REAL);

CREATE TABLE IF NOT EXISTS connection_stats (
    id INTEGER PRIMARY KEY, timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
    established_count INTEGER, listening_count INTEGER, time_wait_count INTEGER, total_count INTEGER);
CREATE INDEX IF NOT EXISTS idx_conn_stats_ts ON connection_stats(timestamp);

CREATE TABLE IF NOT EXISTS container_stats (
    id INTEGER PRIMARY KEY, timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
    container_id TEXT NOT NULL, container_name TEXT NOT NULL, status TEXT, cpu_percent REAL, mem_percent REAL, mem_usage_mb REAL);
CREATE INDEX IF NOT EXISTS idx_container_stats_ts ON container_stats(timestamp);
CREATE INDEX IF NOT EXISTS idx_container_stats_name ON container_stats(container_name);

CREATE TABLE IF NOT EXISTS process_history (
    id INTEGER PRIMARY KEY, timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
    process_name TEXT NOT NULL, cpu_percent REAL, memory_percent REAL);
CREATE INDEX IF NOT EXISTS idx_process_history_ts ON process_history(timestamp);

CREATE TABLE IF NOT EXISTS ping_history (
    id INTEGER PRIMARY KEY, timestamp DATETIME DEFAULT CURRENT_TIMESTAMP, success INTEGER NOT NULL, latency_ms REAL);
CREATE INDEX IF NOT EXISTS idx_ping_history_ts ON ping_history(timestamp);

CREATE TABLE IF NOT EXISTS disk_room (
    day TEXT NOT NULL, disk TEXT NOT NULL, free REAL NOT NULL, total REAL NOT NULL, PRIMARY KEY (day, disk));

CREATE TABLE IF NOT EXISTS folder_room (
    day TEXT NOT NULL, disk TEXT NOT NULL, sizes TEXT NOT NULL, partly INTEGER NOT NULL, cut INTEGER NOT NULL, PRIMARY KEY (day, disk));

CREATE TABLE IF NOT EXISTS readings (
    id INTEGER PRIMARY KEY, timestamp DATETIME DEFAULT CURRENT_TIMESTAMP, name TEXT NOT NULL, value REAL NOT NULL);
CREATE INDEX IF NOT EXISTS idx_readings_name ON readings(name, timestamp);
"""

# (table, its time, key in the config section 'database', days when that says nothing)
RETENTION = (
    ('system_metrics', 'timestamp', 'metrics_retention_days', 7),
    ('crypto_prices', 'timestamp', 'crypto_retention_days', 90),
    ('fx_rates', 'timestamp', 'fx_retention_days', 90),
    ('alerts', 'timestamp', 'alerts_retention_days', 365),
    ('weather_snapshots', 'timestamp', 'weather_retention_days', 30),
    ('news_articles', 'fetched_at', 'news_retention_days', 30),
    ('speedtest_results', 'timestamp', 'speedtest_retention_days', 365),
    ('connection_stats', 'timestamp', 'connection_stats_retention_days', 7),
    ('container_stats', 'timestamp', 'container_stats_retention_days', 7),
    ('process_history', 'timestamp', 'process_retention_days', 3),
    ('ping_history', 'timestamp', 'ping_retention_days', 7),
    ('readings', 'timestamp', 'readings_retention_days', 7),
    ('disk_room', 'day', 'disk_room_retention_days', 3650),
    ('folder_room', 'day', 'folder_room_retention_days', 30),
)


def _ago(**span) -> str:
    """This long ago, written as SQLite's CURRENT_TIMESTAMP does."""
    return f"{datetime.now(UTC) - timedelta(**span):%Y-%m-%d %H:%M:%S}"


def _at(moment: float) -> str:
    """A unix time, written as SQLite's CURRENT_TIMESTAMP does."""
    return f"{datetime.fromtimestamp(moment, UTC):%Y-%m-%d %H:%M:%S}"


def _temps(text: str | None) -> list[float]:
    try:
        return json.loads(text) if text else []
    except (ValueError, TypeError):
        return []


class DatabaseManager:
    """Any thread may use it."""

    def __init__(self, path: str = DATABASE_FILE):
        self.config = ConfigManager()
        self.path = path
        self._local = threading.local()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self._get_connection().executescript(SCHEMA)

    # -- plumbing --------------------------------------------------------------------
    def _get_connection(self) -> sqlite3.Connection:
        """This thread's own connection."""
        connection = getattr(self._local, 'connection', None)
        if connection is None:
            connection = self._local.connection = sqlite3.connect(self.path, timeout=30)
            connection.execute("PRAGMA journal_mode=WAL")       # Reading and writing at the same time
            connection.execute("PRAGMA synchronous=NORMAL")
            # Without a limit the log keeps the size of the largest write ever made
            connection.execute(f"PRAGMA journal_size_limit={WAL_LIMIT_BYTES}")
            connection.row_factory = sqlite3.Row
        return connection

    def close(self):
        """Close this thread's connection. The next question opens a new one."""
        connection = getattr(self._local, 'connection', None)
        if connection:
            connection.close()
            self._local.connection = None

    def _write(self, table: str, columns: str, rows, how: str = "INSERT"):
        """Add rows to a table, all in one go."""
        marks = ", ".join("?" * len(columns.split(",")))
        try:
            with self._get_connection() as connection:
                connection.executemany(f"{how} INTO {table} ({columns}) VALUES ({marks})", rows)
        except sqlite3.Error as e:
            logger.error(f"Could not write to {table}: {e}")

    def _read(self, sql: str, *values) -> list[sqlite3.Row]:
        try:
            return self._get_connection().execute(sql, values).fetchall()
        except sqlite3.Error as e:
            logger.error(f"Could not read the database: {e}")
            return []

    # -- processor, memory, temperature and traffic --------------------------------------
    def save_metrics(self, cpu: float, ram: float, disk: float, temps: list[float], upload: float, download: float):
        """Percentages, degrees and bytes per second."""
        self._write('system_metrics', "cpu_percent, ram_percent, disk_percent, temp_cores, upload_speed, download_speed",
                    [(cpu, ram, disk, json.dumps(temps), upload, download)])

    def get_recent_metrics(self, count: int = 300) -> list[dict[str, Any]]:
        """The last so many samples, oldest first."""
        rows = self._read("""SELECT timestamp, cpu_percent AS cpu, ram_percent AS ram, disk_percent AS disk, temp_cores AS temps,
                                    upload_speed AS upload, download_speed AS download
                             FROM system_metrics ORDER BY timestamp DESC LIMIT ?""", count)
        return [{**row, 'temps': _temps(row['temps'])} for row in reversed(rows)]

    def get_metrics_buckets(self, hours: int, points: int = 240) -> dict[str, list[Any]]:
        """The last so many hours, averaged into evenly spaced buckets.

        Buckets without samples (the dashboard was off) are None, so charts can
        show the gap instead of drawing across it.
        """
        keys = ('cpu', 'ram', 'temp', 'upload', 'download')
        series: dict[str, list[Any]] = {k: [None] * points for k in keys}
        start = _ago(hours=hours)
        for row in self._read("""
                SELECT CAST((julianday(timestamp) - julianday(?)) * 86400.0 / ? AS INTEGER) AS bucket,
                       AVG(cpu_percent) AS cpu, AVG(ram_percent) AS ram,
                       AVG((SELECT MAX(value) FROM json_each(temp_cores))) AS temp,
                       AVG(upload_speed) AS upload, AVG(download_speed) AS download
                FROM system_metrics WHERE timestamp > ? GROUP BY bucket""", start, hours * 3600 / points, start):
            if 0 <= row['bucket'] < points:
                for k in keys:
                    series[k][row['bucket']] = row[k]
        return series

    def save_readings(self, values: dict[str, float]):
        """What the charts on people's views show, by the name of the reading."""
        self._write('readings', "name, value", list(values.items()))

    def get_reading_buckets(self, name: str, hours: int, points: int = 240) -> list[float | None]:
        """As get_metrics_buckets, for one reading."""
        series: list[float | None] = [None] * points
        start = _ago(hours=hours)
        for row in self._read("""SELECT CAST((julianday(timestamp) - julianday(?)) * 86400.0 / ? AS INTEGER) AS bucket, AVG(value) AS value
                FROM readings WHERE name = ? AND timestamp > ? GROUP BY bucket""", start, hours * 3600 / points, name, start):
            if row['bucket'] >= 0:
                series[min(row['bucket'], points - 1)] = row['value']
        return series

    # -- alerts and speed tests ------------------------------------------------------------
    def get_disk_days(self) -> list[tuple[str, float]]:
        """How full the system disk was, on average, for each day that is kept: (2026-12-29, percent)."""
        return [(row['day'], row['disk']) for row in self._read("""SELECT date(timestamp) AS day, AVG(disk_percent) AS disk
            FROM system_metrics WHERE disk_percent > 0 GROUP BY day ORDER BY day""")]

    def save_disk_room(self, disks: list[dict[str, Any]]):
        """What each disk has left, in bytes. One line a day, by the day here: the last one of the day stays."""
        today = str(date.today())
        self._write('disk_room', "day, disk, free, total", [(today, d['mountpoint'], d['free'], d['total']) for d in disks],
                    how="INSERT OR REPLACE")

    def get_disk_room(self, days: int = 31) -> dict[str, list[tuple[str, float, float]]]:
        """For each disk the last days it was there, oldest first: (2026-12-29, free, total)."""
        found: dict[str, list] = {}
        for row in self._read("SELECT day, disk, free, total FROM disk_room WHERE day >= ? ORDER BY day", str(date.today() - timedelta(days=days))):
            found.setdefault(row['disk'], []).append((row['day'], row['free'], row['total']))
        return found

    def save_folders(self, disk: str, found: Measured):
        """How large its folders are today."""
        self._write('folder_room', "day, disk, sizes, partly, cut", [(str(date.today()), disk, json.dumps(found.sizes), found.partly, found.cut)],
                    how="INSERT OR REPLACE")

    def get_folders(self, disk: str, days: int = 14) -> list[tuple[str, Measured]]:
        """The days on which its folders were measured, oldest first."""
        found = []
        for row in self._read("SELECT * FROM folder_room WHERE disk = ? AND day >= ? ORDER BY day", disk, str(date.today() - timedelta(days=days))):
            try:
                found.append((row['day'], Measured(json.loads(row['sizes']), bool(row['partly']), bool(row['cut']))))
            except ValueError:
                logger.error("Could not read what the folders of a disk were")
        return found

    def get_container_memory(self, hours: int = 24, parts: int = 6) -> dict[str, list[float]]:
        """What each container used over the last hours, in MB: averages of equal parts, for those that ran all the time."""
        rows = self._read("""SELECT container_name AS name, CAST((julianday(timestamp) - julianday(?)) * 24.0 / ? AS INTEGER) AS part,
            AVG(mem_usage_mb) AS used FROM container_stats WHERE timestamp > ? AND status = 'running' AND mem_usage_mb > 0
            GROUP BY name, part ORDER BY name, part""", _ago(hours=hours), hours / parts, _ago(hours=hours))
        found: dict[str, dict[int, float]] = {}
        for row in rows:
            found.setdefault(row['name'], {})[min(row['part'], parts - 1)] = row['used']
        return {name: [by_part[i] for i in range(parts)] for name, by_part in found.items() if len(by_part) == parts}

    def save_alert(self, alert_type: str, message: str, severity: str = 'warning'):
        """alert_type: see AlertRecord."""
        self._write('alerts', "alert_type, message, severity", [(alert_type, message, severity)])

    def get_alerts_history(self, limit: int = 100) -> list[dict[str, Any]]:
        """Newest first, with the time in UTC."""
        rows = self._read("SELECT timestamp, alert_type AS type, message, severity FROM alerts ORDER BY timestamp DESC, id DESC LIMIT ?",
                          limit)
        return [{**row, 'timestamp': datetime.fromisoformat(row['timestamp'])} for row in rows]

    def save_speedtest(self, download_mbps: float, upload_mbps: float, ping_ms: float):
        """Megabits per second, and milliseconds."""
        self._write('speedtest_results', "download_mbps, upload_mbps, ping_ms", [(download_mbps, upload_mbps, ping_ms)])

    def get_speedtest_history(self, limit: int = 30) -> list[dict[str, Any]]:
        """Newest first."""
        return [dict(row) for row in self._read("""SELECT timestamp, download_mbps, upload_mbps, ping_ms FROM speedtest_results
                                                   ORDER BY timestamp DESC, id DESC LIMIT ?""", limit)]

    # -- prices ----------------------------------------------------------------------------
    def save_crypto_price(self, coin: str, price: float, change_24h: float | None = None, market_cap: float | None = None):
        """In euros; the change in percent."""
        self._write('crypto_prices', "coin_name, price, change_24h, market_cap", [(coin, price, change_24h, market_cap)])

    def get_crypto_history(self, coin: str, hours: int = 24) -> list[float]:
        """Prices, oldest first."""
        return [row['price'] for row in self._read(
            "SELECT price FROM crypto_prices WHERE coin_name = ? AND timestamp > ? ORDER BY timestamp", coin, _ago(hours=hours))]

    def save_fx_rate(self, pair: str, rate: float):
        """pair: EUR/USD, for what a euro is worth in dollars."""
        self._write('fx_rates', "pair, rate", [(pair, rate)])

    def get_fx_history(self, pair: str, hours: int = 24) -> list[float]:
        """Rates, oldest first."""
        return [row['rate'] for row in self._read(
            "SELECT rate FROM fx_rates WHERE pair = ? AND timestamp > ? ORDER BY timestamp", pair, _ago(hours=hours))]

    # -- kept to look back in ------------------------------------------------------------------
    def save_weather(self, temp: float, code: int, humidity: float, forecast: dict | None = None):
        """code: the kind of weather, by the WMO's numbers."""
        self._write('weather_snapshots', "current_temp, weather_code, humidity, forecast_json",
                    [(temp, code, humidity, json.dumps(forecast) if forecast else None)])

    def save_news(self, source: str, articles: list[dict[str, Any]]):
        """Each headline once. source: for articles that don't name their own."""
        self._write('news_articles', "article_hash, source, title, summary, link", [
            (hashlib.md5(a.get('title', '').encode()).hexdigest(), a.get('source') or source, a.get('title', ''),
             a.get('summary', ''), a.get('link', '')) for a in articles], how="INSERT OR IGNORE")

    def save_connection_stats(self, established: int, listening: int, time_wait: int, total: int):
        """How many connections were in each state."""
        self._write('connection_stats', "established_count, listening_count, time_wait_count, total_count",
                    [(established, listening, time_wait, total)])

    def save_container_stats(self, containers: list[dict[str, Any]]):
        """containers: as DockerManager.get_containers gives them."""
        self._write('container_stats', "container_id, container_name, status, cpu_percent, mem_percent, mem_usage_mb", [
            (c.get('id', ''), c.get('name', ''), c.get('status', ''), c.get('cpu_perc', 0), c.get('mem_perc', 0),
             (c.get('mem_usage') or 0) / (1024 * 1024)) for c in containers])

    def save_process_history(self, processes: list[dict[str, Any]]):
        """processes: as SystemMonitor.get_detailed_processes gives them."""
        self._write('process_history', "process_name, cpu_percent, memory_percent", [
            (p.get('name') or '', p.get('cpu_percent', 0), p.get('memory_percent', 0)) for p in processes])

    def save_ping_result(self, success: bool, latency_ms: float | None = None):
        """latency_ms: None without an answer."""
        self._write('ping_history', "success, latency_ms", [(int(success), latency_ms)])

    # -- looking back at one moment ----------------------------------------------------------------
    def busiest(self, at: float, minutes: int = 10) -> list[tuple[str, float, float, float]]:
        """The programs in the time around it, busiest first: name, on average percent of one core and of the memory, and the most of one core."""
        span = _at(at - minutes * 60), _at(at + minutes * 60)
        rows = self._read("""SELECT name, SUM(cpu) AS cpu, SUM(ram) AS ram, MAX(cpu) AS peak,
            (SELECT COUNT(DISTINCT timestamp) FROM process_history WHERE timestamp BETWEEN ? AND ?) AS looks
            FROM (SELECT process_name AS name, SUM(cpu_percent) AS cpu, SUM(memory_percent) AS ram FROM process_history
                  WHERE timestamp BETWEEN ? AND ? GROUP BY name, timestamp) GROUP BY name ORDER BY cpu DESC""", *span, *span)
        return [(row['name'], row['cpu'] / row['looks'], row['ram'] / row['looks'], row['peak']) for row in rows]

    def containers_around(self, at: float, minutes: int = 10) -> list[tuple[str, float, float]]:
        """The containers that ran, busiest first: name, percent of one core, and memory in MB."""
        return [(row['name'], row['cpu'], row['mb']) for row in self._read("""SELECT container_name AS name, AVG(cpu_percent) AS cpu, AVG(mem_usage_mb) AS mb
            FROM container_stats WHERE timestamp BETWEEN ? AND ? AND status = 'running' GROUP BY name ORDER BY cpu DESC""",
                                                                              _at(at - minutes * 60), _at(at + minutes * 60))]

    def container_days(self, name: str) -> list[tuple[str, float, float]]:
        """One container for each day that is kept: memory in MB, and percent of one core."""
        return [(row['day'], row['mb'], row['cpu']) for row in self._read("""SELECT date(timestamp, 'localtime') AS day, AVG(mem_usage_mb) AS mb,
            AVG(cpu_percent) AS cpu FROM container_stats WHERE container_name = ? AND status = 'running' GROUP BY day ORDER BY day""", name)]

    def figures_around(self, at: float, hours: int = 5) -> list[dict[str, Any]]:
        """Averages of half an hour, up to an hour after it: at, cpu and its peak, ram, temp, up and down."""
        return [dict(row) for row in self._read("""SELECT CAST(strftime('%s', timestamp) AS INTEGER) / 1800 * 1800 AS at, AVG(cpu_percent) AS cpu,
            MAX(cpu_percent) AS peak, AVG(ram_percent) AS ram, AVG((SELECT MAX(value) FROM json_each(temp_cores))) AS temp,
            AVG(upload_speed) AS up, AVG(download_speed) AS down FROM system_metrics
            WHERE timestamp BETWEEN ? AND ? GROUP BY 1 ORDER BY 1""", _at(at - hours * 3600), _at(at + 3600))]

    def pings_around(self, at: float, hours: int = 5) -> list[dict[str, Any]]:
        """As figures_around: how often the internet was asked, how often it gave no answer, and how long the others took."""
        return [dict(row) for row in self._read("""SELECT CAST(strftime('%s', timestamp) AS INTEGER) / 1800 * 1800 AS at, COUNT(*) AS asked,
            SUM(NOT success) AS missed, AVG(CASE WHEN success THEN latency_ms END) AS ms
            FROM ping_history WHERE timestamp BETWEEN ? AND ? GROUP BY 1 ORDER BY 1""", _at(at - hours * 3600), _at(at + 3600))]

    def alerts_before(self, at: float, hours: int = 24) -> list[tuple[str, int, float]]:
        """What was alerted in the hours before it, newest first. Those that differ only in their figure go together: the last one, how many, and when."""
        return [(row['message'], row['count'], row['last']) for row in self._read("""SELECT message, COUNT(*) AS count,
            MAX(CAST(strftime('%s', timestamp) AS INTEGER)) AS last FROM alerts WHERE timestamp BETWEEN ? AND ?
            GROUP BY alert_type, CASE WHEN instr(message, ':') > 0 AND alert_type IN ('cpu', 'ram', 'temp', 'disk') THEN '' ELSE message END
            ORDER BY last DESC LIMIT 30""",
                                                                                 _at(at - hours * 3600), _at(at + 60))]

    # -- cleaning up -----------------------------------------------------------------------------
    def cleanup_old_data(self):
        """Delete what is older than its retention, and shrink the file when that leaves much room."""
        retention = self.config.get('database') or {}
        try:
            connection = self._get_connection()
            with connection:
                for table, time, key, days in RETENTION:
                    connection.execute(f"DELETE FROM {table} WHERE {time} < ?", (_ago(days=retention.get(key, days)),))
            # VACUUM rewrites the whole file through the write-ahead log, so only
            # do it when there is real space to win, then fold the log back in
            free, pages = (connection.execute(f"PRAGMA {what}").fetchone()[0] for what in ('freelist_count', 'page_count'))
            if pages and free / pages > VACUUM_FREE_SHARE:
                connection.execute("VACUUM")
            connection.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
            logger.info("Database cleanup completed")
        except sqlite3.Error as e:
            logger.error(f"Error during database cleanup: {e}")
