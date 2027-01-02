"""
The phone as a remote for this screen: what shows now, and what a phone can do with it.

Everything here runs on the thread of the screen. PhoneLink shares state() with the phones and passes on what they ask.
"""

import time
from urllib.parse import urlsplit

from PyQt6 import sip
from PyQt6.QtCore import QObject, QTimer
from PyQt6.QtWidgets import QAbstractSpinBox, QLineEdit, QTextEdit

import lines
from pagebook import Refused
from ui.board import CALENDAR, LOGS, MARKETS, NETWORK, NEWS, SYSTEM
from ui.dialogs import PhotoDialog, SharedDialog
from ui.layers import KEYS, LOCK, open_slabs
from ui.pointer import Pointer

SHOWN = QLineEdit.EchoMode.Normal

# What a phone may ask, and the kind of value that goes with it
SCREEN_ACTIONS = {'pause': bool, 'dark': bool, 'close': None, 'scroll': int, 'story': int, 'read': None, 'range': int,
                  'quote': str, 'month': int, 'filter': int, 'open': str, 'type': str, 'enter': None, 'move': list, 'tap': None, 'wheel': int}
LONGEST_TYPED, LONGEST_WORD, FARTHEST = 4000, 40, 2000


def fits(action: str, value) -> bool:
    """Whether a phone sent the right kind of value for one of SCREEN_ACTIONS."""
    kind = SCREEN_ACTIONS[action]
    if kind is None:
        return True
    if type(value) is not kind:
        return False
    if kind is list:
        return len(value) == 2 and all(type(v) in (int, float) and abs(v) <= FARTHEST for v in value)
    if kind is str:
        return len(value) <= (LONGEST_TYPED if action == 'type' else LONGEST_WORD)
    return kind is bool or abs(value) <= FARTHEST


class ScreenRemote(QObject):
    """Looks at the main window for phones, and presses its buttons for them."""

    def __init__(self, app):
        """app: the main window."""
        super().__init__(app)
        self._app = app
        self.pointer = Pointer(app)
        self._shared: dict | None = None        # What still has to be shown
        self._before = None         # The sheets that were open when something shared came over them
        self._typing = None         # The field a phone types in, and what stood before and after its words
        self._fields = 0
        self._openers = {
            'forecast': lambda: app.show_weather_detail((app._last_data or {}).get('weather') or {}),
            'system': lambda: app.show_system_detail(app.system_page.shown),
            'processes': app.show_process_detail,
            'storage': lambda: app.show_storage_detail((app._last_data or {}).get('disk_detailed') or []),
            'calendar': self._open_calendar,
            'connections': lambda: app.show_network_info_detail(app.network_page.shown),
            'reminders': app.assistant.open_reminders, 'timer': lambda: app._open_from_widget('timer', None),
            'briefing': app.assistant.open_briefing, 'controls': app.show_controls,
        }

    def _open_calendar(self):
        """Without one the dashboard asks for a secret link, on a sheet that no phone can use."""
        if not self._app.calendars.all():
            raise Refused("There is no calendar yet. Add one on your phone.")
        self._app._open_from_widget('calendar', None)

    # -- what shows ---------------------------------------------------------------------
    @property
    def _page(self) -> int:
        return self._app.stack.currentIndex()

    @property
    def sheet(self):
        """What lies on top of the pages; None when that is nothing. The keyboard belongs to the sheet under it."""
        slabs = [s for s in open_slabs(self._app) if s.layer not in (KEYS, LOCK)]
        return sorted(slabs, key=lambda s: s.layer)[-1] if slabs else None       # Of two alike, the newest

    def state(self) -> dict:
        """What a phone needs to be a remote for what shows now."""
        app, page, sheet = self._app, self._page, self.sheet
        out = {'page': app.book.ids[page], 'paused': app.rotation.paused, 'held': app.rotation.held, 'dark': app.is_dark,
               'locked': app.lock_screen.is_open, 'sheet': self._about(sheet) if sheet else None,
               'typing': self._field()}
        if page == NEWS and app.news_page.story:
            story, (index, count) = app.news_page.story, app.news_page.place
            out['story'] = {k: story.get(k) or "" for k in ('title', 'link', 'source', 'topic', 'image_url', 'published', 'summary')}
            out['story'].update(index=index, count=count)
        elif page in (SYSTEM, NETWORK):
            out['range'] = app.pages[page].ranges.hours
        elif page == MARKETS:
            out['quote'] = app.markets_page.chosen
        elif page == LOGS:
            out['filter'] = app.logs_page.filter
        return out

    def _about(self, sheet) -> dict:
        """A private sheet only says that it is there."""
        if self._closed_off:
            return {'title': "", 'private': True, 'pages': None}
        name, turner = getattr(sheet, 'title_label', None), getattr(sheet, 'turner', None)
        title = " ".join(name.text().split()) if name else getattr(sheet, 'called', "A sheet")
        return {'title': title, 'private': False, 'pages': turner.place if turner else None}

    # -- typing for the screen --------------------------------------------------------------
    def _field(self) -> dict | None:
        """The text field someone tapped, when a phone may type in it. Never a PIN or anything on a private sheet."""
        field = self._app.keyboard.field
        if field is None or sip.isdeleted(field) or self._app.lock_screen.is_open or self._closed_off \
                or isinstance(field.parentWidget(), QAbstractSpinBox) or getattr(field, 'echoMode', lambda: SHOWN)() != SHOWN:
            self._typing = None
            return None
        if self._typing is None or self._typing[0] is not field:
            text = field.toPlainText() if isinstance(field, QTextEdit) else field.text()
            at = field.textCursor().position() if isinstance(field, QTextEdit) else field.cursorPosition()
            self._fields += 1
            self._typing = field, text[:at], text[at:]
        return {'id': self._fields, 'name': field.placeholderText() or "Type for the dashboard", 'long': isinstance(field, QTextEdit),
                'sends': bool(field.property("sends"))}

    def _type(self, words: str):
        """Everything the phone typed so far, in place of what it typed before."""
        if not self._field():
            raise Refused("Tap a text field on the dashboard first.")
        field, before, after = self._typing
        if isinstance(field, QTextEdit):
            field.setPlainText(before + words + after)
            cursor = field.textCursor()
            cursor.setPosition(len(before + words))
            field.setTextCursor(cursor)
        else:
            field.setText(before + words.replace("\n", " ") + after)
            field.setCursorPosition(len(before + words))

    def _enter(self):
        """What the Enter key does: send, or put the keyboard away."""
        if self._field():
            field = self._typing[0]
            self._app.keyboard.close_keys()
            if field.property("sends"):
                QTimer.singleShot(0, field.returnPressed.emit)

    @property
    def _closed_off(self) -> bool:
        """Whether a private sheet is open anywhere, also under another one."""
        return any(getattr(s, 'private', False) for s in open_slabs(self._app))

    def turn(self, by: int):
        """One page further (1) or back (-1). Under a sheet nobody would see it."""
        if self._ready():
            self._app.turn_page(by)

    def show_page(self, number: int):
        """A page by its number."""
        if self._ready():
            self._app.open_page(number)

    def _ready(self) -> bool:
        """Light the screen. False when something lies over the pages."""
        self._app.light()
        return self.sheet is None and not self._app.lock_screen.is_open

    def do(self, action: str, value=None):
        """action: one of SCREEN_ACTIONS. What doesn't fit what shows now is refused: the phone was a moment behind."""
        app = self._app
        if action == 'pause':
            app.rotation.pause(value)
        elif action == 'dark':
            app.darken() if value else app.light()
        elif app.lock_screen.is_open:
            raise Refused("The dashboard is locked. Unlock it on its screen.")
        elif action in ('move', 'tap', 'wheel', 'type', 'enter'):
            if self._closed_off:
                raise Refused("That one can only be used on the dashboard itself.")
            app.light()
            {'move': lambda: self.pointer.nudge(*value), 'tap': self.pointer.tap, 'wheel': lambda: self.pointer.wheel(value),
             'type': lambda: self._type(value), 'enter': self._enter}[action]()
        elif action in ('close', 'scroll'):
            self._on_sheet(action, value)
        elif not self._ready():
            raise Refused("Something else is open on the dashboard. Close it first.")
        else:
            app.rotation.hold()
            self._on_page(action, value)

    def _on_sheet(self, action: str, value):
        sheet = self.sheet
        if sheet is None:
            return
        if action == 'close':       # Also a private one: it gives nothing away, and otherwise a phone could lock itself out
            getattr(sheet, 'leave', sheet.dismiss)()
        elif self._closed_off:
            raise Refused("That one can only be used on the dashboard itself.")
        elif getattr(sheet, 'turner', None):
            sheet.turner.turn(1 if value > 0 else -1)

    def share(self, title: str, text: str, link: str, photo: str):
        """Something a phone shared: a link to read, a photo or a piece of text. It comes over whatever is open, and in place
        of what was shared before: sheets that wait inside each other would pile up."""
        app = self._app
        app.light()
        if app.lock_screen.is_open or self._closed_off:
            raise Refused("The dashboard can't show that now. Unlock it or close what is open on it first.")
        app.rotation.hold()
        app.voice.answer(lines.SHOWN)
        self._shared = {'title': title, 'text': text, 'link': link, 'photo': photo}
        if self._before is None:
            self._show_shared()
            return
        for sheet in reversed([s for s in open_slabs(app) if s not in self._before]):
            sheet.dismiss()

    def _show_shared(self):
        self._before = open_slabs(self._app)
        try:
            while self._shared and not self._closed_off and not self._app.lock_screen.is_open:
                sent, self._shared = self._shared, None
                self._show_one(**sent)
        finally:
            self._shared = self._before = None

    def _show_one(self, title: str, text: str, link: str, photo: str):
        app = self._app
        if photo:
            app.photos.refresh()
            PhotoDialog(app.photos, photo, app).exec()
        elif link:
            app.show_news_detail({'title': title or link, 'link': link, 'source': urlsplit(link).hostname or "Shared",
                                  'published': time.time(), 'summary': text if text != title else ""})
        else:
            sheet = SharedDialog(title, text, app)
            if sheet.choose() == 'note':
                app.alert_overlay.say(app.commands.run(['note', text])['text'])

    def _on_page(self, action: str, value):
        app, page = self._app, self._page
        if action in ('story', 'read') and page == NEWS:
            if action == 'story':
                app.news_page.pick(1 if value > 0 else -1)
            else:
                app.news_page.open_story()
        elif action == 'range' and page in (SYSTEM, NETWORK):
            app.pages[page].ranges.choose(value)
        elif action == 'quote' and page == MARKETS:
            app.markets_page.choose(value)
        elif action == 'month' and page == CALENDAR:
            app.calendar_page.turn(1 if value > 0 else -1)
        elif action == 'filter' and page == LOGS:
            app.logs_page.choose(value)
        elif action == 'open' and value in self._openers:
            self._openers[value]()
        else:
            raise Refused("The dashboard shows something else by now.")
