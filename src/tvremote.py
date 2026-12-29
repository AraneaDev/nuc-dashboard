"""
Remote control of Android and Google TVs, as Google's own TV app does it.

The TV shows a code once; after that it recognises the certificate kept in
~/.nuc-dashboard. The library is asyncio, so it gets a thread with its own loop.
"""

import asyncio
import logging
import os
import threading

from PyQt6.QtCore import QObject, pyqtSignal

from files import FOLDER

logger = logging.getLogger(__name__)

CONNECT_S = 8
APPS = [
    # Name, link that opens it, tile colour, ink
    ("Netflix", "https://www.netflix.com/title", "#c11119", "#ffffff"),
    ("YouTube", "https://www.youtube.com", "#e8e8e8", "#e00000"),
    ("Spotify", "spotify://", "#1ed760", "#0b1a10"),
    ("Disney+", "https://www.disneyplus.com", "#10246e", "#ffffff"),
    ("Prime Video", "https://app.primevideo.com", "#0f79af", "#ffffff"),
]


class TvRemote(QObject):
    """Every method returns at once; what came of it arrives as a signal. host: the address of the TV."""

    ready = pyqtSignal(str)               # Address: connected, keys work
    code_wanted = pyqtSignal(str)         # Address: the TV shows a code now
    code_refused = pyqtSignal(str)        # Address: that wasn't the code
    failed = pyqtSignal(str, str)         # Address, what went wrong

    def __init__(self, parent=None, folder: str = FOLDER):
        super().__init__(parent)
        self._folder = folder
        self._loop = None
        self._remotes: dict[str, object] = {}
        self._connected: set[str] = set()

    def _run(self, work, host: str):
        if self._loop is None:
            self._loop = asyncio.new_event_loop()
            threading.Thread(target=self._loop.run_forever, name="tv-remote", daemon=True).start()

        async def guarded():
            try:
                await work()
            except Exception as e:
                logger.warning(f"TV remote: {type(e).__name__}: {e}")
                self.failed.emit(host, "The TV doesn't answer. Is it on?")
        asyncio.run_coroutine_threadsafe(guarded(), self._loop)

    def _remote(self, host: str):
        if host not in self._remotes:
            from androidtvremote2 import AndroidTVRemote
            self._remotes[host] = AndroidTVRemote(
                "NUC Dashboard", os.path.join(self._folder, "tv-cert.pem"), os.path.join(self._folder, "tv-key.pem"),
                host, loop=self._loop)
        return self._remotes[host]

    def open(self, host: str):
        """Connect; ends in ready, code_wanted or failed."""
        async def work():
            from androidtvremote2 import InvalidAuth
            if host in self._connected:
                self.ready.emit(host)
                return
            remote = self._remote(host)
            os.makedirs(self._folder, exist_ok=True)
            before = os.umask(0o077)  # The key lets anyone holding it use the TV
            try:
                await remote.async_generate_cert_if_missing()
            finally:
                os.umask(before)
            try:
                await self._connect(host)
            except InvalidAuth:
                await asyncio.wait_for(remote.async_start_pairing(), CONNECT_S)
                self.code_wanted.emit(host)
        self._run(work, host)

    async def _connect(self, host: str):
        remote = self._remote(host)
        await asyncio.wait_for(remote.async_connect(), CONNECT_S)
        remote.keep_reconnecting(lambda: self._connected.discard(host))
        self._connected.add(host)
        self.ready.emit(host)

    async def _reach(self, host: str) -> bool:
        """Connected, or connected now. Keys from the phone can come before the panel ever opened the remote."""
        if host in self._connected:
            return True
        from androidtvremote2 import InvalidAuth
        try:
            await self._remote(host).async_generate_cert_if_missing()
            await self._connect(host)
            return True
        except InvalidAuth:
            self.failed.emit(host, "Pair the TV on the dashboard's screen first")
            return False

    def enter_code(self, host: str, code: str):
        """The code the TV shows; ends in ready, code_refused or failed."""
        async def work():
            from androidtvremote2 import InvalidAuth
            try:
                await asyncio.wait_for(self._remote(host).async_finish_pairing(code), CONNECT_S)
            except InvalidAuth:
                self.code_refused.emit(host)
                return
            await self._connect(host)
        self._run(work, host)

    def press(self, host: str, key: str):
        """key: Android's name for it without KEYCODE_, such as DPAD_UP."""
        async def work():
            if await self._reach(host):
                self._remote(host).send_key_command(key)
        self._run(work, host)

    def launch(self, host: str, link: str):
        """Open an app by one of its links; see APPS."""
        async def work():
            if await self._reach(host):
                self._remote(host).send_launch_app_command(link)
        self._run(work, host)
