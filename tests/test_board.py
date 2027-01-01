"""Tests for the board's pages, status assessment and formatters."""
import time
from datetime import datetime
from unittest.mock import patch

import pytest

from ui.board import (
    LOGS,
    NETWORK,
    PAGES,
    SYSTEM,
    ContainersPage,
    HomePage,
    LogsPage,
    MarketsPage,
    NavRail,
    NetworkPage,
    NewsPage,
    SystemPage,
    assess,
    worst_tone,
)
from ui.board.kit import compass, fmt_ago, fmt_bytes, fmt_duration, fmt_rate, real_disks, weather_text


def snapshot(**overrides):
    """A DataWorker-shaped snapshot with healthy values."""
    data = {
        'cpu': 12.0,
        'temp': [45.0, 47.0],
        'ram': {'total': 32e9, 'available': 28e9, 'percent': 12.5},
        'disk': {'total': 4e12, 'used': 0.8e12, 'percent': 20.0},
        'disk_detailed': [
            {'mountpoint': '/', 'total': 4e12, 'used': 0.8e12, 'free': 3.2e12, 'percent': 20.0},
            {'mountpoint': '/boot/efi', 'total': 1e9, 'used': 6e6, 'free': 0.99e9, 'percent': 0.6},
        ],
        'uptime': 3 * 86400 + 5 * 3600,
        'load_avg': (0.5, 0.4, 0.3),
        'detailed_processes': [{'name': 'python', 'cpu_percent': 12.0, 'memory_percent': 1.0},
                               {'name': 'kthreadd', 'cpu_percent': 0.0, 'memory_percent': 0.0}],
        'extended_system_info': {'cpu_per_core': [10, 20, 95, 0], 'cpu_freq': {'current': 2400},
                                 'swap': {'used': 1e9}},
        'containers': [
            {'id': 'a1', 'name': 'web-nginx-1', 'status': 'running', 'image': 'nginx', 'cpu_perc': 1.5, 'mem_usage': 30e6},
            {'id': 'b2', 'name': 'web-db-1', 'status': 'exited', 'image': 'postgres'},
            {'id': 'c3', 'name': 'buildx_buildkit_builder-' + 'x' * 60, 'status': 'running', 'image': 'unknown'},
        ],
        'local_ip': '192.168.0.10', 'public_ip': '203.0.113.5', 'gateway': '192.168.0.1',
        'ping': True,
        'services': {'docker': True, 'ssh': True},
        'weather': {
            'current_weather': {'temperature': 17.6, 'weathercode': 3, 'windspeed': 12, 'winddirection': 30},
            'hourly': {'apparent_temperature': [15.0] * 24},
            'daily': {
                'time': ['2026-09-26', '2026-09-27', '2026-09-28', '2026-09-29', '2026-09-30'],
                'temperature_2m_max': [18, 20, 19, 24, 23], 'temperature_2m_min': [13, 13, 16, 16, 17],
                'precipitation_probability_max': [22, 8, 49, 60, 10],
                'sunset': ['2026-09-26T19:29'] * 5,
            },
        },
        'news': [{'title': f'Story {i}', 'summary': 'Summary', 'link': f'https://example.com/{i}',
                  'published': time.time() - i * 3600, 'source': 'BBC'} for i in range(5)],
        'crypto': {'bitcoin': {'eur': 73000, 'eur_24h_change': 1.2, 'eur_24h_vol': 2e10}},
        'crypto_news': [{'title': 'Coin news', 'published': time.time() - 600}],
        'fx': {'usd': 1.14},
        'fx_history_api': [{'rate': 1.10}, {'rate': 1.14}],
        'upload_speed': 11000, 'download_speed': 16000,
        'listening_ports': [{'port': 22}, {'port': 22}, {'port': 80}],
        'interfaces': [{'name': 'lo', 'isup': True, 'speed': 0}, {'name': 'eno1', 'isup': True, 'speed': 1000}],
        'connection_stats': {'ESTABLISHED': 5, 'TIME_WAIT': 2, 'CLOSE_WAIT': 1, 'LISTEN': 3},
        'system_logs': [
            {'timestamp': datetime.now(), 'level': 'INFO', 'source': 'cron', 'message': 'ok'},
            {'timestamp': datetime.now(), 'level': 'ERROR', 'source': 'kernel', 'message': 'bad'},
        ],
        'cpu_history': [10, 20, 30], 'ram_history': [12, 12, 13], 'temp_history': [[44, 45], [46, 47]],
        'net_upload_history': [1, 2, 3], 'net_download_history': [3, 2, 1],
        'session_net_totals': {'download': 5e6, 'upload': 1e6},
    }
    data.update(overrides)
    return data


class TestAssess:
    def test_healthy_snapshot_has_no_findings(self):
        findings = assess(snapshot())
        assert findings == []
        assert worst_tone(findings) == 'rise'

    def test_full_local_disk_is_a_fault_pointing_at_system(self):
        disks = [{'mountpoint': '/', 'device': '/dev/nvme0n1p2', 'fstype': 'ext4',
                  'total': 4e12, 'free': 0.1e12, 'percent': 97.5}]
        findings = assess(snapshot(disk_detailed=disks))
        assert findings[0].tone == 'fault'
        assert findings[0].text == "System disk is 98% full"
        assert findings[0].page == SYSTEM

    @pytest.mark.parametrize("device,fstype", [
        ("//192.168.1.71/Media", "cifs"),
        ("nas.local:/export", "nfs4"),
        ("user@host:/data", "fuse.sshfs"),
    ])
    def test_full_network_share_is_not_a_finding(self, device, fstype):
        disks = [{'mountpoint': '/mnt/nas', 'device': device, 'fstype': fstype,
                  'total': 48e12, 'free': 1e12, 'percent': 97.9}]
        assert assess(snapshot(disk_detailed=disks)) == []

    def test_faults_sort_before_warnings(self):
        findings = assess(snapshot(cpu=97, ping=False))
        assert [f.tone for f in findings] == ['fault', 'warn']
        assert findings[0].page == NETWORK

    def test_stopped_service_points_at_logs(self):
        findings = assess(snapshot(services={'docker': False}))
        assert findings[0].text == "Docker is not running"
        assert findings[0].page == LOGS

    def test_thresholds_come_from_config(self):
        assert assess(snapshot(cpu=60), {'cpu_threshold': 50})[0].tone == 'warn'


class TestFormatters:
    def test_bytes_and_rates(self):
        assert fmt_bytes(512) == "512 B"
        assert fmt_bytes(16_221) == "16 KB"
        assert fmt_bytes(3.02e12) == "3.0 TB"
        assert fmt_rate(16_221) == "16 KB/s"

    def test_duration(self):
        assert fmt_duration(15 * 86400 + 17 * 3600) == "15 days, 17 h"
        assert fmt_duration(3 * 3600 + 5 * 60) == "3 h 5 min"

    def test_ago(self):
        now = time.time()
        assert fmt_ago(now) == "just now"
        assert fmt_ago(now - 3 * 3600) == "3 h ago"
        assert fmt_ago(now - 86400 - 10) == "yesterday"
        assert fmt_ago(now - 40 * 86400).startswith("on ")

    def test_real_disks_skip_boot_and_duplicates(self):
        disks = real_disks([
            {'mountpoint': '/', 'total': 4e12}, {'mountpoint': '/', 'total': 4e12},
            {'mountpoint': '/boot/efi', 'total': 1e9}, {'mountpoint': '/mnt/media', 'total': 8e12},
        ])
        assert [d['name'] for d in disks] == ["System disk", "Media"]

    def test_weather_words(self):
        assert weather_text(3) == "Overcast"
        assert weather_text(None) == "–"
        assert compass(27) == "NE"


class TestPages:
    @pytest.mark.parametrize("page_cls", [
        HomePage, SystemPage, ContainersPage, NetworkPage, MarketsPage, NewsPage, LogsPage,
    ])
    def test_page_renders_snapshot(self, qapp, page_cls):
        page = page_cls()
        page.resize(1280, 660)
        page.update_data(snapshot())
        page.update_data(snapshot(cpu=55))  # Second pass reuses built rows
        assert not page.grab().isNull()

    @pytest.mark.parametrize("page_cls", [
        HomePage, SystemPage, ContainersPage, NetworkPage, MarketsPage, NewsPage, LogsPage,
    ])
    def test_page_tolerates_empty_snapshot(self, qapp, page_cls):
        page_cls().update_data({})

    def test_home_headline_names_the_problem(self, qapp):
        page = HomePage()
        disks = [{'mountpoint': '/', 'device': '/dev/sda1', 'fstype': 'ext4',
                  'total': 4e12, 'free': 0.1e12, 'percent': 97.9}]
        page.update_data(snapshot(disk_detailed=disks))
        assert page.headline.text() == "System disk is 98% full"
        page.update_data(snapshot())
        assert page.headline.text() == "Everything is running normally"

    def test_home_rows_navigate(self, qapp):
        page = HomePage()
        pages = []
        page.navigate.connect(pages.append)
        page.containers.clicked.emit()
        assert pages == [PAGES.index("Containers")]

    def test_container_actions_emit_ids(self, qapp):
        page = ContainersPage()
        page.update_data(snapshot())
        seen = []
        page.stop_requested.connect(lambda cid: seen.append(('stop', cid)))
        page.start_requested.connect(lambda cid: seen.append(('start', cid)))
        for cid, action in (('a1', 'stop'), ('b2', 'start'), ('a1', None)):
            with patch('ui.dialogs.container.ContainerDialog.choose', return_value=action):
                page._rows[cid].clicked.emit()
        assert seen == [('stop', 'a1'), ('start', 'b2')]
        assert page.headline.text() == "2 of 3 containers are running"

    def test_long_container_name_does_not_widen_rows(self, qapp):
        page = ContainersPage()
        page.resize(1280, 660)
        page.update_data(snapshot())
        page.show()
        qapp.processEvents()
        assert page.body.minimumSizeHint().width() <= page.scroll.viewport().width()
        page.close()

    def test_logs_filter_errors(self, qapp):
        page = LogsPage()
        page.update_data(snapshot())
        page._filters.button(2).click()
        rows = [page.list.itemAt(i).widget() for i in range(page.list.count() - 1)]
        assert [r.entry['source'] for r in rows] == ['kernel']

    def test_speedtest_states(self, qapp):
        page = NetworkPage()
        page.set_speedtest_running()
        assert not page.test_btn.isEnabled()
        page.update_speedtest_results(500.0, 100.0, 12.0)
        assert page.test_btn.isEnabled()
        assert page.test_down.text() == "500 Mbps down, 100 up"

    def test_nav_rail_click_emits_index(self, qapp):
        from PyQt6.QtCore import QEvent, Qt
        from PyQt6.QtGui import QMouseEvent
        rail = NavRail(PAGES)
        rail.resize(1280, 48)
        clicked = []
        rail.tab_clicked.connect(clicked.append)
        assert not rail.grab().isNull()  # Painting lays out the tabs
        pos = rail._tab_rects[2].center()
        event = QMouseEvent(QEvent.Type.MouseButtonRelease, pos, pos, Qt.MouseButton.LeftButton,
                            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
        rail.mouseReleaseEvent(event)
        assert clicked == [2]

    def test_log_columns_do_not_overlap(self, qapp):
        page = LogsPage()
        page.resize(1280, 660)
        page.update_data(snapshot(system_logs=[
            {'timestamp': datetime.now(), 'level': 'INFO', 'source': 'postfix/qmgr-long-name',
             'message': 'x' * 400}]))
        page.show()
        qapp.processEvents()
        row = page.list.itemAt(0).widget()
        for often in (0, 180):
            places = [place for place in row.columns(often) if place.width()]
            assert len(places) == (4 if often else 3) and places[-1].right() <= row.width()
            for left, right in zip(places, places[1:]):
                assert left.right() < right.left()
        page.close()


def test_no_dry_words_while_it_rains():
    from ui.board.home import rain_outlook
    assert rain_outlook([10] * 24, 8, 61) == "Dry again soon" and rain_outlook([10] * 24, 8, 3) == "No rain expected"
    assert rain_outlook([10, 10, 80], 8, 61) == "More rain from 10:00" and rain_outlook([10, 10, 80], 8, 3) == "Rain likely from 10:00"
