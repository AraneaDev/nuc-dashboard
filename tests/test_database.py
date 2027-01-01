"""The database, in a file of its own for each test."""
import sqlite3

import pytest

from database import DatabaseManager


@pytest.fixture
def db(tmp_path):
    manager = DatabaseManager(str(tmp_path / "dashboard.db"))
    yield manager
    manager.close()


def rows(db, query):
    return [tuple(row) for row in sqlite3.connect(db.path).execute(query)]


def test_metrics(db):
    db.save_metrics(45.5, 60.2, 75.0, [50.0, 52.0], 1024.0, 2048.0)
    db.save_metrics(50, 61, 75, [], 0, 0)
    first, second = db.get_recent_metrics(count=10)
    assert (first['cpu'], first['ram'], first['disk'], first['temps']) == (45.5, 60.2, 75.0, [50.0, 52.0])
    assert second['cpu'] == 50
    assert len(db.get_recent_metrics(count=1)) == 1


def test_broken_temperatures_do_not_cost_the_other_figures(db):
    db.save_metrics(50, 50, 50, [40, 42], 1000, 2000)
    with sqlite3.connect(db.path) as raw:
        raw.execute("UPDATE system_metrics SET temp_cores = 'invalid json'")
    metrics, = db.get_recent_metrics(count=10)
    assert (metrics['cpu'], metrics['temps']) == (50, [])


def test_alerts_come_newest_first(db):
    db.save_alert('cpu', "HIGH CPU: 95%")
    db.save_alert('ram', "HIGH MEMORY: 98%", 'critical')
    newest, oldest = db.get_alerts_history(limit=10)
    assert (newest['message'], newest['type'], newest['severity']) == ("HIGH MEMORY: 98%", 'ram', 'critical')
    assert oldest['message'] == "HIGH CPU: 95%"


def test_prices_come_oldest_first(db):
    for price in (50000, 50100, 50200):
        db.save_crypto_price('bitcoin', price)
    db.save_crypto_price('ethereum', 3000)
    db.save_fx_rate('EUR/USD', 1.085)
    assert db.get_crypto_history('bitcoin', hours=1) == [50000, 50100, 50200]
    assert db.get_fx_history('EUR/USD', hours=1) == [1.085]


def test_speed_tests(db):
    db.save_speedtest(100.5, 25.3, 15.2)
    result, = db.get_speedtest_history()
    assert (result['download_mbps'], result['upload_mbps'], result['ping_ms']) == (100.5, 25.3, 15.2)


def test_what_is_only_kept_to_look_back_in(db):
    db.save_weather(18.5, 0, 65.0, {'daily': [15]})
    db.save_connection_stats(32, 5, 10, 47)
    db.save_container_stats([{'id': 'a', 'name': 'web', 'status': 'running', 'cpu_perc': 1.5, 'mem_perc': 2, 'mem_usage': 1048576}])
    db.save_process_history([{'name': 'python3', 'cpu_percent': 9, 'memory_percent': 1}])
    db.save_ping_result(True, 15.5)
    db.save_ping_result(False)
    assert rows(db, "SELECT current_temp, forecast_json FROM weather_snapshots") == [(18.5, '{"daily": [15]}')]
    assert rows(db, "SELECT total_count FROM connection_stats") == [(47,)]
    assert rows(db, "SELECT container_name, mem_usage_mb FROM container_stats") == [('web', 1.0)]
    assert rows(db, "SELECT process_name FROM process_history") == [('python3',)]
    assert rows(db, "SELECT success, latency_ms FROM ping_history") == [(1, 15.5), (0, None)]


def test_a_headline_is_kept_once(db):
    story = {'title': "A title", 'summary': "Text", 'link': "https://example.com", 'source': "Example"}
    db.save_news("Feed", [story, story, {'title': "Another"}])
    db.save_news("Feed", [story])
    assert rows(db, "SELECT source, title FROM news_articles ORDER BY title") == [("Example", "A title"), ("Feed", "Another")]


def test_old_rows_go(db):
    """After the days in the settings, or the usual ones."""
    db.save_metrics(1, 1, 1, [], 0, 0)
    db.save_metrics(2, 2, 2, [], 0, 0)
    db.save_speedtest(1, 1, 1)
    with sqlite3.connect(db.path) as raw:
        raw.execute("UPDATE system_metrics SET timestamp = datetime('now', '-8 days') WHERE id = 1")
        raw.execute("UPDATE speedtest_results SET timestamp = datetime('now', '-300 days')")
    db.cleanup_old_data()
    assert [m['cpu'] for m in db.get_recent_metrics()] == [2]
    assert len(db.get_speedtest_history()) == 1


def test_an_empty_database(db):
    assert db.get_recent_metrics() == db.get_alerts_history() == db.get_crypto_history('bitcoin') == []


def test_a_database_that_cannot_be_written_is_no_reason_to_stop(db):
    with sqlite3.connect(db.path) as raw:
        raw.execute("DROP TABLE alerts")
    db.save_alert('cpu', "HIGH CPU")
    assert db.get_alerts_history() == []


def test_it_works_again_after_close(db):
    db.save_alert('cpu', "HIGH CPU")
    db.close()
    assert len(db.get_alerts_history()) == 1


def test_readings_on_a_chart(db):
    """Averages of equal parts, with nothing where the dashboard was off."""
    db.save_readings({'ping': 10.0, 'load': 1.0})
    db.save_readings({'ping': 30.0})
    with sqlite3.connect(db.path) as raw:
        raw.execute("INSERT INTO readings (timestamp, name, value) VALUES (datetime('now', '-20 hours'), 'ping', 5), (datetime('now', '-8 days'), 'ping', 1)")
    found = db.get_reading_buckets('ping', 24, points=24)
    assert len(found) == 24 and found[-1] == 20.0 and found[3:5].count(5.0) == 1 and found[10] is None
    assert db.get_reading_buckets('nothing', 24, points=4) == [None] * 4
    db.cleanup_old_data()
    assert rows(db, "SELECT COUNT(*) FROM readings") == [(4,)]


def test_room_on_disks_for_years(db):
    """One line a day for each disk, with the last figures of that day."""
    db.save_disk_room([{'mountpoint': '/', 'free': 50, 'total': 100}, {'mountpoint': '/mnt/nas', 'free': 9, 'total': 10}])
    db.save_disk_room([{'mountpoint': '/mnt/nas', 'free': 8, 'total': 10}])
    with sqlite3.connect(db.path) as raw:
        raw.execute("INSERT INTO disk_room (day, disk, free, total) VALUES (date('now', '-3 days'), '/mnt/nas', 9, 10), "
                    "(date('now', '-900 days'), '/mnt/nas', 10, 10), (date('now', '-5000 days'), '/mnt/nas', 10, 10)")
    db.cleanup_old_data()
    assert rows(db, "SELECT COUNT(*) FROM disk_room") == [(4,)]
    found = db.get_disk_room()
    assert [f[1:] for f in found['/mnt/nas']] == [(9, 10), (8, 10)] and len(found['/']) == 1
