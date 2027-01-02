"""
The network: addresses, connections and traffic, whether the internet answers, and the services of this machine.
"""

import ipaddress
import logging
import socket
import subprocess
import sys
import time
from collections import Counter
from functools import lru_cache
from typing import Any, NamedTuple

import psutil
import requests

import permissions

logger = logging.getLogger(__name__)

REQUEST_TIMEOUT = 3
PING_HOST = "8.8.8.8"

# Services that only start when someone connects: until then their socket listens for them. Docker has a
# socket too, but doesn't belong here: while Docker is stopped, so are the containers.
ON_DEMAND = {'ssh': 'ssh.socket'}

STATES = ('ESTABLISHED', 'TIME_WAIT', 'CLOSE_WAIT', 'LISTEN', 'SYN_SENT', 'SYN_RECV', 'FIN_WAIT1', 'FIN_WAIT2', 'LAST_ACK',
          'CLOSING', 'NONE')
CODES = {'01': 'ESTABLISHED', '02': 'SYN_SENT', '03': 'SYN_RECV', '04': 'FIN_WAIT1', '05': 'FIN_WAIT2', '06': 'TIME_WAIT', '07': 'CLOSE',
         '08': 'CLOSE_WAIT', '09': 'LAST_ACK', '0A': 'LISTEN', '0B': 'CLOSING'}       # As the kernel writes them
SOCKETS = '/proc/net'
PROGRAMS_S = 600       # How long the programs behind the listening ports count
PORTS = {
    21: 'ftp', 22: 'ssh', 25: 'smtp', 53: 'dns', 80: 'http', 110: 'pop3', 139: 'samba', 143: 'imap', 443: 'https', 445: 'samba',
    631: 'printing', 953: 'dns control', 993: 'imaps', 995: 'pop3s',
    3306: 'mysql', 3389: 'rdp', 5432: 'postgres', 5900: 'vnc', 6379: 'redis', 8000: 'http-alt', 8080: 'http-alt',
    8443: 'https-alt', 9000: 'php-fpm', 9090: 'prometheus', 9100: 'node-exporter', 10000: 'webmin', 20000: 'usermin', 27017: 'mongodb',
}
COUNTERS = ('bytes_sent', 'bytes_recv', 'packets_sent', 'packets_recv', 'errin', 'errout', 'dropin', 'dropout')
FAMILIES = {'AF_INET': 'ipv4', 'AF_INET6': 'ipv6'}


class End(NamedTuple):
    """One side of a connection."""

    ip: str
    port: int


class Connection(NamedTuple):
    """The part of psutil's that is used here."""

    status: str
    laddr: End
    raddr: End | None
    inode: str


@lru_cache(maxsize=1024)
def _end(words: str) -> End:
    """0100007F:0016 is 127.0.0.1, port 22: the address in words of four bytes, each the way this machine keeps them."""
    address, port = words.split(":")
    raw = bytes.fromhex(address)
    if sys.byteorder == 'little':
        raw = b"".join(raw[i:i + 4][::-1] for i in range(0, len(raw), 4))
    return End(socket.inet_ntop(socket.AF_INET if len(raw) == 4 else socket.AF_INET6, raw), int(port, 16))


def _sockets() -> list[Connection]:
    """All connections, from the kernel's own lists. Those don't say which program has them. A program with many workers may
    open the same port for each of them: that counts once."""
    found = []
    for name in ('tcp', 'tcp6', 'udp', 'udp6'):
        try:
            with open(f"{SOCKETS}/{name}") as f:
                lines = f.readlines()[1:]
        except FileNotFoundError:
            if name.endswith('6'):      # A machine without IPv6
                continue
            raise
        seen = set()
        for line in lines:
            facts = line.split()
            if (same := tuple(facts[1:4])) in seen:
                continue
            seen.add(same)
            there = _end(facts[2])
            found.append(Connection(CODES.get(facts[3], 'NONE') if name.startswith('tcp') else 'NONE', _end(facts[1]), there if there.port else None, facts[9]))
    return found


def _range(address: str) -> str:
    """The part of an address its neighbours share: 192.168.1.x or 2001:db8:1:2::x. Who exactly it is isn't shown."""
    ip = ipaddress.ip_address(address.split('%')[0])
    ip = getattr(ip, 'ipv4_mapped', None) or ip         # The same machine, seen by a program that listens for both kinds
    if ip.is_loopback:
        return "This machine"
    if ip.version == 4:
        return str(ip).rpartition('.')[0] + '.x'
    return str(ipaddress.ip_network((ip, 64), strict=False).network_address).rstrip(':') + '::x'


def _program(pid: int | None) -> str | None:
    """The name of a running program; None when it is gone or belongs to someone else."""
    try:
        return psutil.Process(pid).name() if pid else None
    except psutil.Error:
        return None


def _output(command: list[str], timeout: float = 5) -> str:
    """What a command says; empty when it fails."""
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
        return result.stdout if result.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


class NetworkMonitor:
    """What can't be read gives an empty answer, never an exception."""

    def __init__(self):
        self._ports: list[dict[str, Any]] = []      # With their programs, and for which sockets and when
        self._ports_of, self._ports_at = None, 0.0

    # -- connections and cards ---------------------------------------------------------
    def get_connections(self) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """The listening ports and the connection stats. Which program listens takes a look at every file every program has open,
        so that is only done when a port came or went, and now and then."""
        try:
            sockets, now = _sockets(), time.monotonic()
            listening = {(s.laddr, s.inode) for s in sockets if s.status == 'LISTEN'}
            if listening != self._ports_of or now - self._ports_at > PROGRAMS_S:
                self._ports, self._ports_of, self._ports_at = self.get_listening_ports(), listening, now
            return self._ports, self.get_connection_stats(sockets)
        except (OSError, ValueError, IndexError) as e:
            logger.debug(f"Could not read the kernel's lists: {e}")
        try:
            found = psutil.net_connections(kind='inet')
        except Exception:       # Each says so in its own way
            found = None
        return self.get_listening_ports(found), self.get_connection_stats(found)

    def get_listening_ports(self, connections: list | None = None) -> list[dict[str, Any]]:
        """Which programs wait for visitors, by port."""
        try:
            listening = [c for c in (psutil.net_connections(kind='inet') if connections is None else connections) if c.status == 'LISTEN' and c.laddr]
        except Exception as e:
            logger.warning(f"Could not read the listening ports: {e}")
            return []
        return sorted(({'port': c.laddr.port, 'address': c.laddr.ip, 'pid': c.pid, 'process': _program(c.pid), 'protocol': 'TCP',
                        'service': PORTS.get(c.laddr.port, f'port-{c.laddr.port}')} for c in listening), key=lambda p: p['port'])

    def get_connection_stats(self, connections: list | None = None) -> dict[str, Any]:
        """How many connections are in each state, the total, and which ranges of addresses have the most."""
        stats: dict[str, Any] = {**dict.fromkeys(STATES, 0), 'total': 0}
        remotes = Counter()
        try:
            for conn in psutil.net_connections(kind='inet') if connections is None else connections:
                if (conn.status or 'NONE') in stats:
                    stats[conn.status or 'NONE'] += 1
                stats['total'] += 1
                if conn.status == 'ESTABLISHED' and conn.raddr:
                    remotes[_range(conn.raddr.ip)] += 1
            stats['top_remotes'] = remotes.most_common(5)
        except Exception as e:
            logger.warning(f"Could not read the connections: {e}")
            stats['error'] = 'Permission denied'
        return stats

    def get_interface_stats(self) -> list[dict[str, Any]]:
        """Every network card but the loopback: ones that are up first, then by name. Speed is in megabits per second."""
        try:
            counters, addresses = psutil.net_io_counters(pernic=True), psutil.net_if_addrs()
            interfaces = []
            for name, stats in psutil.net_if_stats().items():
                if name == 'lo':
                    continue
                interface = {'name': name, 'isup': stats.isup, 'speed': stats.speed, 'mtu': stats.mtu,
                             'duplex': getattr(stats.duplex, 'name', str(stats.duplex))}
                if name in counters:
                    interface |= {key: getattr(counters[name], key) for key in COUNTERS}
                if name in addresses:
                    interface['addresses'] = [{'ip': a.address, 'netmask': a.netmask, 'type': FAMILIES[a.family.name]}
                                              for a in addresses[name] if a.family.name in FAMILIES]
                interfaces.append(interface)
            return sorted(interfaces, key=lambda i: (not i['isup'], i['name']))
        except Exception as e:
            logger.error(f"Error getting interface stats: {e}")
            return []

    def get_network_io(self) -> Any | None:
        """The counters of all cards together: bytes_sent, bytes_recv and more."""
        try:
            return psutil.net_io_counters()
        except Exception as e:
            logger.error(f"Error getting network IO: {e}")
            return None

    # -- the way out -------------------------------------------------------------------
    def check_ping(self, host: str = PING_HOST) -> bool:
        """Whether the internet answers."""
        return self.get_ping_latency(host) is not None

    def get_ping_latency(self, host: str = PING_HOST) -> float | None:
        """Milliseconds; None without an answer."""
        _, found, after = _output(['ping', '-c', '1', '-W', '2', host]).partition('time=')
        try:
            return float(after.split()[0]) if found else None
        except (ValueError, IndexError):
            return None

    def get_gateway(self) -> str | None:
        """The router's address."""
        words = _output(['ip', 'route', 'show', 'default']).split()
        return words[2] if words[:2] == ['default', 'via'] and len(words) > 2 else None

    def get_dns_servers(self) -> list[str]:
        """The servers that look up names, as written down on this machine."""
        try:
            with open('/etc/resolv.conf') as f:
                lines = [line.split() for line in f]
        except OSError:
            return []
        return [words[1] for words in lines if len(words) > 1 and words[0] == 'nameserver']

    def get_ip_address(self) -> str:
        """This machine's address on the home network. Nothing is sent: the system only picks the card it would use."""
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect((PING_HOST, 80))
                return s.getsockname()[0]
        except Exception:
            return "127.0.0.1"

    def get_public_ip(self) -> str | None:
        """The address the internet sees; None when nobody answers."""
        try:
            response = requests.get("https://api.ipify.org?format=json", timeout=REQUEST_TIMEOUT)
            return response.json().get("ip") if response.status_code == 200 else None
        except (requests.RequestException, ValueError):
            return None

    # -- services ------------------------------------------------------------------------
    def check_service_active(self, service_name: str) -> bool:
        """Whether a systemd service runs, or waits to be started by its socket (see ON_DEMAND)."""
        state = self._unit_state(service_name)
        if state == 'inactive' and service_name in ON_DEMAND:
            return self._unit_state(ON_DEMAND[service_name]) == 'active'
        return state == 'active'

    @staticmethod
    def is_installed(service_name: str) -> bool:
        """Whether systemd knows this service, running or not."""
        return _output(['systemctl', 'show', '--property=LoadState', '--value', service_name]).strip() in ('loaded', 'masked')

    @staticmethod
    def _unit_state(unit: str) -> str:
        """What systemd says about a unit: active, inactive, failed; empty when it can't be asked."""
        try:
            result = subprocess.run(['systemctl', 'is-active', unit], capture_output=True, text=True, timeout=5)
            return result.stdout.strip()
        except Exception:
            return ''

    def service_log(self, service_name: str, lines: int = 40) -> str:
        """The end of what a service wrote to the journal."""
        try:
            return subprocess.run(['journalctl', '-u', service_name, '-n', str(lines), '--no-pager', '-o', 'short-iso'],
                                  capture_output=True, text=True, timeout=10).stdout
        except (OSError, subprocess.SubprocessError) as e:
            logger.error(f"No journal of {service_name}: {type(e).__name__}")
            return ""

    def restart_service(self, service_name: str) -> bool | tuple[bool, str]:
        """Whether it worked; with what to say when it isn't allowed."""
        command = ['systemctl', 'restart', service_name]
        if not permissions.allowed(command):
            return False, f"Restarting {service_name} {permissions.NOT_YET}"
        try:
            result = subprocess.run(['sudo', '-n', *command], capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.SubprocessError) as e:
            logger.error(f"Error restarting service {service_name}: {e}")
            return False
        if result.returncode:
            logger.error(f"Error restarting service {service_name}: {result.stderr}")
            return False
        logger.info(f"Service {service_name} restarted")
        return True


def run_speedtest() -> dict[str, float] | None:
    """Bits per second down and up, and the ping in milliseconds. Takes about half a minute; None when it fails."""
    import speedtest  # Takes a while to load, and hardly anybody needs it
    try:
        test = speedtest.Speedtest()
        test.get_best_server()
        found = {'download': test.download(), 'upload': test.upload(), 'ping': test.results.ping}
        logger.info(f"Speedtest complete: {found['download'] / 1e6:.1f} Mbps down, {found['upload'] / 1e6:.1f} Mbps up")
        return found
    except (speedtest.SpeedtestException, OSError, AttributeError) as e:
        logger.error(f"Error running speedtest: {e}")
        return None
