"""
The voice: whether it speaks, which one, how loud, and what it keeps to itself.
"""

from collections.abc import Callable

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QButtonGroup, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from options import OPTIONS, value_of
from pagebook import Refused
from theme import TOUCH
from ui.base import TouchDialog
from ui.board.controls import SignButton, VolumeBar
from ui.board.kit import Rule, Switch, button, chip, lbl
from voices import ENGINES, choices

from .parts import field


class VoiceDialog(TouchDialog):
    """Everything counts at once, so you hear what you choose. voice: the Voice; keep(key, value) puts a setting in place.
    hearing: the Hearing, for phones that talk back."""

    def __init__(self, voice, config, keep: Callable[[str, object], None], parent=None, hearing=None,
                 keep_hearing: Callable[[bool], None] = lambda _on: None):
        super().__init__(parent, 980, title="Voice", area="Assistant")
        self._voice, self._config, self._keep = voice, config, keep
        self.hear = self.add_header_button("Hear it", self._hear)
        self.get = self.add_header_button("Download", voice.install, 'signal')
        col = self.body_layout
        col.setSpacing(16)
        self.enabled = self._switch(col, 'enabled', "Speak aloud",
                                    "Reminders, the briefing, a finished timer, urgent alerts and short answers to your phone. "
                                    "Silent at night, except for reminders")
        pair = QHBoxLayout()
        pair.setSpacing(40)
        col.addLayout(pair)
        self.appointments = self._switch(pair, 'appointments', "Say appointments too", "Anyone in the room hears them")
        self._hearing, self.heard = hearing, None
        if hearing:
            self.heard = self._row(pair, "Talk from a phone", "", hearing.enabled, keep_hearing)
            hearing.changed.connect(self.show_hearing)
        col.addWidget(Rule())
        row = QHBoxLayout()
        row.setSpacing(12)
        self.engines = QButtonGroup(self)
        for i, (engine, name) in enumerate(ENGINES.items()):
            c = chip(name)
            c.setChecked(engine == voice.chosen.engine)
            self.engines.addButton(c, i)
            row.addWidget(c, 1)
        self.engines.idClicked.connect(self._choose_engine)
        col.addLayout(row)
        col.addWidget(self._picker())
        col.addWidget(self._server())
        self.state = lbl("", "note", elided=True)
        col.addWidget(self.state)
        self.volume = VolumeBar()
        self.volume.set_value(value_of(config, 'voice.volume'))
        self.volume.moved.connect(lambda level: keep('volume', max(5, level)))
        self.called = QLineEdit(value_of(config, 'voice.name'))
        self.called.setPlaceholderText("None")
        self.called.setMaxLength(20)
        self.called.setFixedHeight(TOUCH)
        self.called.editingFinished.connect(self._rename)
        foot = QHBoxLayout()
        foot.setSpacing(24)
        foot.addWidget(field("Its name", self.called), 1)
        foot.addWidget(field("Volume", self.volume), 2)
        col.addLayout(foot)
        col.addStretch()
        voice.changed.connect(self.show_state)
        self.show_state()
        if hearing:
            self.show_hearing()

    def _switch(self, col, key: str, name: str, about: str) -> Switch:
        return self._row(col, name, about, bool(value_of(self._config, f"voice.{key}")), lambda on: self._keep(key, on))

    def _row(self, col, name: str, about: str, on: bool, keep: Callable[[bool], None]) -> Switch:
        row = QHBoxLayout()
        words = QVBoxLayout()
        words.setSpacing(2)
        words.addWidget(lbl(name, "title"))
        note = lbl(about, "meta")
        note.setWordWrap(True)
        words.addWidget(note)
        row.addLayout(words, 1)
        switch = Switch(name)
        switch.about = note
        switch.setChecked(on)
        switch.toggled.connect(keep)
        row.addWidget(switch)
        col.addLayout(row, 1)
        return switch

    def _picker(self) -> QWidget:
        """One voice at a time, with the ones beside it an arrow away."""
        self.picker = QWidget()
        row = QHBoxLayout(self.picker)
        row.setContentsMargins(0, 0, 0, 0)
        self.name = lbl("", "headline")
        self.name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.before, self.after = SignButton('previous', "The voice before", TOUCH), SignButton('next', "The next voice", TOUCH)
        self.before.clicked.connect(lambda: self._step(-1))
        self.after.clicked.connect(lambda: self._step(1))
        row.addWidget(self.before)
        row.addWidget(self.name, 1)
        row.addWidget(self.after)
        return self.picker

    def _server(self) -> QWidget:
        self.server = QWidget()
        row = QHBoxLayout(self.server)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        self.address, self.server_voice = QLineEdit(), QLineEdit()
        for edit, hint, wide in ((self.address, "http://192.168.1.20:8000", 3), (self.server_voice, "Name of the voice", 2)):
            edit.setPlaceholderText(hint)
            edit.setFixedHeight(TOUCH)
            edit.setMaxLength(300 if edit is self.address else 80)
            row.addWidget(edit, wide)
        self.use = button("Use it")
        self.use.clicked.connect(self._use_server)
        row.addWidget(self.use)
        if self._voice.chosen.engine == 'server':
            self.address.setText(value_of(self._config, 'voice.server'))
            self.server_voice.setText(self._voice.chosen.voice)
        return self.server

    # -- choosing ------------------------------------------------------------
    def _choose_engine(self, number: int):
        self._voice.stop('sample')
        self._keep('engine', list(ENGINES)[number])
        if not self.address.text():
            self.address.setText(value_of(self._config, 'voice.server'))

    def _step(self, by: int):
        there = choices(self._voice.chosen.engine, self._voice.folder)
        self._voice.stop('sample')
        self._keep('voice', there[(there.index(self._voice.chosen.voice) + by) % len(there)])

    def _use_server(self):
        address, name = self.address.text().strip(), self.server_voice.text().strip()
        if not address.startswith(("http://", "https://")) or " " in address:
            self.state.setText("The address has to start with http:// or https://")
            return
        self._keep('server', address)
        self._keep('voice', name or "default")

    def _rename(self):
        name = self.called.text().strip()
        if name == value_of(self._config, 'voice.name'):
            return
        try:
            self._keep('name', OPTIONS['voice.name'].read([name]) if name else "")
        except Refused:
            self.state.setText("A name has letters only, at most 20")

    def _hear(self):
        self._rename()
        self._voice.sample()
        self.show_state()

    def show_state(self):
        """What the voice can do now."""
        voice, engine = self._voice, self._voice.chosen.engine
        self.picker.setVisible(engine != 'server')
        self.server.setVisible(engine == 'server')
        self.name.setText(voice.chosen.name)
        self.state.setText(voice.state)
        self.get.setVisible(engine != 'server' and not voice.ready)
        self.get.setEnabled(not voice.busy)
        self.hear.setVisible(voice.ready)
        self.refit()

    def show_hearing(self):
        """How listening to phones stands."""
        hearing = self._hearing
        self.heard.about.setText(hearing.busy or hearing.problem or
                                 ("Hold the microphone in the app" if hearing.ready else "Takes a download of 670 MB"))
        self.refit()

    def done(self, code: int):
        """Closing it ends the sample too."""
        if self.is_open:
            self._voice.stop('sample')
            self._voice.changed.disconnect(self.show_state)
            if self._hearing:
                self._hearing.changed.disconnect(self.show_hearing)
        super().done(code)
