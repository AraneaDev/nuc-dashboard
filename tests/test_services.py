"""The loop that collects everything, the downloads and the histories, with stand-ins for what they ask."""
import threading
from unittest.mock import MagicMock

import pytest

from config import ConfigManager
from services import DataWorker, ExternalDataService, HistoryManager


@pytest.fixture
def clock():
    return [1000.0]


class TestDownloads:
    @pytest.fixture
    def service(self, clock):
        info = MagicMock()
        info.get_weather.return_value = {'t': 1}
        self.info, self.public_ip = info, MagicMock(return_value="203.0.113.7")
        return ExternalDataService(info, self.public_ip, clock=lambda: clock[0])

    def test_each_source_has_its_own_pace(self, service, clock):
        service.fetch_all()
        clock[0] += 301
        service.fetch_all()
        assert (self.info.get_crypto_prices.call_count, self.info.get_weather.call_count) == (2, 1)
        ConfigManager().set_nested('throttle', 'weather_seconds', value=120)       # Counts at once
        assert service.due('weather') and not service.due('news')

    def test_a_failure_keeps_the_last_answer_and_its_age(self, service, clock):
        service.refresh('weather')
        at = service.updated_at['weather']
        clock[0] += 1800
        self.info.get_weather.return_value = {}
        service.refresh('weather')
        assert (service.get('weather'), service.updated_at['weather']) == ({'t': 1}, at)
        assert not service.due('weather')
        clock[0] += 60
        assert service.due('weather')          # Sooner than usual

    def test_one_that_breaks_does_not_stop_the_others(self, service):
        self.info.get_weather.side_effect = KeyError('temperature')
        service.fetch_all()
        assert service.get('weather', "nothing") == "nothing"
        assert service.get('public_ip') == "203.0.113.7"

    def test_the_address_is_unknown_until_someone_answers(self, service, clock):
        self.public_ip.return_value = None
        service.refresh('public_ip')
        assert service.get('public_ip', "N/A") == "N/A"
        assert 'public_ip' not in service.updated_at

    def test_each_coin_asks_for_its_own_history(self, service):
        service.fetch_all()
        assert [call.args[0] for call in self.info.get_crypto_history.call_args_list] == ['bitcoin', 'ethereum', 'nexo']


class TestHistory:
    def test_it_keeps_the_last_points(self):
        history = HistoryManager(length=3)
        for cpu in range(5):
            history.add_system_metrics(cpu, 50, [40], 1, 2)
        found = history.snapshot()
        assert found['cpu_history'] == [2, 3, 4]
        assert found['net_download_history'] == [2, 2, 2]

    def test_speeds_come_from_the_counters(self):
        history = HistoryManager()
        assert history.network_speeds(1000, 5000, 10.0) == (0, 0)
        assert history.network_speeds(3000, 9000, 12.0) == (1000, 2000)
        assert history.session_totals() == {'upload': 2000, 'download': 4000}
        assert history.network_speeds(0, 0, 14.0) == (0, 0)       # The card started again
        assert history.session_totals() == {'upload': 0, 'download': 0}

    def test_it_goes_on_where_the_database_stopped(self):
        db = MagicMock()
        db.get_recent_metrics.return_value = [{'cpu': 10, 'ram': 20, 'temps': [30], 'upload': 1, 'download': 2},
                                              {'cpu': 11, 'ram': 21, 'temps': [], 'upload': None, 'download': 2}]
        db.get_crypto_history.return_value = [100.0, 101.0]
        db.get_fx_history.return_value = []
        found = HistoryManager(db).snapshot()
        assert found['cpu_history'] == [10] * 15 + [11] * 15       # Stored every 30 s, shown every 2 s
        assert (found['temp_history'][-1], found['net_upload_history'][-1]) == ([0.0], 0.0)
        assert HistoryManager(db).prices('bitcoin') == [100.0, 101.0]
        assert found['eurusd_history'] == [0.0] * 300


class TestWorker:
    @pytest.fixture
    def worker(self, qapp):
        system, network, docker, info, db = (MagicMock() for _ in range(5))
        system.get_cpu_usage.return_value, system.get_cpu_temp.return_value = 10.0, [50.0]
        system.get_memory_usage.return_value = {'total': 100, 'available': 50, 'percent': 50.0}
        system.get_disk_usage.return_value = {'total': 100, 'used': 50, 'percent': 50.0}
        network.get_network_io.return_value = MagicMock(bytes_sent=0, bytes_recv=0)
        network.get_connection_stats.return_value = {'ESTABLISHED': 3, 'total': 9}
        db.get_recent_metrics.return_value = db.get_crypto_history.return_value = db.get_fx_history.return_value = []
        return DataWorker(docker, system, network, info, db_manager=db)

    def cycles(self, worker, count):
        for worker._cycle in range(count):
            worker._collect_containers()
            worker._collect_details()

    def test_a_snapshot_has_everything_from_the_start(self, worker):
        worker._collect_system()
        found = worker._snapshot()
        assert (found['cpu'], found['temp'], found['public_ip'], found['weather']) == (10.0, [50.0], "N/A", {})
        assert {'containers', 'updates', 'services', 'sites', 'calendar', 'usage', 'updated_at'} <= set(found)

    def test_containers_are_measured_as_often_as_the_settings_say(self, worker):
        def measured():
            return [i for i, call in enumerate(worker.docker_mgr.get_containers.call_args_list) if call.kwargs['include_stats']]
        self.cycles(worker, 16)
        assert measured() == [5, 10, 15]            # Every ten seconds, but not the very first time
        worker.docker_mgr.get_containers.reset_mock()
        worker.config.set_nested('throttle', 'container_stats_seconds', value=20)
        self.cycles(worker, 21)
        assert measured() == [10, 20]

    def test_services_come_from_the_settings(self, worker):
        worker.config.set_nested('services', 'check_list', value=['nginx'])
        worker.net_mon.is_installed.side_effect = lambda name: name == 'mysql'
        worker.net_mon.check_service_active.side_effect = lambda name: name == 'mysql'
        said = []
        worker.alert_triggered.connect(lambda message, _at: said.append(message))
        assert worker._check_services() == {'nginx': False, 'database': True}
        assert said == ["SERVICE DOWN: NGINX"]
        worker.db.save_alert.assert_called_once_with('service', "SERVICE DOWN: NGINX")

    def test_the_room_on_disks_is_kept_twice_an_hour(self, worker):
        nas = {'mountpoint': '/mnt/nas', 'device': '//nas/Media', 'fstype': 'cifs', 'total': 44e12, 'free': 2e12, 'percent': 95}
        worker.sys_mon.get_detailed_disk_usage.return_value = [nas, {**nas, 'mountpoint': '/boot/efi', 'total': 1e9}]
        worker.check_updates = lambda: None
        self.cycles(worker, 901)
        kept = [call.args[0] for call in worker.db.save_disk_room.call_args_list]
        assert len(kept) == 2 and [d['mountpoint'] for d in kept[0]] == ['/mnt/nas']

    def test_orders_are_looked_after_without_any_view(self, worker):
        """Their commands come before those of views, which may be too many."""
        seen = []
        worker.outputs.refresh, worker.probes.refresh = (lambda asks: seen.append(list(asks))), (lambda readings: seen.append(readings))
        worker.approvals.used = lambda asks: seen.append(list(asks))
        worker._aside = lambda *_: None
        orders = [{'id': 1, 'name': "A", 'command': "id", 'when': "is x"}, {'id': 2, 'name': "B", 'read': "service ssh", 'when': "is not running"},
                  {'id': 3, 'name': "C", 'command': "ls", 'when': "is x", 'paused': True}]
        worker.config.set_nested('assistant', 'orders', value=orders)
        worker.config.set_nested('ui', 'own', value=[{'id': "own-1", 'name': "V", 'blocks': [{'type': "text", 'command': "w", 'at': [1, 1, 2, 1]}]}])
        worker._start_side_threads()
        assert seen[0] == {"service ssh"} and [a.command for a in seen[1]] == ["id", "w"] and {a.command for a in seen[2]} == {"id", "ls", "w"}

    def test_the_ping_is_kept_with_its_time(self, worker):
        worker.net_mon.check_ping.return_value, worker.net_mon.get_ping_latency.return_value = True, 12.5
        worker.check_updates = lambda: None
        self.cycles(worker, 1)
        worker.db.save_ping_result.assert_called_once_with(True, 12.5)
        worker.db.save_connection_stats.assert_called_once_with(3, 0, 0, 9)

    def test_each_download_is_kept_once(self, worker):
        worker.external._answers['crypto'] = {'bitcoin': {'eur': 80000, 'eur_24h_change': 1.5}}
        worker._keep_downloads()
        worker.db.save_crypto_price.assert_not_called()
        for at in (1.0, 1.0, 2.0):
            worker.external.updated_at['crypto'] = at
            worker._keep_downloads()
        assert worker.db.save_crypto_price.call_count == 2
        assert worker._snapshot()['coin_histories']['bitcoin'][-2:] == [80000, 80000]

    def test_a_slow_job_is_not_started_twice(self, worker):
        may_end, started = threading.Event(), []

        def slow():
            started.append(1)
            may_end.wait(5)
        worker._aside('slow', slow)
        worker._aside('slow', slow)
        may_end.set()
        worker._threads['slow'].join(5)
        assert started == [1]
        worker.db.close.assert_called_once()       # The connection of that thread
        worker._aside('slow', slow)
        worker._threads['slow'].join(5)
        assert started == [1, 1]

    def test_readings_for_the_views_that_show(self, worker):
        def view(page, kind, read):
            return {'id': page, 'name': page, 'blocks': [{'type': kind, 'read': read, 'at': [1, 1, 3, 2]}]}
        worker.config.set_nested('ui', 'own', value=[view('nas', 'chart', "ping"), view('box', 'chart', "cpu"), view('off', 'text', "service ssh"),
                                                     {'id': 'bad', 'name': "Bad", 'blocks': [7, {'type': "x", 'at': [1, 1, 1, 1]}]}])
        worker.config.set_nested('ui', 'hidden', value=['off'])
        worker.probes = MagicMock(there={}, **{'snapshot.return_value': {}})
        worker._latest.update(cpu=5.0, ping=True, ping_latency=12.5)
        for worker._cycle in range(31):
            found = worker._snapshot()
            worker._follow_readings(found)
        assert [c.args[0] for c in worker.db.save_readings.call_args_list] == [{'ping': 12.5}] * 2       # Once a minute, and never the processor
        assert found['reading_history'] == {'ping': [12.5] * 31}
        assert worker._readings() == set()
        worker.open_page = 'off'                     # A hidden page that someone opens is alive too
        assert worker._readings() == {"service ssh"}

    def test_commands_for_the_views_that_show(self, worker):
        def view(page, command):
            return {'id': page, 'name': page, 'blocks': [{'type': 'text', 'command': command, 'at': [1, 1, 3, 2]}]}
        worker.config.set_nested('ui', 'own', value=[view('nas', "uptime -p"), view('off', "date")])
        worker.config.set_nested('ui', 'hidden', value=['off'])
        worker.probes = MagicMock(there={}, **{'snapshot.return_value': {}})
        worker.outputs, worker.approvals = MagicMock(missing=""), MagicMock()
        worker._aside = lambda *_: None
        worker._start_side_threads()
        assert [a.command for a in worker.outputs.refresh.call_args.args[0]] == ["uptime -p"]
        assert [a.command for a in worker.approvals.used.call_args.args[0]] == ["uptime -p", "date"]       # Hidden for a month isn't unused
        worker.open_page = 'off'
        worker._start_side_threads()
        assert len(worker.outputs.refresh.call_args.args[0]) == 2
        assert worker._snapshot()['no_commands'] == ""

    def test_it_stops_when_asked(self, worker, qtbot):
        worker._start_side_threads = worker.check_updates = lambda: None
        with qtbot.waitSignal(worker.data_ready, timeout=5000):
            worker.start()
        worker.running = False
        assert worker.wait(2000)
