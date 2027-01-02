"""
The first start: one question at a time, and every one can be skipped. What someone chooses counts at once.
"""


from PyQt6.QtCore import pyqtSignal

from ui.base import TouchDialog
from ui.board.kit import lbl

from .parts import Readable
from .setup_steps import STEPS, GestureStep, Offers


class SetupDialog(Readable, TouchDialog):
    """The steps, with Back and Next. Closing it halfway keeps where it was, in `ui.setup`."""

    changed = pyqtSignal()          # Something to save and to show
    moved = pyqtSignal()            # Another step: only to save
    subject = "Setting up"

    def __init__(self, offers: Offers, parent=None, at: int = 0):
        super().__init__(parent, 1200, self.TALLEST, title="Set up", area="Dashboard")
        self._offers = offers
        self.all_done, self._mine = False, False
        self.step = None
        self.close_button.clicked.disconnect()
        self.close_button.clicked.connect(lambda: self.reject())
        self.count = self.add_header_widget(lbl("", "meta"))
        self.old = self.add_header_button("I have a backup", offers.bring_back)
        self.back = self.add_footer_button("Back", lambda: self.go(self.at - 1))
        self.next = self.add_footer_button("", self._go_on, 'signal')
        self.go(at)

    def go(self, at: int):
        """Show a step, as things are now."""
        self.at = max(0, min(at, len(STEPS) - 1))
        if self.step:
            self.body_layout.removeWidget(self.step)
            self.step.hide()
            self.step.deleteLater()
        self.step = STEPS[self.at](self._offers)
        self.step.changed.connect(self._tell)
        self.step.answered.connect(self._label)
        self.body_layout.addWidget(self.step, 1)
        self.count.setText(f"{self.at + 1} of {len(STEPS)}")
        self.back.setEnabled(self.at > 0)
        self.old.setVisible(self.at == 0)
        self._offers.config.set_nested('ui', 'setup', value=self.at)
        self.moved.emit()
        self._label()

    def _label(self):
        last = self.at == len(STEPS) - 1
        self.next.setText("Done" if last else "Next" if self.step.chosen else "Skip")

    def _go_on(self):
        if self.at < len(STEPS) - 1:
            self.go(self.at + 1)
        else:
            self.all_done = True
            self.accept()

    def _tell(self):
        self._mine = True
        self.changed.emit()
        self._mine = False

    def follow(self):
        """Something else changed the settings, such as the assistant beside it."""
        if not self._mine and not isinstance(self.step, GestureStep):
            self._offers.picked = None
            self.go(self.at)

    def dismiss(self):
        """A pull or a touch beside it doesn't close this one: those are what people try out here."""
        self._settle_back()
        if isinstance(self.step, GestureStep):
            self.step.try_out('pull')

    def leave(self):
        """Closed on purpose, by a phone."""
        self.reject()

    def refresh(self, *_):
        """New figures came in."""
        self.step.refresh()

    def two_fingers(self) -> bool:
        """A tap with two fingers. True when it was only to try it."""
        if not isinstance(self.step, GestureStep):
            return False
        self.step.try_out('two')
        return True
