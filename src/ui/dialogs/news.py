"""
One news story to read: its text comes from the article's own page.
"""

import threading
from contextlib import suppress

from PyQt6.QtCore import QRectF, pyqtSignal
from PyQt6.QtGui import QPainter, QPixmap
from PyQt6.QtWidgets import QWidget

from logic.news import article_text, clean
from theme import CUT
from ui.base import TouchDialog
from ui.board.kit import cut_path, fmt_ago, lbl

from .parts import Readable


class _Photo(QWidget):
    """A picture that fills its place, keeping more of the top, where faces are."""

    def __init__(self, photo: QPixmap):
        super().__init__()
        self._photo = photo
        self.setMinimumHeight(120)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        area = QRectF(self.rect())
        wide, high = self._photo.width(), self._photo.height()
        scale = max(area.width() / wide, area.height() / high)
        part = area.width() / scale, area.height() / scale
        p.setClipPath(cut_path(area, CUT))
        p.drawPixmap(area, self._photo, QRectF((wide - part[0]) / 2, (high - part[1]) * 0.3, *part))


class NewsDetailDialog(Readable, TouchDialog):
    """The summary at once, and the full text in its place when that has come in. d: one story of a snapshot's 'news'."""

    _arrived = pyqtSignal(list)     # The paragraphs, from the thread that fetched them; empty when the site refuses
    subject = "this story"

    def __init__(self, d, parent=None, photo=None):
        """photo: the picture of the story, for when there is little to read."""
        byline = "   ".join(p for p in (d.get('source') or "", fmt_ago(d.get('published'))) if p)
        super().__init__(parent, *(self.FULL if d.get('link') else (self.WIDEST,)), title=byline, area="News")
        self.d, self._photo = d, photo
        self.body_layout.setContentsMargins(0, 0, 90, 0)  # Long lines are hard to follow
        headline = lbl(clean(d.get('title', '')), "lead")
        headline.setWordWrap(True)
        self.body_layout.addWidget(headline)
        self.body_layout.setSpacing(18)
        self._summary = self._paragraph(clean(d.get('summary') or '') or "The feed has no summary for this story.")
        self._note = lbl("Fetching the full story…" if d.get('link') else "", "note")
        self.body_layout.addWidget(self._note)
        self.body_layout.addStretch()
        if d.get('link'):
            self._arrived.connect(self._show_text)
            threading.Thread(target=self._fetch, args=(d['link'],), name="article", daemon=True).start()

    def _paragraph(self, text: str):
        label = lbl(text, "text", "paper")
        label.setWordWrap(True)
        self.body_layout.addWidget(label)
        return label

    def _fetch(self, link: str):
        paragraphs = article_text(link)
        with suppress(RuntimeError):        # Closed in the meantime
            self._arrived.emit(paragraphs)

    def _show_text(self, paragraphs: list):
        if not paragraphs:
            self._note.setText("The site doesn't share the full text here.")
            if self._photo:
                self.body_layout.takeAt(self.body_layout.count() - 1)       # The picture takes what is left
                self.body_layout.addWidget(_Photo(self._photo), 1)
            return
        self._summary.hide()
        self._note.hide()
        self.body_layout.takeAt(self.body_layout.count() - 1)
        for text in paragraphs:
            self._paragraph(text)
        self.body_layout.addStretch()
