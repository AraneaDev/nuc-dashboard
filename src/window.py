"""
The dashboard's window.

DashboardApp builds the pages and what lies over them, starts everything that runs in the background, and hands each
snapshot of the worker to the page that shows. Turning pages is up to Rotation, phones are up to PhoneLink.
"""

import logging
import time
from datetime import UTC, datetime

from PyQt6.QtCore import QEvent, QPoint, QRect, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import QApplication, QMainWindow, QVBoxLayout, QWidget

import agents
import lines
from actions import Actions
from agents import installed as installed_agents
from approved import Approvals
from assistant import Assistant
from attention import Attention
from away import Away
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
from first_start import FirstStart
from fitting import SCREEN
from hearing import Hearing
from lock import PinStore
from logic.coins import coins
from logic.docker import DockerManager
from logic.external import InfoManager
from logic.network import NetworkMonitor
from logic.radio import station_line, stations
from logic.system import SystemControl, SystemMonitor
from measures import Measures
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
from reminders import Reminders
from rights import Rights
from rotation import Rotation
from services import DataWorker
from sheets import Sheets
from styles import board_theme
from theme import LOOK, set_text_size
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
from ui.board.night import NightScreen
from ui.board.view import ViewPage
from ui.boot import BootScreen
from ui.chat import ChatPanel
from ui.dialogs import (
    LogDialog,
)
from ui.dialogs.confirm import ask
from ui.gestures import INPUT, TouchRouter
from ui.keyboard import Keyboard
from ui.layers import NIGHT, TOAST, open_slabs, restack
from ui.lock import LockScreen, ask_pin
from ui.pager import Pager
from ui.shade import Shade
from ui.utils import picture_of
from version import VERSION
from views import read as read_view
from views import values
from voice import Voice
from workers import DataLoaderWorker

logger = logging.getLogger(__name__)

SAID_BACK = ('timer', 'music', 'speedtest', 'remote')      # Buttons on a view that give a message
PHONES_MS = 2500           # The phone app loads once the first figures are there
HOME_SCRIM = 0.0           # Wallpaper at full strength on Home
PAGE_SCRIM = 0.72          # Dimmed behind charts and lists
RAIL_MS = 200              # The bar that fills under the page that shows, and the clock
NIGHT_MS = 5000
DAY_MS = 24 * 60 * 60 * 1000
AGENTS_MS = 5 * 60 * 1000
WRONG_S = 60 * 60          # Between two messages that something went wrong in the program
RESTART = 75               # The exit code that makes run.sh start the dashboard again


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
        self._timers: list[QTimer] = []     # What goes on by itself; see _every()
        self.actions, self.measures = Actions(self), Measures(self)
        self.rights, self.sheets, self.first_start = Rights(self), Sheets(self), FirstStart(self)
        self.exit_code = 0
        self.warm_timer = QTimer(self)
        self.warm_timer.timeout.connect(self._warm_up)

        self._make_managers()
        self.boot.step(0.4, "Building the pages")
        self._make_helpers()
        self.setup_ui()
        self.apply_styles()
        self.setup_layers()
        self.voice = Voice(self.config, self.cast, lambda: self.is_dark or self.night.nobody_up(), self.load, self)
        self.voice.changed.connect(self._show_voice)
        self.hearing = Hearing(self.config, self.load, self)
        self.assistant = Assistant(self)
        self.boot.step(0.8, "Reading the server")

        self._load_history_from_db()
        self._start()
        logger.info(f"Dashboard {VERSION} started")

    def _make_managers(self):
        """What knows the machine, and what keeps people's things."""
        self.config = ConfigManager()
        self.book = PageBook(self.config)
        self.night = NightWatch(lambda: self.config.get('night'))
        self.docker_mgr = DockerManager()
        self.sys_mon = SystemMonitor()
        self.net_mon = NetworkMonitor()
        self.info_mgr = InfoManager()
        self.sys_control = SystemControl()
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

    def _make_helpers(self):
        """What the pages and sheets need to be there: messages, phones, commands and the chat."""
        self._told_wrong, self._wrong_waits = None, False
        self.went_wrong.connect(self._tell_wrong)
        self.backups = Backups(self)
        self.backups.failed.connect(lambda why: self.tell(why, alarm=True))
        self.bridge = RemoteBridge()     # Pages and workers report to it, for the phones
        self.bridge.away, self.bridge.pin = self.away, self.pin
        self.bridge.pairing.removed = self._phone_removed

        self._text_size = self.config.get_nested('ui', 'text_size')
        set_text_size(self._text_size)
        self.notices = Notices(self)
        self.commands = Commands(self)
        self.chat = Chat(self.commands, installed_agents(), self.config, self)
        self.chat.calendar_readers = self.calendars.may_read
        self.chat.memory = self.memory.for_agent

    def _every(self, milliseconds: int, what) -> QTimer:
        """Do this again and again. closeEvent stops all of them."""
        timer = QTimer(self)
        timer.timeout.connect(what)
        timer.start(milliseconds)
        self._timers.append(timer)
        return timer

    def _start(self):
        """Everything that runs by itself, now that the screen stands there."""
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

        self._on_slide_changed(self.stack.currentIndex())
        QApplication.instance().installEventFilter(self)

        self.rail_timer = self._every(RAIL_MS, self._update_rail)
        self._every(NIGHT_MS, self._check_night)
        self._every(DAY_MS, self._run_daily_cleanup)
        self._every(AGENTS_MS, self.look_for_agents)        # Agents that are installed or logged in meanwhile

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
        self.rail.arrange_wanted.connect(self.sheets.arrange)
        self.stack = Pager()
        self.rotation = Rotation(self.book, self.config, self.stack, lambda: bool(self._night_screen or open_slabs(self)), self)
        self.stack.about_to_show.connect(self._prepare_page)
        self.stack.travelling.connect(self._on_travel)
        layout.addWidget(self.stack, 1)

        self.pages = [build() for build in (self._home, self._media, self._system, self._containers, self._network, self._markets, self._news,
                                            self._logs, self._ai, self._calendar)]
        for page in self.pages:
            self.stack.addWidget(page)
        self._own_pages = {}        # Id -> the page someone made, as it stands in the pager
        self._apply_order()
        self.stack.setCurrentIndex(self.book.number(self.book.main))

    def _home(self) -> HomePage:
        self.home_page = HomePage(
            thresholds_provider=self.thresholds,
            place_provider=lambda: self.config.get_nested('location', 'name') or "",
            figures=self.config.get_nested('ui', 'figures'))
        self.home_page.figures_moved.connect(lambda keys: self.keep('figures', keys))
        self.home_page.figures_wanted.connect(lambda: self.sheets.arrange(tab=1))
        self.home_page.navigate.connect(self.open_page)
        self.home_page.controls_wanted.connect(self.sheets.controls)
        self.home_page.weather_requested.connect(self.sheets.weather)
        self.home_page.place_wanted.connect(self.sheets.choose_place)
        return self.home_page

    def _media(self) -> RemotePage:
        self.cast = CastHub(self)
        self.library = Library(self.config, parent=self)
        self.cast.play_from(self.library)
        self.tv = TvRemote(self)
        self.remote_page = RemotePage(self.cast, self.tv, lambda: stations(self.config.get_nested('radio', 'stations')), self.library)
        self.remote_page.music_wanted.connect(self.play_music)
        self.remote_page.photo_changed.connect(self.backdrop.set_photo)
        self.remote_page.stations_moved.connect(self._keep_stations)
        self.remote_page.stations_wanted.connect(lambda: self.sheets.settings("Music"))
        self.cast.changed.connect(self._show_playing)
        self.cast.failed.connect(self._remote_failed)
        self.tv.failed.connect(lambda _host, reason: self._remote_failed(reason))
        self.cast.start()
        self.library.refresh()
        return self.remote_page

    def _system(self) -> SystemPage:
        self.system_page = SystemPage(thresholds_provider=self.thresholds)
        self.system_page.system_detail_requested.connect(self.sheets.system)
        self.system_page.processes_requested.connect(self.sheets.processes)
        self.system_page.storage_requested.connect(self.sheets.storage)
        self.system_page.history_requested.connect(self.measures.load)
        return self.system_page

    def _containers(self) -> ContainersPage:
        self.containers_page = ContainersPage(order=self.config.get_nested('ui', 'containers'))
        self.containers_page.order_changed.connect(lambda names: self.keep('containers', names))
        self.containers_page.restart_requested.connect(self.actions.restart_container)
        self.containers_page.start_requested.connect(self.actions.start_container)
        self.containers_page.stop_requested.connect(self.actions.stop_container)
        self.containers_page.logs_requested.connect(self.sheets.logs)
        return self.containers_page

    def _network(self) -> NetworkPage:
        self.network_page = NetworkPage()
        self.network_page.speedtest_requested.connect(self.measures.run_speedtest)
        self.network_page.connections_requested.connect(self.sheets.connections)
        self.network_page.history_requested.connect(self.measures.load)
        return self.network_page

    def _markets(self) -> MarketsPage:
        self.markets_page = MarketsPage(order=self.config.get_nested('ui', 'quotes'),
                                        coins=coins(self.config.get_nested('crypto', 'coins')))
        self.markets_page.order_changed.connect(lambda keys: self.keep('quotes', keys))
        self.markets_page.detail_requested.connect(self.sheets.quote)
        self.markets_page.article_clicked.connect(self.sheets.story)
        return self.markets_page

    def _news(self) -> NewsPage:
        self.news_page = NewsPage()
        self.news_page.article_clicked.connect(self.sheets.story)
        self.news_page.photo_changed.connect(self.backdrop.set_photo)
        return self.news_page

    def _logs(self) -> LogsPage:
        self.logs_page = LogsPage()
        self.logs_page.entry_requested.connect(lambda title, text: LogDialog(title, text, self).exec())
        return self.logs_page

    def _ai(self) -> OwnPage:
        self.ai_page = OwnPage(self.book.pages['ai'], self.thresholds, fixed=True)
        self.ai_page.wanted.connect(self.sheets.behind)
        return self.ai_page

    def _calendar(self) -> CalendarPage:
        self.calendar_page = CalendarPage()
        self.calendar_page.day_requested.connect(self.sheets.day)
        self.calendar_page.calendars_requested.connect(self.sheets.calendars)
        self.calendar_page.weather_requested.connect(self.sheets.weather)
        return self.calendar_page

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
        self.shade.arrange_wanted.connect(self.sheets.arrange)
        self.shade.settings_wanted.connect(self.sheets.settings)
        self.chat_panel = ChatPanel(self, self.chat, self.looking_at)
        self.shade.chat_wanted.connect(lambda: self.chat_panel.ask(False))
        self.shade.mute_wanted.connect(lambda: self.sheets.keep_voice('muted', not value_of(self.config, 'voice.muted')))
        self.shade.reminders_wanted.connect(lambda: self.assistant.open_reminders())
        self.shade.controls_wanted.connect(self.sheets.controls)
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
        return values(read_view(blocks), self.latest, bool(self.config.get_nested('assistant', 'logins')),
                      self.approvals.readable) if blocks else None

    # ------------------------------------------------------------ your own order
    def thresholds(self) -> dict:
        """The limits for alerts, from the settings."""
        return self.config.get('alerts') or {}

    def keep(self, key: str, value):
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
                widget = self._own_page(page)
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

    def _own_page(self, page) -> OwnPage | ViewPage:
        """The widget for a page somebody made."""
        widget = ViewPage(page, self.thresholds) if page.blocks else OwnPage(page, self.thresholds)
        widget.wanted.connect(self.sheets.behind)
        if page.blocks:
            # After the click is done: the answer may replace the button
            widget.pressed.connect(lambda words: QTimer.singleShot(0, lambda: self.press(words)))
            widget.asked.connect(lambda what: QTimer.singleShot(0, lambda: self.sheets.command(what)))
        else:
            widget.place_wanted.connect(lambda place: self.sheets.widget(page.id, place))
        return widget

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

    # ---------------------------------------------------------------- people's own music
    def play_music(self, place: tuple, song: int = 0, shuffle: bool = False) -> int:
        """What stands at a place in the library, from this song on. Gives how many songs that is."""
        songs, at = self.library.queue(place, song, shuffle) if self.library.enabled else ([], 0)
        if songs:
            self.cast.play_songs(songs, at)
        return len(songs)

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
            self.alert_overlay.say("Something went wrong here. Tap to make a report", alarm=True, tap=self.sheets.report)

    def keep_pages(self):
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

    def _keep_stations(self, order: list):
        self.config.set_nested('radio', 'stations', value=[station_line(s) for s in order])
        self.config.save()

    # -------------------------------------------------------- for the command line
    def show_page(self, page: str):
        """By its id, or the sheet that goes by one."""
        if page in SHEETS:
            self.sheets.controls()
        else:
            self.open_page(self.book.number(page))

    def remote_state(self) -> dict:
        """What a phone would get now."""
        return build_state(self.bridge.get_data(), self.bridge)

    @property
    def last_data(self) -> dict | None:
        """The newest snapshot; None until the first one."""
        return self._last_data

    @property
    def latest(self) -> dict:
        """The same, empty until then."""
        return self._last_data or {}

    def findings(self) -> list[str]:
        """What needs attention, as Home says it."""
        return [f.text for f in assess(self.latest, self.thresholds())]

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
        self.keep('text_size', 'large' if on else 'normal')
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

    # ------------------------------------------------------------------ on a thread of its own
    def load(self, fetch, then=None, failed=None):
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

    def look_for_agents(self, then=None):
        """See which AI agents can be used now. then: gets what was found, with what each one misses."""
        def show(found):
            self.chat.set_agents([f.agent for f in found if f.agent])
            if then:
                then(found)
        self.load(agents.look, show)

    def checkup(self) -> list[Check]:
        """What this machine offers."""
        rights = self.rights.state
        return checkup(self.docker_mgr.available, bool(rights and rights.may('power')), [agent.name for agent in self.chat.agents.values()])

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
            self.sheets.controls()
        elif event.key() == Qt.Key.Key_P:
            self.sheets.settings()
        super().keyPressEvent(event)

    def mousePressEvent(self, event):
        """Keep the focus here, for the shortcuts."""
        self.setFocus()
        super().mousePressEvent(event)

    def _phone_removed(self):
        """Its key goes too. The app refuses it already, so this can take its time."""
        paired = {d['id'] for d in self.bridge.pairing.devices()}
        self.load(lambda: self.away.keep_only(paired))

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
        self.measures.load_speedtests()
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
            self.rights.look()
            self.backups.start()
            QTimer.singleShot(600, self.first_start.welcome)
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
        self.measures.refresh()

        # Only update the currently visible slide
        current_slide = self.stack.currentIndex()
        self._update_slide(current_slide, data)
        self.data_shown.emit(data)

    def _run_daily_cleanup(self):
        """In the background, so a big cleanup never freezes the screen."""
        self.load(self.db.cleanup_old_data)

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

        for timer in (self.rotation.timer, *self._timers):
            timer.stop()
        QApplication.instance().removeEventFilter(self)

        # Ask the worker to stop. Threads are never terminated: one killed while it holds
        # Python's lock freezes the whole process. main() ends whatever is still running.
        self.worker.running = False
        self.worker.wait(500)

        self.db.close()
        event.accept()
        QTimer.singleShot(0, lambda: QApplication.exit(self.exit_code))      # Once this event is dealt with


