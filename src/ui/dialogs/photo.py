"""
One photo as large as it fits, and the others.
"""

from contextlib import suppress

from PyQt6.QtWidgets import QWidget

from pagebook import Refused
from theme import TOUCH
from ui.base import TouchDialog
from ui.board.controls import SignButton
from ui.board.draw import EmptyState
from ui.board.photo import PhotoFace

from .confirm import ask


class PhotoDialog(TouchDialog):
    """Starts at the photo `key`. Only photos that came from a phone can be removed here."""

    def __init__(self, photos, key: str | None = None, parent: QWidget | None = None):
        super().__init__(parent, *self.FULL, title="Photos", area="Album")
        self._photos, self.key = photos, key
        self.gone = self.add_header_button("Remove", self._remove, 'fault')
        self.back = self.add_header_widget(SignButton('left', "Photo before this", TOUCH))
        self.on = self.add_header_widget(SignButton('right', "Next photo", TOUCH))
        self.back.clicked.connect(lambda: self._turn(-1))
        self.on.clicked.connect(lambda: self._turn(1))
        self.face = PhotoFace(cover=False)
        self.replace_body(self.face)
        self.none = EmptyState("No photos yet", "Send them from the phone app, or put pictures in ~/.nuc-dashboard/photos.")
        self.replace_body(self.none)
        self._show()

    def _turn(self, by: int):
        keys = sorted(self._photos.all())
        if keys:
            self.key = keys[(keys.index(self.key) + by) % len(keys)] if self.key in keys else keys[0]
        self._show()

    def _show(self):
        files = self._photos.all()
        keys = sorted(files)
        if self.key not in files:
            self.key = keys[0] if keys else None
        self.set_title(f"Photo {keys.index(self.key) + 1} of {len(keys)}" if self.key else "Photos")
        self.gone.setVisible(bool(self.key) and self._photos.can_remove(self.key))
        self.back.setEnabled(len(keys) > 1)
        self.on.setEnabled(len(keys) > 1)
        self.face.setVisible(bool(self.key))
        self.none.setVisible(not self.key)
        if self.key:
            self.face.show_photo(files[self.key])

    def _remove(self):
        if not ask("Remove this photo?", "It was sent from a phone. The dashboard's copy is deleted.", "Remove", self.host):
            return
        keys = sorted(self._photos.all())
        after = keys[(keys.index(self.key) + 1) % len(keys)] if self.key in keys else None
        with suppress(Refused):         # Gone already
            self._photos.remove(self.key)
        self.key = after
        self._show()
