"""
Collects everything the pages show, every two seconds, and hands it over as one snapshot.

Each part has its own pace, in cycles of the loop. What can take long (downloads, apt, the agents' programs, websites,
calendars, photos) runs on side threads, so a slow answer never holds up the live figures.
"""

import logging
import threading
import time
from collections import deque
from collections.abc import Callable
from datetime import datetime

from PyQt6.QtCore import QThread, pyqtSignal

import folders
from approved import Approvals
from calendars import CalendarBook, CalendarMonitor
from config import ConfigManager
from database import DatabaseManager
from logic.coins import coins
from logic.docker import DockerManager
from logic.external import InfoManager, place_of
from logic.network import NetworkMonitor
from logic.sites import SiteMonitor, read_sites
from logic.system import SystemMonitor
from logic.usage import UsageMonitor
from orders import asks as order_asks
from orders import read as read_orders
from orders import wanted as order_readings
from outputs import Outputs
from pagebook import PageBook
from photos import Photos
from readings import Probes, charted, value, wanted
from ui.board.wording import real_disks
from views import Block, asks
from views import read as read_view

from .alert_service import AlertRecord, AlertService
from .external_data import ExternalDataService
from .history_manager import HISTORY_LENGTH, HistoryManager

logger = logging.getLogger(__name__)

CYCLE_S = 2
SERVICES = ('docker', 'ssh')                 # Watched when the config has no list, as far as they are installed
DATABASES = ('mariadb', 'mysql')             # Either one counts as "the database"
CONTAINER_STATS_S = 10                       # When the config section 'throttle' doesn't say
PROCESSES, LOG_LINES = 20, 300              # The page puts lines that say the same together

# How often, in cycles
EVERY_10_S, EVERY_30_S, EVERY_MINUTE, EVERY_30_MINUTES, EVERY_HOUR = 5, 15, 30, 900, 1800


class DataWorker(QThread):
    """The loop behind the live figures. What takes long goes to side threads; the loop reads what they found."""

    data_ready = pyqtSignal(object)              # The snapshot, a dict
    alert_triggered = pyqtSignal(str, object)    # Message, and when

    def __init__(self, docker_mgr: DockerManager, sys_mon: SystemMonitor, net_mon: NetworkMonitor, info_mgr: InfoManager,
                 db_manager: DatabaseManager | None = None, calendars: CalendarBook | None = None,
                 photos: Photos | None = None, approvals: Approvals | None = None, parent=None):
        super().__init__(parent)
        self.docker_mgr, self.sys_mon, self.net_mon = docker_mgr, sys_mon, net_mon
        self.db = db_manager
        self.config = ConfigManager()
        self.running = True

        self.alerts = AlertService(self._on_alert, self.config)
        self.external = ExternalDataService(info_mgr, net_mon.get_public_ip, self.config)
        self.usage = UsageMonitor()
        self.sites = SiteMonitor()
        self.calendar = CalendarMonitor(calendars or CalendarBook(""))
        self.photos = photos or Photos("")
        self.probes = Probes()
        self.approvals = approvals or Approvals()
        self.outputs = Outputs(self.approvals)
        self.open_page = ""                                 # Its id, set by the window; a hidden page is read for while it is open
        self.history = HistoryManager(self.db, coins=self._coins())
        self._charted: dict[str, deque] = {}                # The last ten minutes of what stands on people's charts

        self._cycle = 0
        self._threads: dict[str, threading.Thread] = {}     # Side threads by what they do
        self._measured: dict[str, str] = {}                 # Disk -> the last day on which its folders had their turn
        self._saved_at: dict[str, float] = {}               # Source -> the download already written to the database
        # The parts of the snapshot, each kept until its next turn
        self._latest: dict = {
            'containers': [], 'ping': False, 'services': {}, 'updates': {}, 'connection_stats': {}, 'system_logs': [],
            'detailed_processes': [], 'disk_detailed': [], 'extended_system_info': {}, 'local_ip': "N/A",
        }

    def _on_alert(self, record: AlertRecord):
        self.alert_triggered.emit(record.message, record.timestamp)
        if self.db:
            self.db.save_alert(record.alert_type, record.message)

    # -- on side threads -------------------------------------------------------------
    def _aside(self, what: str, work: Callable, *args):
        """Do it on a side thread, unless the one from last time is still busy."""
        def run():
            try:
                work(*args)
            except Exception as e:
                logger.error(f"Side thread {what} failed: {e}", exc_info=True)
            finally:
                if self.db:
                    self.db.close()  # The connection belongs to this thread

        if what not in self._threads or not self._threads[what].is_alive():
            self._threads[what] = threading.Thread(target=run, name=what, daemon=True)
            self._threads[what].start()

    def check_updates(self):
        """Count the updates that are waiting. apt takes seconds."""
        self._aside('update-check', lambda: self._latest.update(updates=self.sys_mon.get_pending_updates()))

    def _tell_all(self, alert_type: str, find: Callable, *args):
        """find: looks at something and returns the messages worth an alert."""
        for message in find(*args):
            self.alerts.tell(alert_type, message)

    def _start_side_threads(self):
        """Everything that decides for itself whether its time has come."""
        self._aside('external-data', self.external.fetch_all)
        if self.usage.due:
            self._aside('agent-usage', self._tell_all, 'usage', self.usage.refresh)
        sites = self._sites()
        if self.sites.due(sites):
            self._aside('websites', self._tell_all, 'site', self.sites.refresh, sites, self._latest['ping'])
        if self.calendar.due:
            self._aside('calendars', self.calendar.refresh)
        if self.photos.due:
            self._aside('photos', self.photos.refresh)
        orders = read_orders(self.config.get_nested('assistant', 'orders'))
        self.probes.refresh(self._readings() | order_readings(orders))
        self.outputs.refresh([*order_asks(orders), *asks(self._blocks())])
        self.approvals.used([o.ask for o in orders if o.ask] + asks(b for page in PageBook(self.config).own if page.blocks for b in read_view(page.blocks)))

        self._measure_folders(datetime.now())

    def _measure_folders(self, now: datetime):
        """At night, one full disk after the other. One that fails waits for the next night."""
        if not self.db:
            return
        orders = read_orders(self.config.get_nested('assistant', 'orders'))

        def walk(mounts):
            for mount in mounts:
                last = self.db.get_folders(mount)
                self._measured[mount] = str(now.date())
                if last and last[-1][0] == str(now.date()):     # Before a restart
                    continue
                found = folders.measure(mount)
                if found:
                    self.db.save_folders(mount, found)

        mounts = folders.due(self._latest['disk_detailed'], orders, self._measured, now)
        if mounts:
            self._aside('folders', walk, mounts)

    def _coins(self) -> tuple[str, ...]:
        return coins(self.config.get_nested('crypto', 'coins'))

    def _sites(self) -> list[tuple[str, str]]:
        return read_sites(self.config.get_nested('sites', 'list'))

    def _blocks(self) -> list[Block]:
        """What stands on the views that turn by, and on the one that is open."""
        book = PageBook(self.config)
        hidden = set(book.hidden) - {self.open_page}
        return [b for page in book.own if page.blocks and page.id not in hidden for b in read_view(page.blocks)]

    def _readings(self) -> set[str]:
        return wanted(self._blocks())

    def _follow_readings(self, snapshot: dict):
        """Keep what stands on a chart and has no history of its own. The snapshot gets the last ten minutes."""
        now = {name: value(name, snapshot).number for name in sorted(charted(self._blocks()))}
        self._charted = {name: self._charted.get(name, deque(maxlen=HISTORY_LENGTH)) for name in now}
        for name, number in now.items():
            self._charted[name].append(number)
        snapshot['reading_history'] = {name: list(series) for name, series in self._charted.items()}
        known = {name: number for name, number in now.items() if number is not None}
        if known and self.db and self._now(EVERY_MINUTE):
            self.db.save_readings(known)

    # -- in the loop -------------------------------------------------------------------
    def _now(self, cycles: int) -> bool:
        """Whether something that happens once every so many cycles is due. The first cycle does everything."""
        return self._cycle % cycles == 0

    def _collect_system(self):
        monitor = self.sys_mon
        cpu, temps, ram, disk = monitor.get_cpu_usage(), monitor.get_cpu_temp(), monitor.get_memory_usage(), monitor.get_disk_usage()
        counters = self.net_mon.get_network_io()
        up, down = self.history.network_speeds(counters.bytes_sent, counters.bytes_recv, time.time()) if counters else (0.0, 0.0)
        self._latest.update(cpu=cpu, temp=temps, ram=ram, disk=disk, upload_speed=up, download_speed=down,
                            uptime=monitor.get_uptime(), load_avg=monitor.get_load_avg())
        self.history.add_system_metrics(cpu, ram['percent'], temps, up, down)
        self.alerts.check(cpu=cpu, ram=ram['percent'], disk=disk['percent'], temp=max(temps, default=0))
        if self.db and self._now(EVERY_30_S):
            self.db.save_metrics(cpu, ram['percent'], disk['percent'], temps, up, down)

    def _collect_containers(self):
        seconds = self.config.get_nested('throttle', 'container_stats_seconds') or CONTAINER_STATS_S
        # Their figures take a second or two, so the very first list comes without
        with_stats = self._cycle > 0 and self._now(max(1, round(seconds / CYCLE_S)))
        self._latest['containers'] = self.docker_mgr.get_containers(include_stats=with_stats)
        if self.db and with_stats:
            self.db.save_container_stats(self._latest['containers'])

    def _collect_details(self):
        """What changes less often, or costs more to find out."""
        latest, network = self._latest, self.net_mon
        if self._now(EVERY_10_S):
            latest['detailed_processes'] = self.sys_mon.get_detailed_processes(PROCESSES)
            latest.update(
                listening_ports=network.get_listening_ports(), interfaces=network.get_interface_stats(), gateway=network.get_gateway(),
                dns_servers=network.get_dns_servers(), ping_latency=network.get_ping_latency(),
                connection_stats=network.get_connection_stats(), local_ip=network.get_ip_address())
        if self._now(EVERY_30_S):
            latest['disk_detailed'] = self.sys_mon.get_detailed_disk_usage()
            latest['extended_system_info'] = self.sys_mon.get_extended_system_info()
            latest['system_logs'] = self.sys_mon.get_recent_logs(LOG_LINES)
            if self.db:
                self.db.save_process_history(latest['detailed_processes'])
        if self._now(EVERY_MINUTE):
            latest['ping'] = network.check_ping()
            latest['services'] = self._check_services()
            if self.db:
                self.db.save_ping_result(latest['ping'], latest['ping_latency'])
        if self._now(EVERY_30_MINUTES) and self.db:
            self.db.save_disk_room(real_disks(latest['disk_detailed']))
            stats = latest['connection_stats']
            self.db.save_connection_stats(*(stats.get(k, 0) for k in ('ESTABLISHED', 'LISTEN', 'TIME_WAIT', 'total')))
        if self._now(EVERY_HOUR):
            self.check_updates()

    def _check_services(self) -> dict[str, bool]:
        # What someone asked for is watched as it is; of the usual ones only what this machine has
        installed = self.net_mon.is_installed
        names = self.config.get_nested('services', 'check_list') or [name for name in SERVICES if installed(name)]
        found = {name: self.net_mon.check_service_active(name) for name in names}
        databases = [name for name in DATABASES if installed(name)]
        if databases:
            found['database'] = any(self.net_mon.check_service_active(name) for name in databases)
        for name, active in found.items():
            self.alerts.check_service(name, active)
        return found

    # -- downloads ------------------------------------------------------------------------
    def _is_new(self, source: str) -> bool:
        """True once for each successful download."""
        at = self.external.updated_at.get(source)
        if at is None or self._saved_at.get(source) == at:
            return False
        self._saved_at[source] = at
        return True

    def _keep_downloads(self):
        """Write each download to the database, once."""
        get = self.external.get
        if self._is_new('crypto'):
            self.history.follow(self._coins())
            for coin in self._coins():
                quote = get('crypto').get(coin) or {}
                if quote.get('eur'):
                    self.history.add_price(coin, quote['eur'])
                    if self.db:
                        self.db.save_crypto_price(coin, quote['eur'], quote.get('eur_24h_change'), quote.get('eur_market_cap'))
        if self._is_new('fx') and get('fx').get('usd'):
            self.history.add_rate(get('fx')['usd'])
            if self.db:
                self.db.save_fx_rate('EUR/USD', get('fx')['usd'])
        if self._is_new('weather') and self.db:
            weather, hour = get('weather'), datetime.now().hour
            now = weather.get('current_weather') or {}
            humidity = (weather.get('hourly') or {}).get('relative_humidity_2m') or []
            self.db.save_weather(now.get('temperature', 0), now.get('weathercode', 0),
                                 humidity[hour] if hour < len(humidity) else 0, weather.get('daily'))
        for source, name in (('news', "Unknown"), ('crypto_news', "Crypto")):
            if self._is_new(source) and self.db:
                self.db.save_news(name, get(source))

    def _snapshot(self) -> dict:
        """Everything as it is now. The pages keep it, so nothing in it changes afterwards."""
        get = self.external.get
        return {
            **self._latest,
            **self.history.snapshot(),
            'session_net_totals': self.history.session_totals(),
            'placed': bool(place_of(self.config)), 'weather': get('weather', {}), 'news': get('news', []), 'crypto': get('crypto', {}), 'fx': get('fx', {}),
            'crypto_news': get('crypto_news', []), 'public_ip': get('public_ip', "N/A"), 'updated_at': dict(self.external.updated_at),
            # A day for coins, half a year for the euro
            'docker': self.docker_mgr.available, 'coins': self._coins(), 'fx_history_api': get('fx_history'),
            'coin_histories': {coin: get(f'{coin}_history') or self.history.prices(coin) for coin in self._coins()},
            'usage': self.usage.snapshot(), 'calendar': self.calendar.snapshot(), 'sites': self.sites.snapshot(self._sites()),
            'readings': self.probes.snapshot(), 'readable': self.probes.there,
            'outputs': self.outputs.snapshot(), 'no_commands': self.outputs.missing,
        }

    # -- the loop ----------------------------------------------------------------------------
    def run(self):
        """Until `running` is False."""
        logger.info("DataWorker started")
        while self.running:
            try:
                self._collect_system()
                self._collect_containers()
                self._collect_details()
                self._start_side_threads()
                self._keep_downloads()
                snapshot = self._snapshot()
                self._follow_readings(snapshot)
                self.data_ready.emit(snapshot)
                self._cycle += 1
            except Exception as e:
                logger.error(f"Error in DataWorker loop: {e}", exc_info=True)
                time.sleep(1)       # What keeps failing shouldn't fill the log
            for _ in range(CYCLE_S * 10):      # In small steps, so stopping doesn't take long
                if not self.running:
                    break
                time.sleep(0.1)
