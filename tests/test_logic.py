"""This machine, its containers and network, and what comes from the internet, all with stand-ins."""
import calendar
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import docker
import psutil
import requests

from logic.docker import DockerManager
from logic.external import REQUEST_TIMEOUT, InfoManager
from logic.network import NetworkMonitor, run_speedtest
from logic.system import SystemControl, SystemMonitor


class TestInfoManager(unittest.TestCase):
    def setUp(self):
        self.im = InfoManager()

    @patch('requests.get')
    def test_get_crypto_prices(self, mock_get):
        mock_get.return_value.status_code = 200
        mock_get.return_value.json.return_value = {'bitcoin': {'eur': 50000}}

        data = self.im.get_crypto_prices()
        self.assertEqual(data['bitcoin']['eur'], 50000)

    @patch('requests.get')
    def test_get_crypto_prices_timeout(self, mock_get):
        """Should return empty dict on timeout."""
        mock_get.side_effect = requests.exceptions.Timeout()
        data = self.im.get_crypto_prices()
        self.assertEqual(data, {})

    @patch('requests.get')
    def test_get_crypto_prices_http_error(self, mock_get):
        """Should return empty dict on HTTP error."""
        mock_get.return_value.status_code = 500
        data = self.im.get_crypto_prices()
        self.assertEqual(data, {})

    @patch('requests.get')
    def test_get_crypto_news(self, mock_get):
        """The feed says when in GMT, whatever the time zone here."""
        mock_get.return_value.content = b"""<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/"><channel><item>
            <title>Coin &amp;amp; more</title><link>https://example.com/1</link><description>&lt;p&gt;Text&lt;/p&gt;</description>
            <pubDate>Mon, 28 Dec 2026 12:00:00 GMT</pubDate><media:content url="https://example.com/a.jpg" medium="image"/>
            </item></channel></rss>"""
        story, = self.im.get_crypto_news()
        self.assertEqual((story['title'], story['summary'], story['link']), ("Coin & more", "Text", "https://example.com/1"))
        self.assertEqual(story['published'], calendar.timegm((2026, 12, 28, 12, 0, 0)))
        self.assertEqual(story['image_url'], "https://example.com/a.jpg")

    @patch('requests.get')
    def test_no_crypto_news(self, mock_get):
        mock_get.side_effect = requests.exceptions.ConnectionError()
        self.assertEqual(self.im.get_crypto_news(), [])

    @patch('requests.get')
    def test_histories(self, mock_get):
        mock_get.return_value.status_code = 200
        mock_get.return_value.json.return_value = {'prices': [[1, 10.0], [2, 11.0]]}
        self.assertEqual(self.im.get_crypto_history('bitcoin'), [10.0, 11.0])
        mock_get.return_value.json.return_value = {'rates': {'2026-12-02': {'USD': 1.2}, '2026-12-01': {'USD': 1.1}}}
        self.assertEqual(self.im.get_fx_history(), [{'date': '2026-12-01', 'rate': 1.1}, {'date': '2026-12-02', 'rate': 1.2}])

    @patch('requests.get')
    def test_every_request_has_a_timeout(self, mock_get):
        mock_get.return_value.content = b""
        for ask in (self.im.get_weather, self.im.get_crypto_prices, self.im.get_fx_rates, self.im.get_fx_history, self.im.get_crypto_news):
            ask()
            self.assertEqual(mock_get.call_args.kwargs['timeout'], REQUEST_TIMEOUT)

    @patch('requests.get')
    def test_get_fx_rates(self, mock_get):
        mock_get.return_value.status_code = 200
        mock_get.return_value.json.return_value = {'rates': {'USD': 1.1}}

        rates = self.im.get_fx_rates()
        self.assertEqual(rates['usd'], 1.1)

    @patch('requests.get')
    def test_get_weather(self, mock_get):
        mock_get.return_value.status_code = 200
        mock_get.return_value.json.return_value = {'current_weather': {'temperature': 20}}

        weather = self.im.get_weather()
        self.assertEqual(weather['current_weather']['temperature'], 20)

    @patch('requests.get')
    def test_get_weather_timeout(self, mock_get):
        """Should return empty dict on timeout."""
        mock_get.side_effect = requests.exceptions.Timeout()
        weather = self.im.get_weather()
        self.assertEqual(weather, {})

    @patch('requests.get')
    def test_get_weather_http_error(self, mock_get):
        """Should return empty dict on HTTP error."""
        mock_get.return_value.status_code = 503
        weather = self.im.get_weather()
        self.assertEqual(weather, {})


class TestSystemMonitor(unittest.TestCase):
    def setUp(self):
        self.sm = SystemMonitor()

    def test_cpu_usage(self):
        cpu = self.sm.get_cpu_usage()
        self.assertTrue(isinstance(cpu, (int, float)))

    def test_memory_usage(self):
        mem = self.sm.get_memory_usage()
        self.assertIn('total', mem)
        self.assertIn('percent', mem)

    @patch('psutil.sensors_temperatures')
    def test_cpu_temp(self, mock_temps):
        # Mock structure: {'coretemp': [sbench(label='Package id 0', current=50.0, ...)]}
        entry = MagicMock()
        entry.label = 'Core 0'
        entry.current = 50.0
        mock_temps.return_value = {'coretemp': [entry]}

        temp = self.sm.get_cpu_temp()
        self.assertEqual(temp, [50.0])

    @patch('psutil.sensors_temperatures')
    def test_cpu_temp_no_sensors(self, mock_temps):
        """Should return [0.0] when no temperature sensors available."""
        mock_temps.return_value = {}
        temp = self.sm.get_cpu_temp()
        self.assertEqual(temp, [0.0])

    @patch('psutil.sensors_temperatures')
    def test_cpu_temp_none_sensors(self, mock_temps):
        """Should return [0.0] when sensors return None."""
        mock_temps.return_value = None
        temp = self.sm.get_cpu_temp()
        self.assertEqual(temp, [0.0])

    @patch('psutil.sensors_temperatures')
    def test_cpu_temp_package_fallback(self, mock_temps):
        """Should fallback to Package temp when no Core temps available."""
        entry = MagicMock()
        entry.label = 'Package id 0'
        entry.current = 65.0
        mock_temps.return_value = {'coretemp': [entry]}

        temp = self.sm.get_cpu_temp()
        self.assertEqual(temp, [65.0])

    @patch('psutil.sensors_temperatures')
    def test_cpu_temp_multiple_cores(self, mock_temps):
        """Should return all core temperatures."""
        entries = []
        for i in range(4):
            entry = MagicMock()
            entry.label = f'Core {i}'
            entry.current = 50.0 + i
            entries.append(entry)
        mock_temps.return_value = {'coretemp': entries}

        temp = self.sm.get_cpu_temp()
        self.assertEqual(temp, [50.0, 51.0, 52.0, 53.0])

    @patch('psutil.sensors_temperatures')
    def test_cpu_temp_k10temp(self, mock_temps):
        """Should support AMD k10temp sensors."""
        entry = MagicMock()
        entry.label = 'Tdie'
        entry.current = 72.0
        mock_temps.return_value = {'k10temp': [entry]}

        temp = self.sm.get_cpu_temp()
        self.assertEqual(temp, [72.0])

    @patch('psutil.sensors_temperatures')
    def test_cpu_temp_exception(self, mock_temps):
        """Should return [0.0] on exception."""
        mock_temps.side_effect = Exception("Sensor error")
        temp = self.sm.get_cpu_temp()
        self.assertEqual(temp, [0.0])

    @patch('psutil.disk_usage')
    def test_get_disk_usage(self, mock_du):
        mock_du.return_value.total = 100
        mock_du.return_value.used = 50
        mock_du.return_value.percent = 50.0

        du = self.sm.get_disk_usage()
        self.assertEqual(du['percent'], 50.0)

    @patch('psutil.disk_partitions')
    @patch('psutil.disk_usage')
    def test_get_detailed_disk_usage(self, mock_du, mock_dp):
        partition = MagicMock()
        partition.mountpoint = "/mnt/data"
        partition.device = "/dev/sdb1"
        partition.fstype = "ext4"
        mock_dp.return_value = [partition]

        mock_du.return_value.total = 1024 * 1024 * 200 # 200MB
        mock_du.return_value.used = 1024 * 1024 * 100
        mock_du.return_value.free = 1024 * 1024 * 100
        mock_du.return_value.percent = 50.0

        ddu = self.sm.get_detailed_disk_usage()
        self.assertEqual(len(ddu), 1)
        self.assertEqual(ddu[0]['mountpoint'], "/mnt/data")

    @patch('psutil.boot_time')
    def test_get_uptime(self, mock_bt):
        mock_bt.return_value = 0 # Epoch
        with patch('time.time', return_value=100):
            self.assertEqual(self.sm.get_uptime(), 100)

    @patch('psutil.getloadavg')
    def test_get_load_avg(self, mock_la):
        mock_la.return_value = (0.5, 0.3, 0.1)
        self.assertEqual(self.sm.get_load_avg(), (0.5, 0.3, 0.1))

    def _programs(self, **ticks):
        """A /proc with these programs: what they used of the processor, in ticks, and of the memory, in pages."""
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        for pid, (used, pages, started) in ticks.items():
            os.makedirs(f"{folder}/{pid[1:]}")
            with open(f"{folder}/{pid[1:]}/stat", "w") as f:        # A name can hold anything, also brackets and spaces
                f.write(f"{pid[1:]} (a) b (c)) S 1 1 1 0 -1 4194560 1 1 1 1 {used} 0 0 0 20 0 1 0 {started} 1000 {pages} 1 1")
        os.makedirs(f"{folder}/self")
        return patch('logic.system.PROC', folder)

    @patch('psutil.virtual_memory', return_value=MagicMock(total=100 * os.sysconf('SC_PAGE_SIZE')))
    @patch('psutil.Process')
    def test_processes(self, mock_process, _memory):
        """The busiest first, and only those are looked at closely. What may not be read counts as nothing."""
        mock_process.side_effect = lambda pid: MagicMock(as_dict=lambda fields: {
            1: {'pid': 1, 'name': 'hidden', 'cmdline': None}, 2: {'pid': 2, 'name': 'busy', 'cmdline': ['busy', '-v']},
            3: {'pid': 3, 'name': 'big'}}[pid])
        tick = os.sysconf('SC_CLK_TCK')
        with self._programs(p1=(5, 0, 7), p2=(5, 2, 7), p3=(5, 30, 7)), patch('time.monotonic', return_value=100):
            self.assertEqual([p['cpu_percent'] for p in self.sm.get_detailed_processes()], [0, 0, 0])
        with self._programs(p1=(5, 0, 7), p2=(5 + 2 * tick, 2, 7), p3=(5, 30, 8)), patch('time.monotonic', return_value=110):
            found = self.sm.get_detailed_processes()
        self.assertEqual([p['name'] for p in found], ['big', 'busy', 'hidden'])
        self.assertEqual([(p['cpu_percent'], p['memory_percent']) for p in found], [(0, 30), (20, 2), (0, 0)])
        self.assertEqual((found[2]['rss'], found[2]['cmdline_str'], found[1]['cmdline_str']), (0, '', 'busy -v'))
        mock_process.reset_mock()
        with self._programs(p1=(5, 0, 9), p2=(5, 2, 9), p3=(5, 30, 9)):       # Others, with the same numbers
            self.assertEqual(len(self.sm.get_detailed_processes(count=1)), 1)
        mock_process.assert_called_once_with(3)

    @patch('psutil.Process', side_effect=psutil.NoSuchProcess(1))
    def test_processes_that_cannot_be_read(self, _mock):
        with self._programs(p1=(5, 1, 7)):
            self.assertEqual(self.sm.get_detailed_processes(), [])
        with patch('logic.system.PROC', '/nowhere'):
            self.assertEqual(self.sm.get_detailed_processes(), [])

    def test_only_the_sensors_of_the_processor_are_read(self):
        """Asking the others, such as the one of the disk or the wifi, takes ten times as long."""
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root)
        for chip, name, sensors in (('hwmon0', 'nvme', {'temp1': ("Composite", 30000)}),
                                    ('hwmon1', 'coretemp', {'temp1': ("Package id 0", 61000), 'temp2': ("Core 0", 55000), 'temp3': ("Core 1", 57000)})):
            os.makedirs(f"{root}/{chip}")
            for file, text in {'name': name, **{f"{k}_{what}": v for k, both in sensors.items() for what, v in zip(('label', 'input'), both)}}.items():
                with open(f"{root}/{chip}/{file}", "w") as f:
                    f.write(f"{text}\n")
        with patch('logic.system.HWMON', root), patch('psutil.sensors_temperatures') as slow:
            self.assertEqual(sorted(self.sm.get_cpu_temp()), [55.0, 57.0])
            slow.assert_not_called()
            shutil.rmtree(f"{root}/hwmon1")
            slow.return_value = {}
            self.assertEqual(self.sm.get_cpu_temp(), [0.0])

    @patch('psutil.disk_usage')
    def test_get_disk_usage_error(self, mock_du):
        """Should return 0 percent on error."""
        mock_du.side_effect = PermissionError("Permission denied")
        du = self.sm.get_disk_usage()
        self.assertEqual(du['percent'], 0)

    @patch('psutil.disk_partitions')
    def test_get_detailed_disk_usage_empty(self, mock_dp):
        """Should fallback to root when no partitions found."""
        mock_dp.return_value = []

        with patch('psutil.disk_usage') as mock_du:
            mock_du.return_value.total = 1024 * 1024 * 1024
            mock_du.return_value.used = 512 * 1024 * 1024
            mock_du.return_value.free = 512 * 1024 * 1024
            mock_du.return_value.percent = 50.0

            ddu = self.sm.get_detailed_disk_usage()
            self.assertEqual(len(ddu), 1)
            self.assertEqual(ddu[0]['mountpoint'], '/')

    @patch('psutil.disk_partitions')
    def test_get_detailed_disk_usage_filters_snap(self, mock_dp):
        """Should filter out snap mounts."""
        snap_partition = MagicMock()
        snap_partition.mountpoint = "/snap/core/1234"
        snap_partition.device = "/dev/loop0"
        snap_partition.fstype = "squashfs"

        real_partition = MagicMock()
        real_partition.mountpoint = "/home"
        real_partition.device = "/dev/sda2"
        real_partition.fstype = "ext4"

        mock_dp.return_value = [snap_partition, real_partition]

        with patch('psutil.disk_usage') as mock_du:
            mock_du.return_value.total = 1024 * 1024 * 200
            mock_du.return_value.used = 1024 * 1024 * 100
            mock_du.return_value.free = 1024 * 1024 * 100
            mock_du.return_value.percent = 50.0

            ddu = self.sm.get_detailed_disk_usage()
            # Should only have the real partition
            mounts = [d['mountpoint'] for d in ddu]
            self.assertNotIn('/snap/core/1234', mounts)

class TestDockerManager(unittest.TestCase):
    @patch('docker.from_env')
    def test_get_containers(self, mock_docker):
        mock_client = MagicMock()
        mock_docker.return_value = mock_client
        mock_container = MagicMock()
        mock_container.name = "test_container"
        mock_container.status = "running"
        mock_container.short_id = "12345"
        mock_container.image.tags = ["test_image:latest"]
        mock_client.containers.list.return_value = [mock_container]

        dm = DockerManager()
        containers = dm.get_containers()
        self.assertEqual(len(containers), 1)
        self.assertEqual(containers[0]['name'], "test_container")

    @patch('docker.from_env')
    def test_container_actions(self, mock_env):
        mock_client = MagicMock()
        mock_env.return_value = mock_client
        mock_container = MagicMock()
        mock_client.containers.get.return_value = mock_container

        dm = DockerManager()

        # Stop
        self.assertTrue(dm.stop_container("123"))
        mock_container.stop.assert_called_once()

        # Start
        self.assertTrue(dm.start_container("123"))
        mock_container.start.assert_called_once()

        self.assertTrue(dm.restart_container("123"))
        mock_container.restart.assert_called_once()

        # Logs
        mock_container.logs.return_value = b"log output"
        self.assertEqual(dm.get_container_logs("123"), "log output")

    @patch('docker.from_env')
    def test_stats_are_kept_between_measurements(self, mock_docker):
        """Measuring takes seconds, so the list in between comes with the last figures."""
        running, stopped = (MagicMock(id=i, status=s) for i, s in (('a', 'running'), ('b', 'exited')))
        mock_docker.return_value.containers.list.return_value = [running, stopped]
        dm = DockerManager()
        dm._calculate_stats = MagicMock(return_value=(12.5, 3.0, 1000))
        self.assertEqual([c['cpu_perc'] for c in dm.get_containers(include_stats=True)], [12.5, 0.0])
        self.assertEqual([c['cpu_perc'] for c in dm.get_containers()], [12.5, 0.0])
        dm._calculate_stats.assert_called_once_with(running)

    @patch('docker.from_env')
    def test_containers_are_only_looked_at_when_something_changed(self, mock_docker):
        """Everything about every container is a question to Docker for each of them."""
        client, one = mock_docker.return_value, MagicMock(id='a', status='running')
        client.containers.list.return_value = [one]
        client.api.containers.return_value = [{'Id': 'a', 'State': 'running', 'Status': "Up 1 minute", 'Image': 'redis:7'}]
        dm = DockerManager()
        first = dm.get_containers()
        client.api.containers.return_value = [{'Id': 'a', 'State': 'running', 'Status': "Up 2 minutes", 'Image': 'redis:7'}]
        self.assertEqual(dm.get_containers(), first)
        client.containers.list.assert_called_once()
        one.status, client.api.containers.return_value = 'exited', [{'Id': 'a', 'State': 'exited', 'Status': "Exited (1)", 'Image': 'sha256:1234'}]
        self.assertEqual(first[0]['image'], 'redis:7')
        now = dm.get_containers()[0]
        self.assertEqual((now['status'], now['image']), ('exited', 'unknown'))
        dm.get_containers(include_stats=True)           # With the figures comes everything else
        self.assertEqual(client.containers.list.call_count, 3)

    @patch('docker.from_env')
    def test_docker_unavailable(self, mock_docker):
        """Should handle Docker not being available."""
        mock_docker.side_effect = docker.errors.DockerException("Docker socket not found")
        dm = DockerManager()

        self.assertFalse(dm.available)
        self.assertEqual(dm.get_containers(), [])
        self.assertFalse(dm.restart_container("123"))
        self.assertFalse(dm.start_container("123"))
        self.assertFalse(dm.stop_container("123"))

    @patch('docker.from_env')
    def test_container_not_found(self, mock_docker):
        """Should handle container not found error."""
        mock_client = MagicMock()
        mock_docker.return_value = mock_client
        mock_client.containers.get.side_effect = Exception("Container not found")

        dm = DockerManager()
        self.assertFalse(dm.restart_container("nonexistent"))

    @patch('docker.from_env')
    def test_container_no_image_tags(self, mock_docker):
        """Should handle containers with no image tags."""
        mock_client = MagicMock()
        mock_docker.return_value = mock_client
        mock_container = MagicMock()
        mock_container.name = "test_container"
        mock_container.status = "exited"
        mock_container.short_id = "12345"
        mock_container.image.tags = []
        mock_client.containers.list.return_value = [mock_container]

        dm = DockerManager()
        containers = dm.get_containers()
        self.assertEqual(containers[0]['image'], 'unknown')

    @patch('docker.from_env')
    def test_get_container_logs_error(self, mock_docker):
        """Should handle log retrieval errors."""
        mock_client = MagicMock()
        mock_docker.return_value = mock_client
        mock_client.containers.get.side_effect = Exception("Permission denied")

        dm = DockerManager()
        logs = dm.get_container_logs("123")
        self.assertIn("Error", logs)

    @patch('docker.from_env')
    def test_calculate_stats(self, mock_docker):
        """Should calculate container CPU and memory stats."""
        mock_client = MagicMock()
        mock_docker.return_value = mock_client
        mock_container = MagicMock()
        mock_container.stats.return_value = {
            'cpu_stats': {
                'cpu_usage': {'total_usage': 100000, 'percpu_usage': [50000, 50000]},
                'system_cpu_usage': 1000000
            },
            'precpu_stats': {
                'cpu_usage': {'total_usage': 50000},
                'system_cpu_usage': 500000
            },
            'memory_stats': {'usage': 1024 * 1024 * 100, 'limit': 1024 * 1024 * 1000}
        }

        dm = DockerManager()
        cpu_p, mem_p, mem_usage = dm._calculate_stats(mock_container)
        self.assertGreater(cpu_p, 0)
        self.assertAlmostEqual(mem_p, 10.0, places=1)

    @patch('docker.from_env')
    def test_calculate_stats_error(self, mock_docker):
        """Should handle stats calculation errors."""
        mock_client = MagicMock()
        mock_docker.return_value = mock_client
        mock_container = MagicMock()
        mock_container.stats.side_effect = Exception("Stats error")

        dm = DockerManager()
        cpu_p, mem_p, mem_usage = dm._calculate_stats(mock_container)
        self.assertEqual(cpu_p, 0.0)
        self.assertEqual(mem_p, 0.0)
        self.assertEqual(mem_usage, 0)

class TestSystemControl(unittest.TestCase):
    def setUp(self):
        patcher = patch('subprocess.run', return_value=MagicMock(returncode=0))
        self.run = patcher.start()
        self.addCleanup(patcher.stop)
        self.sc = SystemControl()
        self.run.reset_mock()

    def commands(self):
        return [call.args[0] for call in self.run.call_args_list]

    def test_each_action_runs_its_command(self):
        for action, command in ((self.sc.reboot, 'reboot'), (self.sc.shutdown, 'shutdown now')):
            self.run.reset_mock()
            self.assertTrue(action()[0])
            self.assertEqual(self.commands(), [['sudo', '-n', *command.split()]])

    def test_the_network_goes_by_another_name_on_each_system(self):
        for active, name in (('NetworkManager', 'NetworkManager'), ('systemd-networkd', 'systemd-networkd'), ('', 'networking')):
            self.run.side_effect = lambda command, active=active, **_: MagicMock(
                returncode=0 if command[0] == 'sudo' or command[-1] == active else 3)
            self.assertTrue(self.sc.restart_networking()[0])
            self.assertEqual(self.commands()[-1], ['sudo', '-n', 'systemctl', 'restart', name])

    @patch('shutil.which', return_value=None)
    def test_no_updates_without_apt(self, _which):
        self.assertIn("no apt", self.sc.update_system()[1])
        self.assertEqual(self.commands(), [])

    @patch('shutil.which', return_value='/usr/bin/apt-get')
    def test_update_fetches_the_lists_first(self, _which):
        self.assertEqual(self.sc.update_system(), (True, "Updates installed"))
        self.assertEqual(self.commands(), [['sudo', '-n', 'apt-get', 'update'], ['sudo', '-n', 'apt-get', 'upgrade', '-y']])

    def test_what_went_wrong(self):
        for error, text in ((subprocess.TimeoutExpired('reboot', 10), "Reboot timed out"),
                            (subprocess.CalledProcessError(1, 'reboot', stderr=b"no"), "Reboot failed. The dashboard's log says why.")):
            self.run.side_effect = error
            self.assertEqual(self.sc.reboot(), (False, text))

    def test_nothing_runs_that_is_not_allowed(self):
        """Nor half of it: the lists are only fetched when installing may follow."""
        with patch('permissions._ask_sudo', return_value="    (root) NOPASSWD: /usr/bin/apt-get update\n"), patch('shutil.which', return_value="x"):
            for action in (self.sc.reboot, self.sc.update_system):
                worked, said = action()
                self.assertFalse(worked)
                self.assertIn("isn't allowed yet", said)
        self.assertEqual(self.commands(), [])


class TestSpeedtest(unittest.TestCase):
    @patch('speedtest.Speedtest')
    def test_run_speedtest(self, mock_speedtest):
        test = mock_speedtest.return_value
        test.download.return_value, test.upload.return_value, test.results.ping = 1000000, 500000, 10
        self.assertEqual(run_speedtest(), {'download': 1000000, 'upload': 500000, 'ping': 10})

    @patch('speedtest.Speedtest', side_effect=OSError("no network"))
    def test_no_result(self, _mock):
        self.assertIsNone(run_speedtest())


class TestNetworkMonitor(unittest.TestCase):
    def setUp(self):
        self.nm = NetworkMonitor()

    @patch('psutil.net_io_counters')
    def test_get_network_io(self, mock_io):
        mock_io.return_value = "io_data"
        self.assertEqual(self.nm.get_network_io(), "io_data")

    @patch('psutil.net_io_counters')
    def test_get_network_io_error(self, mock_io):
        """Should return None on error."""
        mock_io.side_effect = Exception("Network error")
        self.assertIsNone(self.nm.get_network_io())

    @patch('socket.socket')
    def test_get_ip_address(self, mock_socket):
        mock_sock_inst = MagicMock()
        mock_socket.return_value.__enter__.return_value = mock_sock_inst
        mock_sock_inst.getsockname.return_value = ['192.168.1.50']

        self.assertEqual(self.nm.get_ip_address(), '192.168.1.50')

    @patch('socket.socket')
    def test_get_ip_address_error(self, mock_socket):
        """Should return localhost on error."""
        mock_socket.side_effect = Exception("No network")
        self.assertEqual(self.nm.get_ip_address(), '127.0.0.1')

    @patch('requests.get')
    def test_get_public_ip(self, mock_get):
        mock_get.return_value.status_code = 200
        mock_get.return_value.json.return_value = {'ip': '1.2.3.4'}
        self.assertEqual(self.nm.get_public_ip(), '1.2.3.4')

    @patch('requests.get')
    def test_get_public_ip_timeout(self, mock_get):
        """Nobody knows it after a timeout."""
        mock_get.side_effect = requests.exceptions.Timeout()
        self.assertIsNone(self.nm.get_public_ip())

    @patch('requests.get')
    def test_get_public_ip_http_error(self, mock_get):
        """Nobody knows it after a HTTP error."""
        mock_get.return_value.status_code = 500
        self.assertIsNone(self.nm.get_public_ip())

    @patch('subprocess.run')
    def test_check_service_active(self, mock_run):
        mock_run.return_value.stdout = "active\n"
        self.assertTrue(self.nm.check_service_active('ssh'))

        mock_run.return_value.stdout = "inactive\n"
        self.assertFalse(self.nm.check_service_active('ssh'))

    @patch('subprocess.run')
    def test_check_service_started_on_demand(self, mock_run):
        """SSH waiting behind its socket is fine; a failed SSH or a stopped Docker is not."""
        states = {'ssh': 'inactive', 'ssh.socket': 'active', 'docker': 'inactive', 'docker.socket': 'active'}
        mock_run.side_effect = lambda command, **_: MagicMock(stdout=states[command[-1]] + "\n")
        self.assertTrue(self.nm.check_service_active('ssh'))
        self.assertFalse(self.nm.check_service_active('docker'))
        states['ssh'] = 'failed'
        self.assertFalse(self.nm.check_service_active('ssh'))

    @patch('subprocess.run')
    def test_check_service_error(self, mock_run):
        """Should return False on subprocess error."""
        mock_run.side_effect = Exception("Command failed")
        self.assertFalse(self.nm.check_service_active('ssh'))

    @patch('subprocess.run')
    def test_ping(self, mock_run):
        mock_run.return_value = MagicMock(returncode=0, stdout="64 bytes from 8.8.8.8: icmp_seq=1 ttl=118 time=12.4 ms\n")
        self.assertEqual(self.nm.get_ping_latency(), 12.4)
        self.assertTrue(self.nm.check_ping())
        mock_run.return_value = MagicMock(returncode=1, stdout="")
        self.assertIsNone(self.nm.get_ping_latency())
        self.assertFalse(self.nm.check_ping())

    @patch('subprocess.run')
    def test_check_ping_exception(self, mock_run):
        """Should return False on exception."""
        mock_run.side_effect = OSError("ping not found")
        self.assertFalse(self.nm.check_ping())

    @patch('subprocess.run')
    def test_gateway(self, mock_run):
        mock_run.return_value = MagicMock(returncode=0, stdout="default via 10.0.0.1 dev eth0 proto dhcp\n")
        self.assertEqual(self.nm.get_gateway(), "10.0.0.1")
        mock_run.return_value.stdout = ""
        self.assertIsNone(self.nm.get_gateway())

    @patch('subprocess.run')
    def test_restart_service(self, mock_run):
        mock_run.return_value = MagicMock(returncode=0)
        self.assertTrue(self.nm.restart_service('docker'))
        self.assertEqual(mock_run.call_args.args[0], ['sudo', '-n', 'systemctl', 'restart', 'docker'])
        mock_run.return_value = MagicMock(returncode=1, stderr="no")
        self.assertFalse(self.nm.restart_service('docker'))
        mock_run.side_effect = subprocess.TimeoutExpired('systemctl', 30)
        self.assertFalse(self.nm.restart_service('docker'))

