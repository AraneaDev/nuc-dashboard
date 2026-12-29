"""Ports, network cards and connections, as the network sheet shows them."""
import unittest
from unittest.mock import MagicMock, patch

import psutil

from logic.network import NetworkMonitor


class TestNetworkMonitorListeningPorts(unittest.TestCase):
    """Tests for NetworkMonitor listening ports method."""

    def setUp(self):
        self.nm = NetworkMonitor()

    @patch('psutil.net_connections')
    def test_get_listening_ports(self, mock_net_conns):
        """Should return list of listening ports with services."""
        mock_conn1 = MagicMock()
        mock_conn1.status = 'LISTEN'
        mock_conn1.laddr.ip = '0.0.0.0'
        mock_conn1.laddr.port = 22
        mock_conn1.pid = 1234

        mock_conn2 = MagicMock()
        mock_conn2.status = 'LISTEN'
        mock_conn2.laddr.ip = '0.0.0.0'
        mock_conn2.laddr.port = 80
        mock_conn2.pid = 5678

        mock_net_conns.return_value = [mock_conn1, mock_conn2]

        with patch('psutil.Process') as mock_process:
            mock_proc = MagicMock()
            mock_proc.name.return_value = 'testproc'
            mock_process.return_value = mock_proc

            ports = self.nm.get_listening_ports()

        self.assertEqual(len(ports), 2)
        # Should be sorted by port number
        self.assertEqual(ports[0]['port'], 22)
        self.assertEqual(ports[0]['service'], 'ssh')
        self.assertEqual(ports[1]['port'], 80)
        self.assertEqual(ports[1]['service'], 'http')

    @patch('psutil.net_connections')
    def test_get_listening_ports_filters_non_listen(self, mock_net_conns):
        """Should only return connections in LISTEN state."""
        mock_listen = MagicMock()
        mock_listen.status = 'LISTEN'
        mock_listen.laddr.ip = '0.0.0.0'
        mock_listen.laddr.port = 22
        mock_listen.pid = 1234

        mock_established = MagicMock()
        mock_established.status = 'ESTABLISHED'
        mock_established.laddr.ip = '192.168.1.1'
        mock_established.laddr.port = 45678
        mock_established.pid = 5678

        mock_net_conns.return_value = [mock_listen, mock_established]

        with patch('psutil.Process') as mock_process:
            mock_proc = MagicMock()
            mock_proc.name.return_value = 'testproc'
            mock_process.return_value = mock_proc

            ports = self.nm.get_listening_ports()

        self.assertEqual(len(ports), 1)
        self.assertEqual(ports[0]['port'], 22)

    @patch('psutil.net_connections')
    def test_get_listening_ports_permission_denied(self, mock_net_conns):
        """Should return empty list on permission denied."""
        mock_net_conns.side_effect = psutil.AccessDenied(pid=0)

        ports = self.nm.get_listening_ports()
        self.assertEqual(ports, [])

    @patch('psutil.net_connections')
    def test_ports_have_names(self, mock_net_conns):
        """By port, and with a name for the well-known ones."""
        mock_net_conns.return_value = [MagicMock(status='LISTEN', pid=None, **{'laddr.port': p}) for p in (12345, 5432, 22)]
        self.assertEqual([p['service'] for p in self.nm.get_listening_ports()], ['ssh', 'postgres', 'port-12345'])


class TestNetworkMonitorInterfaceStats(unittest.TestCase):
    """Tests for NetworkMonitor interface stats method."""

    def setUp(self):
        self.nm = NetworkMonitor()

    @patch('psutil.net_if_stats')
    @patch('psutil.net_io_counters')
    @patch('psutil.net_if_addrs')
    def test_get_interface_stats(self, mock_addrs, mock_io, mock_stats):
        """Should return interface statistics."""
        # Mock interface stats
        mock_if_stat = MagicMock()
        mock_if_stat.isup = True
        mock_if_stat.speed = 1000
        mock_if_stat.mtu = 1500
        mock_if_stat.duplex.name = 'FULL'
        mock_stats.return_value = {'eth0': mock_if_stat}

        # Mock I/O counters
        mock_io_counter = MagicMock()
        mock_io_counter.bytes_sent = 1000000
        mock_io_counter.bytes_recv = 2000000
        mock_io_counter.packets_sent = 1000
        mock_io_counter.packets_recv = 2000
        mock_io_counter.errin = 0
        mock_io_counter.errout = 0
        mock_io_counter.dropin = 0
        mock_io_counter.dropout = 0
        mock_io.return_value = {'eth0': mock_io_counter}

        # Mock addresses
        mock_addr = MagicMock()
        mock_addr.family.name = 'AF_INET'
        mock_addr.address = '192.168.1.100'
        mock_addr.netmask = '255.255.255.0'
        mock_addrs.return_value = {'eth0': [mock_addr]}

        interfaces = self.nm.get_interface_stats()

        self.assertEqual(len(interfaces), 1)
        self.assertEqual(interfaces[0]['name'], 'eth0')
        self.assertTrue(interfaces[0]['isup'])
        self.assertEqual(interfaces[0]['speed'], 1000)
        self.assertEqual(interfaces[0]['bytes_sent'], 1000000)
        self.assertEqual(interfaces[0]['bytes_recv'], 2000000)
        self.assertEqual(len(interfaces[0]['addresses']), 1)
        self.assertEqual(interfaces[0]['addresses'][0]['ip'], '192.168.1.100')

    @patch('psutil.net_if_stats')
    @patch('psutil.net_io_counters')
    @patch('psutil.net_if_addrs')
    def test_get_interface_stats_filters_loopback(self, mock_addrs, mock_io, mock_stats):
        """Should filter out loopback interface."""
        mock_if_stat = MagicMock()
        mock_if_stat.isup = True
        mock_if_stat.speed = 0
        mock_if_stat.mtu = 65536
        mock_if_stat.duplex.name = 'UNKNOWN'

        mock_eth = MagicMock()
        mock_eth.isup = True
        mock_eth.speed = 1000
        mock_eth.mtu = 1500
        mock_eth.duplex.name = 'FULL'

        mock_stats.return_value = {'lo': mock_if_stat, 'eth0': mock_eth}
        mock_io.return_value = {}
        mock_addrs.return_value = {}

        interfaces = self.nm.get_interface_stats()

        names = [i['name'] for i in interfaces]
        self.assertNotIn('lo', names)
        self.assertIn('eth0', names)

    @patch('psutil.net_if_stats')
    def test_get_interface_stats_error(self, mock_stats):
        """Should return empty list on error."""
        mock_stats.side_effect = Exception("Interface error")

        interfaces = self.nm.get_interface_stats()
        self.assertEqual(interfaces, [])


class TestNetworkMonitorConnectionStats(unittest.TestCase):
    """Tests for NetworkMonitor connection stats method."""

    def setUp(self):
        self.nm = NetworkMonitor()

    @patch('psutil.net_connections')
    def test_get_connection_stats(self, mock_net_conns):
        """Should return connection state summary."""
        mock_established = MagicMock()
        mock_established.status = 'ESTABLISHED'
        mock_established.raddr.ip = '192.168.1.10'

        mock_established2 = MagicMock()
        mock_established2.status = 'ESTABLISHED'
        mock_established2.raddr.ip = '192.168.1.20'

        mock_listen = MagicMock()
        mock_listen.status = 'LISTEN'
        mock_listen.raddr = None

        mock_time_wait = MagicMock()
        mock_time_wait.status = 'TIME_WAIT'
        mock_time_wait.raddr = None

        mock_net_conns.return_value = [
            mock_established, mock_established2, mock_listen, mock_time_wait
        ]

        stats = self.nm.get_connection_stats()

        self.assertEqual(stats['ESTABLISHED'], 2)
        self.assertEqual(stats['LISTEN'], 1)
        self.assertEqual(stats['TIME_WAIT'], 1)
        self.assertEqual(stats['total'], 4)

        # Should have top remotes
        self.assertIn('top_remotes', stats)
        self.assertGreater(len(stats['top_remotes']), 0)

    @patch('psutil.net_connections')
    def test_get_connection_stats_permission_denied(self, mock_net_conns):
        """Should return stats with error on permission denied."""
        mock_net_conns.side_effect = psutil.AccessDenied(pid=0)

        stats = self.nm.get_connection_stats()
        self.assertIn('error', stats)
        self.assertEqual(stats['error'], 'Permission denied')

    @patch('psutil.net_connections')
    def test_get_connection_stats_groups_remotes(self, mock_net_conns):
        """Should group remote IPs by /24 prefix."""
        connections = []
        for i in range(5):
            mock_conn = MagicMock()
            mock_conn.status = 'ESTABLISHED'
            mock_conn.raddr.ip = f'192.168.1.{i}'
            connections.append(mock_conn)

        mock_net_conns.return_value = connections

        stats = self.nm.get_connection_stats()

        # All should be grouped under 192.168.1.x
        self.assertEqual(len(stats['top_remotes']), 1)
        self.assertEqual(stats['top_remotes'][0][0], '192.168.1.x')
        self.assertEqual(stats['top_remotes'][0][1], 5)
