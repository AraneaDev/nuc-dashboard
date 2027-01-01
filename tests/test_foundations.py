"""Regression tests for the data loop, stored history and background loading."""
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from logic.docker import DockerManager
from logic.system import SystemMonitor, _journal_text

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize("value,text", [
    (None, ""), ("plain", "plain"), ([72, 105], "Hi"), (["a", "b"], "a b"), ([], ""), ([255], "\ufffd"),
])
def test_journal_text(value, text):
    assert _journal_text(value) == text


def test_null_journal_fields_do_not_break_the_log(monkeypatch):
    lines = [{'MESSAGE': None, 'SYSLOG_IDENTIFIER': None}, {'MESSAGE': [72, 105], 'SYSLOG_IDENTIFIER': 'app'}]
    monkeypatch.setattr(subprocess, 'run', lambda *a, **k: MagicMock(
        returncode=0, stdout="\n".join(json.dumps(x) for x in lines)))
    logs = SystemMonitor().get_recent_logs(2)
    assert [(e['source'], e['message']) for e in logs] == [('system', ''), ('app', 'Hi')]


def test_container_stats_without_percpu_usage():
    """cgroup v2 reports online_cpus and leaves percpu_usage out."""
    container = MagicMock()
    container.stats.return_value = {
        'cpu_stats': {'cpu_usage': {'total_usage': 300}, 'system_cpu_usage': 2000, 'online_cpus': 4},
        'precpu_stats': {'cpu_usage': {'total_usage': 100}, 'system_cpu_usage': 1000},
        'memory_stats': {'usage': 50, 'limit': 200},
    }
    assert DockerManager._calculate_stats(MagicMock(), container) == (80.0, 25.0, 50)


def test_background_loader_runs(qtbot):
    from workers import DataLoaderWorker
    worker = DataLoaderWorker(lambda x: x * 2, 21)
    with qtbot.waitSignal(worker.data_loaded, timeout=3000) as got:
        worker.start()
    worker.wait()
    assert got.args == [42]


def test_compaction_keeps_every_change(tmp_path):
    path = tmp_path / "dashboard.db"
    db = sqlite3.connect(path)
    db.executescript("""
        CREATE TABLE crypto_prices (id INTEGER PRIMARY KEY, timestamp, coin_name, price, change_24h, market_cap);
        CREATE TABLE fx_rates (id INTEGER PRIMARY KEY, timestamp, pair, rate);
        CREATE TABLE weather_snapshots (id INTEGER PRIMARY KEY, timestamp, current_temp, weather_code, humidity, forecast_json);
    """)
    prices = [('10:00', 'a', 1), ('10:01', 'b', 9), ('10:02', 'a', 1), ('10:03', 'a', 2), ('10:04', 'a', 1),
              ('10:05', 'a', 1), ('11:00', 'a', 1)]
    db.executemany("INSERT INTO crypto_prices (timestamp, coin_name, price) VALUES ('2026-01-01 ' || ? || ':00', ?, ?)", prices)
    db.commit()
    db.close()
    subprocess.run([sys.executable, ROOT / "scripts" / "compact-db.py", path], check=True, capture_output=True)
    kept = sqlite3.connect(path).execute("SELECT id FROM crypto_prices ORDER BY id").fetchall()
    assert [i for i, in kept] == [1, 2, 4, 5, 7]
    backup, = (tmp_path / "backups").glob("*.db")
    assert sqlite3.connect(backup).execute("SELECT COUNT(*) FROM crypto_prices").fetchone() == (7,)


def test_what_takes_long_to_load_waits_until_it_is_needed():
    """These packages together take longer than all the rest of starting up."""
    heavy = ('fastapi', 'uvicorn', 'feedparser', 'speedtest', 'cryptography', 'icalendar')
    src = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src')
    code = f"import sys; sys.path.insert(0, {src!r}); import main; print([m for m in {heavy!r} if m in sys.modules])"
    said = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, timeout=60)
    assert said.stdout.strip() == '[]', said.stderr


def test_a_phone_app_that_does_not_load_leaves_the_dashboard_alone(monkeypatch, caplog):
    from bridge import ApiServerThread
    monkeypatch.setitem(sys.modules, 'api_server', None)
    ApiServerThread(None).run()
    assert "No phone app" in caplog.text
