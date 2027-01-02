"""
Cast devices in the house: TVs, Chromecasts and speakers.

They announce themselves on the network, so one that is switched on shows up by
itself. A device counts as present while its connection stands: many don't say
goodbye when their power goes. All library callbacks come from other threads;
the page only sees plain copies through devices() and the changed signal.
The speaker of this machine itself (speaker.py) stands in the same list.
"""

import logging
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import psutil
from PyQt6.QtCore import QObject, pyqtSignal

from away import Away
from device import Device
from logic.radio import LOGOS, content_type
from speaker import HERE, Speaker

logger = logging.getLogger(__name__)

TV_SERVICE = "_androidtvremote2._tcp.local."
IDLE_APPS = {None, "", "Backdrop"}  # Screensavers; nothing is on
PLAIN_PLAYER = "Default Media Receiver"  # What radio plays in
PLAIN_PLAYER_ID = "CC1AD845"
# A TV that was idle can take longer to open its player than it allows itself, and refuses a second
# request that comes right after. Asked again a few seconds later it works.
LAUNCH_TRIES = 4
LAUNCH_WAIT_S = 12        # For its answer
LAUNCH_PAUSE_S = 4
START_WAIT_S = 15


class _Listener:
    """One device's callbacks from pychromecast."""

    def __init__(self, hub, key):
        self.hub, self.key = hub, key

    def new_connection_status(self, status):
        self.hub._set(self.key, online=status.status == "CONNECTED")

    def new_cast_status(self, status):
        app = "" if status.display_name in IDLE_APPS else status.display_name
        if app == PLAIN_PLAYER:
            app = "Casting"
        gone = {} if app else {'state': "", 'title': "", 'artist': "", 'image': "", 'can_pause': False, 'can_skip': False}
        self.hub._set(self.key, app=app, volume=round((status.volume_level or 0) * 100), muted=bool(status.volume_muted),
                      fixed_volume=status.volume_control_type == "fixed", **gone)

    def new_media_status(self, status):
        state = status.player_state or ""
        self.hub._set(
            self.key, state="" if state in ("UNKNOWN", "IDLE") else state, title=status.title or "",
            artist=status.artist or status.series_title or "",
            image=next((i.url for i in status.images or [] if i.url), "") or "",
            can_pause=bool(status.supports_pause), can_skip=bool(status.supports_queue_next))

    def load_media_failed(self, queue_item_id, error_code):
        if not self.hub._is_starting(self.key):  # A start reports for itself
            self.hub.failed.emit("The device couldn't play that")


def _home_addresses() -> list[str]:
    """Where to look for devices: every address of this machine but the one of the tunnel, which has only phones behind it and refuses the question."""
    return [a.address for found in psutil.net_if_addrs().values() for a in found if a.family == socket.AF_INET and not Away.covers(a.address)]


class CastHub(QObject):
    """Finds the devices, follows what they do and tells them what to do. Every command returns at once."""

    changed = pyqtSignal()
    failed = pyqtSignal(str)

    def __init__(self, parent=None, speaker: Speaker | None = None):
        super().__init__(parent)
        self._lock = threading.Lock()
        self._devices: dict[str, Device] = {}
        self._casts: dict[str, object] = {}
        self._tv_hosts: dict[str, str] = {}  # Service name -> address
        self._browser = self._zeroconf = None
        self._turns: dict[str, int] = {}     # Which start is the latest, per device
        self._levels: dict[str, int] = {}    # Volume still to be sent, per device
        # One at a time and in order, so quick taps on volume can't overtake each other
        self._jobs = ThreadPoolExecutor(1, thread_name_prefix="cast")
        self._speaker = speaker or Speaker(self)
        self._speaker.changed.connect(lambda values: self._set(HERE, **values))
        self._speaker.failed.connect(self.failed)
        self._add(self._speaker.device())

    # -- finding -------------------------------------------------------------
    def start(self):
        """Start looking for devices."""
        self._speaker.start()
        self._jobs.submit(self._start)

    def close(self):
        """The dashboard is leaving: silence here. What plays elsewhere goes on."""
        self._speaker.close()

    def soften(self, on: bool):
        """The radio on this machine gets softer while the voice speaks."""
        self._speaker.soften(on)

    def _start(self):
        try:
            import zeroconf
            from pychromecast.discovery import CastBrowser, SimpleCastListener
            self._zeroconf = zeroconf.Zeroconf(interfaces=_home_addresses() or zeroconf.InterfaceChoice.All)
            self._browser = CastBrowser(SimpleCastListener(self._found, None, self._found), self._zeroconf)
            self._browser.start_discovery()
            zeroconf.ServiceBrowser(self._zeroconf, TV_SERVICE, handlers=[self._tv_found])
        except Exception as e:
            logger.error(f"Can't look for cast devices: {type(e).__name__}: {e}")

    def _found(self, uuid, _service):
        info = self._browser.devices.get(uuid)
        if info:
            self._jobs.submit(self._attach, info)

    def _attach(self, info):
        key = str(info.uuid)
        self._add(Device(key, info.friendly_name or "Unnamed device", info.model_name or "", info.host or "",
                         "speaker" if info.cast_type in ("audio", "group") else ""))
        if key in self._casts:
            return
        import pychromecast
        # Retries for as long as the dashboard runs, so a device comes back when its power does
        cast = pychromecast.get_chromecast_from_cast_info(info, self._zeroconf, tries=None, retry_wait=15, timeout=10)
        self._casts[key] = cast
        listener = _Listener(self, key)
        cast.register_connection_listener(listener)
        cast.register_status_listener(listener)
        cast.media_controller.register_status_listener(listener)
        cast.start()

    def _tv_found(self, zeroconf, service_type, name, state_change):
        def look_up():
            info = zeroconf.get_service_info(service_type, name, 3000)
            # TVs give IPv6 addresses too; casting goes by the IPv4 one
            for host in info.parsed_addresses() if info else []:
                if ":" not in host:
                    self._tv_hosts[name] = host
            self._mark_tvs()
        if state_change.name != "Removed":
            self._jobs.submit(look_up)

    def _mark_tvs(self):
        with self._lock:
            hosts = set(self._tv_hosts.values())
            self._devices = {k: replace(d, tv_remote=d.host in hosts) for k, d in self._devices.items()}
        self.changed.emit()

    # -- state ---------------------------------------------------------------
    def _add(self, device: Device):
        with self._lock:
            known = self._devices.get(device.id)
            if known:  # Renamed, or a new address
                device = replace(known, name=device.name, model=device.model, host=device.host, kind=device.kind)
            self._devices[device.id] = replace(device, tv_remote=device.host in self._tv_hosts.values())
        self.changed.emit()

    def _set(self, key: str, **values):
        with self._lock:
            old = self._devices.get(key)
            if not old:
                return
            new = self._devices[key] = replace(old, **values)
        if new != old:
            if new.online != old.online:
                logger.info(f"{new.name} is {'on' if new.online else 'off'}")
            self.changed.emit()

    def devices(self) -> list[Device]:
        """The ones that are on, by name; this machine itself comes last."""
        with self._lock:
            return sorted((d for d in self._devices.values() if d.online), key=lambda d: (d.id == HERE, d.name.lower()))

    # -- control -------------------------------------------------------------
    def _do(self, key: str, action, what: str):
        def run():
            cast = self._casts.get(key)
            try:
                if cast is None:
                    raise ConnectionError("unknown device")
                action(cast)
            except Exception as e:
                logger.warning(f"Cast {what} failed: {type(e).__name__}: {e}")
                self.failed.emit(f"Couldn't {what}")
        self._jobs.submit(run)

    def play_pause(self, key: str):
        """Pause what plays, or go on."""
        device = self._devices.get(key)
        if device and device.playing:
            # A live stream can't always pause; stopping it is what was meant
            if key == HERE and device.can_pause:
                self._speaker.pause()
            elif device.can_pause:
                self._do(key, lambda c: c.media_controller.pause(), "pause")
            else:
                self.stop(key)
        elif device and device.starting:
            self.stop(key)
        elif key == HERE:
            self._speaker.resume()
        else:
            self._do(key, lambda c: c.media_controller.play(), "play")

    def next(self, key: str):
        """The next song, where the app allows that."""
        if key == HERE:
            self._speaker.next()
            return
        self._do(key, lambda c: c.media_controller.queue_next(), "skip")

    def previous(self, key: str):
        """The song before, where the app allows that."""
        if key == HERE:
            self._speaker.previous()
            return
        self._do(key, lambda c: c.media_controller.queue_prev(), "go back")

    def stop(self, key: str):
        """Close what is open on it."""
        if key == HERE:
            self._speaker.stop()
            return
        self._turns[key] = self._turns.get(key, 0) + 1  # Gives up a start as well
        self._set(key, starting="")
        self._do(key, lambda c: c.quit_app(), "stop")

    def set_volume(self, key: str, level: int):
        """level: 0 to 100."""
        level = max(0, min(100, int(level)))
        self._set(key, volume=level, muted=False)  # Shows at once; the device confirms later
        if key == HERE:
            self._speaker.set_volume(level)
            return
        self._levels[key] = level

        def send(cast):
            newest = self._levels.pop(key, None)  # A drag asks faster than a device answers
            if newest is not None:
                cast.set_volume(newest / 100)
        self._do(key, send, "change the volume")

    # -- people's own music, on this machine only --------------------------------
    def play_from(self, library):
        """Where the songs are."""
        self._speaker.library = library

    def play_songs(self, songs: list[int], at: int = 0):
        """One after the other, on this machine's own speaker."""
        self._speaker.play_songs(songs, at)

    # -- radio ---------------------------------------------------------------
    def _is_starting(self, key: str) -> bool:
        device = self._devices.get(key)
        return bool(device and device.starting)

    def play_station(self, key: str, name: str, url: str):
        """Has its own thread: a TV can take twenty seconds, and volume must keep working."""
        if key == HERE:
            self._speaker.play(name, url)
            return
        turn = self._turns[key] = self._turns.get(key, 0) + 1
        self._set(key, starting=name)
        threading.Thread(target=self._start_station, args=(key, name, url, turn), name="radio", daemon=True).start()

    def _start_station(self, key: str, name: str, url: str, turn: int):
        def superseded():
            return self._turns.get(key) != turn
        try:
            cast = self._casts[key]
            opened = self._open_player(cast, superseded)
            if superseded():
                return
            if opened:
                cast.media_controller.play_media(
                    url, content_type(url), title=name, thumb=LOGOS.get(name), stream_type="LIVE",
                    metadata={'metadataType': 0, 'title': name, 'subtitle': "Radio"})
                until = time.monotonic() + START_WAIT_S
                while time.monotonic() < until and not superseded():
                    status = cast.media_controller.status
                    if status.player_state == "PLAYING" and status.content_id == url:
                        logger.info(f"{name} plays on {self._devices[key].name}")
                        return
                    time.sleep(0.2)
        except Exception as e:
            logger.warning(f"Radio: {type(e).__name__}: {e}")
        finally:
            if not superseded():
                self._set(key, starting="")
        if not superseded():
            where = self._devices[key].name
            logger.warning(f"{name} didn't start on {where}")
            self.failed.emit(f"{name} didn't start on {where}. Try once more.")

    def _open_player(self, cast, superseded) -> bool:
        """An idle TV refuses the first time, so it is asked again after a pause."""
        for attempt in range(LAUNCH_TRIES):
            if attempt:
                time.sleep(LAUNCH_PAUSE_S)
            if superseded():
                return False
            if cast.app_id == PLAIN_PLAYER_ID:
                return True
            if self._launch_player(cast):
                return True
            logger.info(f"The player didn't open, attempt {attempt + 1} of {LAUNCH_TRIES}")
        return False

    @staticmethod
    def _launch_player(cast) -> bool:
        """Ask once, and wait for the answer."""
        answered, result = threading.Event(), []

        def answer(success, _response):
            result.append(success)
            answered.set()
        cast.socket_client.receiver_controller.launch_app(PLAIN_PLAYER_ID, callback_function=answer)
        answered.wait(LAUNCH_WAIT_S)
        return bool(result and result[0])
