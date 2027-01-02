"""
News: one story at a time. Its picture fills the screen behind a large headline;
the next three stories wait along the bottom. Moves on by itself, or on tap.
"""

import re
import time

from PyQt6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, QSize, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetricsF, QImageReader, QPainter, QPixmap, QTextLayout
from PyQt6.QtNetwork import QNetworkRequest
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from logic.news import TOPICS
from theme import FONT, LIGHT, MINT, SURFACE, TEXT, px
from ui.utils import get_network_manager

from .draw import alpha
from .kit import SIDE, BoardRow, EmptyState, fmt_ago, lbl, stale_note

STORY_MS = 30_000
HOLD_MS = 3_600_000  # How long a story someone picked stays
SCREEN = QSize(1280, 720)
UPCOMING = 3
TRY_AGAIN_S = 300    # Before asking again for a picture that didn't come


def fit_lines(font: QFont, text: str, width: float, lines: int) -> list[str]:
    """Wrap text to a number of lines; the last ends in "…" when it doesn't fit."""
    layout = QTextLayout(text, font)
    layout.beginLayout()
    out = []
    while len(out) < lines:
        line = layout.createLine()
        if not line.isValid():
            break
        line.setLineWidth(width)
        out.append((line.textStart(), line.textLength()))
    layout.endLayout()
    # Qt counts in UTF-16, where an emoji takes two places
    units = text.encode('utf-16-le', 'surrogatepass')

    def part(start: int, end: int | None = None) -> str:
        return units[2 * start:None if end is None else 2 * end].decode('utf-16-le', 'surrogatepass').strip()
    result = [part(a, a + n) for a, n in out]
    if out and 2 * sum(out[-1]) < len(units):
        result[-1] = QFontMetricsF(font).elidedText(part(out[-1][0]), Qt.TextElideMode.ElideRight, width)
    return result


class Pictures:
    """Downloads story pictures, scaled down to the screen, and keeps the last ones. Only what was shown lately stays unpacked: that takes
    thirty times the room."""

    LIMIT = 30
    LEAST_OPEN = 4               # The story on screen and the next three, however large
    OPEN_BYTES = 28_000_000      # Unpacked. Six photos that fill the screen, or hundreds of logos

    def __init__(self, arrived):
        """arrived is called after every download, also one that failed."""
        self._arrived = arrived
        self._have: dict[str, QByteArray] = {}      # As they came
        self._open: dict[str, QPixmap] = {}         # The last ones asked for, the newest at the end
        self._missed: dict[str, float] = {}     # When a download failed, by time.monotonic()
        self._busy: dict[str, object] = {}

    def get(self, url: str | None) -> QPixmap | None:
        """The picture when it is there; else it is asked for and None comes back."""
        if not url or url in self._busy:
            return None
        if url in self._have:
            photo = self._open.pop(url, None) or self.decode(self._have[url])
            self._keep_open(url, photo)
            return photo
        if url in self._missed and time.monotonic() - self._missed[url] < TRY_AGAIN_S:
            return None
        request = QNetworkRequest(QUrl(url))
        request.setTransferTimeout(10_000)
        request.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, "Mozilla/5.0 (X11; Linux x86_64) RSS reader")
        reply = get_network_manager().get(request)
        self._busy[url] = reply
        reply.finished.connect(lambda: self._done(url, reply))
        return None

    def _keep_open(self, url: str, photo: QPixmap):
        self._open[url] = photo
        while len(self._open) > self.LEAST_OPEN and sum(p.width() * p.height() * 4 for p in self._open.values()) > self.OPEN_BYTES:
            self._open.pop(next(iter(self._open)))

    def _done(self, url, reply):
        self._busy.pop(url, None)
        data = reply.readAll()
        photo = self.decode(data)
        self._missed.pop(url, None)
        kept, value = (self._missed, time.monotonic()) if photo is None else (self._have, data)
        kept[url] = value
        if photo is not None:
            self._keep_open(url, photo)
        while len(kept) > self.LIMIT:
            self._open.pop(gone := next(iter(kept)), None)
            kept.pop(gone)
        reply.deleteLater()
        self._arrived()

    @staticmethod
    def decode(data: QByteArray) -> QPixmap | None:
        """No larger than the screen needs; None when it isn't a picture."""
        buffer = QBuffer(data)
        buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        reader = QImageReader(buffer)
        reader.setAutoTransform(True)
        size = reader.size()
        if size.isValid() and size.width() > SCREEN.width() and size.height() > SCREEN.height():
            reader.setScaledSize(size.scaled(SCREEN, Qt.AspectRatioMode.KeepAspectRatioByExpanding))
        image = reader.read()
        return None if image.isNull() else QPixmap.fromImage(image)


class NextStory(QWidget):
    """A small picture with the headline beside it. The first one carries the countdown."""

    clicked = pyqtSignal()
    THUMB_W, H, LINE = 128, 84, 2

    def __init__(self, parent=None):
        super().__init__(parent)
        self._title, self._photo, self._progress, self._down = "", None, None, False
        self._thumb = None          # The photo at its size here
        self.setFixedHeight(self.H + 12)

    def show_story(self, title: str, photo: QPixmap | None):
        """Without a title there is nothing here, also nothing to tap."""
        if (title, photo) != (self._title, self._photo):
            self._title, self._photo, self._thumb = title, photo, None
            self.update()

    def set_progress(self, fraction: float | None):
        """How far the countdown is, 0 to 1; None hides it."""
        before, self._progress = self._progress, fraction
        if (before is None) != (fraction is None) or round((before or 0) * self.width()) != round((fraction or 0) * self.width()):
            self.update(0, 0, self.width(), self.LINE)

    def mousePressEvent(self, event):
        self._down = True
        self.update()

    def mouseReleaseEvent(self, event):
        self._down = False
        self.update()
        if self._title and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()

    def _small(self, photo: QPixmap, ratio: float) -> QPixmap:
        """Cut to the shape of its place, keeping more of the top, and made small: once, as a fade behind it draws this again and again."""
        part = QSize(self.THUMB_W, self.H).scaled(photo.size(), Qt.AspectRatioMode.KeepAspectRatio).expandedTo(QSize(1, 1))
        cut = photo.copy((photo.width() - part.width()) // 2, round((photo.height() - part.height()) * 0.3), part.width(), part.height())
        return cut.scaled(QSize(self.THUMB_W, self.H) * ratio, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)

    def paintEvent(self, event):
        if not self._title:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        w = self.width()
        p.fillRect(QRectF(0, 0, w, self.LINE), alpha(TEXT, 0.22))
        if self._progress is not None:
            p.fillRect(QRectF(0, 0, w * self._progress, self.LINE), QColor(MINT))
        if event.rect().bottom() < self.LINE:       # Only the countdown went on
            return
        thumb = QRectF(0, 12, self.THUMB_W, self.H)
        if self._photo:
            self._thumb = self._thumb or self._small(self._photo, self.devicePixelRatioF())
            p.drawPixmap(thumb, self._thumb, QRectF(self._thumb.rect()))
        else:
            p.fillRect(thumb, QColor(SURFACE))
        if self._down:
            p.fillRect(self.rect(), alpha(MINT, 0.12))
        font = QFont(FONT)
        font.setPixelSize(px(20))
        font.setWeight(QFont.Weight.Medium)
        p.setFont(font)
        p.setPen(QColor(LIGHT))
        x = self.THUMB_W + 14
        lines = fit_lines(font, self._title, w - x, 3)
        step = round(px(20) * 1.32)
        y = 12 + (self.H - len(lines) * step) / 2
        for i, line in enumerate(lines):
            p.drawText(QRectF(x, y + i * step, w - x + 4, step), Qt.AlignmentFlag.AlignVCenter, line)


class NewsPage(QWidget):
    """The story on screen, and the next three. It counts only while the page shows."""

    article_clicked = pyqtSignal(dict)
    photo_changed = pyqtSignal(object)  # QPixmap or None, for the backdrop

    def __init__(self, parent=None):
        super().__init__(parent)
        self._stories: list[dict] = []
        self._index = 0
        self._elapsed = 0
        self._story_ms, self._hold_ms = STORY_MS, HOLD_MS
        self._held = False
        self._pictures = Pictures(self._show)

        root = QVBoxLayout(self)
        root.setContentsMargins(SIDE, 0, SIDE, 28)
        root.setSpacing(0)
        self.empty = EmptyState("Fetching the news", "This takes a few seconds after a restart.")
        root.addWidget(self.empty, 1)
        root.addStretch(1)

        meta = QHBoxLayout()
        meta.setSpacing(0)
        self.topic = lbl("", "note", "live")
        self.byline = lbl("", "note")
        self.note = lbl("", "note", "warn")
        for w in (self.topic, self.byline):
            meta.addWidget(w)
        meta.addStretch()
        meta.addWidget(self.note)
        root.addLayout(meta)
        root.addSpacing(8)
        self.title = lbl("", "story")
        self.summary = lbl("", "text")
        # Only the words open the story, so a hand on the photo can swipe
        self.words = BoardRow(ruled=False)
        self.words.clicked.connect(self.open_story)
        text = QVBoxLayout(self.words)
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(10)
        text.addWidget(self.title)
        text.addWidget(self.summary)
        root.addWidget(self.words)
        root.addSpacing(26)

        strip = QHBoxLayout()
        strip.setSpacing(28)
        self.upcoming = []
        for step in range(1, UPCOMING + 1):
            tile = NextStory()
            tile.clicked.connect(lambda s=step: self.pick(s))
            strip.addWidget(tile, 1)
            self.upcoming.append(tile)
        root.addLayout(strip)

        self._timer = QTimer(self)
        self._timer.setInterval(200)
        self._timer.timeout.connect(self._tick)

    # -- which story ---------------------------------------------------------
    @property
    def story(self) -> dict | None:
        """The one on screen."""
        return self._stories[self._index] if self._stories else None

    @property
    def place(self) -> tuple[int, int]:
        """Which story this is, from 1, and how many there are."""
        return self._index + 1, len(self._stories)

    def advance(self, steps: int = 1):
        """Further along the list, round and round; the time starts again."""
        if self._stories:
            self._index = (self._index + steps) % len(self._stories)
            self._elapsed = 0
            self._held = False
            self._show()

    def pick(self, steps: int = 0):
        """Someone chose this story: it stays much longer than one that came by itself."""
        self.advance(steps)
        self._held = bool(self._stories)      # Before the first news there is nothing to hold

    def set_pace(self, story_ms: int, hold_ms: int):
        """How long a story stays by itself, and once someone picked it."""
        self._story_ms, self._hold_ms = story_ms, hold_ms

    def _tick(self):
        self._elapsed += self._timer.interval()
        if self._elapsed >= (self._hold_ms if self._held else self._story_ms):
            self.advance()
        else:
            self.upcoming[0].set_progress(0 if self._held else self._elapsed / self._story_ms)

    def showEvent(self, event):
        super().showEvent(event)
        self._timer.start()
        self._show()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._timer.stop()
        self._held = False

    def open_story(self):
        """Read the story on screen."""
        if self.story:
            self.pick()
            self.article_clicked.emit(self.story)

    def photo_of(self, story: dict) -> QPixmap | None:
        """The picture of a story, if it is here."""
        return self._pictures.get(story.get('image_url'))

    # -- content -------------------------------------------------------------
    def update_data(self, data: dict):
        """Newest figures on the page. data: a snapshot of the DataWorker."""
        self.note.setText(stale_note(data, 'news'))
        stories = data.get('news') or []
        links = [s.get('link') for s in stories]
        if not stories or links == [s.get('link') for s in self._stories]:
            return
        # A refresh keeps the story on screen when it is still in the list
        current = self.story.get('link') if self.story else None
        if self._held and current not in links:
            stories, links = [self.story, *stories], [current, *links]
        self._stories = list(stories)
        if current not in links:
            self._elapsed = 0
        self._index = links.index(current) if current in links else 0
        self._show()

    def _fit(self, label: QLabel, text: str, width: int, lines: int) -> int:
        """Fill a label with as much as fits; returns the number of lines."""
        label.ensurePolished()
        fitted = fit_lines(label.font(), text, width, lines)
        label.setText("\n".join(fitted))
        return len(fitted)

    def _show(self):
        story = self.story
        self.empty.setVisible(story is None)
        if story is None:
            return
        self.topic.setText(TOPICS.get(story.get('topic'), ""))
        facts = [story.get('source') or "", fmt_ago(story.get('published'))]
        self.byline.setText(("    " if self.topic.text() else "") + "    ".join(f for f in facts if f))
        lines = self._fit(self.title, story.get('title') or "", 1120, 3)
        # A long headline says enough by itself
        summary = re.sub(r"<[^>]+>", "", story.get('summary') or "")
        self._fit(self.summary, summary if lines < 3 else "", 1000, 2)
        self.summary.setVisible(bool(self.summary.text()))
        for step, tile in enumerate(self.upcoming, 1):
            if step >= len(self._stories):
                tile.show_story("", None)
                continue
            following = self._stories[(self._index + step) % len(self._stories)]
            tile.show_story(following.get('title') or "", self._pictures.get(following.get('image_url')))
        if self.isVisible():
            self.photo_changed.emit(self._pictures.get(story.get('image_url')))
