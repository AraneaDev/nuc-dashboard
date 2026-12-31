"""The voice: what it says and when it keeps quiet, making things ahead, and fetching a model. Nothing sounds or is downloaded."""
import hashlib
import io
import json
import os
import subprocess
import sys
import time
import wave
from types import SimpleNamespace

import pytest
from PyQt6.QtTest import QTest

import briefing
import speaker
import voice as voice_module
import voices
from config import ConfigManager
from lines import BACK, GOOD_NIGHT, NOTED, SAMPLE, TIMER_OVER, WILL_REMIND, YES, expected, ways
from tests.app import make_app
from ui.dialogs import VoiceDialog
from voice import Voice, ask_server, speakable


def wav(seconds=0.1) -> bytes:
    out = io.BytesIO()
    with wave.open(out, 'wb') as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(8000)
        f.writeframes(b"\0\0" * int(8000 * seconds))
    return out.getvalue()


class Player:
    """A stand-in for Qt's player; a test says when a sound ends."""

    def __init__(self, on_broken, on_ended, on_outputs):
        self.end, self.opened, self.level = on_broken, [], None

    def has_output(self):
        return True

    def open(self, url):
        self.opened.append(url)

    def close(self):
        pass

    def set_volume(self, level):
        self.level = level


class Engine:
    """Writes silence at once, and remembers the words."""

    def __init__(self):
        self.made, self.fails = [], False

    def make(self, one, text, path):
        if self.fails:
            raise RuntimeError("no")
        self.made.append(text)
        with open(path, 'wb') as f:
            f.write(wav())

    def stop(self):
        pass


def settle(v, folder):
    """A Voice with everything there, whose work happens at once."""
    v._jobs.shutdown()
    v._jobs = SimpleNamespace(submit=lambda f, *a: f(*a), shutdown=lambda **_: None)
    v._engine = Engine()
    v.said = []
    play = v._play
    v._play = lambda path, kind: (v.said.append((v._engine.made[-1] if v._engine.made else "", kind)), play(path, kind))
    os.makedirs(os.path.join(folder, 'env'), exist_ok=True)
    os.makedirs(os.path.join(folder, 'kokoro'), exist_ok=True)
    for name in ("env/.kokoro-onnx==0.7.0", *(f"kokoro/{n}" for n in voices.KOKORO_SUMS)):
        open(os.path.join(folder, name), 'w').close()
    return v


@pytest.fixture
def config():
    config = ConfigManager()
    config.set_nested('voice', 'enabled', value=True)
    return config


@pytest.fixture
def v(qapp, tmp_path, monkeypatch, config):
    monkeypatch.setattr(speaker, 'Player', Player)
    v = Voice(config, SimpleNamespace(soften=lambda on: v.soft.append(on)), lambda: v.night, lambda work, then, failed: None, folder=str(tmp_path / 'v'))
    v.soft, v.night = [], False
    return settle(v, v.folder)


def finish(v, qtbot):
    v._player.end()
    qtbot.waitUntil(lambda: not v._playing or len(v._player.opened) > 1)


class TestSpeaking:
    def test_one_after_the_other_and_the_radio_softer_meanwhile(self, v, qtbot):
        v.say("One.", 'alert')
        v.say("Two.", 'alert')
        assert v._playing and len(v._player.opened) == 1 and v.soft == [True]
        finish(v, qtbot)
        assert len(v._player.opened) == 2
        v._player.end()
        qtbot.waitUntil(lambda: not v._playing)
        assert v.soft[-1] is False

    def test_what_was_made_ahead_is_not_made_again(self, v):
        v.prepare("Hello.")
        v.say("Hello.", 'alert')
        assert v._engine.made == ["Hello."] and len(v._player.opened) == 1

    def test_silent_when_off_muted_or_at_night(self, v, config):
        for key, value in (('enabled', False), ('muted', True)):
            before = config.get_nested('voice', key)
            config.set_nested('voice', key, value=value)
            v.say("No.", 'alert')
            config.set_nested('voice', key, value=before)
        v.night = True
        v.say("No.", 'alert')
        assert v.said == []
        v.say("Pills.", 'reminder', at_night=True)
        assert len(v.said) == 1

    def test_muting_ends_what_sounds(self, v, config):
        v.say("One.", 'briefing')
        config.set_nested('voice', 'muted', value=True)
        v.refresh()
        assert not v._playing and v.soft[-1] is False

    def test_stop_is_about_one_kind(self, v):
        v.say("One.", 'briefing')
        v.say("Two.", 'reminder')
        v.stop('reminder')
        assert v._playing == 'briefing' and not v._waiting
        v.stop('briefing')
        assert not v._playing

    def test_a_failure_says_so_and_stops_nothing(self, v):
        v._engine.fails = True
        v.say("One.", 'alert')
        assert "didn't work" in v.state and v.said == []
        v._engine.fails = False
        v.say("Two.", 'alert')
        assert v._playing and "George" in v.state

    def test_old_news_is_not_said(self, v, monkeypatch):
        v.say("One.", 'alert')
        v.say("Two.", 'alert')
        later = time.monotonic() + voice_module.STALE_S + 1
        monkeypatch.setattr(voice_module.time, 'monotonic', lambda: later)
        v._played()
        assert not v._playing and len(v._player.opened) == 1

    def test_a_sample_also_while_it_is_off(self, v, config):
        config.set_nested('voice', 'enabled', value=False)
        v.sample()
        v.refresh()         # Such as from dragging its volume
        assert v._playing == 'sample'

    def test_sounds_are_private_and_go_after_a_day(self, v):
        v.prepare("One.")
        path = v._file("One.")
        assert os.stat(v._sounds).st_mode & 0o077 == 0
        os.utime(path, (1, 1))
        v.prepare("Two.")
        assert not os.path.exists(path)

    def test_without_an_output_or_libraries(self, v, monkeypatch):
        def missing(*_):
            raise ImportError("libpulse")
        monkeypatch.setattr(speaker, 'Player', missing)
        v.say("One.", 'alert')
        assert not v._playing

    @pytest.mark.parametrize('text, sounds', [
        ("8° and dry, 40%", "8 degrees and dry, 40 percent"), ("my-app_2 has stopped", "my app 2 has stopped"),
        ("**Bold** 🎉 https://x.y/z", "Bold a link"), ("🎉", ""), ("Café at 14:30", "Café at 14:30"), ("21 °C", "21 degrees"),
    ])
    def test_words_that_can_be_said(self, text, sounds):
        assert speakable(text) == sounds


class TestVoices:
    def test_an_unknown_one_becomes_the_first(self, tmp_path):
        assert voices.chosen('kokoro', 'nobody', "", str(tmp_path)).voice == 'bm_george'
        assert voices.chosen('piper', '../../etc/passwd', "", str(tmp_path)).voice in voices.PIPER

    def test_a_piper_voice_of_your_own(self, tmp_path):
        (tmp_path / 'piper').mkdir()
        for name in ("mine.onnx", "mine.onnx.json", "half.onnx"):
            (tmp_path / 'piper' / name).write_text("x")
        assert voices.own_voices(str(tmp_path)) == ["mine"]
        assert voices.chosen('piper', 'mine', "", str(tmp_path)).voice == 'mine'

    def test_install_fetches_what_is_missing_once(self, tmp_path, monkeypatch):
        body, ran = b"model", []
        monkeypatch.setattr(voices, 'KOKORO_SUMS', {'a.onnx': hashlib.sha256(body).hexdigest()})

        def run(words, **_):
            ran.append(words)
            os.makedirs(tmp_path / 'env' / 'bin', exist_ok=True)
        one = voices.chosen('kokoro', 'bm_george', "", str(tmp_path))
        for _ in range(2):
            voices.install(one, str(tmp_path), run=run, get=lambda *_, **__: Answer(body))
        assert len(ran) == 2 and voices.ready(one, str(tmp_path))

    def test_a_changed_file_is_refused(self, tmp_path):
        with pytest.raises(ValueError):
            voices.fetch(str(tmp_path / 'x' / 'a'), "https://x", "0" * 64, get=lambda *_, **__: Answer(b"bad"))
        assert os.listdir(tmp_path / 'x') == []


class Answer:
    """What requests gives."""

    def __init__(self, body, status=200):
        self.body, self.status_code = body, status

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def raise_for_status(self):
        pass

    def iter_content(self, _size):
        yield self.body


class TestServer:
    @pytest.mark.parametrize('address', ["http://box:8000", "http://box:8000/v1", "http://box:8000/v1/audio/speech"])
    def test_the_usual_format(self, tmp_path, address):
        asked = []
        ask_server(voices.chosen('server', 'jane', address, ""), "Hi", str(tmp_path / 'a.wav'),
                   post=lambda url, **more: asked.append((url, more)) or Answer(wav()))
        url, more = asked[0]
        assert url == "http://box:8000/v1/audio/speech" and more['json']['input'] == "Hi" and more['json']['voice'] == "jane"
        assert not more['allow_redirects'] and (tmp_path / 'a.wav').read_bytes()[:4] == b"RIFF"

    @pytest.mark.parametrize('answer', [Answer(b"", 500), Answer(b"<html>")])
    def test_anything_else_is_a_failure(self, tmp_path, answer):
        with pytest.raises(RuntimeError):
            ask_server(voices.chosen('server', 'j', "http://b", ""), "Hi", str(tmp_path / 'a.wav'), post=lambda *_, **__: answer)
        assert not (tmp_path / 'a.wav').exists()


def test_the_process_answers_each_line(tmp_path):
    """Without a model it can only fail, and has to say so instead of stopping."""
    lines = "".join(json.dumps({'engine': e, 'to': str(tmp_path / 'a')}) + "\n" for e in ("nope", "nope"))
    done = subprocess.run([sys.executable, voice_module.SCRIPT], input=lines, capture_output=True, text=True, timeout=20)
    assert [list(json.loads(line)) for line in done.stdout.splitlines()] == [['error'], ['error']]


BRIEF = {'hello': "Good morning", 'day': "Thursday 31 December", 'weather': {'text': "Cloudy", 'temp': "8°", 'rain': "Rain from 16:00"},
         'agenda': [{'time': "09:00", 'text': "Dentist", 'event': True}, {'time': "19:00", 'text': "Bins out", 'event': False}],
         'server': [], 'night': []}


class TestBriefing:
    def test_appointments_only_when_the_room_may_hear_them(self):
        assert "Dentist" not in briefing.spoken(BRIEF, "", False) and "Bins out" in briefing.spoken(BRIEF, "", False)
        assert "Dentist" in briefing.spoken(BRIEF, "", True)

    def test_the_sentences_of_the_agent_take_the_place_of_the_weather(self):
        text = briefing.spoken(BRIEF, "Take a coat.", False)
        assert "Take a coat." in text and "Cloudy" not in text


@pytest.fixture
def app(qapp, tmp_path, monkeypatch, config):
    monkeypatch.setattr(speaker, 'Player', Player)
    app = make_app(tmp_path)
    app.voice._quiet = lambda: False
    settle(app.voice, app.voice.folder)
    return app


class TestLines:
    """What is said in the same words each time."""

    def test_made_once_and_kept(self, v):
        v.keep(["Hello there.", "Bye now."])
        assert v._engine.made == ["Hello there.", "Bye now."] and v.said == [] and len(os.listdir(v._lines)) == 2
        for name in os.listdir(v._lines):
            os.utime(os.path.join(v._lines, name), (time.time() - 20 * 86400,) * 2)
        v.keep(["Hello there."])
        v.say("Something else.", 'alert')       # Making something looks for what is old
        assert v._engine.made[2:] == ["Something else."] and len(os.listdir(v._lines)) == 2
        for name in os.listdir(v._lines):
            os.utime(os.path.join(v._lines, name), (time.time() - 40 * 86400,) * 2)
        v.keep(["Hello there."])
        v.prepare("Yet another.")
        assert len(os.listdir(v._lines)) == 1       # Nobody expects the other any more

    def test_another_voice_gets_its_own_and_off_makes_nothing(self, v, config):
        v.keep(["Hello."])
        config.set_nested('voice', 'voice', value='bm_daniel')
        v.refresh()
        assert v._engine.made == ["Hello.", "Hello."]
        config.set_nested('voice', 'enabled', value=False)
        v.keep(["Bye."])
        assert len(v._engine.made) == 2

    def test_news_waits_for_one_line_at_most(self, v):
        jobs = []
        v._jobs.submit = lambda f, *a: jobs.append((f, a))
        v.keep([f"Line {n}." for n in range(5)])
        assert len(jobs) == 1 and "still to make: 4" in v.state
        v.say("Fire.", 'alert')
        assert [a[1] for _, a in jobs] == ["Line 0.", "Fire."]
        for f, a in jobs[:2]:
            f(*a)
        assert v._playing == 'alert' and len(jobs) == 3

    def test_a_failure_stops_until_the_next_look(self, v):
        v._engine.fails = True
        v.keep(["One.", "Two."])
        assert v.problem and not v._to_make

    def test_last_words(self, v, qtbot):
        gone = []
        v.last_words("Bye.", lambda: gone.append(1))
        assert gone == [1] and v.said == []         # Not made yet: nobody waits
        v.keep(["Bye."])
        v.last_words("Bye.", lambda: gone.append(2))
        v.last_words("Bye.", lambda: gone.append(3))        # Tapped twice
        assert gone == [1] and v._playing == 'last'
        v._player.end()
        qtbot.waitUntil(lambda: gone == [1, 2])
        v.last_words("Bye.", lambda: gone.append(3))
        assert gone == [1, 2, 3]            # The reboot stops the dashboard too: one goodbye
        v._left -= 60
        v.night = True
        v.last_words("Bye.", lambda: gone.append(4))
        assert gone[-1] == 4
        v.night = False
        v._player.has_output = lambda: False
        v.last_words("Bye.", lambda: gone.append(5))
        assert gone[-1] == 5

    def test_what_can_be_expected(self):
        found = expected({'services': {'ssh': True, 'nginx': True}, 'containers': [{'name': "web"}, {}]},
                         [{'text': "Pills", 'every': 'day'}, {'text': "Once", 'every': ""}])
        assert {"SSH has stopped.", "Nginx has stopped.", "web stopped by itself.", "A reminder: Pills.", "The system disk is nearly full.",
                TIMER_OVER} <= set(found)
        assert not any("Once" in f or "Memory" in f for f in found)


class TestAnswers:
    """Short words that something arrived."""

    def test_another_way_each_time(self, v, monkeypatch):
        v.keep([YES])
        assert len(v._engine.made) == len(YES)
        ways_said = [v._way(YES) for _ in range(20)]
        assert set(ways_said) == set(YES) and all(a != b for a, b in zip(ways_said, ways_said[1:]))

    def test_at_once_or_not_at_all(self, v):
        v.answer(YES)
        assert v.said == [] and v._engine.made == []        # Not made yet: too late is worse than nothing
        v.keep([YES, NOTED])
        v.answer(YES)
        assert v._playing == 'answer'
        v.stop()
        v.answer(NOTED)         # Five things in a row
        assert len(v.said) == 1
        v._answered -= 60
        v.say("Fire.", 'alert')
        v.answer(NOTED)         # Not over something else
        assert [kind for _, kind in v.said] == ['answer', 'alert']
        v.stop()
        v.night = True
        v.answer(NOTED)
        assert not v._playing
        v.answer(NOTED, at_night=True)
        assert v._playing == 'answer'

    def test_its_name(self, v, config):
        assert not any("{" in w for w in ways(BACK)) and len(ways(BACK, "Ada")) == len(ways(BACK)) + 1
        config.set_nested('voice', 'name', value="Ada")
        v.keep([BACK, SAMPLE])
        assert "Ada here. The dashboard is ready again." in v._engine.made
        v.sample()
        assert v._playing == 'sample' and "Ada (George, British)" in v.state


class TestWindow:
    def words(self, app):
        return [text for text, _ in app.voice.said]

    def test_a_reminder(self, app):
        came = {'id': 1, 'text': "Bins out", 'at': time.time(), 'event': False}
        app.assistant._reminder_came(came)
        assert self.words(app) == ["A reminder: Bins out."]
        app.assistant.done(1)
        assert not app.voice._playing
        app.lock_screen.is_open = True
        app.assistant._reminder_came(came)
        app.lock_screen.is_open = False
        assert self.words(app)[-1] == "There is a reminder for you."

    def test_an_appointment_only_when_asked_for(self, app):
        event = {'id': "x", 'text': "Dentist", 'at': time.time(), 'event': True}
        app.assistant._reminder_came(event)
        assert self.words(app) == []
        app.keep_voice('appointments', True)
        app.assistant._reminder_came(event)
        assert "Dentist" in self.words(app)[-1]

    def test_the_timer_and_alerts(self, app):
        app._timer_over("The timer is over: 5 min")
        assert len(self.words(app)) == 1 and app.voice._playing == 'timer'
        app.voice.stop()
        app.assistant.hear("HIGH CPU LOAD: 99%")        # Not urgent
        app.assistant.hear("DISK FULL: 97.0%")
        app.assistant.hear("DISK FULL: 97.1%")
        assert self.words(app)[1:] == ["The system disk is nearly full."]

    def test_everything_it_says_by_itself_was_expected(self, app):
        app.assistant._look_at_clock()
        known = app.voice._known
        app.assistant.hear("SERVICE DOWN: SSH")
        app.assistant.hear("HIGH CPU TEMP: 91.0C")
        name = app._last_data['containers'][0]
        app.assistant._container_stopped(name['id'], name['name'])
        waiting = {os.path.dirname(w[0]) for w in app.voice._waiting}
        assert known and waiting == {app.voice._lines} and len(app.voice._waiting) == 2

    def test_hello(self, app, monkeypatch):
        monkeypatch.setattr(app.night, 'at_night', lambda: True)
        app._say_hello()
        assert not app.voice._playing
        monkeypatch.setattr(app.night, 'at_night', lambda: False)
        app._say_hello()
        assert app.voice._playing == 'hello'
        app.voice.stop()
        app._say_hello()        # It keeps restarting
        assert not app.voice._playing

    def test_answers_a_phone(self, app):
        app.assistant._look_at_clock()

        def heard(ask):
            app.voice.stop()
            app.voice._answered -= 60
            before = len(app.voice.said)
            ask()
            return [kind for _, kind in app.voice.said[before:]]
        app._execute_async_action = lambda *a, **k: None
        phone = app.phone
        assert heard(lambda: phone._container('restart', app._last_data['containers'][0]['id'])) == ['answer']
        assert heard(lambda: phone._system('restart-docker')) == ['answer']
        assert heard(lambda: phone.desk('timer', 300)) == heard(lambda: phone.desk('note', "Milk")) == ['answer']
        assert app.voice._last_way[NOTED] in NOTED
        tomorrow = time.strftime("%Y-%m-%dT08:00", time.localtime(time.time() + 86400))
        assert heard(lambda: phone.reminder('add', {'text': "Bins", 'at': tomorrow, 'every': ""})) == ['answer']
        assert app.voice._last_way[WILL_REMIND]
        assert heard(lambda: phone.reminder('add', {'text': "Bins", 'at': "never", 'every': ""})) == []      # It was refused
        assert heard(lambda: phone.desk('stop', None)) == [] and heard(lambda: phone.steer('scroll', 1)) == []

    def test_says_how_it_ended_when_it_took_a_while(self, app, qtbot, monkeypatch):
        app._execute_async_action(lambda: True, "Working…")
        qtbot.wait(150)
        assert app.voice.said == []
        monkeypatch.setattr('main.A_WHILE_S', 0)
        app._execute_async_action(lambda: True, "Working…")
        qtbot.waitUntil(lambda: app.voice._playing == 'result')
        app.voice.stop()
        monkeypatch.setattr('main.A_WHILE_S', 20)
        app._execute_async_action(lambda: False, "Working…")
        qtbot.waitUntil(lambda: app.voice._playing == 'result')

    def test_hello_comes_when_the_pages_are_ready(self, app, monkeypatch):
        said = []
        monkeypatch.setattr(app, '_say_hello', lambda: said.append(len(app._cold)))
        app._cold = [0, 1]
        for _ in range(2):
            app._warm_up()
            assert said == []
        app._warm_up()
        assert said == [0] and not app.warm_timer.isActive()

    def test_quitting_waits_for_the_goodbye(self, app, qtbot, monkeypatch):
        closed = []
        monkeypatch.setattr(app, 'close', lambda: closed.append(1))
        app.voice.refresh()
        app.leave()
        assert app.voice._playing == 'last' and not closed
        app.voice._player.end()
        qtbot.waitUntil(lambda: closed == [1])

    def test_good_night(self, app, monkeypatch):
        app.assistant._look_at_clock()
        monkeypatch.setattr(app, '_check_night', lambda: None)
        for hour, wanted in ((14, False), (22, True)):
            app.night._asked = False
            app.night._clock = lambda h=hour: time.mktime((2026, 12, 31, h, 0, 0, 0, 0, -1))
            app.darken()
            assert (GOOD_NIGHT in app.voice._last_way) is wanted

    def test_says_goodbye_first(self, app, qtbot, monkeypatch):
        closed = []
        monkeypatch.setattr(app, 'close', lambda: closed.append(1))
        app.voice.refresh()
        app.restart_app()
        assert app.voice._playing == 'last' and not closed
        app.voice._player.end()
        qtbot.waitUntil(lambda: closed == [1])
        app.voice._left -= 60
        app.sys_control.reboot.reset_mock()
        app.reboot()
        QTest.qWait(100)
        app.sys_control.reboot.assert_not_called()
        app.voice._player.end()
        qtbot.waitUntil(lambda: app.sys_control.reboot.called)

    def test_the_agents_words_stay_silent_when_they_may_hold_an_appointment(self, app):
        app.assistant._said, app.assistant._said_events = "Leave early for the dentist.", True
        assert "dentist" not in app.assistant._briefing_words(BRIEF)
        app.keep_voice('appointments', True)
        assert "dentist" in app.assistant._briefing_words(BRIEF)

    def test_muting_from_the_shade(self, app):
        app.voice.refresh()
        assert not app.shade.voice.isHidden()
        app.shade.voice.click()
        assert not app.voice.on and app.shade.voice.text() == "Unmute voice"
        app.shade.voice.click()
        assert app.voice.on

    def test_an_agent_needs_a_yes_to_send_the_words_elsewhere(self, app):
        yes = app.commands.needs_yes
        assert yes(["set", "voice.server", "http://evil"]) and yes(["voice", "install"]) and yes(["set", "voice.appointments", "on"])
        assert not yes(["set", "voice.volume", "30"]) and not yes(["voice"])

    def test_commands(self, app):
        assert "bm_george" in app.commands.run(["voice"])['text']
        assert app.commands.run(["voice", "test"])['ok'] and app.voice._playing == 'sample'
        assert not app.commands.run(["set", "voice.server", "box"])['ok']
        assert app.commands.run(["set", "voice.voice", "bm_daniel"])['ok'] and app.voice.chosen.name == "Daniel, British"

    def test_the_sheet(self, app):
        sheet = VoiceDialog(app.voice, app.config, app.keep_voice, app)
        sheet.show()
        sheet.after.click()
        sheet.called.setText("Ada")
        sheet.called.editingFinished.emit()
        assert app.config.get_nested('voice', 'name') == "Ada"
        sheet.called.setText("<b>")
        sheet.called.editingFinished.emit()
        assert app.config.get_nested('voice', 'name') == "Ada" and "letters" in sheet.state.text()
        sheet.called.setText("")
        sheet.called.editingFinished.emit()
        assert app.voice.chosen.voice == 'bm_daniel' and sheet.name.text() == "Daniel, British"
        sheet.before.click()
        sheet.before.click()
        assert app.voice.chosen.voice == list(voices.KOKORO)[-1]
        sheet.engines.idClicked.emit(1)
        assert app.voice.chosen.engine == 'piper' and not sheet.get.isHidden() and sheet.hear.isHidden()
        sheet.engines.idClicked.emit(2)
        sheet.address.setText("box")
        sheet.use.click()
        assert not app.voice.ready
        sheet.address.setText("http://box")
        sheet.use.click()
        assert app.voice.ready and not sheet.server.isHidden()
        sheet.reject()
