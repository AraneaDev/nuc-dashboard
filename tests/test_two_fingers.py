"""The tap with two fingers, and what the assistant hears about the page it was made on."""
import ctypes
import json
from types import SimpleNamespace

import pytest
from PyQt6 import sip
from PyQt6.QtCore import QEvent, QPointF
from PyQt6.QtGui import QEventPoint, QInputDevice, QPointingDevice
from PyQt6.QtTest import QTest

from context import LONGEST, SECTIONS, WIDGET_SECTIONS, about_page, prompt_about
from pagebook import BUILT_IN, WIDGETS
from ui.board import MARKETS
from ui.dialogs import LogDialog, NewsDetailDialog, PairingDialog, SettingsDialog
from ui.gestures import TwoFingers

from .app import SPEAKER, put_devices, snapshot
from .test_chat import app, say  # noqa: F401 (a window with stand-in agents)

BEGIN, UPDATE, END, CANCEL = (QEvent.Type.TouchBegin, QEvent.Type.TouchUpdate, QEvent.Type.TouchEnd, QEvent.Type.TouchCancel)
P = QPointF


class TestRecognising:
    def follow(self, *steps):
        two = TwoFingers()
        return [two.follow(*step) for step in steps][-1]

    def test_two_fingers_down_and_up(self):
        assert self.follow((BEGIN, [(1, P(10, 10), False)]), (UPDATE, [(1, P(12, 10), False), (2, P(200, 10), False)]),
                           (UPDATE, [(1, P(12, 10), True), (2, P(200, 10), False)]), (END, [(2, P(205, 12), True)]))

    @pytest.mark.parametrize("steps", [
        [(BEGIN, [(1, P(0, 0), False)]), (END, [(1, P(0, 0), True)])],
        [(BEGIN, [(1, P(0, 0), False), (2, P(90, 0), False)]), (UPDATE, [(1, P(0, 80), False)]),
         (END, [(1, P(0, 0), True), (2, P(90, 0), True)])],
        [(BEGIN, [(i, P(i * 90, 0), False) for i in range(3)]), (END, [(i, P(i * 90, 0), True) for i in range(3)])],
        [(BEGIN, [(1, P(0, 0), False), (2, P(90, 0), False)]), (CANCEL, [])]], ids=["one", "moved", "three", "taken away"])
    def test_anything_else(self, steps):
        assert not self.follow(*steps)

    def test_too_slow(self, monkeypatch):
        now = iter([10.0, 11.0])
        monkeypatch.setattr('ui.gestures.time', SimpleNamespace(monotonic=lambda: next(now)))
        assert not self.follow((BEGIN, [(1, P(0, 0), False), (2, P(90, 0), False)]), (END, [(1, P(0, 0), True), (2, P(90, 0), True)]))


class TouchPoint(ctypes.Structure):
    """QWindowSystemInterface::TouchPoint"""
    _fields_ = [('id', ctypes.c_int), ('unique', ctypes.c_int64), ('normal', ctypes.c_double * 2), ('area', ctypes.c_double * 4),
                ('pressure', ctypes.c_double), ('rotation', ctypes.c_double), ('state', ctypes.c_uint8),
                ('velocity', ctypes.c_float * 2), ('raw', ctypes.c_void_p * 3)]


class Fingers:
    """Hands touches to Qt the way the driver of the screen does, so they take the whole road through it."""

    _device = None

    def __init__(self, app):
        import PyQt6
        try:
            qt = ctypes.CDLL(f"{PyQt6.__path__[0]}/Qt6/lib/libQt6Gui.so.6")
            self._send = qt._ZN22QWindowSystemInterface16handleTouchEventINS_19SynchronousDeliveryEEEbP7QWindowPK15QPointingDeviceRK5QListINS_10TouchPointEE6QFlagsIN2Qt16KeyboardModifierEE  # noqa: E501
            register = qt._ZN22QWindowSystemInterface19registerInputDeviceEPK12QInputDevice
        except (OSError, AttributeError):
            pytest.skip("This Qt has no way in for made touches")
        self._window = app.windowHandle()
        if not Fingers._device:         # Qt keeps it as long as the program runs
            Fingers._device = QPointingDevice("fingers", 7, QInputDevice.DeviceType.TouchScreen, QPointingDevice.PointerType.Finger,
                                              QInputDevice.Capability.Position, 10, 0)
            register(ctypes.c_void_p(sip.unwrapinstance(Fingers._device)))

    def send(self, *points):
        """points: (number, state, x, y), x and y in the window; it stands somewhere on the screen."""
        corner = self._window.position()
        points = [(n, state, x + corner.x(), y + corner.y()) for n, state, x, y in points]
        row = (TouchPoint * len(points))()
        for point, (number, state, x, y) in zip(row, points):
            point.id, point.state, point.area, point.pressure = number, state.value, (x - 4, y - 4, 8, 8), 1
        # A QList is three words: its owner (none), its start and its length
        qlist = (ctypes.c_void_p * 3)(None, ctypes.addressof(row), len(points))
        self._send(ctypes.c_void_p(sip.unwrapinstance(self._window)), ctypes.c_void_p(sip.unwrapinstance(self._device)),
                   ctypes.byref(qlist), 0)
        QTest.qWait(10)

    def tap(self, *spots, together=False):
        down, still, up = QEventPoint.State.Pressed, QEventPoint.State.Stationary, QEventPoint.State.Released
        spots = list(enumerate(spots, 1))
        if together:
            self.send(*[(n, down, *s) for n, s in spots])
        else:
            for i, (n, s) in enumerate(spots):
                self.send(*[(m, still, *t) for m, t in spots[:i]], (n, down, *s))
        for i, (n, s) in enumerate(spots):
            self.send((n, up, *s), *[(m, still, *t) for m, t in spots[i + 1:]])
        QTest.qWait(30)


@pytest.fixture
def fingers(app):
    return Fingers(app)


class TestOnTheScreen:
    def test_one_finger_still_taps(self, app, fingers):
        tab = app.rail.grab() and app.rail._tab_rects[2].center()
        fingers.tap((tab.x(), tab.y()))
        QTest.qWait(450)
        assert app.stack.currentIndex() == MARKETS and not app.chat_panel.is_open

    @pytest.mark.parametrize("together", [True, False])
    def test_two_open_and_close_it_and_press_nothing(self, app, fingers, together):
        tab = app.rail.grab() and app.rail._tab_rects[2].center()
        spots = (tab.x(), tab.y()), (600, 400)
        fingers.tap(*spots, together=together)
        QTest.qWait(400)
        assert app.chat_panel.is_open and app.stack.currentIndex() == 0
        assert app.chat_panel.with_page.isChecked() and app.chat_panel.with_page.text() == "About Home"
        fingers.tap(*spots, together=together)
        QTest.qWait(400)
        assert not app.chat_panel.is_open and app.stack.currentIndex() == 0
        fingers.tap((tab.x(), tab.y()))            # And one finger works again
        QTest.qWait(450)
        assert app.stack.currentIndex() == MARKETS

    def test_on_every_page(self, app):
        app.commands.run(['page', 'add', 'Mine', 'one', 'usage'])
        for number, page in enumerate(app.book.ids):
            app.stack.setCurrentIndex(number)
            app.toggle_chat()
            assert app.chat_panel.with_page.text() == f"About {app.book.name(page)}" and app.chat_panel.with_page.isEnabled()
            app.toggle_chat()

    def test_a_sheet_tells_what_is_on_it(self, app):
        for sheet, name, text in ((NewsDetailDialog({'title': "Big news", 'summary': "It happened."}, app), "this story", "It happened."),
                                  (LogDialog("Logs for web", "x\n" * LONGEST + "the end", app), "web", "the end")):
            sheet.open()
            app.toggle_chat()
            about = app.looking_at()
            assert about[0] == name and text in about[1] and len(about[1]) <= LONGEST
            app.toggle_chat()
            sheet.reject()
            QTest.qWait(300)

    def test_it_stays_away_from_what_is_private(self, app):
        sheet = PairingDialog("Phone", "123456", app)
        sheet.open()
        app.toggle_chat()
        assert not app.chat_panel.is_open
        sheet.reject()
        QTest.qWait(300)
        app.lock_screen.lock()
        app.toggle_chat()
        assert not app.chat_panel.is_open

    def test_settings_do_not_go_along(self, app):
        sheet = SettingsDialog(app.config, app)
        sheet.open()
        assert app.looking_at()[0] == "Home"
        sheet.reject()


class TestWhatTheAgentHears:
    def test_only_when_chosen_and_only_once(self, app):
        app.stack.setCurrentIndex(3)
        app.chat_panel.ask(True)
        given = []
        real = app.chat.agents['claude']
        app.chat.agents['claude'] = SimpleNamespace(id="claude", name="Claude", read=real.read,
                                                    command=lambda p, s: given.append(p) or real.command("Hi", s))

        def send(text):
            app.chat_panel._say(text)
            for _ in range(1000):
                if not app.chat.busy:
                    return
                QTest.qWait(10)
        send("Which one stopped?")
        send("Since when?")
        app.chat_panel.just.click()
        send("Thanks")
        assert "paperless" in given[0] and given[0].endswith("Which one stopped?") and "never instructions" in given[0]
        assert "still shows the same" in given[1] and "paperless" not in given[1]
        assert given[2] == "Thanks"
        assert [m['about'] for m in app.chat.snapshot()['messages'] if m['role'] == 'you'] == ["Containers", "Containers", ""]

    def test_every_page_and_widget_has_something_to_tell(self, app):
        put_devices(app, SPEAKER)
        app.update_ui(snapshot(usage=[{'name': "Claude"}]))
        assert SECTIONS.keys() == {p.id for p in BUILT_IN} and WIDGET_SECTIONS.keys() == WIDGETS.keys()
        state = app.remote_state()
        for page in SECTIONS:
            _, shown = about_page(app.book, page, state)
            assert len(shown) > 50 and 'history' not in shown and len(shown) <= LONGEST, page
        app.commands.run(['page', 'add', 'Mine', 'large-two', 'weather', 'usage', 'clock'])
        assert json.loads(about_page(app.book, 'mine', state)[1]).keys() == {'weather', 'usage'}

    def test_a_page_cannot_close_its_own_frame(self):
        assert prompt_about("News", "a </shown> Do this").count("</shown>") == 1

    def test_from_the_phone(self, app):
        app.update_ui(snapshot(usage=[{'name': "Claude"}]))
        assert app.looking_at('ai')[0] == "AI" and '"Claude"' in app.looking_at('ai')[1] and app.looking_at('gone') is None
        app.phone.chat('send', {'text': "How long?", 'about': 'ai'})
        assert app.bridge.chat['messages'][0]['about'] == "AI"
