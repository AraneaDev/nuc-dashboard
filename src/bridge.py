"""
RemoteBridge stands between the window and the phone app's server: the window puts there what phones may see, and what a
phone wants comes out as a signal. ApiServerThread runs that server.
"""

import importlib
import logging
import threading
import time

from PyQt6.QtCore import QObject, QThread, pyqtSignal

from calendars import CalendarBook
from pagelist import BUILT_IN
from pairing import PairingManager
from photos import Photos

logger = logging.getLogger(__name__)

# What the phone app is made of, from the ground up. Python loads one thing at a time, and the window stands still meanwhile
PARTS = ('ssl', 'asyncio', 'http.cookies', 'email.message', 'anyio', 'typing_extensions', 'pydantic_core', 'pydantic.fields', 'pydantic.main',
         'starlette.requests', 'starlette.responses', 'jinja2', 'fastapi.openapi.models', 'fastapi', 'h11', 'uvicorn')
BREATH_S = 0.05         # Between two of those, for the window


class RemoteBridge(QObject):
    """What phones may see and ask. PhoneLink connects the signals; the attributes are replaced as a whole, never changed,
    because the server reads them from its own threads."""

    sig_turn = pyqtSignal(int)              # 1 for the next page, -1 for the one before
    sig_show_page = pyqtSignal(int)         # A page's number
    sig_screen = pyqtSignal(str, object)    # One of SCREEN_ACTIONS and what goes with it
    sig_quit_app = pyqtSignal()
    sig_system_action = pyqtSignal(str)     # One of SYSTEM_ACTIONS
    sig_container_action = pyqtSignal(str, str)     # One of CONTAINER_ACTIONS, container id
    sig_speedtest = pyqtSignal()
    sig_remote = pyqtSignal(str, str, str)  # Device id, one of REMOTE_ACTIONS, value
    sig_music = pyqtSignal(tuple, int, bool)    # A place in the library, a song in it or 0, and whether to shuffle
    sig_chat = pyqtSignal(str, dict)        # One of CHAT_ACTIONS and its body
    sig_heard = pyqtSignal(str, bool, object)   # What someone said, whether the screen goes along, and a Future for the answer
    sig_desk = pyqtSignal(str, object)      # One of DESK_ACTIONS and what goes with it
    sig_reminder = pyqtSignal(str, dict)    # One of REMINDER_ACTIONS and its body
    sig_share = pyqtSignal(dict)            # Something to show: title, text, link and photo
    sig_pair_code = pyqtSignal(str, str)    # Phone name, code to show on the dashboard
    sig_pair_done = pyqtSignal(bool)        # True when paired, False when given up
    sig_away = pyqtSignal(str)              # Name of a phone that comes in from outside

    def __init__(self, pairing=None):
        super().__init__()
        self.pairing = pairing or PairingManager()
        self.away = None            # Away and the PinStore, set by the app
        self.pin = None
        self.latest_data = {}
        self._lock = threading.Lock()
        # Set by the app: alert thresholds and a blocking container log reader
        self.thresholds = dict
        self.container_logs = None
        self.devices = list   # TVs and speakers that are on
        self.library = None   # People's own music, set by the app
        self.hearing = None   # Hearing, for phones that talk
        self.stations = list  # Radio: names and addresses
        self.kiosk_page = 0
        self.screen = {}            # ScreenRemote.state()
        self.report = ""            # The last one that was made on the screen, for a phone to copy
        self.desk = {'note': "", 'timer': {'state': 'idle', 'length': 0, 'ends': 0, 'left': 0}}    # Desk.snapshot()
        self.own = []               # Pages people made: id, layout and widgets
        self.calendars = CalendarBook("")      # The app puts its own ones here
        self.photos = Photos("")
        self.chat = {}              # Chat.snapshot(), replaced as a whole
        self.pages = [(p.id, p.name) for p in BUILT_IN]
        self.order = [p.id for p in BUILT_IN]       # As in the bar on the screen, hidden ones last
        self.hidden = []
        self.reminders = {'due': [], 'all': []}     # Reminders.due() and .all()
        self.speedtest = {'running': False}
        self.action = {'id': 0}

    def update_data(self, data: dict):
        """The newest snapshot of the worker."""
        with self._lock:
            self.latest_data = data

    def get_data(self):
        """None until the worker's first round is over."""
        with self._lock:
            return self.latest_data

    def set_speedtest(self, **fields):
        """running, failed, down, up, ping, when and history; ones that aren't given stay as they are."""
        with self._lock:
            self.speedtest = {**self.speedtest, **fields}

    def set_action(self, message: str, state: str):
        """state: 'busy', 'done' or 'failed'. Each call gets a new id so remotes notice it."""
        with self._lock:
            self.action = {'id': self.action['id'] + 1, 'message': message, 'state': state,
                           'at': time.time()}


class ApiServerThread(QThread):
    """Loads the phone app and serves it until the dashboard ends."""

    def __init__(self, bridge: RemoteBridge):
        super().__init__()
        self.bridge = bridge

    def run(self):
        """Whatever goes wrong here, the dashboard itself goes on: an exception that leaves a QThread ends the whole program."""
        try:
            for part in PARTS:
                importlib.import_module(part)
                time.sleep(BREATH_S)
            from api_server import PhoneApp
            PhoneApp(self.bridge).run()
        except Exception as e:
            logger.error(f"No phone app: {type(e).__name__}: {e}", exc_info=True)
