"""Talking to the dashboard from a phone: what sentences mean, who carries them out, and the model around it. Nothing listens or is downloaded."""
import json
import os
import sys
import threading
from concurrent.futures import Future
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import hearing as hearing_module
import lines
import voices
from briefing import weather_now
from config import ConfigManager
from device import Device
from hearing import LONGEST, Hearing
from pagelist import BUILT_IN
from refusal import Refused
from spoken import Around, bare, understand
from tests.app import make_app
from tests.test_away import call
from ui.chat import _Entry
from ui.dialogs import VoiceDialog

NOW = datetime(2026, 12, 31, 17, 44).timestamp()        # A Thursday
TV = Device('tv', "TV", app="Music", state="PLAYING", volume=30)
AROUND = Around("Ada", {p.name.lower(): p.id for p in BUILT_IN} | {'kitchen': 'kitchen'}, ["Groove Salad", "Radio Paradise", "NPO Radio 1"], [TV])


def meant(text, around=AROUND):
    """The first command to try, as it is typed."""
    found = understand(text, around, NOW)
    return found and " ".join(found[0])


class TestSentences:
    @pytest.mark.parametrize("text, command", [
        ("Ada, how is the server doing?", "status"), ("Eda, how's the server?", "status"), ("Hoe gaat het met de server?", "status"),
        ("What's the weather like?", "weather"), ("Wat voor weer is het?", "weather"), ("Thank you, Ada.", "thanks"),
        ("Good night, Ada", "dark"), ("Welterusten", "dark"), ("Undo that", "undo"), ("Run a speed test", "speedtest"),
        ("Set a timer for twelve minutes.", "timer 12m"), ("Set a 5 minute timer", "timer 5m"), ("Hey Ada, set a timer for an hour and a half, please", "timer 1h30m"),
        ("Set a timer for 1 hour and 20 minutes", "timer 1h20m"), ("Start a timer for half an hour", "timer 30m"), ("Set a timer for 90 seconds", "timer 90s"),
        ("Zet een timer op vijfentwintig minuten", "timer 25m"), ("Zet een timer van anderhalf uur", "timer 1h30m"),
        ("Kun je een timer van tien minuten zetten?", "timer 10m"), ("Zet een timer voor een kwartier alsjeblieft", "timer 15m"),
        ("Add two minutes to the timer", "timer add 2m"), ("Stop the timer", "timer stop"), ("Zet de timer uit", "timer stop"),
        ("Show the news", "page open news"), ("Laat het nieuws zien", "page open news"), ("Ga naar de agenda", "page open calendar"),
        ("Could you show me the calendar, please?", "page open calendar"), ("Open the kitchen page", "page open kitchen"),
    ])
    def test_simple_ones(self, text, command):
        assert meant(text) == command

    @pytest.mark.parametrize("text, command", [
        ("Remind me tomorrow at half past eight to take out the bins.", "remind tomorrow at 8:30 Take out the bins"),
        ("Remind me to take out the bins tomorrow at 8.", "remind tomorrow at 8:00 Take out the bins"),
        ("Remind me at eight to call mom.", "remind at 20:00 Call mom"),                 # The first eight to come
        ("Remind me at 8 p.m. to call mom", "remind at 8pm Call mom"),
        ("Remind me tomorrow at three to swim", "remind tomorrow at 15:00 Swim"),       # Nobody means the night
        ("Remind me tomorrow at 3 a.m. to look", "remind tomorrow at 3am Look"),
        ("Remind me in twenty minutes to check the oven.", "remind in 20m Check the oven"),
        ("Remind me every Thursday at seven in the evening to put the bins out", "remind every thursday at 19:00 Put the bins out"),
        ("Remind me tonight at nine to lock the door", "remind today at 21:00 Lock the door"),
        ("Remind me tomorrow evening to buy two apples", "remind tomorrow at 20:00 Buy two apples"),
        ("Remind me on Monday at quarter to nine to call the dentist", "remind monday at 8:45 Call the dentist"),
        ("Remind me to call Bob at 8:15 about dinner", "remind at 20:15 Call Bob about dinner"),
        ("Remind me tomorrow morning to call Marc", "remind tomorrow at 9:00 Call Marc"),
        ("Herinner me morgen om half negen eraan om de vuilnis buiten te zetten.", "remind tomorrow at 8:30 De vuilnis buiten te zetten"),
        ("Herinner me er vanavond om acht uur aan dat ik moet bellen", "remind today at 20:00 Ik moet bellen"),
        ("Herinner me over acht uur aan de was", "remind in 8h De was"),                # Not at eight
        ("Herinner me elke donderdag om kwart over zeven aan de container", "remind every thursday at 7:15 De container"),
        ("Herinner me zaterdagavond aan het feest", "remind saturday at 20:00 Het feest"),
        ("Herinner me om vijf voor acht aan het journaal", "remind at 19:55 Het journaal"),
    ])
    def test_reminders(self, text, command):
        assert meant(text) == command

    @pytest.mark.parametrize("text, command", [
        ("Pause the music", "remote tv play-pause"), ("Stop", "remote tv stop"), ("Volgende nummer", "remote tv next"), ("Volume 40", "remote tv volume 40"),
        ("Zet het volume op dertig procent", "remote tv volume 30"), ("Turn it down", "remote tv volume 20"), ("Zet de muziek harder", "remote tv volume 40"),
        ("Play Groove Salad", "remote here station Groove Salad"), ("Zet NPO Radio 1 aan", "remote here station NPO Radio 1"),
        ("Play the radio", "remote here station Groove Salad"), ("Play some music", "music shuffle"),
    ])
    def test_music(self, text, command):
        assert meant(text) == command

    def test_a_title_may_have_by_in_it(self):
        assert understand("Play Stand by Me", AROUND, NOW) == [["music", "play", "stand", "by", "me"], ["music", "play", "stand", "me"]]

    def test_the_one_that_plays_and_otherwise_this_machine(self):
        here = Device('here', "NUC", app="Radio", state="PLAYING", volume=95)
        assert meant("Louder", Around(devices=[TV, here])) == "remote here volume 100"
        with pytest.raises(Refused, match="Nothing plays"):
            meant("Pause", Around())
        with pytest.raises(Refused, match="already"):       # It is one key, so it would do the opposite
            meant("Resume the music")

    @pytest.mark.parametrize("text", [
        "Restart the paperless container.", "Stop the paperless container", "Turn off the server", "Reboot", "Why did my 5 minute timer not go off?",
        "How long is left on the timer?", "Show the news for five minutes.", "Zet de lamp aan", "Remind me to read in the garden", "Remind me about the meeting",
        "Remind me on January 3rd to pay rent", "Remind me tomorrow", "What is the capital of France?", "Ada", "Show", "",
    ])
    def test_everything_else_is_for_the_agent(self, text):
        assert meant(text) is None

    def test_the_name_only_where_it_was_said(self):
        assert bare("Ada, Ada's birthday", "Ada") == "Ada's birthday" and bare("Add two minutes", "Ada") == "Add two minutes"
        assert bare("Okay") == "Okay"


@pytest.fixture
def app(qapp, tmp_path):
    window = make_app(tmp_path)
    window.voice.answer = MagicMock()
    return window


class TestDoing:
    def said(self, app, text, about=False):
        answer = Future()
        app.bridge.sig_heard.emit(text, about, answer)
        return answer.result(0)

    def test_a_timer_and_an_answer_aloud(self, app):
        assert self.said(app, "Set a timer for five minutes")['kind'] == 'done'
        assert app.desk.snapshot()['timer']['state'] == 'running'
        app.voice.answer.assert_called_once_with(lines.TIMER_SET)

    def test_a_reminder_says_when(self, app):
        got = self.said(app, "Remind me tomorrow at half past eight to feed the cat")
        assert got['kind'] == 'done' and "8:30" in got['text'] and "Feed the cat" in got['text']
        app.voice.answer.assert_called_once_with(lines.WILL_REMIND)

    def test_how_it_goes(self, app, monkeypatch):
        monkeypatch.setattr(app, 'findings', lambda: ["The disk is nearly full"])
        assert self.said(app, "How is the server?")['text'] == "The disk is nearly full"
        app.voice.answer.assert_called_once_with(lines.TROUBLE)

    def test_the_rest_goes_to_the_agent_with_the_screen_if_asked(self, app, monkeypatch):
        sent = []
        monkeypatch.setattr(type(app.chat), 'agent', property(lambda _: 'claude'))
        monkeypatch.setattr(app.chat, 'send', lambda text, about, spoken: sent.append((text, bool(about))) or spoken)
        assert self.said(app, "Restart paperless", True) == {'kind': 'chat', 'text': ""}
        assert self.said(app, "Play something nobody has")['kind'] == 'chat'
        assert sent == [("Restart paperless", True), ("Play something nobody has", False)]
        monkeypatch.setattr(app.chat, 'send', lambda *_, **__: False)
        assert self.said(app, "Restart paperless")['kind'] == 'failed'

    def test_the_words_are_behind_a_sign_in_the_chat(self, app, monkeypatch):
        monkeypatch.setattr(type(app.chat), 'agent', property(lambda _: 'claude'))
        app.chat._talks['claude'] = type(app.chat.talk)()
        monkeypatch.setattr(app.chat, '_start', lambda *_: None)
        assert self.said(app, "Asked surfer doing")['kind'] == 'chat'
        app.chat.send("Typed")
        said, typed = app.chat.snapshot()['messages']
        assert said['spoken'] and said['text'] == "Asked surfer doing" and not typed['spoken']
        entry, plain = _Entry(said, app.chat), _Entry(typed, app.chat)
        assert entry.label.isHidden() and not plain.label.isHidden()
        entry.heard.click()
        assert not entry.label.isHidden() and entry.label.text() == "Asked surfer doing"
        entry.heard.click()
        assert entry.label.isHidden()

    def test_without_an_agent_it_says_so(self, app):
        got = self.said(app, "Restart paperless")
        assert got['kind'] == 'failed' and "agent" in got['text']

    def test_nothing_that_needs_a_yes(self, app, monkeypatch):
        ran = MagicMock()
        monkeypatch.setattr(app.commands, 'run', ran)
        monkeypatch.setattr('listener.understand', lambda *_: [['container', 'stop', 'postgres'], ['restart', 'dashboard']])
        assert self.said(app, "Whatever")['kind'] == 'failed'
        ran.assert_not_called()

    def test_a_locked_screen_stays_as_it_is(self, app, monkeypatch):
        monkeypatch.setattr(app.lock_screen, 'is_open', True)
        shown = MagicMock()
        monkeypatch.setattr(app, 'show_page', shown)
        assert "locked" in self.said(app, "Show the calendar")['text']
        shown.assert_not_called()

    def test_too_late_is_not_done_after_all(self, app):
        answer = Future()
        answer.cancel()
        app.bridge.sig_heard.emit("Set a timer for five minutes", False, answer)
        assert app.desk.snapshot()['timer']['state'] == 'idle'

    def test_a_bug_never_ends_the_dashboard(self, app, monkeypatch):
        monkeypatch.setattr('listener.understand', MagicMock(side_effect=KeyError("x")))
        assert self.said(app, "Hello")['kind'] == 'failed'

    def test_the_weather_in_words(self):
        weather = {'current_weather': {'temperature': 4.4, 'weathercode': 3}, 'daily': {'temperature_2m_max': [7.0], 'temperature_2m_min': [1.0]}}
        assert weather_now({'weather': weather}, datetime(2026, 12, 31, 12)).startswith("4°, ") and weather_now({}) == ""


ECHO = """import sys, json, base64
for line in sys.stdin:
    job = json.loads(line)
    sound = base64.b64decode(job.get('sound', ''))
    if sound[:2] == b'!!':
        sys.exit()
    print(json.dumps({'error': 'bad'} if sound[:2] == b'??' else {'text': f' {len(sound)} '} if sound else {}), flush=True)
"""


@pytest.fixture
def ears(qapp, tmp_path, monkeypatch):
    """Hearing with a stand-in for the model."""
    script = tmp_path / 'echo.py'
    script.write_text(ECHO)
    monkeypatch.setattr(hearing_module, 'SCRIPT', str(script))
    monkeypatch.setattr(voices, 'python_of', lambda _: sys.executable)
    monkeypatch.setattr(Hearing, 'ready', True)
    config = ConfigManager()
    config.set_nested('hearing', 'enabled', value=True)
    os.makedirs(tmp_path / 'hearing')
    h = Hearing(config, lambda work, then, _failed: then(work()))
    yield h
    h.close()


class TestModel:
    def test_off_by_default(self, qapp):
        h = Hearing(ConfigManager(), None)
        assert not h.enabled and not h.on
        with pytest.raises(Refused, match="off"):
            h.write_down(b"\0" * 20000)

    def test_words_come_back_and_nothing_is_kept(self, ears, tmp_path):
        before = set(tmp_path.rglob('*'))
        assert ears.write_down(b"\1" * 20001) == "20000"
        assert ears.write_down(b"\1" * 100) == ""               # A tap
        assert set(tmp_path.rglob('*')) == before

    def test_it_comes_back_after_it_broke(self, ears):
        for wrong in (b"!!", b"??"):
            with pytest.raises(Refused):
                ears.write_down(wrong + b"\0" * 20000)
        assert ears.write_down(b"\1" * 20000) == "20000"

    def test_out_of_the_memory_when_nobody_talks(self, ears, qtbot, monkeypatch):
        monkeypatch.setattr(hearing_module, 'IDLE_S', 0.1)
        ears.write_down(b"\1" * 20000)
        qtbot.waitUntil(lambda: ears._process is None)

    def test_awake_before_the_first_word(self, ears, qtbot):
        ears.wake()
        qtbot.waitUntil(lambda: ears._process is not None and not ears._turn.locked())

    def test_turned_off_it_leaves(self, ears, qtbot):
        ears.write_down(b"\1" * 20000)
        ears._config.set_nested('hearing', 'enabled', value=False)
        ears.refresh()
        qtbot.waitUntil(lambda: ears._process is None)

    def test_fetching_only_what_is_known(self, qapp, tmp_path, monkeypatch):
        fetched, packages = [], []

        def fetch(path, url, told):
            fetched.append((os.path.basename(path), told))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, 'w').close()

        def add(_folder, package, marker, *_):
            packages.append(package)
            os.makedirs(os.path.dirname(marker))
            open(marker, 'w').close()
        monkeypatch.setattr(voices, 'fetch', fetch)
        monkeypatch.setattr(voices, 'add_packages', add)
        h = Hearing(ConfigManager(), lambda work, then, _failed: then(work()))
        assert h.state == "Not downloaded yet"
        h.install()
        assert h.ready and h.state == "Ready" and dict(fetched) == hearing_module.SUMS and packages == [hearing_module.PACKAGES]
        h.install()
        assert len(fetched) == len(hearing_module.SUMS)


class TestPhone:
    @pytest.fixture
    def phone(self, app, tmp_path):
        from api_server import PhoneApp
        from pairing import PairingManager
        bridge = app.bridge
        bridge.pairing = PairingManager(str(tmp_path / "devices.json"))
        cookie = bridge.pairing.confirm(*bridge.pairing.start('Pixel'))
        server = PhoneApp(bridge)
        bridge.hearing = MagicMock(on=True)

        def ask(body, path="/api/hear", cookie=cookie):
            got = []
            thread = threading.Thread(target=lambda: got.append(call(server.app, "192.168.0.20", "POST", path, body, cookie)))
            thread.start()
            return got, thread
        ask.bridge = bridge
        return ask

    def answered(self, qtbot, asked):
        got, thread = asked
        qtbot.waitUntil(lambda: bool(got), timeout=5000)
        thread.join()
        return got[0]

    def test_from_sound_to_a_timer(self, phone, app, qtbot):
        phone.bridge.hearing.write_down.return_value = "Set a timer for five minutes."
        status, body = self.answered(qtbot, phone(b"\1\0" * 9000))
        assert status == 200 and body['heard'] == "Set a timer for five minutes." and body['kind'] == 'done'
        phone.bridge.hearing.write_down.assert_called_once_with(b"\1\0" * 9000)
        assert app.desk.snapshot()['timer']['state'] == 'running'

    def test_what_can_go_wrong(self, phone, qtbot):
        hear = phone.bridge.hearing.write_down
        hear.return_value = " . "
        assert self.answered(qtbot, phone(b"\0" * 9000))[1]['kind'] == 'nothing'
        hear.side_effect = Refused("It is off")
        assert self.answered(qtbot, phone(b"\0" * 9000)) == (422, {'detail': "It is off"})
        assert self.answered(qtbot, phone(b"\0" * (LONGEST + 1)))[0] == 413
        assert self.answered(qtbot, phone(b"\0" * 9000, cookie=None))[0] == 401

    def test_a_finger_on_the_button_wakes_the_model(self, phone, qtbot):
        assert self.answered(qtbot, phone({}, "/api/hear/ready"))[0] == 200
        phone.bridge.hearing.wake.assert_called_once()

    def test_the_button_only_shows_when_it_works(self, app):
        from phone_state import build_phone
        assert build_phone(None, app.bridge)['hearing'] is False
        app.bridge.hearing = SimpleNamespace(on=True)
        assert build_phone(None, app.bridge)['hearing'] is True


class TestSheet:
    def test_the_switch_downloads_the_first_time(self, app, qtbot, monkeypatch):
        fetched = MagicMock()
        monkeypatch.setattr(app.hearing, 'install', fetched)
        sheet = VoiceDialog(app.voice, app.config, app.sheets.keep_voice, app, app.hearing, app.sheets.keep_hearing)
        sheet.show()
        assert "670 MB" in sheet.heard.about.text() and not sheet.heard.isChecked()
        sheet.heard.click()
        assert app.hearing.enabled
        fetched.assert_called_once()
        app.hearing.busy = "Downloading 670 MB…"
        app.hearing.changed.emit()
        assert sheet.heard.about.text() == "Downloading 670 MB…"
        sheet.reject()

    def test_commands(self, app):
        assert app.commands.run(['hearing'])['text'] == "Not downloaded yet"
        assert app.commands.needs_yes(['hearing', 'install'])
        assert json.dumps(app.commands.run(['hearing'])['data'])
