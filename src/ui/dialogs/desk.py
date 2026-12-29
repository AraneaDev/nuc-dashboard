"""
The sheets behind the timer, the note and the websites.
"""

from contextlib import suppress
from datetime import datetime

from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QTextEdit, QVBoxLayout, QWidget

from desk import IDLE, LONGEST_NOTE, OVER, PAUSED, RUNNING
from logic.sites import LONGEST_NAME, MOST, parse_site, read_sites, site_line
from pagebook import Refused
from theme import FAULT_TEXT, FONT, px
from ui.base import TouchDialog
from ui.board.desk import TimerFace
from ui.board.kit import Dot, button, lbl
from ui.utils import clear_layout

from .confirm import ask
from .parts import adder


class TimerDialog(TouchDialog):
    """A tap on a time starts it."""

    MINUTES = (1, 3, 5, 10, 15, 20, 25, 30, 45, 60, 90, 120)

    def __init__(self, desk, parent=None):
        super().__init__(parent, 1000, 560, title="Timer", area="Desk")
        self._desk = desk
        self.face = TimerFace(hint=False)
        self.face.setFixedHeight(190)
        self.body_layout.addWidget(self.face)
        grid = QGridLayout()
        grid.setSpacing(12)
        self.times = {}
        for i, minutes in enumerate(self.MINUTES):
            b = self.times[minutes] = button(f"{minutes} min" if minutes < 60 else f"{minutes / 60:g} hour{'s' if minutes > 60 else ''}")
            b.clicked.connect(lambda _on, m=minutes: desk.run_timer(m * 60))
            grid.addWidget(b, i // 6, i % 6)
        self.body_layout.addLayout(grid)
        self.body_layout.addStretch()
        self.pause = self.add_footer_button("Pause", self._pause)
        self.more = self.add_footer_button("1 min more", self._more)
        self.off = self.add_footer_button("Stop", desk.stop_timer, 'fault')
        desk.changed.connect(self._show)
        self.finished.connect(self._seen)
        self._show()

    def _show(self):
        state = self._desk.state
        self.face.show_timer(self._desk.snapshot()['timer'])
        self.pause.setText("Go on" if state == PAUSED else "Pause")
        self.pause.setEnabled(state in (RUNNING, PAUSED))
        self.more.setEnabled(state in (RUNNING, PAUSED))
        self.off.setText("Done" if state == OVER else "Stop")
        self.off.setEnabled(state != IDLE)

    def _pause(self):
        (self._desk.resume if self._desk.state == PAUSED else self._desk.pause)()

    def _more(self):
        with suppress(Refused):         # A day is the most
            self._desk.add_time(60)

    def _seen(self):
        """Closing it after it went off is enough."""
        self._desk.changed.disconnect(self._show)
        if self._desk.state == OVER:
            self._desk.stop_timer()


class NoteDialog(TouchDialog):
    """Paper: what is on it when the sheet closes, stays."""

    def __init__(self, desk, parent=None):
        super().__init__(parent, 1000, 420, title="Note", area="Desk")
        self._desk = desk
        self.text = QTextEdit()
        self.text.setAcceptRichText(False)
        self.text.setPlaceholderText("Tap to type")
        self.text.setPlainText(desk.note)
        self.text.setFixedHeight(230)
        self.text.setStyleSheet(f"font-family: {FONT}; font-size: {px(24)}px;")
        self.text.textChanged.connect(self._count)
        self.body_layout.addWidget(self.text)
        self.room = lbl("", "meta")
        self.body_layout.addWidget(self.room)
        self.body_layout.addStretch()
        self.add_header_button("Clear", self.text.clear)
        self._opened_with = self._typed()
        self.finished.connect(self._keep_note)
        self._count()

    def _typed(self) -> str:
        return self.text.toPlainText().strip()

    def _keep_note(self):
        """Only when it was changed here: a phone may have written another one meanwhile."""
        if self._typed() == self._opened_with:
            return
        try:
            self._desk.write(self._typed()[:LONGEST_NOTE])
        except Refused as e:
            toasts = getattr(self.host, 'alert_overlay', None)
            if toasts:
                toasts.say(str(e), alarm=True)

    def _count(self):
        left = LONGEST_NOTE - len(self._typed())
        self.room.setText(f"{left} characters left" if left >= 0 else f"{-left} characters too long; the end will be cut off")


def site_words(site: dict) -> str:
    """How a website is doing, in a few words. site: one of a snapshot's 'sites'."""
    if site['up'] is None:
        return "Not checked yet"
    if site['up']:
        return f"{site['ms']} ms" if site['ms'] is not None else "Up"
    when = datetime.fromtimestamp(site['since'])
    return f"Down since {when.strftime('%H:%M' if when.date() == datetime.now().date() else '%a %H:%M')}"


class SitesDialog(TouchDialog):
    """The websites that are watched: add one, or take one away."""

    LEAST = 360

    def __init__(self, config, data: dict, parent=None):
        super().__init__(parent, self.WIDEST, title="Websites", area="Watch")
        self._config = config
        self._rows = {}                         # Address: its dot and the label under its name
        self._sites = read_sites(config.get_nested('sites', 'list'))
        self._known: dict[str, dict] = {}       # Address: how it was at the last look
        self._list = QWidget()
        self._grid = QGridLayout(self._list)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(40)
        self._grid.setVerticalSpacing(4)
        self._grid.setColumnStretch(0, 1)
        self._grid.setColumnStretch(1, 1)
        self.body_layout.addWidget(self._list)
        self.body_layout.addStretch()
        self.problem = lbl("", "note", elided=True)
        self.body_layout.addWidget(self.problem)
        row, self.name, self.address, self.add = adder("Address, like example.org", LONGEST_NAME, lambda: self._say(""), self._add)
        self.body_layout.addLayout(row)
        self._lay_out()
        self.fill(data)

    def _say(self, problem: str):
        """What is wrong, or with nothing wrong what this is for."""
        self.problem.setStyleSheet(f"color: {FAULT_TEXT};" if problem else "")
        self.problem.setText(problem or "They are checked every minute. You get a message when one goes down, and when it is back.")

    def _lay_out(self):
        clear_layout(self._grid)
        self._rows = {}
        for i, (name, url) in enumerate(self._sites):
            self._grid.addWidget(self._row(name, url), i // 2, i % 2)
        if not self._sites:
            self._grid.addWidget(lbl("No websites yet. Add the first one below.", "text"), 0, 0, 1, 2)
        self.add.setEnabled(len(self._sites) < MOST)
        self._say("" if len(self._sites) < MOST else f"{MOST} is the most. Remove one to add another.")
        self.refit()

    def _row(self, name: str, url: str) -> QWidget:
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(14)
        dot, state = Dot(12), lbl("", "note", elided=True)
        h.addWidget(dot)
        words = QVBoxLayout()
        words.setSpacing(0)
        words.addWidget(lbl(name, "text", "paper", elided=True))
        words.addWidget(state)
        h.addLayout(words, 1)
        gone = button("Remove")
        gone.setAccessibleName(f"Remove {name}")
        gone.clicked.connect(lambda: self._remove(name, url))
        h.addWidget(gone)
        self._rows[url] = dot, state
        return row

    def fill(self, data: dict):
        """New figures came in."""
        sites = read_sites(self._config.get_nested('sites', 'list'))
        if sites != self._sites:        # A command or the assistant changed the list
            self._sites = sites
            self._lay_out()
        self._known = {s['url']: s for s in data.get('sites') or []}
        for url, (dot, state) in self._rows.items():
            site = self._known.get(url) or {'up': None}
            dot.set_tone({True: 'rise', False: 'fault', None: 'dim'}[site['up']])
            why = f": {site['why']}" if site['up'] is False and site['why'] else ""
            state.setText(site_words(site) + why)

    def _keep(self, sites):
        self._sites = sites
        self._config.set_nested('sites', 'list', value=[site_line(s) for s in sites])
        self._config.save()
        self._lay_out()
        self.fill({'sites': list(self._known.values())})

    def _add(self):
        address = self.address.text().strip()
        if address and "://" not in address:
            address = f"https://{address}"
        site = parse_site(f"{self.name.text().strip()} {address}")
        if not self.name.text().strip() or not address:
            self._say("Give a name and an address.")
        elif not site or " " in address:
            self._say("That address isn't right. It should look like example.org or http://10.0.0.5:8080.")
        elif site[1] in [url for _, url in self._sites]:
            self._say("That address is on the list already.")
        else:
            self.name.clear()
            self.address.clear()
            self._keep([*self._sites, site])

    def _remove(self, name: str, url: str):
        if ask(f"Remove {name}?", "The dashboard stops checking this website.", "Remove", self.host):
            self._keep([s for s in self._sites if s[1] != url])
