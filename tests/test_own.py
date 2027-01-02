"""Pages people make, their widgets, and the usage of the AI agents."""
import json
import time
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from PyQt6.QtCore import QPoint
from PyQt6.QtTest import QTest

from config import ConfigManager
from logic.usage import (
    ClaudeTokens,
    Limit,
    UsageMonitor,
    claude_time,
    percent_text,
    read_antigravity,
    read_claude,
    read_codex,
)
from pagebook import PageBook
from pagelist import LAYOUTS, MOST_OWN, READY, WIDGETS
from refusal import Refused
from ui.board.nav import CORNER
from ui.board.own import OwnPage, places
from ui.board.usage import UsageBars, resets_text, tokens_text
from ui.board.widgets import PARTS
from ui.dialogs import NewPageDialog, UsageDialog, WidgetDialog

from .app import snapshot, turned
from .test_touch import app, finger  # noqa: F401 (fixtures)

NOW = datetime(2026, 12, 27, 23, 0, tzinfo=ZoneInfo("Europe/Amsterdam")).timestamp()


def at(*when):
    return datetime(*when, tzinfo=ZoneInfo("Europe/Amsterdam")).timestamp()


def usage(*limits, **extra):
    return {'id': 'claude', 'name': "Claude", 'limits': [{'name': n, 'left': left, 'resets': r} for n, left, r in limits],
            'tokens': 3751156, 'tokens_about': "this week, here", 'at': time.time(), 'failed': False, **extra}


class TestReading:
    def test_claude(self):
        text = ("You are using your subscription\n\nCurrent session: 12% used · resets 3:30am (Europe/Amsterdam)\n"
                "Current week (all models): 49% used · day 6 of 7 · resets Dec 29, 7pm (Europe/Amsterdam)\n"
                "Current week (Fable): 6% used · resets Jan 2 at 12am (Europe/Amsterdam)\nLast 24h · 81% used elsewhere")
        assert read_claude(text, NOW) == [Limit("5 hours", 88, at(2026, 12, 28, 3, 30)), Limit("Week", 51, at(2026, 12, 29, 19)),
                                          Limit("Week, Fable", 94, at(2027, 1, 2))]
        assert read_claude("Please log in", NOW) == []

    @pytest.mark.parametrize("text", ["soon", "Feb 31, 7pm", "", "Xyz 3, 7pm"])
    def test_a_moment_it_does_not_know(self, text):
        assert claude_time(text, NOW) is None

    def test_a_moment_that_just_passed_is_not_next_year(self):
        assert claude_time("Dec 27, 10pm (Europe/Amsterdam)", NOW) == at(2026, 12, 27, 22)

    def test_codex(self):
        limits, tokens = read_codex({'accountId': "secret", 'rateLimits': {
            'primary': {'usedPercent': 8, 'windowDurationMins': 43200, 'resetsAt': 1800735764},
            'secondary': {'usedPercent': 30, 'windowDurationMins': 10080}}}, {'summary': {'lifetimeTokens': 5}})
        assert limits == [Limit("30 days", 92, 1800735764), Limit("Week", 70, None)] and tokens == 5
        assert read_codex({}, {}) == ([], None)

    def test_antigravity(self):
        answer = {'command': {'data': {'groups': [
            {'name': "Gemini Models", 'buckets': [{'window': 'weekly', 'remaining_fraction': 0.5, 'reset_time': "2027-01-03T21:19:52Z"}]},
            {'name': "Claude and GPT models", 'buckets': [{'window': '5h', 'remaining_fraction': 1}, {'window': 'weekly'}]}]}}}
        assert read_antigravity(answer) == [Limit("Week, Gemini", 50, at(2027, 1, 3, 22, 19, 52)), Limit("5 hours, Claude, GPT", 100)]
        assert read_antigravity({}) == []

    def test_tokens_of_claude_count_each_answer_once(self, tmp_path):
        def line(answer, when, new, kind='assistant'):
            return json.dumps({'type': kind, 'requestId': "r", 'timestamp': when, 'message': {
                'id': answer, 'usage': {'input_tokens': 1, 'output_tokens': new, 'cache_read_input_tokens': 100}}})
        first = [line("a", "2026-12-27T10:00:00Z", 5), line("a", "2026-12-27T10:00:01Z", 9), line("old", "2026-12-01T10:00:00Z", 99),
                 line("b", "2026-12-27T11:00:00Z", 20, 'user'), '{"usage" "assistant" broken']
        (tmp_path / "one.jsonl").write_text("\n".join(first))
        (tmp_path / "resumed.jsonl").write_text(first[1] + "\n" + line("c", "2026-12-27T12:00:00Z", 3))
        count = ClaudeTokens(str(tmp_path / "**" / "*.jsonl"))
        assert count.since(at(2026, 12, 25)) == (10 + 4, 200)
        with open(tmp_path / "one.jsonl", 'a') as f:
            f.write("\n" + line("d", "2026-12-27T13:00:00Z", 1))
        assert count.since(at(2026, 12, 25)) == (16, 300)


class TestMonitor:
    def monitor(self, answers):
        agent = SimpleNamespace(id='codex', name="Codex")

        def ask(_agent):
            left = answers.pop(0)
            if left is None:
                raise OSError("gone")
            return {'limits': [Limit("Week", left)], 'tokens': 5, 'tokens_about': "in total"}
        return UsageMonitor(lambda: [agent], {'codex': ask}, SimpleNamespace(since=lambda _s: (0, 0)))

    def test_says_it_once_when_a_limit_runs_low(self):
        monitor = self.monitor([50, 19, 18, 4, 90, 10])
        assert monitor.snapshot() is None and monitor.due
        said = [monitor.refresh() for _ in range(6)]
        assert said == [[], ["Codex has 19% left (week)"], [], ["Codex has 4% left (week)"], [], ["Codex has 10% left (week)"]]
        assert not monitor.due

    def test_quiet_about_what_was_low_at_the_start(self):
        assert self.monitor([10]).refresh() == []

    def test_keeps_the_last_answer(self):
        monitor = self.monitor([50, None])
        monitor.refresh()
        monitor.refresh()
        kept = monitor.snapshot()[0]
        assert kept['failed'] and kept['limits'][0]['left'] == 50

    def test_the_words(self):
        assert [percent_text(x) for x in (0, 0.4, 51, 99.6, 100)] == ["0%", "less than 1%", "51%", "99%", "100%"]
        assert [tokens_text(n) for n in (3751156, 750000, 900)] == ["3.8 million tokens", "750 thousand tokens", "900 tokens"]
        now = time.mktime((2026, 12, 27, 12, 0, 0, 0, 0, -1))
        assert resets_text(now + 3600, now) == "resets 13:00" and resets_text(now + 2 * 86400, now) == "resets Tue 12:00"
        assert resets_text(now + 20 * 86400, now) == "resets 16 Jan" and resets_text(None, now) == ""


class TestBook:
    def test_make_fill_and_delete(self):
        book = PageBook(ConfigManager())
        page = book.add("  My  page ", 'large-two', ['usage'])
        assert page == 'my-page' and book.ids[-1] == page and book.order[-1] == page and book.seconds(page) == 60
        book.put(page, 3, 'clock')
        assert book.pages[page].widgets == ('usage', '', 'clock')
        book.set_layout(page, 'one')
        assert book.pages[page].widgets == ('usage',)
        book.rename(page, "Mine")
        assert book.find("mine") == page
        book.set_main(page)
        book.set_time(page, 120)
        book.move(page, 2)
        book.remove(page)
        assert book.main == 'home' and book.own == [] and page not in book.order
        assert book.add("My page") == page and book.own_seconds(page) is None

    @pytest.mark.parametrize("change", [
        lambda b: b.add("Home"), lambda b: b.add("own"), lambda b: b.add(" "), lambda b: b.add("x" * 15), lambda b: b.add("A", 'round'),
        lambda b: b.add("A", 'one', ['clock', 'clock']), lambda b: b.add("A", 'one', ['radio']), lambda b: b.put('own', 4, 'clock'),
        lambda b: b.put('own', 0, 'clock'), lambda b: b.put('own', 1, 'radio'), lambda b: b.put('news', 1, 'clock'),
        lambda b: b.remove('home'), lambda b: b.rename('own', "News"), lambda b: b.set_layout('own', 'round')])
    def test_refuses_and_changes_nothing(self, change):
        config = ConfigManager()
        book = PageBook(config)
        book.add("Own")
        before = config.snapshot()
        with pytest.raises(Refused):
            change(book)
        assert config.snapshot() == before

    def test_names_that_make_no_id(self):
        book = PageBook(ConfigManager())
        assert [book.add(n) for n in ("2027", "日本", "a b", "a.b")] == ['page-2027', 'page', 'a-b', 'a-b-2']
        for i in range(4):
            book.set_group(book.own[i].id, 'server')
            book.add(f"More {i}")
        assert MOST_OWN == 8
        with pytest.raises(Refused, match="8 pages"):
            book.add("Ninth")

    @pytest.mark.parametrize("kept", [None, "x", [1], [{'id': 'home', 'name': "X", 'layout': 'one'}],
                                      [{'id': 'a', 'name': 3, 'layout': 'one'}],
                                      [{'id': 'a', 'name': "A", 'layout': 'gone'}], [{'id': '../a', 'name': "A", 'layout': 'one'}]])
    def test_a_config_someone_broke(self, kept):
        config = ConfigManager()
        config.set_nested('ui', 'own', value=kept)
        assert PageBook(config).own == []

    def test_an_unknown_widget_leaves_its_place_empty(self):
        config = ConfigManager()
        config.set_nested('ui', 'own', value=[{'id': 'a', 'name': "A", 'layout': 'halves', 'widgets': ['radio', 'clock', 'clock']}])
        assert PageBook(config).own[0].widgets == ('', 'clock')

    def test_every_widget_has_a_part(self):
        assert PARTS.keys() == WIDGETS.keys()


class TestWidgets:
    @pytest.mark.parametrize("data", [{}, snapshot(), snapshot(usage=[], news=[], containers=[], weather={}), snapshot(usage=[usage()])])
    @pytest.mark.parametrize("layout", LAYOUTS)
    def test_every_widget_in_every_place(self, qapp, caplog, layout, data):
        count = len(LAYOUTS[layout].places)
        for widget in WIDGETS:
            page = OwnPage(SimpleNamespace(layout=layout, widgets=(widget,) * count))
            page.resize(1280, 656)
            page.update_data(data)
            assert not page.grab().isNull()
            for part, place in zip(page.parts, places(layout)):
                assert part.size() == place.size(), widget      # Nothing pushes it wider or higher
                part._open()
        assert not caplog.records

    def test_bars_show_every_limit_or_the_tightest(self, qapp):
        bars = UsageBars()
        bars.set_usage([usage(("Week", 51, None), ("Week, Fable", 6, None))])
        bars.resize(700, 600)
        assert len(bars.rows()[0][1]) == 2
        bars.resize(360, 100)
        assert [r['name'] for r in bars.rows()[0][1]] == ["Week, Fable"]
        assert not bars.grab().isNull()


class TestWindow:
    def run(self, app, *words):
        answer = app.commands.run(list(words))
        assert answer['ok'], answer['text']
        return answer

    def test_commands_make_a_page_and_undo_takes_it_away(self, app):
        self.run(app, 'page', 'add', 'Desk', 'large-two', 'usage', 'status', 'clock')
        assert app.stack.count() == 11 and app.rail._pages[-1] == "Desk" and app.bridge.pages[-1] == ('desk', "Desk")
        self.run(app, 'page', 'open', 'desk')
        turned(app)
        assert app.stack.currentWidget().page.id == 'desk'
        self.run(app, 'page', 'put', 'desk', '3', 'weather')
        assert app.stack.currentWidget().page.widgets == ('usage', 'status', 'weather')
        self.run(app, 'page', 'layout', 'desk', 'halves')
        self.run(app, 'page', 'name', 'desk', 'Agents')
        assert "Agents" in self.run(app, 'page', 'list')['data']['pages'][-1]['name']
        assert "halves" in self.run(app, 'widgets')['text']
        for _ in range(4):
            self.run(app, 'undo')
        assert app.stack.count() == 10 and app.stack.currentIndex() == 0      # Back on the main page

    def test_the_others_stay_what_they_are_when_one_goes(self, app):
        for name in "ABC":
            self.run(app, 'page', 'add', name, 'one', 'clock')
        self.run(app, 'page', 'open', 'c')
        turned(app)
        shown = app.stack.currentWidget()
        self.run(app, 'page', 'remove', 'a')
        assert app.stack.currentWidget() is shown and app.book.ids[app.stack.currentIndex()] == 'c'
        assert app.rail._current == app.stack.currentIndex() == app.bridge.kiosk_page

    def test_touch_a_place(self, app, finger, monkeypatch):
        self.run(app, 'page', 'add', 'Desk', 'large-two', '', 'status', 'empty')
        self.run(app, 'page', 'open', 'desk')
        turned(app)
        asked = []

        def answer(sheet):
            finger.up()                                           # Nobody chooses with the finger still down
            asked.append(sheet.widget)
            sheet._pick('clock')
            return 1
        monkeypatch.setattr(WidgetDialog, 'exec', answer)
        spot = places('large-two')[0].center()
        finger.tap(spot.x(), spot.y() + 64)                       # An empty place
        QTest.qWait(50)
        assert asked == [""] and app.book.pages['desk'].widgets == ('clock', 'status', '')
        spot = places('large-two')[1].center()
        finger.down(spot.x(), spot.y() + 64)                      # Holding a widget
        QTest.qWait(700)
        assert asked == ["", 'status'] and app.book.pages['desk'].widgets == ('clock', 'clock', '')

    def test_a_tap_opens_what_is_behind_it(self, app, finger, monkeypatch):
        opened = []
        monkeypatch.setattr(UsageDialog, 'exec', lambda self: opened.append(self))
        app.update_ui(snapshot(usage=[usage(("Week", 51, None))]))
        self.run(app, 'page', 'add', 'Desk', 'large-two', 'usage', 'containers')
        self.run(app, 'page', 'open', 'desk')
        turned(app)
        finger.tap(300, 300)
        assert len(opened) == 1
        spot = places('large-two')[1].center() + QPoint(0, 64)
        finger.tap(spot.x(), spot.y())
        turned(app)
        assert app.book.ids[app.stack.currentIndex()] == 'containers'

    def test_ai_came_with_the_dashboard(self, app, finger, monkeypatch):
        """Also when someone made a page with that name before it did."""
        app.config.set_nested('ui', 'own', value=[{'id': 'ai', 'name': "AI", 'layout': 'one', 'widgets': ['clock']}])
        app.config.set_nested('ui', 'pages', value=['home', 'news', 'ai', 'system'])
        app.apply_settings()
        assert app.book.own == [] and app.stack.count() == 10 and app.bridge.order[4:6] == ['ai', 'system']
        assert app.book.pages['ai'].widgets == ('usage', 'status', 'clock')
        assert not app.commands.run(['page', 'remove', 'ai'])['ok'] and not app.commands.run(['page', 'put', 'ai', '1', 'news'])['ok']
        self.run(app, 'page', 'open', 'ai')
        turned(app)
        asked, opened = [], []
        monkeypatch.setattr(WidgetDialog, 'exec', lambda self: asked.append(self))
        monkeypatch.setattr(UsageDialog, 'exec', lambda self: opened.append(self))
        app.update_ui(snapshot(usage=[usage(("Week", 51, None))]))
        finger.down(300, 300)
        QTest.qWait(700)
        finger.up()
        assert asked == [] and len(opened) == 1                   # Just a tap, as on the other pages

    def test_the_phone_gets_the_order_of_the_bar(self, app):
        self.run(app, 'page', 'move', 'news', '2')
        self.run(app, 'page', 'hide', 'system')
        assert app.remote_state()['page_order'] == [*app.book.shown, 'system'] and app.bridge.order[1] == 'news'

    def test_the_rotation_visits_it(self, app):
        self.run(app, 'page', 'add', 'Desk', 'one', 'usage')
        assert app.book.following('markets', None) in ('news', 'desk') and app.rotation.page_ms(9) == 60_000

    def test_a_full_bar_keeps_the_open_page_in_view(self, app):
        for name in ("Fourteen chars", "Fourteen CHAR2", "Fourteen CHAR3", "Fourteen CHAR4"):
            self.run(app, 'page', 'add', name)
        for index in range(12):
            app.rail.set_current(index)
            app.rail.grab()
            tab = app.rail._tab_rects[app.rail.items.index(index)]
            assert tab.left() >= 0 and tab.right() <= app.rail.width() - CORNER + 16, index

    def test_the_assistant_can_see_the_usage(self, app):
        app.update_ui(snapshot(usage=[usage(("Week", 51, None))]))
        assert self.run(app, 'show', 'usage')['data'][0]['limits'][0]['left'] == 51


class TestReadyPages:
    """Pages to begin with, when someone adds one."""

    def sheet(self, app):
        return NewPageDialog(app.book, app.last_data or {}, app, app.thresholds)

    def test_what_there_is(self, app):
        sheet = self.sheet(app)
        assert [c.text() for c in sheet.cards] == ["Photos", "Family", "Desk", "Morning", "Health", "Make your own"]
        for ready in READY:
            assert len(ready.widgets) == len(LAYOUTS[ready.layout].places) and set(ready.widgets) <= set(WIDGETS)
        assert set().union(*(r.widgets for r in READY)) >= {'photo', 'note', 'timer', 'calendar', 'weather', 'news', 'sites'}

    def test_one_tap_makes_it_and_goes_there(self, app, monkeypatch):
        monkeypatch.setattr('sheets.NewPageDialog.exec', lambda self: self.cards[0].click() or 1)
        app.sheets.add_page()
        made = app.book.own[-1]
        assert (made.name, made.layout, made.widgets) == ("Photos", 'one', ('photo',))
        assert app.stack.currentIndex() == app.book.number(made.id) or app.stack.moving

    def test_a_second_one_gets_another_name(self, app):
        for _ in range(3):
            self.sheet(app).cards[0].click()
        assert [p.name for p in app.book.own[-3:]] == ["Photos", "Photos 2", "Photos 3"]

    def test_your_own(self, app, monkeypatch):
        asked = []
        monkeypatch.setattr('sheets.NewPageDialog.exec', lambda self: self.cards[-1].click() or 1)
        monkeypatch.setattr('sheets.OwnPageDialog.exec', lambda self: asked.append(self.page))
        before = len(app.book.own)
        app.sheets.add_page()
        assert asked == [None] and len(app.book.own) == before

    def test_no_room(self, app, monkeypatch):
        sheet = self.sheet(app)
        def full(*_args):
            raise Refused("The bar is full.")
        monkeypatch.setattr(app.book, 'add', full)
        sheet.cards[0].click()
        assert sheet.problem.text() == "The bar is full." and sheet.page is None
