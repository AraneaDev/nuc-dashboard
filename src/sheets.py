"""
Opening the sheets that lie over the pages, with what each of them needs.
"""

import logging

from PyQt6.QtCore import QTimer

import report
from approved import Ask
from fitting import measured
from logic.external import find_places
from logic.radio import find_stations
from options import value_of
from pagebook import Refused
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
    OwnPageDialog,
    PhotoDialog,
    PlaceDialog,
    ProcessDetailDialog,
    ReportDialog,
    RestoreDialog,
    SettingsDialog,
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
from ui.layers import open_slabs

logger = logging.getLogger(__name__)


class Sheets:
    """Opening the sheets that lie over the pages, with what each of them needs, for the main window."""

    def __init__(self, app):
        """app: the main window."""
        self._app = app

    def command(self, what: Ask):
        """The sheet on which a person reads a command of a view, and says yes or no."""
        CommandDialog(what, self._app.approvals, self._app.latest.get('no_commands') or "", self._app).exec()

    def behind(self, kind: str, what):
        """A tap on a widget opens what is behind it."""
        if kind == 'page':
            self._app.show_page(what)
        elif kind == 'weather':
            self.weather(what)
        elif kind == 'place':
            self.choose_place()
        elif kind == 'usage':
            UsageDialog(what, self._app).exec()
        elif kind == 'timer':
            TimerDialog(self._app.desk, self._app).exec()
        elif kind == 'note':
            NoteDialog(self._app.desk, self._app).exec()
        elif kind == 'sites':
            dialog = SitesDialog(self._app.config, self._app.latest, self._app)
            self._app.data_shown.connect(dialog.fill)
            dialog.exec()
        elif kind == 'calendar':
            if not self._app.calendars.all():
                self.calendars()
                return
            dialog = CalendarDialog(self._app.latest.get('calendar') or {}, self._app)
            self._app.data_shown.connect(dialog.fill)
            dialog.edit_wanted.connect(self.calendars)
            dialog.exec()
        elif kind == 'photo':
            PhotoDialog(self._app.photos, what, self._app).exec()

    def day(self, day):
        """Everything of one day in the calendars."""
        DayDialog(self._app.latest.get('calendar') or {}, day, self._app).exec()

    def calendars(self):
        """The list of calendars, with who may read them."""
        dialog = CalendarsDialog(self._app.calendars, self._app.chat.snapshot()['agents'], self._app.latest, self._app)
        self._app.data_shown.connect(dialog.fill)
        dialog.exec()

    def voice(self):
        """The sheet of the voice."""
        VoiceDialog(self._app.voice, self._app.config, self.keep_voice, self._app, self._app.hearing, self.keep_hearing).exec()

    def keep_voice(self, key: str, value):
        """A setting of the voice, from its sheet or the shade. It counts at once."""
        self._app.config.set_nested('voice', key, value=value)
        self._app.config.save()
        self._app.voice.problem = ""
        self._app.voice.refresh()

    def keep_hearing(self, on: bool):
        """Whether phones can talk to the dashboard. The first time that takes a download."""
        self._app.config.set_nested('hearing', 'enabled', value=on)
        self._app.config.save()
        if on and not self._app.hearing.ready:
            self._app.hearing.install()
        self._app.hearing.refresh()

    def report(self):
        """The sheet with a report. A phone can copy what stands there."""
        self._app.bridge.report = ""
        screen = measured(self._app.screen())
        checks = [(check.name, check.there) for check in self._app.checkup()]

        def load(then):
            def came(text):
                self._app.bridge.report = text
                then(text)
            self._app.load(lambda: report.make(screen, checks), came, lambda _error: then(None))
        ReportDialog(load, report.save, bool(self._app.bridge.pairing.devices()), self._app).exec()

    def backup(self):
        """The sheet with backups."""
        BackupDialog(self._app.backups, lambda: self._choose_folder("Backup", "Where do backups go?"), self.bring_back, self._app).exec()

    def bring_back(self, name: str):
        """Show what is in a backup, and after a yes restart with it."""
        sheet = RestoreDialog(name, lambda password, then: self._app.backups.read(name, password, then), self._app)
        sheet.exec()
        if not sheet.found or not self._app.pin_given():
            return

        def ready(failed):
            if failed:
                self._app.tell(str(failed), alarm=True)
            else:
                self._app.restart_app()
        try:
            self._app.backups.restore(sheet.found, ready)
        except Refused as e:
            self._app.tell(str(e), alarm=True)

    def music(self):
        """The sheet with the folders."""
        MusicDialog(self._app.library, self._app.config, self._keep_music, self._choose_folder, self._app).exec()

    def _choose_folder(self, area: str = "Music", ask: str = "Where is your music?") -> str:
        dialog = FolderDialog(self._app.load, self._app, area, ask)
        return dialog.path if dialog.exec() else ""

    def _keep_music(self, key: str, value):
        self._app.config.set_nested('music', key, value=value)
        self._app.config.save()
        self._app.library.refresh()

    def widget(self, page: str, place: int):
        """Ask what goes in a place of a page someone made."""
        dialog = WidgetDialog(self._app.book.pages[page].widgets[place - 1], self._app.latest, self._app,
                              self._app.thresholds)
        dialog.page_wanted.connect(lambda: self.page(page))
        if dialog.exec():
            self._app.book.put(page, place, dialog.widget)
            self._app.keep_pages()

    def page(self, page: str):
        """The name and layout of a page someone made."""
        if OwnPageDialog(self._app.book, page, self._app).exec():
            self._app.keep_pages()

    def add_page(self):
        """Make a page out of the ready ones, or an empty one, and go to it."""
        dialog = NewPageDialog(self._app.book, self._app.latest, self._app, self._app.thresholds)
        if not dialog.exec():
            return
        if not dialog.page:
            dialog = OwnPageDialog(self._app.book, None, self._app)
            if not dialog.exec():
                return
        if dialog.page:
            self._app.keep_pages()
            self._app.show_page(dialog.page)

    def arrange(self, tab: int = 0):
        """tab: 0 for the pages, 1 for the figures on Home."""
        dialog = ArrangeDialog(self._app.book, value_of(self._app.config, 'ui.figures'), self._app, tab)
        dialog.pages_changed.connect(self._app.keep_pages)
        dialog.figures_changed.connect(self._keep_figures)
        dialog.page_wanted.connect(self.add_page)
        dialog.exec()

    def _keep_figures(self, keys: list):
        self._app.keep('figures', keys)
        self._app.home_page.show_figures(keys)

    def controls(self):
        """The Controls sheet, and then what someone said yes to. Not twice, and not behind the lock."""
        if self._app.lock_screen.is_open or any(isinstance(s, ControlsDialog) for s in open_slabs(self._app)):
            return
        rights = self._app.rights
        sheet = ControlsDialog(self._app.latest.get('updates'), self._app, rights.state and rights.state.may, rights.allowed)
        sheet.exec()
        if sheet.wanted is None or sheet.wanted in ('reboot', 'shutdown') and not self._app.pin_given():
            return
        does = self._app.actions
        {'update': does.install_updates, 'docker': does.restart_docker, 'network': does.restart_networking, 'reboot': does.reboot,
         'shutdown': does.shut_down, 'restart': self._app.restart_app, 'quit': self._app.close}[sheet.wanted]()

    def story(self, article_data):
        """The story, to read."""
        NewsDetailDialog(article_data, self._app, self._app.news_page.photo_of(article_data)).exec()

    def weather(self, weather_data):
        """The hours and days ahead."""
        WeatherDetailDialog(weather_data, self._app).exec()

    def find_place(self) -> dict | None:
        """Ask for a place by its name; None when someone closed the sheet."""
        dialog = PlaceDialog(find_places, self._app.load, self._app)
        dialog.exec()
        return dialog.found

    def find_station(self) -> dict | None:
        """Ask for a radio station; None when someone closed the sheet."""
        dialog = StationDialog(find_stations, self._app.load, self._app)
        dialog.exec()
        return dialog.found

    def agents(self):
        """The sheet with every agent and what it misses."""
        AgentsDialog(self._app.look_for_agents, self._app).exec()

    def choose_place(self) -> str:
        """Where the weather is for. Kept at once; gives the name, or nothing."""
        place = self.find_place()
        if not place:
            return ""
        for key in ('name', 'latitude', 'longitude'):
            self._app.config.set_nested('location', key, value=place[key])
        self._app.config.save()
        return place['name']

    def system(self, system_data):
        """system_data: what the System page shows; the rest comes from the last snapshot."""
        last = self._app.latest
        SystemDetailDialog({**system_data, 'extended': last.get('extended_system_info') or {},
                            'load_avg': last.get('load_avg'), 'uptime': last.get('uptime', 0)}, self._app).exec()

    def storage(self, storage_data):
        """Every disk."""
        StorageDetailDialog(storage_data, self._app).exec()

    def processes(self):
        """The busiest programs."""
        ProcessDetailDialog(self._app.latest.get('detailed_processes', []), self._app).exec()

    def quote(self, crypto_data):
        """One coin, or the euro."""
        CryptoDetailDialog(crypto_data, self._app).exec()

    def connections(self, network_info_data):
        """Addresses, ports and network cards."""
        NetworkInfoDetailDialog(network_info_data, self._app).exec()

    def logs(self, container_id: str):
        """Fetch what a container wrote, and show it."""
        def show(logs):
            self._app.alert_overlay.settle(key='logs')
            LogDialog(f"Logs for {self._app.actions.container_name(container_id)}", logs, self._app).exec()

        self._app.alert_overlay.busy("Fetching container logs…", 'logs')
        self._app.load(lambda: self._app.docker_mgr.get_container_logs(container_id), show,
                   lambda error: self._app.alert_overlay.settle(f"Failed to fetch logs: {error}", 'logs'))

    def settings(self, tab: str = ""):
        """The Settings sheet. tab: the name of the one to open."""
        dialog = SettingsDialog(self._app.config, self._app, pairing=self._app.bridge.pairing, pin=self._app.pin, find_place=self.find_place,
                                find_station=self.find_station, later=not tab)
        for i in range(dialog.tabs.count()):
            if dialog.tabs.tabText(i) == tab:
                dialog.tabs.setCurrentIndex(i)
        dialog.agents_wanted.connect(self.agents)
        dialog.memory_wanted.connect(self._app.assistant.open_memory)
        dialog.voice_wanted.connect(self.voice)
        dialog.music_wanted.connect(self.music)
        dialog.away_wanted.connect(self.away)
        dialog.backup_wanted.connect(self.backup)
        dialog.report_wanted.connect(self.report)
        dialog.rights_wanted.connect(self._app.rights.show)
        dialog.setup_wanted.connect(lambda: QTimer.singleShot(0, self._app.first_start.again))
        dialog.settings_saved.connect(self._app.on_settings_saved)
        dialog.exec()

    def away(self):
        """The sheet for phones away from home."""
        AwayDialog(self._app.away, self._app.bridge.pairing.devices, lambda: self._app.latest.get('public_ip'), self._app.load, self._app).exec()
