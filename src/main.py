"""
The dashboard's window, and where the program starts.

DashboardApp builds the pages and what lies over them, starts everything that runs in the background, and hands each
snapshot of the worker to the page that shows. Turning pages is up to Rotation, phones are up to PhoneLink.
"""

import argparse
import contextlib
import logging
import os
import signal
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler

from PyQt6 import sip
from PyQt6.QtCore import QEvent, QPoint, QRect, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFont, QFontDatabase
from PyQt6.QtWidgets import QApplication, QMainWindow, QVBoxLayout, QWidget

import agents
import lines
import look
import permissions
import report
from agents import installed as installed_agents
from approved import Approvals, Ask
from assistant import Assistant
from attention import Attention
from away import Away, home_address
from backup import bring_back
from backups import Backups
from bridge import ApiServerThread, RemoteBridge
from calendars import CalendarBook
from cast import CastHub
from chat import NO_CALENDAR, Chat
from checkup import Check, checkup
from commands import Commands
from config import ConfigManager
from context import about_page
from control import ControlServer, agent_socket_path
from database import DatabaseManager
from desk import Desk
from files import FOLDER, kept
from hearing import Hearing
from lock import PinStore
from logic import probes
from logic.coins import coins
from logic.docker import DockerManager
from logic.external import InfoManager, find_places, place_of
from logic.network import NetworkMonitor, run_speedtest
from logic.radio import find_stations, station_line, stations
from logic.system import SystemControl, SystemMonitor
from memory import Memory
from music import Library
from night import NightWatch
from options import value_of
from orders import HIDDEN, Order, Orders
from orders import read as read_orders
from pagebook import SHEETS, PageBook, Refused
from phone_link import PhoneLink
from phone_state import build_state
from photos import Photos
from readings import HISTORIES
from reminders import Reminders
from rotation import Rotation
from services import DataWorker
from styles import board_theme
from theme import FONT, LOOK, set_text_size
from tvremote import TvRemote
from ui.alerts import AlertOverlay, Notices
from ui.board import (
    HOME,
    NEWS,
    PAGES,
    REMOTE,
    Backdrop,
    CalendarPage,
    ContainersPage,
    HomePage,
    LogsPage,
    MarketsPage,
    NavRail,
    NetworkPage,
    NewsPage,
    OwnPage,
    RemotePage,
    SystemPage,
    assess,
    worst_tone,
)
from ui.board.backdrop import UNREADABLE
from ui.board.kit import tabular
from ui.board.night import NightScreen
from ui.board.view import ViewPage
from ui.boot import BootScreen
from ui.chat import ChatPanel
from ui.dialogs import (
    AgentsDialog,
    ArrangeDialog,
    AwayDialog,
    BackupDialog,
    CalendarDialog,
    CalendarsDialog,
    CommandDialog,
    ControlsDialog,
    CryptoDetailDialog,
    DayDialog,
    FolderDialog,
    LogDialog,
    MusicDialog,
    NetworkInfoDetailDialog,
    NewPageDialog,
    NewsDetailDialog,
    NoteDialog,
    Offers,
    OwnPageDialog,
    PermissionsDialog,
    PhotoDialog,
    PlaceDialog,
    ProcessDetailDialog,
    ReportDialog,
    RestoreDialog,
    SettingsDialog,
    SetupDialog,
    SitesDialog,
    StationDialog,
    StorageDetailDialog,
    SystemDetailDialog,
    TimerDialog,
    UsageDialog,
    VoiceDialog,
    WeatherDetailDialog,
    WidgetDialog,
)
from ui.dialogs.confirm import ask
from ui.gestures import INPUT, TouchRouter
from ui.keyboard import Keyboard
from ui.layers import NIGHT, TOAST, open_slabs, restack
from ui.lock import LockScreen, ask_pin
from ui.pager import Pager
from ui.shade import Shade
from ui.utils import picture_of
from upgrade import bring_along
from version import VERSION
from views import read as read_view
from views import values
from voice import Voice
from workers import AsyncActionWorker, DataLoaderWorker

logger = logging.getLogger(__name__)

FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "fonts")
SCREEN = (1280, 720)
SAID_BACK = ('timer', 'music', 'speedtest', 'remote')      # Buttons on a view that give a message
HISTORY_REFRESH_S = 60     # How often a day or week chart is read again
PHONES_MS = 2500           # The phone app loads once the first figures are there
HOME_SCRIM = 0.0           # Wallpaper at full strength on Home
PAGE_SCRIM = 0.72          # Dimmed behind charts and lists
DAY_MS = 24 * 60 * 60 * 1000
AGENTS_MS = 5 * 60 * 1000
A_WHILE_S = 20             # Someone may have walked away: the voice says when it is done
CERTIFICATE_SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts', 'make-certs.sh')
WRONG_S = 60 * 60          # Between two messages that something went wrong in the program
RESTART = 75               # The exit code that makes run.sh start the dashboard again
LOG_BYTES, LOG_FILES = 2_000_000, 3     # A full log makes room for a new one; so many old ones stay


class DashboardApp(QMainWindow):
    """The main window: full screen, without a frame, above everything else."""

    went_wrong = pyqtSignal()          # A mistake somewhere in the program; may come from any thread
    data_shown = pyqtSignal(dict)      # The newest figures, for a sheet that follows them

    def __init__(self, windowed: bool = False):
        """windowed: an ordinary window, to try it out on a desktop."""
        super().__init__()
        self.setWindowTitle("NUC Dashboard")
        self.around = None      # Black, where a screen has another shape
        if windowed:
            self.setFixedSize(*SCREEN)
        else:
            self._fill_screen()
        self.boot = BootScreen(self)
        self.show()
        self.boot.step(0.1, "Starting")

        # Grab keyboard focus for shortcuts
        self.activateWindow()
        self.setFocus()

        self._last_data = None  # The newest snapshot, for the page that shows next
        self._page_data = {}    # Which snapshot each page shows
        self._cold = []         # Pages that were never laid out
        self._night_screen = None
        self._history_at = 0    # When a day or week chart was read last
        self._updating = self._measuring = False     # Updates being installed, a speed test on its way
        self.exit_code = 0
        self.warm_timer = QTimer(self)
        self.warm_timer.timeout.connect(self._warm_up)

        # Initialize managers
        self.config = ConfigManager()
        self.book = PageBook(self.config)
        self.night = NightWatch(lambda: self.config.get('night'))
        self.docker_mgr = DockerManager()
        self.sys_mon = SystemMonitor()
        self.net_mon = NetworkMonitor()
        self.info_mgr = InfoManager()
        self.sys_control = SystemControl()
        self.rights: permissions.State | None = None        # What it may do as root, once that was looked up
        self.db = DatabaseManager()
        self.pin = PinStore()
        self.away = Away()
        self.desk = Desk()
        self.calendars = CalendarBook()
        self.photos = Photos()
        self.approvals = Approvals()
        self.memory = Memory()
        self.orders = Orders()
        self.attention = Attention(enabled=lambda: value_of(self.config, 'assistant.remarks'), parent=self, limits=self.thresholds)
        self.reminders = Reminders(before=lambda: value_of(self.config, 'reminders.before'), parent=self)
        self.boot.step(0.4, "Building the pages")

        self._certificate_waits = []
        self._told_wrong, self._wrong_waits = None, False
        self.went_wrong.connect(self._tell_wrong)
        self.backups = Backups(self)
        self.backups.failed.connect(lambda why: self.tell(why, alarm=True))
        self.bridge = RemoteBridge()     # Pages and workers report to it, for the phones
        self.bridge.away, self.bridge.pin = self.away, self.pin
        self.bridge.pairing.removed = self._phone_removed

        # Setup UI
        self._text_size = self.config.get_nested('ui', 'text_size')
        set_text_size(self._text_size)
        self.notices = Notices(self)
        self.commands = Commands(self)
        self.chat = Chat(self.commands, installed_agents(), self.config, self)
        self.chat.calendar_readers = self.calendars.may_read
        self.chat.memory = self.memory.for_agent
        self.setup_ui()
        self.apply_styles()
        self.setup_layers()
        self.voice = Voice(self.config, self.cast, lambda: self.is_dark or self.night.nobody_up(), self._load, self)
        self.voice.changed.connect(self._show_voice)
        self.hearing = Hearing(self.config, self._load, self)
        self.assistant = Assistant(self)
        self.boot.step(0.8, "Reading the server")

        # Load history from database
        self._load_history_from_db()

        # Start data worker
        self.worker = DataWorker(
            self.docker_mgr, self.sys_mon, self.net_mon, self.info_mgr,
            db_manager=self.db, calendars=self.calendars, photos=self.photos, approvals=self.approvals, parent=self
        )
        self.worker.data_ready.connect(self.update_ui)
        self.worker.alert_triggered.connect(self.handle_alert)
        self.worker.start()

        # Connect slide change to force update visible slide
        self.stack.currentChanged.connect(self._on_slide_changed)
        self._apply_pace()
        self.rotation.start()

        # Drives the fill bar on the active tab and the rail clock
        self.rail_timer = QTimer(self)
        self.rail_timer.timeout.connect(self._update_rail)
        self.rail_timer.start(200)

        self._on_slide_changed(self.stack.currentIndex())

        QApplication.instance().installEventFilter(self)

        # Darkens the screen at night
        self.night_timer = QTimer(self)
        self.night_timer.timeout.connect(self._check_night)
        self.night_timer.start(5000)

        # Old rows go once a day, and once now
        self.cleanup_timer = QTimer(self)
        self.cleanup_timer.timeout.connect(self._run_daily_cleanup)
        self.cleanup_timer.start(DAY_MS)

        # Agents that are installed or logged in meanwhile
        self.agents_timer = QTimer(self)
        self.agents_timer.timeout.connect(self.look_for_agents)
        self.agents_timer.start(AGENTS_MS)

        # Phones
        self.phone = PhoneLink(self, self.bridge)
        self.api_thread = ApiServerThread(self.bridge)
        QTimer.singleShot(PHONES_MS, self.api_thread.start)

        self.desk.over.connect(self._timer_over)
        self.desk.changed.connect(self._show_desk)
        self._show_desk()
        self.desk.start()
        self.assistant.start()
        self.voice.refresh()

        # The command line, and AI agents
        self.control = ControlServer(self.commands.run, self)
        self.control.start()
        self.agent_control = ControlServer(self.chat.from_agent, self, agent_socket_path())
        self.agent_control.start()

        self._run_daily_cleanup()

        logger.info(f"Dashboard {VERSION} started")

    def _fill_screen(self):
        """In the middle of the screen, above everything, out of reach of the window manager."""
        kiosk = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.BypassWindowManagerHint)
        screen = QApplication.primaryScreen().geometry()
        place = QRect(QPoint(0, 0), QSize(*SCREEN))
        place.moveCenter(screen.center())
        if place.width() < screen.width() - 1 or place.height() < screen.height() - 1:
            self.around = QWidget(None, kiosk)
            self.around.setStyleSheet("background: black;")
            self.around.setGeometry(screen)
            self.around.show()
        self.setWindowFlags(kiosk)
        self.setGeometry(place)

    def setup_ui(self):
        """Build the board: a sliding stack of pages above the navigation rail."""
        # The backdrop stays still while pages slide over it
        self.backdrop = Backdrop()
        layout = QVBoxLayout(self.backdrop)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.setCentralWidget(self.backdrop)

        self.rail = NavRail(PAGES)
        self.rail.tab_clicked.connect(self.open_page)
        layout.addWidget(self.rail)
        self.rail.playing_clicked.connect(lambda: self.open_page(REMOTE))
        self.rail.arrange_wanted.connect(self.show_arrange)
        self.stack = Pager()
        self.rotation = Rotation(self.book, self.config, self.stack, lambda: bool(self._night_screen or open_slabs(self)), self)
        self.stack.about_to_show.connect(self._prepare_page)
        self.stack.travelling.connect(self._on_travel)
        layout.addWidget(self.stack, 1)

        self.home_page = HomePage(
            thresholds_provider=self.thresholds,
            place_provider=lambda: self.config.get_nested('location', 'name') or "",
            figures=self.config.get_nested('ui', 'figures'))
        self.home_page.figures_moved.connect(lambda keys: self._keep('figures', keys))
        self.home_page.figures_wanted.connect(lambda: self.show_arrange(tab=1))
        self.home_page.navigate.connect(self.open_page)
        self.home_page.controls_wanted.connect(self.show_controls)
        self.home_page.weather_requested.connect(self.show_weather_detail)
        self.home_page.place_wanted.connect(self.choose_place)

        self.cast = CastHub(self)
        self.library = Library(self.config, parent=self)
        self.cast.play_from(self.library)
        self.tv = TvRemote(self)
        self.remote_page = RemotePage(self.cast, self.tv, lambda: stations(self.config.get_nested('radio', 'stations')), self.library)
        self.remote_page.music_wanted.connect(self.play_music)
        self.remote_page.photo_changed.connect(self.backdrop.set_photo)
        self.remote_page.stations_moved.connect(self._keep_stations)
        self.remote_page.stations_wanted.connect(lambda: self.show_settings("Music"))
        self.cast.changed.connect(self._show_playing)
        self.cast.failed.connect(self._remote_failed)
        self.tv.failed.connect(lambda _host, reason: self._remote_failed(reason))
        self.cast.start()
        self.library.refresh()

        self.system_page = SystemPage(thresholds_provider=self.thresholds)
        self.system_page.system_detail_requested.connect(self.show_system_detail)
        self.system_page.processes_requested.connect(self.show_process_detail)
        self.system_page.storage_requested.connect(self.show_storage_detail)
        self.system_page.history_requested.connect(self._load_metric_history)

        self.containers_page = ContainersPage(order=self.config.get_nested('ui', 'containers'))
        self.containers_page.order_changed.connect(lambda names: self._keep('containers', names))
        self.containers_page.restart_requested.connect(self.restart_container)
        self.containers_page.start_requested.connect(self.start_container)
        self.containers_page.stop_requested.connect(self.stop_container)
        self.containers_page.logs_requested.connect(self.show_logs)

        self.network_page = NetworkPage()
        self.network_page.speedtest_requested.connect(self.run_speedtest)
        self.network_page.connections_requested.connect(self.show_network_info_detail)
        self.network_page.history_requested.connect(self._load_metric_history)

        self.markets_page = MarketsPage(order=self.config.get_nested('ui', 'quotes'),
                                        coins=coins(self.config.get_nested('crypto', 'coins')))
        self.markets_page.order_changed.connect(lambda keys: self._keep('quotes', keys))
        self.markets_page.detail_requested.connect(self.show_crypto_detail)
        self.markets_page.article_clicked.connect(self.show_news_detail)

        self.news_page = NewsPage()
        self.news_page.article_clicked.connect(self.show_news_detail)
        self.news_page.photo_changed.connect(self.backdrop.set_photo)

        self.logs_page = LogsPage()
        self.logs_page.entry_requested.connect(lambda title, text: LogDialog(title, text, self).exec())

        self.ai_page = OwnPage(self.book.pages['ai'], self.thresholds, fixed=True)
        self.ai_page.wanted.connect(self._open_from_widget)

        self.calendar_page = CalendarPage()
        self.calendar_page.day_requested.connect(self.show_day)
        self.calendar_page.calendars_requested.connect(self.edit_calendars)
        self.calendar_page.weather_requested.connect(self.show_weather_detail)

        self.pages = [
            self.home_page, self.remote_page, self.system_page, self.containers_page, self.network_page,
            self.markets_page, self.news_page, self.logs_page, self.ai_page, self.calendar_page,
        ]
        for page in self.pages:
            self.stack.addWidget(page)
        self._own_pages = {}        # Id -> the page someone made, as it stands in the pager
        self._apply_order()
        self.stack.setCurrentIndex(self.book.number(self.book.main))

    def setup_layers(self):
        """What lies over the pages: shade, keyboard, toasts and the lock screen."""
        self.alert_overlay = AlertOverlay(self, self.notices)
        self.keyboard = Keyboard(self)
        self.lock_screen = LockScreen(self.pin, self)
        self.shade = Shade(self, self.cast, self.notices)
        self.shade.dark_wanted.connect(self.darken)
        self.shade.pause_changed.connect(self.rotation.pause)
        self.shade.large_changed.connect(self.set_large_text)
        self.shade.lock_wanted.connect(self.lock_screen.lock)
        self.shade.arrange_wanted.connect(self.show_arrange)
        self.shade.settings_wanted.connect(self.show_settings)
        self.chat_panel = ChatPanel(self, self.chat, self.looking_at)
        self.shade.chat_wanted.connect(lambda: self.chat_panel.ask(False))
        self.shade.mute_wanted.connect(lambda: self.keep_voice('muted', not value_of(self.config, 'voice.muted')))
        self.shade.reminders_wanted.connect(lambda: self.assistant.open_reminders())
        self.shade.controls_wanted.connect(self.show_controls)
        self.shade.can_ask = lambda: self.assistant.errands.possible
        self.shade.why_wanted.connect(lambda notice: self.assistant.open_notice(notice))
        self.notices.changed.connect(lambda: self.rail.set_unread(self.notices.unread))
        self.shade.opening.connect(self._fill_shade)
        self.rail.shade_wanted.connect(self.shade.open)

        self.touch = TouchRouter(self, self.stack, self.shade)
        self.touch.touched.connect(self._touched)
        self.touch.field_tapped.connect(self.keyboard.open_for)
        self.touch.left_field.connect(self.keyboard.close_keys)
        self.touch.two_tapped.connect(self.toggle_chat)
        restack(self)

    # ------------------------------------------------------------ the assistant
    def toggle_chat(self):
        """Two fingers, on any page or sheet: ask about what is on the screen."""
        if self._night_screen or self.lock_screen.is_open or not self._last_data:
            return
        if self.chat_panel.is_open:
            self.chat_panel.reject()
            return
        sheets = open_slabs(self)
        if sheets and hasattr(sheets[-1], 'two_fingers') and sheets[-1].two_fingers():
            return
        if not any(getattr(s, 'private', False) for s in sheets):
            self.keyboard.close_keys()
            if self.shade.is_open:
                self.shade.reject()
            self.chat_panel.ask(True)

    def looking_at(self, page: str | None = None) -> tuple[str, str] | None:
        """The name of the sheet or page on the screen and what it shows; None when there is nothing to tell."""
        if page is None:
            sheets = [s for s in open_slabs(self) if hasattr(s, 'about')]
            if sheets:
                name, shown = sheets[-1].about()
                if getattr(sheets[-1], 'secret', False):
                    return "a sheet", "It shows what a command said, and the person keeps that private."
                hidden = getattr(sheets[-1], 'tells_events', False) and not self.chat.may_read_calendar()
                return name, NO_CALENDAR if hidden else shown
            page = self.book.ids[self.stack.currentIndex()]
        try:
            state = self.remote_state()
            if not self.chat.may_read_calendar():
                state['calendar'] = NO_CALENDAR
            return about_page(self.book, page, state, self.view_values(page))
        except Refused:
            return None

    def standing_orders(self) -> list[Order]:
        """What people asked to keep an eye on."""
        return read_orders(self.config.get_nested('assistant', 'orders'))

    def is_secret(self, order: Order) -> bool:
        """Whether an agent may not know how it stands."""
        return bool(order.ask) and not self.approvals.readable(order.ask)

    def view_values(self, page: str) -> list[dict] | None:
        """What the blocks of a view show, as far as an agent may know; None for another page."""
        blocks = self.book.pages[page].blocks if page in self.book.pages else ""
        return values(read_view(blocks), self._last_data or {}, bool(self.config.get_nested('assistant', 'logins')),
                      self.approvals.readable) if blocks else None

    # ------------------------------------------------------------ your own order
    def thresholds(self) -> dict:
        """The limits for alerts, from the settings."""
        return self.config.get('alerts') or {}

    def _keep(self, key: str, value):
        """Remember a choice about how the dashboard looks."""
        self.config.set_nested('ui', key, value=value)
        self.config.save()

    def _apply_order(self):
        self._place_own_pages()
        self.stack.order = [self.book.number(p) for p in self.book.shown]
        self.rail.set_order(self.stack.order)
        self.rail.set_groups([(g.name, [self.book.number(p) for p in g.pages]) for g in self.book.groups])
        self.bridge.own = [{'id': p.id, 'layout': p.layout, 'widgets': list(p.widgets)} for p in self.book.own]
        self.bridge.order, self.bridge.hidden = [*self.book.shown, *self.book.hidden], list(self.book.hidden)

    def _place_own_pages(self):
        """Build the pages people made as the page book has them now. They come after the built-in ones."""
        wanted, there = {p.id: p for p in self.book.own}, self._own_pages
        if list(there.items()) and [w.page for w in there.values()] == list(wanted.values()) or not there and not wanted:
            return
        self.stack.settle()
        index, built_in = self.stack.currentIndex(), len(PAGES)
        current = self.pages[index].page.id if index >= built_in else None
        self.stack.blockSignals(True)
        for widget in there.values():
            self.stack.removeWidget(widget)
        self._own_pages = {}
        for key, page in wanted.items():
            widget = there.pop(key, None)
            if widget is None or widget.page != page:
                if widget:
                    widget.deleteLater()
                widget = ViewPage(page, self.thresholds) if page.blocks else OwnPage(page, self.thresholds)
                widget.wanted.connect(self._open_from_widget)
                if page.blocks:
                    # After the click is done: the answer may replace the button
                    widget.pressed.connect(lambda words: QTimer.singleShot(0, lambda: self.press(words)))
                    widget.asked.connect(lambda what: QTimer.singleShot(0, lambda: self.show_command(what)))
                else:
                    widget.place_wanted.connect(lambda place, k=key: self.choose_widget(k, place))
            self._own_pages[key] = widget
            self.stack.addWidget(widget)
        for widget in there.values():
            widget.deleteLater()
        self.pages[built_in:] = self._own_pages.values()
        for number in [n for n in self._page_data if n >= built_in]:
            del self._page_data[number]
        self._cold = [n for n in self._cold if n < built_in]
        self.rail.set_pages([self.book.name(p) for p in self.book.ids])
        self.bridge.pages = [(p, self.book.name(p)) for p in self.book.ids]
        if current:
            index = self.book.number(current if current in wanted else self.book.main)
        self.stack.setCurrentIndex(index)
        self.stack.blockSignals(False)
        if current and self._last_data:
            self._on_slide_changed(index)

    def press(self, words: list[str]):
        """What a button on a view does. The words are fixed at the press, whatever happens to the view meanwhile."""
        problem = self.commands.button_problem(words)
        if problem:
            self.tell(problem, alarm=True)       # What it is about may be gone by now
            return
        question = self.commands.question(words)
        if question and not ask(*question, self):
            return
        answer = self.commands.run(words)
        if not answer['ok'] or words[0].lower() in SAID_BACK:       # The rest shows by itself
            self.tell(answer['text'], alarm=not answer['ok'])

    def show_command(self, what: Ask):
        """The sheet on which a person reads a command of a view, and says yes or no."""
        CommandDialog(what, self.approvals, (self._last_data or {}).get('no_commands') or "", self).exec()

    def _open_from_widget(self, kind: str, what):
        """A tap on a widget opens what is behind it."""
        if kind == 'page':
            self.show_page(what)
        elif kind == 'weather':
            self.show_weather_detail(what)
        elif kind == 'place':
            self.choose_place()
        elif kind == 'usage':
            UsageDialog(what, self).exec()
        elif kind == 'timer':
            TimerDialog(self.desk, self).exec()
        elif kind == 'note':
            NoteDialog(self.desk, self).exec()
        elif kind == 'sites':
            dialog = SitesDialog(self.config, self._last_data or {}, self)
            self.data_shown.connect(dialog.fill)
            dialog.exec()
        elif kind == 'calendar':
            if not self.calendars.all():
                self.edit_calendars()
                return
            dialog = CalendarDialog((self._last_data or {}).get('calendar') or {}, self)
            self.data_shown.connect(dialog.fill)
            dialog.edit_wanted.connect(self.edit_calendars)
            dialog.exec()
        elif kind == 'photo':
            PhotoDialog(self.photos, what, self).exec()

    def show_day(self, day):
        """Everything of one day in the calendars."""
        DayDialog((self._last_data or {}).get('calendar') or {}, day, self).exec()

    def edit_calendars(self):
        """The list of calendars, with who may read them."""
        dialog = CalendarsDialog(self.calendars, self.chat.snapshot()['agents'], self._last_data or {}, self)
        self.data_shown.connect(dialog.fill)
        dialog.exec()

    # ------------------------------------------------------------ timer and note
    def _show_desk(self):
        """The timer or the note changed."""
        self.bridge.desk = self.desk.snapshot()
        if self._last_data:
            self.update_ui(self._last_data)

    def _timer_over(self, message: str):
        """It stays until someone touches it, at night too."""
        if self._night_screen:
            self.alert_overlay.layer = NIGHT + 1
        self.alert_overlay.say(message, alarm=True, ms=0)
        self.voice.say(lines.TIMER_OVER, 'timer')
        self.bridge.set_action(message, 'done')

    # ---------------------------------------------------------------- the voice
    def _show_voice(self):
        self.shade.show_voice(self.voice.enabled, bool(value_of(self.config, 'voice.muted')))

    def keep_voice(self, key: str, value):
        """A setting of the voice, from its sheet or the shade. It counts at once."""
        self.config.set_nested('voice', key, value=value)
        self.config.save()
        self.voice.problem = ""
        self.voice.refresh()

    def keep_hearing(self, on: bool):
        """Whether phones can talk to the dashboard. The first time that takes a download."""
        self.config.set_nested('hearing', 'enabled', value=on)
        self.config.save()
        if on and not self.hearing.ready:
            self.hearing.install()
        self.hearing.refresh()

    def show_voice(self):
        """The sheet of the voice."""
        VoiceDialog(self.voice, self.config, self.keep_voice, self, self.hearing, self.keep_hearing).exec()

    # ---------------------------------------------------------------- people's own music
    def play_music(self, place: tuple, song: int = 0, shuffle: bool = False) -> int:
        """What stands at a place in the library, from this song on. Gives how many songs that is."""
        songs, at = self.library.queue(place, song, shuffle) if self.library.enabled else ([], 0)
        if songs:
            self.cast.play_songs(songs, at)
        return len(songs)

    def _keep_music(self, key: str, value):
        self.config.set_nested('music', key, value=value)
        self.config.save()
        self.library.refresh()

    def _choose_folder(self, area: str = "Music", ask: str = "Where is your music?") -> str:
        dialog = FolderDialog(self._load, self, area, ask)
        return dialog.path if dialog.exec() else ""

    def show_report(self):
        """The sheet with a report. A phone can copy what stands there."""
        self.bridge.report = ""
        size = self.screen().size() * self.screen().devicePixelRatio()
        screen = (size.width(), size.height(), scale_for(size.width(), size.height()))
        checks = [(check.name, check.there) for check in self.checkup()]

        def load(then):
            def came(text):
                self.bridge.report = text
                then(text)
            self._load(lambda: report.make(screen, checks), came, lambda _error: then(None))
        ReportDialog(load, report.save, bool(self.bridge.pairing.devices()), self).exec()

    def _tell_look(self):
        """Something in look.json couldn't be used: say so at every start, as it was changed by hand."""
        wrong = [*LOOK.wrong, *UNREADABLE]
        for line in wrong:
            logger.warning(f"Not used from look.json: {line}")
        if wrong:
            self.tell(f"Look: {wrong[0]}" + (" More with “nucdash look”." if len(wrong) > 1 else ""))

    def _tell_wrong(self):
        """A mistake behind a button: say so once an hour at most, as the same one may come back every second."""
        self._wrong_waits = bool(self._night_screen or self.lock_screen.is_open)       # Nobody would see it, or could tap it
        now = time.monotonic()
        if not self._wrong_waits and (self._told_wrong is None or now - self._told_wrong > WRONG_S):
            self._told_wrong = now
            self.alert_overlay.say("Something went wrong here. Tap to make a report", alarm=True, tap=self.show_report)

    def show_backup(self):
        """The sheet with backups."""
        BackupDialog(self.backups, lambda: self._choose_folder("Backup", "Where do backups go?"), self.bring_back, self).exec()

    def bring_back(self, name: str):
        """Show what is in a backup, and after a yes restart with it."""
        sheet = RestoreDialog(name, lambda password, then: self.backups.read(name, password, then), self)
        sheet.exec()
        if not sheet.found or not self.pin_given():
            return

        def ready(failed):
            if failed:
                self.tell(str(failed), alarm=True)
            else:
                self.restart_app()
        try:
            self.backups.restore(sheet.found, ready)
        except Refused as e:
            self.tell(str(e), alarm=True)

    def show_music(self):
        """The sheet with the folders."""
        MusicDialog(self.library, self.config, self._keep_music, self._choose_folder, self).exec()

    def choose_widget(self, page: str, place: int):
        """Ask what goes in a place of a page someone made."""
        dialog = WidgetDialog(self.book.pages[page].widgets[place - 1], self._last_data or {}, self,
                              self.thresholds)
        dialog.page_wanted.connect(lambda: self.edit_page(page))
        if dialog.exec():
            self.book.put(page, place, dialog.widget)
            self._keep_pages()

    def edit_page(self, page: str):
        """The name and layout of a page someone made."""
        if OwnPageDialog(self.book, page, self).exec():
            self._keep_pages()

    def add_page(self):
        """Make a page out of the ready ones, or an empty one, and go to it."""
        dialog = NewPageDialog(self.book, self._last_data or {}, self, self.thresholds)
        if not dialog.exec():
            return
        if not dialog.page:
            dialog = OwnPageDialog(self.book, None, self)
            if not dialog.exec():
                return
        if dialog.page:
            self._keep_pages()
            self.show_page(dialog.page)

    def _keep_pages(self):
        """Someone changed the pages on the screen."""
        self.config.save()
        self._apply_order()
        self.rotation.restart()

    def apply_settings(self):
        """Put the config on the screen after it changed."""
        self._apply_order()
        for sheet in open_slabs(self):       # One about the pages may be open under the chat
            if hasattr(sheet, 'follow'):
                sheet.follow()
        self._apply_pace()
        self._apply_text_size()
        self.home_page.show_figures(self.config.get_nested('ui', 'figures'))
        self.containers_page.set_order(self.config.get_nested('ui', 'containers'))
        self.markets_page.set_order(self.config.get_nested('ui', 'quotes'))
        self.remote_page.show_stations()
        self.voice.refresh()
        self.hearing.refresh()
        self.library.refresh()
        self.rotation.paused = bool(value_of(self.config, 'display.paused'))
        self.rotation.restart()

    def _keep_figures(self, keys: list):
        self._keep('figures', keys)
        self.home_page.show_figures(keys)

    def _keep_stations(self, order: list):
        self.config.set_nested('radio', 'stations', value=[station_line(s) for s in order])
        self.config.save()

    def show_arrange(self, tab: int = 0):
        """tab: 0 for the pages, 1 for the figures on Home."""
        dialog = ArrangeDialog(self.book, value_of(self.config, 'ui.figures'), self, tab)
        dialog.pages_changed.connect(self._keep_pages)
        dialog.figures_changed.connect(self._keep_figures)
        dialog.page_wanted.connect(self.add_page)
        dialog.exec()

    # -------------------------------------------------------- for the command line
    def show_page(self, page: str):
        """By its id, or the sheet that goes by one."""
        if page in SHEETS:
            self.show_controls()
        else:
            self.open_page(self.book.number(page))

    def remote_state(self) -> dict:
        """What a phone would get now."""
        return build_state(self.bridge.get_data(), self.bridge)

    @property
    def last_data(self) -> dict | None:
        """The newest snapshot; None until the first one."""
        return self._last_data

    def findings(self) -> list[str]:
        """What needs attention, as Home says it."""
        return [f.text for f in assess(self._last_data or {}, self.thresholds())]

    def control_device(self, key: str, action: str, value: str):
        """A TV or speaker; see PhoneLink."""
        self.phone.control_device(key, action, value)

    def restart_soon(self):
        """A moment later, so whoever asked gets an answer first."""
        QTimer.singleShot(300, self.restart_app)

    # ------------------------------------------------------------------ the shade
    def _fill_shade(self):
        self.shade.refresh(self.rotation.paused, self.config.get_nested('ui', 'text_size') == 'large')

    def set_large_text(self, on: bool):
        """From the shade."""
        self._keep('text_size', 'large' if on else 'normal')
        self._apply_text_size()

    def _apply_text_size(self):
        size = self.config.get_nested('ui', 'text_size')
        if size != self._text_size:
            self._text_size = size
            set_text_size(size)
            self.apply_styles()

    def pin_given(self) -> bool:
        """Ask for the PIN, if there is one."""
        return ask_pin(self.pin, self)

    def _show_playing(self):
        playing = next((d for d in self.cast.devices() if d.playing), None)
        on_remote = self.stack.currentIndex() == REMOTE
        self.rail.set_playing((playing.title or playing.app or playing.name) if playing and not on_remote else "")

    def handle_alert(self, message, timestamp):
        """Handle incoming alert from DataWorker."""
        self.tell(message, alarm=True)       # The dark screen has its own way to show it
        self.assistant.hear(message)

    # --------------------------------------------------------------- night mode
    def _check_night(self):
        dark = self.night.is_dark()
        if dark and not self._night_screen:
            self.alert_overlay.hide_alert()
            self._night_screen = NightScreen(self)
            self._night_screen.woken.connect(self._woken)
            self._night_screen.show()
            self.stack.settle()
            self.backdrop.hide()        # Hidden pages rest. Whatever moves on one that shows would have the dark screen painted again
            self.assistant.went_dark()
            restack(self)
        elif not dark and self._night_screen:
            self._wake()

    @property
    def is_dark(self) -> bool:
        """Whether the dark screen covers everything."""
        return self._night_screen is not None

    def light(self):
        """Someone asked for the light, from a phone."""
        self._wake()

    def darken(self):
        """Someone asked for the dark."""
        if self.night.bedtime():
            self.voice.answer(lines.GOOD_NIGHT, at_night=True)
        self.night.darken()
        self._check_night()

    def _woken(self):
        """By a finger, so someone is looking."""
        self._wake()
        self.assistant.after_waking()

    def _wake(self):
        screen, self._night_screen = self._night_screen, None
        if not screen:
            return
        self.night.touch()
        self.alert_overlay.hide_alert()
        self.alert_overlay.layer = TOAST
        self.backdrop.show()
        screen.hide()
        screen.deleteLater()
        if self._last_data:
            self.update_ui(self._last_data)

    # ---------------------------------------------------------- chart history
    def _load_metric_history(self, hours):
        """Read a day or a week of metrics on a background thread and hand them to the page."""
        page = self.pages[self.stack.currentIndex()]
        self._history_at = time.time()

        self._load(lambda: self.db.get_metrics_buckets(hours), lambda buckets: page.set_history(hours, buckets))

    def _load(self, fetch, then=None, failed=None):
        """Run fetch on a thread of its own, and then() with what it gives on this one."""
        def run():
            try:
                return fetch()
            finally:
                self.db.close()  # The connection belongs to that thread

        worker = DataLoaderWorker(run, parent=self)
        if then:
            worker.data_loaded.connect(then)
        if failed:
            worker.error_occurred.connect(failed)
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def _refresh_view_history(self, page: ViewPage):
        """Read what the longer charts of a view show, now and then."""
        ranges = page.ranges_wanted()
        if not ranges or time.time() - page.history_at <= HISTORY_REFRESH_S:
            return
        page.history_at = time.time()

        def fetch():
            series = {hours: self.db.get_metrics_buckets(hours) for hours in {h for r, h in ranges if r in HISTORIES}}
            return {(r, hours): series[hours].get(HISTORIES[r][1]) or [] if r in HISTORIES else self.db.get_reading_buckets(r, hours)
                    for r, hours in ranges}
        self._load(fetch, lambda found: page in self.pages and page.show_history(found))        # The view may have changed meanwhile

    def _refresh_metric_history(self):
        page = self.pages[self.stack.currentIndex()]
        if isinstance(page, ViewPage):
            self._refresh_view_history(page)
        hours = getattr(getattr(self.pages[self.stack.currentIndex()], 'ranges', None), 'hours', 0)
        if hours and time.time() - self._history_at > HISTORY_REFRESH_S:
            self._load_metric_history(hours)

    def run_speedtest(self):
        """Measure the internet connection; the result shows on the Network page."""
        if self._measuring:
            return
        self._measuring = True
        self.network_page.set_speedtest_running()
        self.bridge.set_speedtest(running=True)
        self._load(run_speedtest, self._show_speedtest, lambda _error: self._show_speedtest(None))

    def _show_speedtest(self, result: dict | None):
        """result: bits per second and milliseconds; None when the test failed."""
        self._measuring = False
        if not result:
            self.network_page.update_speedtest_results(0, 0, 0)
            self.bridge.set_speedtest(running=False, failed=True)
            return
        self.bridge.set_speedtest(running=False, failed=False)
        self.db.save_speedtest(result['download'] / 1e6, result['upload'] / 1e6, result['ping'])
        self._load_speedtest_history()

    def _load_speedtest_history(self):
        """Show the last speed tests on the Network page and the phones."""
        history = self.db.get_speedtest_history(limit=10)
        if not history:
            return
        history = list(reversed(history))  # Oldest first
        self.network_page.update_speedtest_history(
            [{'download': h['download_mbps'], 'upload': h['upload_mbps']} for h in history])
        self.bridge.set_speedtest(history=[round(h['download_mbps'] or 0) for h in history])
        last = history[-1]
        when = None
        with contextlib.suppress(ValueError, TypeError):
            when = datetime.fromisoformat(str(last['timestamp'])).replace(tzinfo=UTC).timestamp()
        self.network_page.update_speedtest_results(
            last['download_mbps'], last['upload_mbps'], last.get('ping_ms') or 0, when)
        self.bridge.set_speedtest(down=round(last['download_mbps'] or 0), up=round(last['upload_mbps'] or 0),
                                  ping=round(last.get('ping_ms') or 0), when=when)

    def start_system_update(self):
        """Install the updates that are waiting."""
        if self._updating:
            return
        self._updating = True

        def ended(worked):
            self._updating = False
            self.worker.check_updates()
            self.voice.say(lines.UPDATED if worked else lines.NOT_UPDATED, 'updates')
        self._execute_async_action(self.sys_control.update_system, "Installing system updates…", ended=ended)

    def show_controls(self):
        """The Controls sheet, and then what someone said yes to. Not twice, and not behind the lock."""
        if self.lock_screen.is_open or any(isinstance(s, ControlsDialog) for s in open_slabs(self)):
            return
        sheet = ControlsDialog((self._last_data or {}).get('updates'), self, self.rights and self.rights.may, self.allowed)
        sheet.exec()
        if sheet.wanted is None or sheet.wanted in ('reboot', 'shutdown') and not self.pin_given():
            return
        {'update': self.start_system_update, 'docker': self.restart_docker, 'network': self.restart_networking, 'restart': self.restart_app,
         'quit': self.close, 'reboot': self.reboot, 'shutdown': self.shut_down}[sheet.wanted]()

    def show_news_detail(self, article_data):
        """The story, to read."""
        NewsDetailDialog(article_data, self, self.news_page.photo_of(article_data)).exec()

    def show_weather_detail(self, weather_data):
        """The hours and days ahead."""
        WeatherDetailDialog(weather_data, self).exec()

    def find_place(self) -> dict | None:
        """Ask for a place by its name; None when someone closed the sheet."""
        dialog = PlaceDialog(find_places, self._load, self)
        dialog.exec()
        return dialog.found

    def find_station(self) -> dict | None:
        """Ask for a radio station; None when someone closed the sheet."""
        dialog = StationDialog(find_stations, self._load, self)
        dialog.exec()
        return dialog.found

    def look_for_agents(self, then=None):
        """See which AI agents can be used now. then: gets what was found, with what each one misses."""
        def show(found):
            self.chat.set_agents([f.agent for f in found if f.agent])
            if then:
                then(found)
        self._load(agents.look, show)

    def show_agents(self):
        """The sheet with every agent and what it misses."""
        AgentsDialog(self.look_for_agents, self).exec()

    def choose_place(self) -> str:
        """Where the weather is for. Kept at once; gives the name, or nothing."""
        place = self.find_place()
        if not place:
            return ""
        for key in ('name', 'latitude', 'longitude'):
            self.config.set_nested('location', key, value=place[key])
        self.config.save()
        return place['name']

    def checkup(self) -> list[Check]:
        """What this machine offers."""
        return checkup(self.docker_mgr.available, bool(self.rights and self.rights.may('power')), [agent.name for agent in self.chat.agents.values()])

    # ------------------------------------------------------------------ what it may do as root
    def _needs(self) -> permissions.Needs:
        """The names that go in the file for sudo. Asks programs, so not on the screen's thread."""
        watched = self.config.get_nested('services', 'check_list') or \
            [name for name in (self._last_data or {}).get('services') or {} if name != 'database']
        names = [name for name in dict.fromkeys([*watched, 'docker', self.sys_control.network_service()]) if self.net_mon.is_installed(name)]
        try:
            return permissions.Needs(names, probes.disks())
        except probes.Failed:
            return permissions.Needs(names)

    def _look_at_rights(self, then=None):
        """See what is allowed now. then: gets the State."""
        def got(state):
            self._got_rights(state)
            if then:
                then(state)
        self._load(lambda: permissions.look(self._needs()), got)

    def _got_rights(self, state: permissions.State):
        self.rights = state

    def allowed(self, kind: str, command: str = "") -> bool:
        """Whether this may be done; see State.may. Opens the sheet to allow it when it may not. Until it was looked up, trying is fine."""
        if self.rights and not self.rights.may(kind, command):
            self.show_permissions(kind)
        return self.rights is None or self.rights.may(kind, command)

    def show_permissions(self, wanted: str | None = None):
        """The sheet with what the dashboard may do as root. wanted: one of permissions.KINDS."""
        sheet = PermissionsDialog(self.rights, self.change_rights, self, wanted)
        # Someone may have changed the file by hand
        self._look_at_rights(lambda state: sip.isdeleted(sheet) or sheet.show_state(state))
        sheet.exec()

    def change_rights(self, kinds: set[str], password: str, replace: bool, then):
        """Allow exactly these kinds. then: gets the new State, or the NotAllowed that says why not; gives whether somebody saw it."""
        before = self.rights or permissions.State()

        def change():
            problem, needs = None, self._needs()
            try:
                permissions.allow(kinds, needs, password, before, replace)
            except permissions.NotAllowed as e:
                problem = e
            except Exception as e:      # Its text may hold what was typed
                logger.error(f"Changing what the dashboard may do failed: {type(e).__name__}")
                problem = permissions.NotAllowed("That went wrong.")
            state = permissions.look(needs)     # Also after a problem: this is what is true now
            now = state.kinds | ({'docker'} if state.waiting else set())
            if not problem and now != kinds:
                problem = permissions.NotAllowed("It went in, but another rule of sudo on this machine decides otherwise.")
            return problem, state

        def done(answer):
            problem, state = answer
            self._got_rights(state)
            self.worker.probes.look_again()
            if not problem:
                self.tell("Reboot this machine, then the change for Docker counts" if state.waiting or state.leaving else "Changed what the dashboard may do")
            if not then(problem or state) and problem:
                self.tell(str(problem), alarm=True)
        self._load(change, done)

    def _welcome(self):
        """The first start, and going on with it. Someone who already chose a place without it knows their way around."""
        at = self.config.get_nested('ui', 'setup')
        if self.config.get_nested('ui', 'welcomed') or place_of(self.config) and at is None:
            return
        went_on = isinstance(at, int)
        sheet = self.setup_sheet(at if went_on else 0)
        sheet.exec()
        # Who closes it twice at the same step doesn't want it. Still open means that the dashboard stops
        if sheet.all_done or went_on and sheet.at == at and not sheet.is_open:
            self.config.set_nested('ui', 'welcomed', value=True)
        self.config.save()

    def set_up_again(self):
        """From Settings: the same steps, with what is chosen now."""
        self.config.set_nested('ui', 'welcomed', value=True)        # Closing it halfway is fine; it doesn't come back by itself
        self.setup_sheet().exec()
        self.config.save()

    def setup_sheet(self, at: int = 0) -> SetupDialog:
        """The sheet with the steps, tied to this window. at: the step to begin with."""
        sheet = SetupDialog(Offers(
            config=self.config, book=self.book, pairing=self.bridge.pairing, pin=self.pin, checks=self.checkup,
            containers=lambda: (self._last_data or {}).get('containers') or [], choose_place=self.choose_place, address=home_address,
            phones_ready=lambda: os.path.exists(kept("certs", "cert.pem")), make_certificate=self.make_certificate,
            allow=self.show_permissions, bring_back=self.show_backup, making=lambda: self.making_certificate), self, at)
        sheet.moved.connect(self.config.save)
        sheet.changed.connect(self._keep_setup)
        self.data_shown.connect(sheet.refresh)
        return sheet

    def _keep_setup(self):
        self.config.save()
        self.apply_settings()

    def make_certificate(self, then):
        """For the phone app, which starts right after it. then: hears whether it worked. One at a time: two would mix their files."""
        self._certificate_waits.append(then)
        if len(self._certificate_waits) > 1:
            return

        def over(worked: bool):
            waiting, self._certificate_waits = self._certificate_waits, []
            if worked and not self.api_thread.isRunning():
                self.api_thread.start()
            for tell in waiting:
                tell(worked)

        def run():
            try:
                subprocess.run([CERTIFICATE_SCRIPT], check=True, capture_output=True, timeout=60)
            except subprocess.CalledProcessError as e:
                logger.error(f"No certificate: {(e.stderr or b'').decode(errors='replace').strip()[-500:]}")
                raise
        self._load(run, lambda _: over(True), lambda _error: over(False))

    @property
    def making_certificate(self) -> bool:
        """Whether that is going on now."""
        return bool(self._certificate_waits)

    def show_system_detail(self, system_data):
        """system_data: what the System page shows; the rest comes from the last snapshot."""
        last = self._last_data or {}
        SystemDetailDialog({**system_data, 'extended': last.get('extended_system_info') or {},
                            'load_avg': last.get('load_avg'), 'uptime': last.get('uptime', 0)}, self).exec()

    def show_storage_detail(self, storage_data):
        """Every disk."""
        StorageDetailDialog(storage_data, self).exec()

    def show_process_detail(self):
        """The busiest programs."""
        ProcessDetailDialog((self._last_data or {}).get('detailed_processes', []), self).exec()

    def show_crypto_detail(self, crypto_data):
        """One coin, or the euro."""
        CryptoDetailDialog(crypto_data, self).exec()

    def show_network_info_detail(self, network_info_data):
        """Addresses, ports and network cards."""
        NetworkInfoDetailDialog(network_info_data, self).exec()

    def show_logs(self, container_id: str):
        """Fetch what a container wrote, and show it."""
        def show(logs):
            self.alert_overlay.settle(key='logs')
            LogDialog(f"Logs for {self._container_name(container_id)}", logs, self).exec()

        self.alert_overlay.busy("Fetching container logs…", 'logs')
        self._load(lambda: self.docker_mgr.get_container_logs(container_id), show,
                   lambda error: self.alert_overlay.settle(f"Failed to fetch logs: {error}", 'logs'))

    def keyPressEvent(self, event):
        """For a keyboard during development; the kiosk has none."""
        sheets = open_slabs(self)
        if sheets:  # A key typed in a sheet isn't meant for the pages below
            if event.key() == Qt.Key.Key_Escape:
                sorted(sheets, key=lambda s: s.layer)[-1].dismiss()
            return
        if event.key() == Qt.Key.Key_Q:
            self.close()
        elif event.key() == Qt.Key.Key_S:
            self.show_controls()
        elif event.key() == Qt.Key.Key_P:
            self.show_settings()
        super().keyPressEvent(event)

    def mousePressEvent(self, event):
        """Keep the focus here, for the shortcuts."""
        self.setFocus()
        super().mousePressEvent(event)

    def show_settings(self, tab: str = ""):
        """The Settings sheet. tab: the name of the one to open."""
        dialog = SettingsDialog(self.config, self, pairing=self.bridge.pairing, pin=self.pin, find_place=self.find_place,
                                find_station=self.find_station, later=not tab)
        for i in range(dialog.tabs.count()):
            if dialog.tabs.tabText(i) == tab:
                dialog.tabs.setCurrentIndex(i)
        dialog.agents_wanted.connect(self.show_agents)
        dialog.memory_wanted.connect(self.assistant.open_memory)
        dialog.voice_wanted.connect(self.show_voice)
        dialog.music_wanted.connect(self.show_music)
        dialog.away_wanted.connect(self.show_away)
        dialog.backup_wanted.connect(self.show_backup)
        dialog.report_wanted.connect(self.show_report)
        dialog.rights_wanted.connect(self.show_permissions)
        dialog.setup_wanted.connect(lambda: QTimer.singleShot(0, self.set_up_again))
        dialog.settings_saved.connect(self.on_settings_saved)
        dialog.exec()

    def show_away(self):
        """The sheet for phones away from home."""
        AwayDialog(self.away, self.bridge.pairing.devices, lambda: (self._last_data or {}).get('public_ip'), self._load, self).exec()

    def _phone_removed(self):
        """Its key goes too. The app refuses it already, so this can take its time."""
        paired = {d['id'] for d in self.bridge.pairing.devices()}
        self._load(lambda: self.away.keep_only(paired))

    def tell(self, message: str, alarm: bool = False):
        """Say something on the screen; at night it only goes with the notices."""
        if self._night_screen:
            self.notices.add(message, alarm=alarm)
        else:
            private = message.startswith("ORDER:") and self.lock_screen.is_open
            self.alert_overlay.say(message, alarm=alarm, instead=HIDDEN if private else "")

    def restart_app(self):
        """Leave with the exit code that makes run.sh start again."""
        logger.info("Restarting the dashboard")
        self.exit_code = RESTART
        self.close()

    def on_settings_saved(self):
        """Someone pressed Save on the Settings sheet."""
        self.rotation.hold()
        self.apply_settings()
        logger.info("Settings saved and applied")

    def _load_history_from_db(self):
        """Speed tests and alerts from before the restart. The charts' history is up to the worker."""
        self._load_speedtest_history()
        # SQLite wrote these times in UTC
        self.notices.preload([(a['message'], a['timestamp'].replace(tzinfo=UTC).timestamp())
                              for a in self.db.get_alerts_history(limit=30)])

    # ------------------------------------------------------------------ gestures
    def eventFilter(self, obj, event):
        """Every mouse event goes past the touch router first."""
        kind = event.type()
        if kind not in INPUT:           # Everything the program does comes past here
            return False
        if kind == QEvent.Type.KeyPress:
            self._touched()
        return self.touch.handle(obj, event)

    def _touched(self):
        self.night.touch()
        if not self._night_screen:  # Waking the screen isn't a choice
            self.rotation.hold()

    def _apply_pace(self):
        self.news_page.set_pace(value_of(self.config, 'display.story_seconds') * 1000, self.rotation.hold_ms)

    def turn_page(self, by: int):
        """One page further (1) or back (-1), as a phone asks."""
        self.rotation.hold()
        (self.stack.slide_next if by > 0 else self.stack.slide_prev)()

    def open_page(self, index: int):
        """Go to a page someone chose, by its number, and stay there for a while."""
        self.rotation.hold()
        self.stack.slide_to(index)

    def _on_slide_changed(self, index):
        """Update the newly visible slide with latest data."""
        self.rail.set_current(index, by_itself=not self.rotation.held)
        self.bridge.kiosk_page = index
        # A page that goes while it slides in is no longer in the book
        self.worker.open_page = self.book.ids[index] if index < len(self.book.ids) else ""
        self._show_playing()
        self.backdrop.set_scrim(HOME_SCRIM if index == HOME else PAGE_SCRIM)
        if index not in (NEWS, REMOTE):  # Those two bring a picture of their own
            self.backdrop.set_photo(None)
        self._update_rail()
        if self._last_data:
            self._update_slide(index, self._last_data)

    def _prepare_page(self, index):
        """A page is about to come into view: bring it up to date first."""
        if self._last_data:
            self._update_slide(index, self._last_data)

    def _warm_up(self):
        """Lay the pages out one by one while nobody waits, so the first swipe to each is as quick as the next."""
        if not self._cold:
            self.warm_timer.stop()
            return
        self.warm_timer.start(150)
        index = self._cold.pop(0)
        if index != self.stack.currentIndex() and not self.stack.moving:
            self._prepare_page(index)
            self.pages[index].resize(self.stack.size())
            picture_of(self.pages[index])

    def _on_travel(self, here, there, part):
        """The bar and the light on the wallpaper move along with a turning page."""
        self.rail.set_travel(here, there, part)
        start, end = (HOME_SCRIM if i == HOME else PAGE_SCRIM for i in (here, there))
        self.backdrop.set_scrim(start + (end - start) * part)

    def _update_rail(self):
        """The bar that fills while a page has its time, and the clock."""
        self.rail.set_progress(self.rotation.progress)
        self.rail.set_clock(datetime.now().strftime("%A %H:%M"), self.stack.currentIndex() != HOME)

    def _update_slide(self, slide_index, data):
        """Update a specific slide with data."""
        if 0 <= slide_index < len(self.pages) and self._page_data.get(slide_index) is not data:
            self._page_data[slide_index] = data
            try:
                self.pages[slide_index].update_data(data)
            except Exception as e:
                logger.error(f"Failed to update page {self.book.ids[slide_index]}: {e}", exc_info=True)

    def apply_styles(self):
        """Apply the board theme."""
        self.setStyleSheet(board_theme())

    def update_ui(self, data):
        """Update UI widgets - only visible slide gets full updates."""
        if self._wrong_waits:
            self._tell_wrong()
        data = {**data, 'desk': self.desk.snapshot(),
                'photos': {'files': self.photos.all(), 'ready': self.photos.ready, 'seconds': value_of(self.config, 'photos.seconds')}}
        data.update(self.assistant.extras(data))
        # Store data for slide change updates
        first, self._last_data = self._last_data is None, data
        if self.away.moved(data.get('public_ip')):
            self.tell("Your internet address changed. Phones need a new code to connect from outside.", alarm=True)
        if first:
            self.boot.finish()
            self._look_at_rights()
            self.backups.start()
            QTimer.singleShot(600, self._welcome)
            self._tell_look()
            self._cold = list(self.stack.order)
            self.warm_timer.start(1500)

        # Update remote bridge with latest data
        self.bridge.update_data(data)

        # Overall health shows on every page as the rail's status dot
        findings = assess(data, self.thresholds())
        self.rail.set_status(worst_tone(findings))
        self.rail.set_group_tones([worst_tone([f for f in findings if f.page in [self.book.number(p) for p in g.pages]])
                                   for g in self.book.groups])

        if self._night_screen:
            self.assistant.show_night()
            return  # Nobody sees the pages
        self._refresh_metric_history()

        # Only update the currently visible slide
        current_slide = self.stack.currentIndex()
        self._update_slide(current_slide, data)
        self.data_shown.emit(data)

    # ------------------------------------------------------------------ doing things
    def _execute_async_action(self, action, message: str, *args, done: str = "Done", ended=None):
        """Do something to the server on a thread of its own, and say on the screen and the phones how it goes.

        message: what shows meanwhile; done: when it worked and the action has nothing to say itself; ended: called after it.
        """
        whom = args[0] if args and args[0] != 'docker' else ""       # Docker takes all its containers along
        self.attention.handled(whom)
        self.alert_overlay.busy(message, message)
        self.bridge.set_action(message, 'busy')

        began = time.monotonic()

        def finish(worked: bool, said: str):
            self.attention.handled(whom)        # It may have taken a while
            said = said if worked else f"That didn't work: {said}"
            self.alert_overlay.settle(said, message, alarm=not worked)
            self.bridge.set_action(said, 'done' if worked else 'failed')
            if ended:
                ended(worked)
            elif not worked or time.monotonic() - began > A_WHILE_S:
                self.voice.say(lines.DONE if worked else lines.FAILED, 'result')

        worker = AsyncActionWorker(action, *args, done=done, parent=self)     # The window keeps it until it is done
        worker.ended.connect(finish)
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def _container_name(self, container_id: str) -> str:
        containers = (self._last_data or {}).get('containers', [])
        return next((c['name'] for c in containers if c.get('id') == container_id and c.get('name')), container_id[:12])

    def restart_container(self, container_id: str):
        """See DockerManager."""
        name = self._container_name(container_id)
        self._execute_async_action(self.docker_mgr.restart_container, f"Restarting {name}…", container_id, done=f"{name} restarted")

    def start_container(self, container_id: str):
        """See DockerManager."""
        name = self._container_name(container_id)
        self._execute_async_action(self.docker_mgr.start_container, f"Starting {name}…", container_id, done=f"{name} started")

    def stop_container(self, container_id: str):
        """See DockerManager."""
        name = self._container_name(container_id)
        self._execute_async_action(self.docker_mgr.stop_container, f"Stopping {name}…", container_id, done=f"{name} stopped")

    def restart_service(self, name: str):
        """One of the services the dashboard watches."""
        self._execute_async_action(self.net_mon.restart_service, f"Restarting {name}…", name, done=f"{name} restarted")

    def clean_up_docker(self):
        """See DockerManager."""
        self._execute_async_action(self.docker_mgr.clean_up, "Cleaning up Docker…")

    def restart_docker(self):
        """All containers stop for a moment."""
        self._execute_async_action(self.net_mon.restart_service, "Restarting Docker…", 'docker', done="Docker restarted")

    def restart_networking(self):
        """Connections drop for a few seconds."""
        self._execute_async_action(self.sys_control.restart_networking, "Restarting networking…")

    def reboot(self):
        """At once: whoever calls this asked for confirmation and the PIN."""
        self._execute_async_action(self.sys_control.reboot, "Rebooting…")

    def shut_down(self):
        """At once, like reboot()."""
        self._execute_async_action(self.sys_control.shutdown, "Shutting down…")

    def _run_daily_cleanup(self):
        """In the background, so a big cleanup never freezes the screen."""
        self._load(self.db.cleanup_old_data)

    def _remote_failed(self, message: str):
        """A TV or speaker didn't do what was asked."""
        self.bridge.set_action(message, 'failed')
        if not self._night_screen:
            self.alert_overlay.say(message)

    def closeEvent(self, event):
        """Stop everything that runs, and leave."""
        logger.info("Dashboard application shutting down")

        self.voice.close()
        self.hearing.close()
        self.library.close()
        self.cast.close()
        self.chat.stop()
        self.assistant.close()
        self.orders.close()
        self.control.stop()
        self.agent_control.stop()

        # Stop timers first
        self.rotation.timer.stop()
        self.rail_timer.stop()
        self.night_timer.stop()
        self.cleanup_timer.stop()
        self.agents_timer.stop()
        QApplication.instance().removeEventFilter(self)

        # Ask the worker to stop. Threads are never terminated: one killed while it holds
        # Python's lock freezes the whole process. main() ends whatever is still running.
        self.worker.running = False
        self.worker.wait(500)

        self.db.close()
        event.accept()
        QTimer.singleShot(0, lambda: QApplication.exit(self.exit_code))      # Once this event is dealt with


def load_fonts():
    """Register the bundled Inter (interface) and JetBrains Mono (technical values) families with Qt."""
    if not os.path.isdir(FONT_DIR):
        logger.warning(f"Font directory missing: {FONT_DIR}")
        return
    for name in sorted(os.listdir(FONT_DIR)):
        if name.endswith(".ttf") and QFontDatabase.addApplicationFont(os.path.join(FONT_DIR, name)) < 0:
            logger.warning(f"Could not load font {name}")


def start_logging():
    """To the journal, and to a file that never grows without end."""
    os.makedirs(FOLDER, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s', handlers=[
        RotatingFileHandler(kept("dashboard.log"), maxBytes=LOG_BYTES, backupCount=LOG_FILES), logging.StreamHandler()])


def scale_for(width: int, height: int) -> float:
    """How much larger than designed everything has to be to fill a screen of so many pixels."""
    return round(min(width / SCREEN[0], height / SCREEN[1]), 3)


def start_over():
    """The same program from the beginning, for what is only read when it starts."""
    logging.shutdown()
    os.execv(sys.executable, [sys.executable, *sys.argv])


def fit_screen():
    """
    On a screen of another size Qt draws everything larger or smaller. It only takes that from its surroundings when it
    starts, so the program starts itself again, once. Someone who set QT_SCALE_FACTOR keeps their own.
    """
    screen = QApplication.primaryScreen()
    size = screen.size() * screen.devicePixelRatio()
    scale = scale_for(size.width(), size.height())
    if abs(scale - 1) > 0.01 and 'QT_SCALE_FACTOR' not in os.environ:
        logger.info(f"The screen is {size.width()} by {size.height()}: drawing at {scale}")
        os.environ['QT_SCALE_FACTOR'] = str(scale)
        start_over()


def options(words=None) -> argparse.Namespace:
    """What someone typed after the program's name."""
    parser = argparse.ArgumentParser(prog="run.sh", description="A touch dashboard for a small home server.")
    parser.add_argument('--window', action='store_true', help="an ordinary window of 1280x720, to try it out on a desktop")
    parser.add_argument('--version', action='version', version=f"NUC Dashboard {VERSION}")
    return parser.parse_args(words)


WHO_TELLS: list = []         # Called after a mistake, from whatever thread it was on


def stay_up(kind, error, trace):
    """A mistake behind one button goes to the log. Without this, Qt ends the whole program for it."""
    if issubclass(kind, KeyboardInterrupt):
        sys.__excepthook__(kind, error, trace)
        return
    logger.critical("Something went wrong; the dashboard goes on", exc_info=(kind, error, trace))
    with contextlib.suppress(Exception):        # Never a mistake about a mistake
        for tell in WHO_TELLS:
            tell()


def stay_up_aside(wrong):
    """The same for a thread of Python's own, which goes past the other one."""
    if wrong.exc_type is not SystemExit:
        stay_up(wrong.exc_type, wrong.exc_value, wrong.exc_traceback)


def main():
    """Run the dashboard until someone closes it."""
    chosen = options()
    start_logging()
    sys.excepthook, threading.excepthook = stay_up, stay_up_aside
    if bring_back() and look.read() != LOOK:       # The colours were read before the backup put them back
        start_over()
    bring_along()
    app = QApplication(sys.argv[:1])
    if not chosen.window:
        fit_screen()
    load_fonts()
    app.setFont(tabular(QFont(FONT, 13)))
    window = DashboardApp(chosen.window)
    window.show()
    WHO_TELLS.append(window.went_wrong.emit)
    signal.signal(signal.SIGTERM, lambda *_: window.close())       # systemd stops the dashboard, or the machine goes down
    code = app.exec() or window.exit_code
    logging.shutdown()
    os._exit(code)  # Leaves without waiting for the web server or a download in progress


if __name__ == "__main__":
    main()
