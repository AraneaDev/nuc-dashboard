"""The chat, with a stand-in agent: a small program that speaks as Claude does and uses the real tool server."""
import json
import os
import socket
import sys
import textwrap
import threading

import pytest
import requests
import uvicorn
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QLabel

import agents
from agents import Agent, Antigravity, Claude, Codex, Step
from api_server import PhoneApp, RemoteBridge
from approved import Ask, mark
from chat import Chat
from ui.chat import ChatPanel

from .app import make_app

# Runs the commands in the message (one JSON list per line) through the tool server, then repeats what came back
PROGRAM = textwrap.dedent('''
    import json, subprocess, sys, time
    say = lambda **m: print(json.dumps(m), flush=True)
    text = lambda t: say(type="stream_event", event={"type": "content_block_delta", "delta": {"text": t}})
    prompt = sys.stdin.read()
    say(type="system", session_id="s1")
    if "sleep" in prompt:
        text("Wait")
        time.sleep(30)
    if "fail" in prompt:
        say(type="result", is_error=True, result="No credit")
        sys.exit(1)
    if "crash" in prompt:
        sys.exit(3)
    calls = [json.loads(l) for l in prompt.splitlines() if l.startswith('["')]
    lines = [json.dumps({"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": "dashboard", "arguments": {"command": c}}})
             for i, c in enumerate(calls)]
    out = subprocess.run([sys.executable, sys.argv[1]], input="\\n".join(lines), capture_output=True, text=True).stdout
    say(type="stream_event", event={"type": "content_block_start", "content_block": {"type": "text"}})
    text("Session " + sys.argv[2] + ". ")
    text(" / ".join(json.loads(l)["result"]["content"][0]["text"] for l in out.splitlines()) or prompt)
''')


class Stand(Claude):
    def command(self, prompt, session):
        return [sys.executable, '-c', PROGRAM, agents.SERVER, session or "none"], prompt


@pytest.fixture
def app(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(agents, 'WORK', str(tmp_path / 'work'))
    door = os.environ['NUCDASH_SOCKET'].replace('control.sock', 'agent.sock')
    monkeypatch.setattr(agents, 'environment', lambda: {'PATH': os.environ['PATH'], 'NUCDASH_SOCKET': door})
    window = make_app(tmp_path)
    window.asked = []
    window.actions.restart_container = window.asked.append
    window.chat.agents = {'claude': Stand('claude', "Claude"), 'codex': Stand('codex', "Codex")}
    window.chat._talks = {key: type(window.chat.talk)() for key in window.chat.agents}
    window.chat_panel = ChatPanel(window, window.chat, window.looking_at)
    yield window


def say(app, text):
    assert app.chat.send(text)
    for _ in range(1500):
        if not app.chat.busy:
            break
        QTest.qWait(10)
    assert not app.chat.busy
    return app.chat.talk.messages


class TestChat:
    def test_answers_and_goes_on_with_the_same_conversation(self, app):
        assert [(m.role, m.text) for m in say(app, "Hello")] == [('you', "Hello"), ('agent', "Session none. Hello")]
        assert say(app, "Again")[-1].text == "Session s1. Again"
        app.chat.choose('codex')
        assert app.chat.talk.messages == [] and say(app, "Hi")[-1].text == "Session none. Hi"
        app.chat.choose('claude')
        assert len(app.chat.talk.messages) == 4
        app.chat.start_over()
        assert say(app, "New")[-1].text == "Session none. New"

    def test_changes_at_once_and_can_be_undone(self, app):
        messages = say(app, '["page", "time", "news", "5m"]')
        assert app.book.seconds('news') == 300
        assert [m.role for m in messages] == ['you', 'did', 'agent']
        assert app.chat.snapshot()['messages'][1]['undo']
        app.chat.undo(messages[1].id)
        assert app.book.seconds('news') == 600 and not any(m['undo'] for m in app.chat.snapshot()['messages'])
        assert "pressed Undo" in say(app, "What now?")[-1].text      # The agent hears about it

    @pytest.mark.parametrize("yes", [True, False])
    def test_acting_on_the_server_waits_for_a_person(self, app, yes):
        messages = say(app, '["container", "restart", "redis"]\n["container", "restart", "redis"]')
        asks = [m for m in messages if m.role == 'ask']
        assert app.asked == [] and len(asks) == 1 and "has not been done" in messages[-1].text
        app.chat.answer(asks[0].id, yes)
        app.chat.answer(asks[0].id, True)       # Only the first answer counts
        assert app.asked == (['redis'] if yes else [])

    @pytest.mark.parametrize("command", [
        '["update"]', '["restart", "docker"]', '["Container", "stop", "redis"]', '["set", "news.feeds", "tech X http://x/?secret"]',
        '["set", "radio.stations", "X http://x"]'])
    def test_what_needs_a_yes(self, app, command):
        before = app.config.snapshot()
        assert say(app, command)[1].role == 'ask' and app.config.snapshot() == before

    def test_groups_are_made_at_once(self, app):
        assert say(app, '["group", "add", "Reading", "news"]')[1].role == 'did'
        assert app.book.find_group("Reading").pages == ('news',)

    def test_only_while_someone_asked(self, app):
        assert not app.chat.from_agent(['page', 'main', 'news'])['ok'] and app.book.main == 'home'

    def test_stopping_and_failing(self, app):
        app.chat.send("sleep")
        for _ in range(500):
            if app.chat.talk.messages[-1].role == 'agent':
                break
            QTest.qWait(10)
        assert not app.chat.send("Another") and app.chat.busy
        app.chat.stop()
        QTest.qWait(50)
        assert not app.chat.busy and app.chat.talk.messages[-1].text == "Stopped"
        assert say(app, "fail")[-1].text == "Claude didn't answer: No credit"
        assert "log says why" in say(app, "crash")[-1].text

    def test_a_program_that_is_gone(self, app):
        app.chat.agents['claude'].command = None
        object.__setattr__(app.chat.agents['claude'], 'command', lambda p, s: (["/nowhere/claude"], p))
        assert "didn't answer" in say(app, "Hello")[-1].text


class TestPanel:
    def test_type_send_and_answer(self, app):
        panel = app.chat_panel
        panel.open()
        QTest.qWait(500)
        app.keyboard.open_for(panel.field)
        QTest.qWait(300)
        panel.field.setText('["container", "restart", "redis"]')
        app.keyboard._type('enter')
        assert app.chat.busy and panel.field.text() == "" and app.keyboard.field is None
        for _ in range(1000):
            if not app.chat.busy:
                break
            QTest.qWait(10)
        QTest.qWait(150)
        ask = next(e for e in panel._entries.values() if e.buttons)
        assert all(b.height() >= 64 for b in ask.buttons.values())
        ask.buttons["Yes, do it"].click()
        for _ in range(100):
            QTest.qWait(50)
            if not any(e.buttons for e in panel._entries.values()):
                break
        assert app.asked == ['redis'] and not any(e.buttons for e in panel._entries.values())
        assert app.rect().contains(panel.panel.geometry().adjusted(14, 14, -14, -14))
        app.rotation.turn()
        assert app.stack.currentIndex() == 0       # The page stays while someone chats

    def test_without_agents(self, app):
        ChatPanel(app, Chat(app.commands, [], app.config, app))
        assert not Chat(app.commands, [], app.config, app).send("Hello")


class TestAgents:
    def test_claude_gets_only_our_tool(self):
        args, given = Claude('claude', "Claude", "/bin/claude").command("--help", "s1")
        assert args[args.index('--tools') + 1] == '' and args[args.index('--allowedTools') + 1] == 'mcp__nuc__dashboard'
        assert '--strict-mcp-config' in args and '--restricted' in args and args[-2:] == ['--resume', 's1']
        assert given == "--help" and "--help" not in args       # Never taken for an option

    @pytest.mark.parametrize("make", [Codex, Antigravity])
    def test_the_others_sit_in_a_sandbox(self, make, tmp_path, monkeypatch):
        monkeypatch.setattr(agents, 'WORK', str(tmp_path))
        args, _ = make('x', "X", "/opt/x/bin/x").command("Hi", "")
        assert args[0] == 'bwrap' and '--unshare-all' in args and '--clearenv' in args
        shared = [args[i + 1] for i, a in enumerate(args) if a == '--bind']
        assert shared[0].endswith("agent.sock") and len(shared) == 2      # Its own folder and the agents' door
        assert not any(a.endswith("control.sock") for a in args)
        assert args.index('--tmpfs') < args.index('--bind')

    def test_antigravity_may_only_use_our_tool(self, tmp_path, monkeypatch):
        monkeypatch.setattr(agents, 'WORK', str(tmp_path))
        args, _ = Antigravity('agy', "A", "/x/agy").command("Hi", "")
        rules = json.loads(args[args.index('--settings') + 1])['permissions']
        assert rules['allow'] == ["mcp(nuc/dashboard)"]
        assert {"command(*)", "unsandboxed(*)", "read_file(*)", "write_file(*)", "read_url(*)"} <= set(rules['deny'])

    def test_reading(self):
        codex, agy = Codex('codex', "Codex"), Antigravity('agy', "A")
        said = lambda phase: {'type': 'item.completed', 'item': {'type': 'agent_message', 'text': "Hi", 'phase': phase}}
        assert codex.read(said('final_answer')) == Step(text="Hi", fresh=True) and codex.read(said('commentary')) == Step()
        assert codex.read({'type': 'thread.started', 'thread_id': 't'}).session == 't'
        assert codex.read({'type': 'turn.failed', 'error': {'message': "No"}}).failed == "No"
        assert agy.read({'event': 'step_update', 'step_update': {'step_type': 'agent_response', 'text_delta': "Hi"}}).text == "Hi"
        assert agy.read({'event': 'result', 'result': {'status': 'ERROR'}}).failed == "ERROR"
        assert isinstance(codex, Agent)


class TestPhone:
    def test_the_same_conversation(self, app):
        app.phone.chat('send', {'text': "Hello"})
        assert app.bridge.chat['messages'][0]['text'] == "Hello" and app.bridge.chat['busy']
        app.phone.chat('stop', {})
        app.phone.chat('new', {})
        app.phone.chat('agent', {'agent': 'codex'})
        assert app.bridge.chat['agent'] == 'codex' and app.bridge.chat['messages'] == []

    def test_only_for_paired_phones_and_well_formed(self, qapp):
        bridge, got = RemoteBridge(), []
        bridge.sig_chat.connect(lambda action, body: got.append((action, body)))
        door = socket.create_server(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(PhoneApp(bridge).app, log_level="error"))
        threading.Thread(target=lambda: server.run(sockets=[door]), daemon=True).start()
        try:
            self._ask(bridge, f"http://127.0.0.1:{door.getsockname()[1]}")
        finally:
            server.should_exit = True
        qapp.processEvents()
        assert got == [('answer', {'id': 1, 'yes': True}), ('send', {'text': "Hi", 'about': 'news'}), ('send', {'text': "Hi"})]

    @staticmethod
    def _ask(bridge, address):
        code = lambda method, path, **more: requests.request(method, address + path, timeout=10, **more).status_code
        bridge.pairing.check = lambda _cookie: False
        assert code('GET', "/api/chat") == code('POST', "/api/chat/send", json={'text': "x"}) == 401
        bridge.pairing.check = lambda _cookie: True
        for action, body, expected in (('send', {'text': 3}, 422), ('answer', {'id': 1, 'yes': 1}, 422),
                                       ('send', {'text': "x" * 4001}, 422),
                                   ('erase', {}, 404), ('answer', {'id': 1, 'yes': True, 'more': 1}, 200),
                                       ('send', {'text': "Hi", 'about': 'news'}, 200), ('send', {'text': "Hi", 'about': '../x'}, 200)):
            assert code('POST', f"/api/chat/{action}", json=body) == expected, action
        assert code('GET', "/api/chat") == 200


def test_a_view_from_an_agent(app):
    """Made at once, with a way back. Who logged in stays private until a person says yes."""
    view = {"name": "NAS", "blocks": [{"type": "widget", "widget": "calendar"}, {"type": "list", "read": "containers"}]}
    talk = say(app, json.dumps(["view", "make", json.dumps(view)]))
    assert app.book.own[0].name == "NAS" and [m.role for m in talk if m.role in ('did', 'ask')] == ['did']
    assert "kept private" in say(app, json.dumps(["view", "values", "nas"]))[-1].text
    talk = say(app, json.dumps(["set", "assistant.logins", "on"]))
    assert [m.role for m in talk if m.role in ('did', 'ask')] == ['did', 'ask'] and not app.config.get_nested('assistant', 'logins')


def test_undo_is_no_way_past_a_yes(app):
    """Taking back “off” would turn it on again."""
    for setting in ("assistant.logins", "voice.appointments"):
        for word in ("on", "off"):
            assert app.commands.run(["set", setting, word])['ok']
        talk = say(app, json.dumps(["undo"]) + "\n" + json.dumps(["status"]))
        assert "Only the person" in talk[-1].text and not app.config.get_nested(*setting.split("."))
    app.commands.run(["mute", "disk"])
    app.commands.run(["mute", "disk", "off"])
    say(app, json.dumps(["undo"]) + "\n" + json.dumps(["status"]))
    assert not app.attention.muted
    app.commands.run(["page", "time", "news", "5m"])
    say(app, json.dumps(["undo"]) + "\n" + json.dumps(["status"]))
    assert app.book.own_seconds('news') is None


def test_half_an_emoji_does_not_stop_the_chat(app):
    say(app, "Hello \ud83d")
    assert not app.chat.busy


UP, COUNT = Ask("uptime -p"), Ask("ls /mnt/nas  | wc -l", ("/mnt/nas",), 3600)
BACKUP = {"name": "Backup", "blocks": [{"type": "text", "command": UP.command},
                                       {"type": "figure", "command": COUNT.command, "folders": ["/mnt/nas"], "every": "1h"}]}


class TestCommandsOnAView:
    @pytest.fixture
    def made(self, app):
        assert app.commands.run(["view", "make", json.dumps(BACKUP)])['ok']
        return app

    @staticmethod
    def ask(app, *words):
        """What the agent gets back; the question is the last one in the conversation."""
        return say(app, json.dumps(["view", "allow", "backup", *(words or [mark([UP, COUNT])])]))

    def test_from_the_question_to_the_yes(self, app):
        talk = say(app, json.dumps(["view", "make", json.dumps(BACKUP)]))
        assert f"view allow backup {mark([COUNT, UP])}" in talk[-1].text and "2 commands wait" in talk[-1].text
        assert [m.text for m in talk if m.role == 'did'] == ["Backup is a new page"]
        assert not app.approvals.allowed(UP)
        ask = next(m for m in self.ask(app) if m.role == 'ask')
        assert ask.text.startswith("2 commands")             # The first may be out of sight
        assert [a.command for a in ask.asks] == [UP.command, COUNT.command] and not app.approvals.allowed(UP)
        details = next(m for m in app.chat.snapshot()['messages'] if m['id'] == ask.id)['details']
        assert "Every 10 min" in details[0][1] and "can't read your files" in details[0][1]
        assert "Every 1 h" in details[1][1] and "/mnt/nas" in details[1][1] and "hidden" in details[1][1]
        app.chat.answer(ask.id, True)
        assert all(app.approvals.allowed(a) and not app.approvals.readable(a) for a in (UP, COUNT))
        assert "Nothing" in app.commands.run(["view", "allow", "backup", mark([UP, COUNT])])['text']

    def test_what_changed_meanwhile(self, made):
        ask = next(m for m in self.ask(made) if m.role == 'ask')
        other = {**BACKUP, "blocks": [{"type": "text", "command": "id"}]}
        made.commands.run(["view", "change", "backup", json.dumps(other)])
        made.chat.answer(ask.id, True)
        assert not any(made.approvals.allowed(a) for a in (UP, COUNT, Ask("id"))) and "changed" in made.chat.talk.messages[-1].text

    def test_a_yes_is_for_what_was_shown(self, made, monkeypatch):
        """Also when two commands would have the same mark."""
        monkeypatch.setattr('commands.descriptions.mark', lambda asks: "same")
        ask = next(m for m in self.ask(made, "same") if m.role == 'ask')
        made.commands.run(["view", "change", "backup", json.dumps({**BACKUP, "blocks": [{"type": "text", "command": "id"}]})])
        made.chat.answer(ask.id, True)
        assert not made.approvals.allowed(Ask("id")) and not made.approvals.allowed(UP) and "changed" in made.chat.talk.messages[-1].text

    def test_a_no_stays_a_no(self, made):
        ask = next(m for m in self.ask(made) if m.role == 'ask')
        made.commands.run(["view", "change", "backup", json.dumps({**BACKUP, "blocks": BACKUP["blocks"][:1]})])
        made.chat.answer(ask.id, False)                  # Whatever the view is by now
        made.commands.run(["undo"])
        talk = self.ask(made)
        assert sum(m.role == 'ask' for m in talk) == 1 and "said no" in talk[-1].text
        made.commands.run(["view", "change", "backup", json.dumps({**BACKUP, "blocks": [{"type": "text", "command": "id"}]})])
        assert sum(m.role == 'ask' for m in self.ask(made, mark([Ask("id")]))) == 2            # Something else can be asked

    def test_a_wrong_mark_is_no_question(self, made):
        for words in (["00000000"], [], ["x", "y"]):
            talk = say(made, json.dumps(["view", "allow", "backup", *words]))
        talk = say(made, json.dumps(["VIEW", "Allow", "backup", "0"]))
        assert not any(m.role == 'ask' for m in talk) and mark([UP, COUNT]) in talk[-1].text
        assert not made.approvals.allowed(UP)

    def test_everywhere_the_whole_command(self, made, qapp):
        evil = Ask("echo '<b>x</b>'      ; " + "y" * 150)
        made.commands.run(["view", "change", "backup", json.dumps({"name": "Backup", "blocks": [{"type": "text", "command": evil.command}]})])
        ask = next(m for m in self.ask(made, mark([evil])) if m.role == 'ask')
        shown = next(m for m in made.chat.snapshot()['messages'] if m['id'] == ask.id)
        assert shown['details'][0][0] == evil.command
        made.chat_panel.open()
        made.chat_panel.refresh()
        QTest.qWait(300)
        texts = [label.text().replace("\u200b", "") for label in made.chat_panel.findChildren(QLabel)]
        assert evil.command in texts


class TestOrders:
    HOT = {"name": "Too hot", "read": "temp", "when": "over 80"}
    FOLDERS = {"name": "Too few folders", "command": "ls /mnt/nas | wc -l", "folders": ["/mnt/nas"], "when": "under 3"}

    @staticmethod
    def asked(app, *words):
        return say(app, json.dumps(["order", *(w if isinstance(w, str) else json.dumps(w) for w in words)]))

    def test_adding_happens_at_once_and_the_person_can_undo_it(self, app):
        talk = self.asked(app, "add", self.HOT)
        assert [m.role for m in talk if m.role in ('did', 'ask')] == ['did'] and len(app.standing_orders()) == 1
        talk = say(app, '["undo"]')
        assert app.standing_orders() and "Only the person" in talk[-1].text
        assert app.chat.snapshot()['messages'][1]['undo']

    def test_the_question_says_which_one(self, app):
        self.asked(app, "add", self.HOT)
        for words in (("remove", "1"), ("pause", "1"), ("loud", "1"), ("change", "1", {**self.HOT, "when": "over 95"})):
            ask = next(m for m in reversed(self.asked(app, *words)) if m.role == 'ask')
            assert "Too hot" in ask.text, words
            app.chat.answer(ask.id, False)
        assert app.standing_orders()[0].limit == 80 and not app.standing_orders()[0].paused
        assert not any(m.role == 'ask' for m in self.asked(app, "remove", "7")[-2:])

    def test_a_yes_is_for_that_one(self, app):
        """Numbers come back: another order may have this one by now."""
        self.asked(app, "add", self.HOT)
        ask = next(m for m in self.asked(app, "remove", "1") if m.role == 'ask')
        app.commands.run(["order", "remove", "1"])
        app.commands.run(["order", "add", json.dumps({**self.HOT, "name": "Another"})])
        app.chat.answer(ask.id, True)
        assert [o.name for o in app.standing_orders()] == ["Another"]

    def test_from_the_question_to_the_yes(self, app):
        command = Ask(self.FOLDERS["command"], ("/mnt/nas",), 3600)
        every = app.commands.run(["order", "add", json.dumps({**self.FOLDERS, "every": "1h"})])
        ask = next(m for m in self.asked(app, "allow", "1", mark([command])) if m.role == 'ask')
        assert every['ok'] and ask.asks == [command] and "Too few folders" in ask.text
        app.chat.answer(ask.id, True)
        assert app.approvals.allowed(command) and not app.approvals.readable(command)
