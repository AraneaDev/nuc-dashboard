"""
This machine: its figures, programs, journal and waiting updates (SystemMonitor), and what can be done to it (SystemControl).
"""

import glob
import json
import logging
import os
import shutil
import subprocess
import time
from datetime import datetime
from typing import Any

import psutil

logger = logging.getLogger(__name__)

REBOOT_FLAG = '/var/run/reboot-required'  # Written by Ubuntu's packages
SENSORS = ('coretemp', 'cpu_thermal', 'k10temp', 'zenpower')
LEVELS = ('EMERG', 'ALERT', 'CRIT', 'ERROR', 'WARN', 'NOTICE', 'INFO', 'DEBUG')     # By the journal's priority
LONGEST_SOURCE, LONGEST_MESSAGE = 30, 500

# Mounts that say nothing about the disks people have
SKIP_MOUNTS = ('/snap', '/docker')
SKIP_FILESYSTEMS = ('tmpfs', 'overlay', 'shm', 'squashfs', 'devtmpfs')
SMALLEST_DISK = 100 * 1024 * 1024
PROC, HWMON = '/proc', '/sys/class/hwmon'
TICKS, PAGE = os.sysconf('SC_CLK_TCK'), os.sysconf('SC_PAGE_SIZE')
# What is asked about the busiest programs
FIELDS = ['pid', 'name', 'username', 'status', 'memory_info', 'num_threads', 'cpu_times', 'create_time', 'cmdline']


def _first_line(file: str) -> str:
    """Empty when it can't be read."""
    try:
        with open(file) as f:
            return f.readline().strip()
    except OSError:
        return ""


class SystemMonitor:
    """Reads. What can't be read gives a zero or an empty list, never an exception."""

    def __init__(self):
        self._cores: list[str] | None = None        # The files with the temperature of each core, once found
        self._used: dict[tuple[int, bytes], int] = {}       # What each program had used of the processor at the last look
        self._looked = 0.0

    def get_cpu_temp(self) -> list[float]:
        """Degrees of each core; of the whole processor when it doesn't say."""
        try:
            cores = self._core_temps()
            if cores:
                return cores
            temps = psutil.sensors_temperatures()       # Every sensor there is, and some take long to answer
            known = [entry for name in SENSORS for entry in temps.get(name, [])]
            cores = [entry.current for entry in known if entry.label.startswith('Core')]
            whole = [entry.current for entry in known if entry.label.startswith(('Package', 'Tdie'))]
            anything = [entries[0].current for entries in temps.values() if entries]
            return cores or whole[:1] or anything[:1] or [0.0]
        except Exception:      # Sensors differ per machine, and so does what goes wrong
            return [0.0]

    def _core_temps(self) -> list[float]:
        """The sensors of the cores, straight from the kernel. Empty when this processor doesn't have them."""
        if self._cores is None:
            self._cores = [label.replace('_label', '_input') for label in sorted(glob.glob(f'{HWMON}/hwmon*/temp*_label'))
                           if _first_line(os.path.join(os.path.dirname(label), 'name')) in SENSORS and _first_line(label).startswith('Core')]
        try:
            return [int(_first_line(file)) / 1000 for file in self._cores]
        except ValueError:          # They went away, as after a sleep
            self._cores = None
            return []

    def get_cpu_usage(self) -> float:
        """Percent since the last time this was asked."""
        return psutil.cpu_percent(interval=None)

    def get_memory_usage(self) -> dict[str, Any]:
        """In bytes, and the percentage in use."""
        mem = psutil.virtual_memory()
        return {'total': mem.total, 'available': mem.available, 'percent': mem.percent}

    def get_disk_usage(self, path: str = '/') -> dict[str, Any]:
        """One disk, in bytes."""
        try:
            disk = psutil.disk_usage(path)
            return {'total': disk.total, 'used': disk.used, 'percent': disk.percent}
        except OSError:
            return {'total': 0, 'used': 0, 'percent': 0}

    def get_detailed_disk_usage(self) -> list[dict[str, Any]]:
        """Every disk once. Leaves out what programs mount for themselves: snaps, containers, memory."""
        disks, seen = [], set()
        try:
            for part in psutil.disk_partitions(all=True):
                if (any(x in part.mountpoint for x in SKIP_MOUNTS) or 'loop' in part.device
                        or part.fstype in SKIP_FILESYSTEMS or part.device in seen):
                    continue
                seen.add(part.device)
                usage = self._usage_of(part.device, part.mountpoint, part.fstype)
                if usage and usage['total'] >= SMALLEST_DISK:
                    disks.append(usage)
        except OSError as e:
            logger.error(f"Error listing partitions: {e}")
        return disks or [d for d in [self._usage_of('root', '/')] if d]

    @staticmethod
    def _usage_of(device: str, mountpoint: str, fstype: str = "") -> dict[str, Any] | None:
        try:
            usage = psutil.disk_usage(mountpoint)
        except OSError:
            return None
        return {'device': device, 'mountpoint': mountpoint, 'fstype': fstype,
                'total': usage.total, 'used': usage.used, 'free': usage.free, 'percent': usage.percent}

    def get_uptime(self) -> float:
        """Seconds since the machine started."""
        try:
            return time.time() - psutil.boot_time()
        except OSError:
            return 0

    def get_load_avg(self) -> tuple[float, float, float]:
        """Over 1, 5 and 15 minutes."""
        try:
            return psutil.getloadavg()
        except OSError:
            return (0.0, 0.0, 0.0)

    def get_detailed_processes(self, count: int = 15) -> list[dict[str, Any]]:
        """The busiest programs, by processor and memory together, so an idle machine doesn't show only kernel threads.

        The percentage is since the last time this was asked, so only one part of the dashboard should ask.
        """
        try:
            shares = self._shares()
        except OSError as e:
            logger.error(f"Error getting processes: {e}")
            return []
        found = []
        # Everything about every program would cost ten times as much as all other figures together
        for pid, (cpu, memory) in sorted(shares.items(), key=lambda s: sum(s[1]), reverse=True):
            if len(found) == count:
                break
            try:
                found.append(self._process({**psutil.Process(pid).as_dict(FIELDS), 'cpu_percent': cpu, 'memory_percent': memory}))
            except psutil.Error:        # It ended meanwhile
                continue
        return found

    def _shares(self) -> dict[int, tuple[float, float]]:
        """Percent of a core and of the memory, by program."""
        now, total = time.monotonic(), psutil.virtual_memory().total
        passed, used, shares = now - self._looked, {}, {}
        for name in os.listdir(PROC):
            if not name.isdigit():
                continue
            try:
                with open(f'{PROC}/{name}/stat', 'rb') as f:
                    facts = f.read()
                facts = facts[facts.rindex(b')') + 2:].split()         # Only the name can hold spaces
                ticks, started, pages = int(facts[11]) + int(facts[12]), facts[19], int(facts[21])
            except (OSError, ValueError, IndexError):
                continue
            used[int(name), started] = ticks
            before = self._used.get((int(name), started))
            cpu = (ticks - before) / TICKS / passed * 100 if before is not None and passed > 0 else 0.0
            shares[int(name)] = round(cpu, 1), pages * PAGE / total * 100
        self._used, self._looked = used, now
        return shares

    @staticmethod
    def _process(info: dict[str, Any]) -> dict[str, Any]:
        """Fields this user may not read come as None."""
        memory, times = info.get('memory_info'), info.get('cpu_times')
        return {
            **{k: info.get(k) for k in ('pid', 'name', 'username', 'status', 'create_time')},
            **{k: info.get(k) or 0 for k in ('cpu_percent', 'memory_percent', 'num_threads')},
            'rss': memory.rss if memory else 0, 'vms': memory.vms if memory else 0,
            'cpu_time': times.user + times.system if times else 0.0,
            'cmdline_str': ' '.join(info.get('cmdline') or []),
        }

    def get_extended_system_info(self) -> dict[str, Any]:
        """Cores, clock speed and swap, for the details."""
        info = {'cpu_count_logical': psutil.cpu_count(logical=True) or 0, 'cpu_count_physical': psutil.cpu_count(logical=False) or 0,
                'cpu_freq': None, 'cpu_per_core': [], 'swap': None}
        try:
            freq = psutil.cpu_freq()
            if freq:
                info['cpu_freq'] = {'current': freq.current, 'min': freq.min, 'max': freq.max}
            info['cpu_per_core'] = psutil.cpu_percent(interval=None, percpu=True)
            swap = psutil.swap_memory()
            info['swap'] = {'total': swap.total, 'used': swap.used, 'free': swap.free, 'percent': swap.percent}
        except (psutil.Error, OSError, AttributeError) as e:
            logger.error(f"Error getting extended system info: {e}")
        return info

    def get_pending_updates(self) -> dict[str, Any]:
        """
        What "Install updates" would install, and whether an earlier update still needs a reboot.

        Simulates the upgrade against the package lists already on disk, so it needs neither
        root nor the network. 'count' is None when apt can't say.
        """
        count = None
        try:
            result = subprocess.run(
                ['nice', 'apt-get', '-s', '-o', 'Debug::NoLocking=true', 'upgrade'],
                capture_output=True, text=True, timeout=60, env={**os.environ, 'LC_ALL': 'C'}
            )
            if result.returncode == 0:
                count = sum(line.startswith('Inst ') for line in result.stdout.splitlines())
        except (OSError, subprocess.SubprocessError) as e:
            logger.warning(f"Could not check for updates: {e}")
        return {'count': count, 'reboot': os.path.exists(REBOOT_FLAG)}

    def get_recent_logs(self, count: int = 50) -> list[dict[str, Any]]:
        """The last lines of the journal: timestamp, level, source and message. Never empty."""
        lines = []
        try:
            result = subprocess.run(['journalctl', '-n', str(count), '--no-pager', '-o', 'json'],
                                    capture_output=True, text=True, timeout=5)
            lines = result.stdout.splitlines() if result.returncode == 0 else []
        except (OSError, subprocess.SubprocessError) as e:
            logger.warning(f"Could not read the journal: {e}")
        return [entry for entry in map(_journal_entry, lines) if entry] or [
            {'timestamp': datetime.now(), 'level': 'INFO', 'source': 'system', 'message': 'No recent logs found'}]


def _journal_entry(line: str) -> dict[str, Any] | None:
    """One line of journalctl's JSON; None when it can't be read."""
    try:
        entry = json.loads(line)
        priority, at = int(entry.get('PRIORITY') or 6), entry.get('__REALTIME_TIMESTAMP')
        return {
            'timestamp': datetime.fromtimestamp(int(at) / 1_000_000) if at else datetime.now(),
            'level': LEVELS[priority] if 0 <= priority < len(LEVELS) else 'INFO',
            'source': (_journal_text(entry.get('SYSLOG_IDENTIFIER')) or _journal_text(entry.get('_COMM')) or 'system')[:LONGEST_SOURCE],
            'message': _journal_text(entry.get('MESSAGE'))[:LONGEST_MESSAGE],
        }
    except (ValueError, TypeError, AttributeError):
        return None


def _journal_text(value) -> str:
    """A journal field as text.

    journalctl's JSON gives null for oversized fields, a list of byte values for
    non-UTF-8 ones, and a list of strings when a field is repeated.
    """
    if value is None:
        return ''
    if isinstance(value, list):
        if value and all(isinstance(b, int) for b in value):
            return bytes(b & 0xFF for b in value).decode('utf-8', errors='replace')
        return ' '.join(_journal_text(v) for v in value)
    return str(value)


class SystemControl:
    """What needs sudo without a password. Every method gives (it worked, what to tell the person)."""

    def __init__(self):
        self._sudo_available = self._check_sudo()
        if not self._sudo_available:
            logger.warning("Passwordless sudo not available - system commands may fail")

    @property
    def available(self) -> bool:
        """Whether sudo works without a password."""
        return self._sudo_available

    @staticmethod
    def _check_sudo() -> bool:
        try:
            return subprocess.run(['sudo', '-n', 'true'], capture_output=True, timeout=5).returncode == 0
        except (subprocess.SubprocessError, OSError):
            return False

    def _run(self, what: str, done: str, *steps: tuple[list[str], int]) -> tuple[bool, str]:
        """Run commands one after the other. steps: each command without sudo, and the seconds it may take."""
        if not self._sudo_available:
            return False, f"{what} needs sudo without a password. docs/help/permissions.md says how."
        try:
            for command, seconds in steps:
                subprocess.run(['sudo', *command], check=True, timeout=seconds, capture_output=True)
        except subprocess.TimeoutExpired:
            logger.error(f"{what} timed out")
            return False, f"{what} timed out"
        except subprocess.CalledProcessError as e:
            logger.error(f"{what} failed: {e}: {(e.stderr or b'').decode(errors='replace').strip()[-500:]}")
            return False, f"{what} failed. The dashboard's log says why."
        except (subprocess.SubprocessError, OSError) as e:
            logger.error(f"{what} failed: {e}")
            return False, f"{what} failed: {str(e)[:50]}"
        logger.info(done)
        return True, done

    def reboot(self) -> tuple[bool, str]:
        """Everything on this machine goes offline for a while."""
        return self._run("Reboot", "Rebooting…", (['reboot'], 10))

    def shutdown(self) -> tuple[bool, str]:
        """Until someone presses the power button."""
        return self._run("Shutdown", "Shutting down…", (['shutdown', 'now'], 10))

    def update_system(self) -> tuple[bool, str]:
        """Fetch the package lists and install every update. Takes minutes."""
        if not shutil.which('apt-get'):
            return False, "This system has no apt, so updates can't be installed here"
        return self._run("Update", "Updates installed", (['apt-get', 'update'], 300), (['apt-get', 'upgrade', '-y'], 600))

    def restart_networking(self) -> tuple[bool, str]:
        """Connections drop for a few seconds."""
        return self._run("Network restart", "Network restarted", (['systemctl', 'restart', self._network_service()], 30))

    @staticmethod
    def _network_service() -> str:
        """Which one this system uses: Ubuntu Desktop, Ubuntu Server and Debian each have their own."""
        for name in ('NetworkManager', 'systemd-networkd'):
            try:
                if subprocess.run(['systemctl', 'is-active', '--quiet', name], timeout=5).returncode == 0:
                    return name
            except (subprocess.SubprocessError, OSError):
                break
        return 'networking'
