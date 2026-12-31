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

import briefing
import speaker
import voice as voice_module
import voices
from config import ConfigManager
from tests.app import make_app
from ui.dialogs import VoiceDialog
from voice import TIMER_OVER, Voice, ask_server, sentences, speakable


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


LONG = "\n".join(f"- The container number {n} has been running without any trouble at all since last night." for n in "ABCDEFGH")


class TestReading:
    """Answers from the chat."""

    def test_an_answer_in_pieces(self):
        said = sentences("## Status\nAll **fine**, 3.5 GB is free.\n```\nrm -rf x\n```\n| a | b |\n|---|---|\n1. See [the log](https://x.org/y) "
                         "or https://x.org\n- Second one")
        assert said == ["Status.", "All fine, 3.5 GB is free.", "1. See the log or.", "Second one."]
        assert sentences("```\ncode") == [] and sentences("") == []
        assert len(sentences(LONG)) == 8 and 1 < len(sentences(LONG, True)) < 5
        assert max(map(len, sentences("word " * 500))) <= 300
        assert sentences("One. Two. Three.") == ["One.", "Two. Three."]       # Begins soon, then short ones in one breath

    def test_a_few_ahead_and_a_reminder_in_between(self, v, qtbot):
        v.read(LONG, 7)
        assert v.reading == 7 and v._playing == 'chat' and len(v._engine.made) == 3
        v.say("Pills.", 'reminder')
        finish(v, qtbot)
        assert v._playing == 'reminder'
        for _ in range(8):
            v._player.end()
            qtbot.wait(5)
        assert [kind for _, kind in v.said] == ['chat', 'reminder'] + ['chat'] * 7
        assert not v.reading and v.soft[-1] is False and v.soft.count(False) == 1     # The radio stays soft between sentences
        assert len(os.listdir(v._sounds)) <= 2       # The conversation isn't kept, the reminder is

    def test_in_the_right_order(self, v, qtbot):
        v.read(LONG, 1)
        first = [v._file(s) for s in sentences(LONG)]
        for _ in range(8):
            v._player.end()
            qtbot.wait(5)
        assert [u.split("/")[-1] for u in v._player.opened] == [f.split("/")[-1] for f in first]

    def test_stopping_and_failing(self, v, config):
        v.read(LONG, 1)
        v.stop('chat')
        assert not v.reading and not v._playing and not v._waiting and os.listdir(v._sounds) == [] and v.soft[-1] is False
        v._engine.fails = True
        v.read(LONG, 2)
        assert not v.reading and not v._waiting and v.problem
        v._engine.fails = False
        v.read(LONG, 3)
        config.set_nested('voice', 'muted', value=True)
        v.refresh()
        assert not v.reading and not v._playing
        v.read(LONG, 4)
        assert not v.reading

    def test_leaves_nothing_behind_when_the_dashboard_goes(self, v):
        v.read(LONG, 1)
        assert os.listdir(v._sounds)
        v.close()
        assert os.listdir(v._sounds) == []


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
        assert self.words(app) == [TIMER_OVER]
        app.voice.stop()
        app.assistant.hear("HIGH CPU LOAD: 99%")        # Not urgent
        app.assistant.hear("DISK FULL: 97.0%")
        app.assistant.hear("DISK FULL: 97.1%")
        assert self.words(app)[1:] == ["The system disk is nearly full."]

    def answer(self, app, text="It is all fine."):
        app.chat.agents = {'claude': SimpleNamespace(id='claude', name="Claude")}
        app.chat._talks = {'claude': type(app.chat.talk)()}
        number = app.chat._add('agent', text).id
        app.chat._current = None
        app.chat_panel.refresh()
        return number

    def test_the_speaker_beside_an_answer(self, app):
        number = self.answer(app)
        sound = app.chat_panel._entries[number].sound
        sound.click()
        assert self.words(app) == ["It is all fine."] and app.voice.reading == number
        app.chat_panel.refresh()
        assert sound.sign == 'stop' and app.chat.snapshot()['messages'][0]['read'] == 'now'
        sound.click()
        assert not app.voice.reading
        app.phone.chat('read', {'id': number})
        assert app.voice.reading == number
        app.lock_screen.lock()
        assert not app.voice.reading
        app.phone.chat('read', {'id': number})
        assert not app.voice.reading
        app.lock_screen.reject()
        app.keep_voice('muted', True)
        app.chat_panel.refresh()
        assert app.chat_panel._entries[number].sound is None

    def test_new_answers_by_themselves_only_when_wanted(self, app, monkeypatch):
        number, up = self.answer(app), True
        monkeypatch.setattr(app.voice, '_quiet', lambda: not up)
        app.chat_panel.open()
        app.chat.answered.emit(number)
        assert not app.voice.reading        # Off by default
        app.keep_voice('chat', True)
        app.chat.talk.events = True         # It may repeat appointments
        app.chat.answered.emit(number)
        assert not app.voice.reading
        app.chat.talk.events, up = False, False
        app.chat.answered.emit(number)
        assert not app.voice.reading
        up = True
        app.chat.answered.emit(number)
        assert app.voice.reading == number
        app.chat.moved_on.emit()
        assert not app.voice.reading and app.voice._engine.made[-1] == "Yes." and self.words(app)[-1] != "Yes."      # Loaded, not said
        app.chat.answered.emit(number)
        app.chat_panel.reject()             # Closed: silent, also for answers a phone asked for
        assert not app.voice.reading
        app.chat.answered.emit(number)
        assert not app.voice.reading

    def test_a_new_conversation_ends_it(self, app):
        app.read_answer(self.answer(app))
        assert app.voice.reading
        app.chat.start_over()
        assert not app.voice.reading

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
