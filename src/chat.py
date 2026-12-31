"""
The conversation with an agent. Each agent has its own, and it lasts until the dashboard restarts.

A message starts the agent's program, whose output comes in line by line. Meanwhile it sends its commands to
from_agent(). Looking and changing go ahead; what acts on the server waits here for a yes from a person.
Everything runs on the thread of the screen. `changed` comes at most every PACE_MS.
"""

import json
import logging
import os
from dataclasses import dataclass, field

from PyQt6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, pyqtSignal

import agents
from context import prompt_about

logger = logging.getLogger(__name__)

PACE_MS = 80
SILENCE_MS = 180_000      # An agent that says nothing for this long is stopped
LONGEST = 4000            # Characters in a message
MOST_MESSAGES = 100
MOST_ASKS = 5
NO_CALENDAR = "The calendar is switched off for you. The person can switch it on: tap the calendar on the dashboard, then Calendars."


@dataclass
class Message:
    """One balloon in the conversation."""

    id: int
    role: str             # 'you', 'agent', 'did' (a change), 'ask' (waits for a yes) or 'note'
    text: str
    state: str = ""       # Of an ask: open, yes or no
    words: list = field(default_factory=list)
    change: int = 0       # Of a change: its number, to take it back
    about: str = ""       # Of what you said: the page it was about


@dataclass
class Talk:
    """The conversation with one agent."""

    messages: list = field(default_factory=list)
    session: str = ""
    news: list = field(default_factory=list)      # What happened since, for the agent's next turn
    seen: str = ""        # What the agent was last shown of a page
    known: str = ""       # What it was told of Memory
    events: bool = False  # Whether the agent saw appointments, which it may repeat


class Chat(QObject):
    """One conversation per agent, and one answer at a time."""

    changed = pyqtSignal()
    answered = pyqtSignal(int)      # The number of an answer that is complete
    moved_on = pyqtSignal()         # A new question, another agent or a new conversation

    def __init__(self, commands, found, config, parent=None):
        """found: the agents to choose from."""
        super().__init__(parent)
        self._commands, self._config = commands, config
        self.agents = {a.id: a for a in found}
        self._talks = {key: Talk() for key in self.agents}
        self._count = 0
        self.calendar_readers = lambda _agent: False       # Set by the app: whether this agent may read the calendar
        self.memory = lambda: ""        # Set by the app: what people asked to remember, for an agent
        self.reads = lambda _number: ""         # Set by the app: 'can' when it can be read aloud, 'now' while that happens
        self._process = None
        self._current = None          # The answer that is growing
        self._fresh = False
        self._failed = ""
        self._stopped = False
        self._rest = b""
        self.doing = ""
        self._pace = QTimer(self)
        self._pace.setSingleShot(True)
        self._pace.setInterval(PACE_MS)
        self._pace.timeout.connect(self.changed.emit)
        self._silence = QTimer(self)
        self._silence.setSingleShot(True)
        self._silence.setInterval(SILENCE_MS)
        self._silence.timeout.connect(self._too_quiet)

    # -- what it shows --------------------------------------------------------------
    @property
    def agent(self) -> str:
        """The id of the one people talk to now; empty when none is installed."""
        chosen = self._config.get_nested('chat', 'agent')
        return chosen if chosen in self.agents else next(iter(self.agents), "")

    @property
    def busy(self) -> bool:
        """Whether an answer is on its way."""
        return self._process is not None

    @property
    def talk(self) -> Talk:
        """The conversation with the chosen agent."""
        return self._talks.get(self.agent) or Talk()

    def snapshot(self) -> dict:
        """Everything a screen needs. The last change is the only one that can be taken back."""
        return {
            'agents': [{'id': a.id, 'name': a.name} for a in self.agents.values()],
            'agent': self.agent, 'busy': self.busy, 'doing': self.doing,
            'messages': [{'id': m.id, 'role': m.role, 'text': m.text, 'state': m.state, 'command': " ".join(m.words), 'about': m.about,
                          'read': self.reads(m.id) if m.role == 'agent' and m is not self._current else "",
                          'undo': bool(m.change) and m.change == self._commands.last_change} for m in self.talk.messages],
        }

    def _tell(self):
        if not self._pace.isActive():
            self._pace.start()

    def _add(self, role: str, text: str, **more) -> Message:
        self._count += 1
        message = Message(self._count, role, text, **more)
        messages = self.talk.messages
        messages.append(message)
        del messages[:-MOST_MESSAGES]
        self._current = None        # What the agent says next stands below this
        self._tell()
        return message

    def may_read_calendar(self) -> bool:
        """Whether the chosen agent may see events."""
        return self.calendar_readers(self.agent)

    def set_agents(self, found: list):
        """The agents that can be used now. Conversations stay, also with one that is gone for a while."""
        if self.busy or [(a, a.path) for a in found] == [(a, a.path) for a in self.agents.values()]:
            return
        self.agents = {a.id: a for a in found}
        for key in self.agents:
            self._talks.setdefault(key, Talk())
        self._tell()

    # -- what a person does -------------------------------------------------------------
    def choose(self, agent: str):
        """Talk to another agent. Not while an answer is on its way."""
        if agent in self.agents and agent != self.agent and not self.busy:
            self._config.set_nested('chat', 'agent', value=agent)
            self._config.save()
            self.moved_on.emit()
            self._tell()

    def start_over(self):
        """Forget the conversation with this agent."""
        self.stop()
        if self.agent:
            self._talks[self.agent] = Talk()
        self.moved_on.emit()
        self._tell()

    def send(self, text: str, about: tuple[str, str] | None = None) -> bool:
        """about: the name of what the person is looking at and what it shows, when that goes along."""
        text = text.strip()[:LONGEST]
        if not text or self.busy or not self.agent:
            return False
        talk = self.talk
        self.moved_on.emit()
        self._add('you', text, about=about[0] if about else "")
        parts = [*talk.news, text]
        if about:
            seen = prompt_about(*about)
            parts.insert(-1, seen if seen != talk.seen else f"[The person asks about “{about[0]}”, which still shows the same.]")
            talk.seen = seen
            # Pages come as data; a sheet is only words, which may hold anything
            talk.events |= self.may_read_calendar() and (not about[1].startswith("{") or '"calendar"' in about[1])
        known = self.memory()
        if known != talk.known:
            parts.insert(0, known or "[Forget what you were asked to remember before.]")
            talk.known = known
        prompt = "\n".join(parts)
        talk.news = []
        self._start(prompt, talk.session)
        return True

    def answer_of(self, number: int) -> str:
        """The text of an answer in this conversation, or nothing."""
        return next((m.text for m in self.talk.messages if m.id == number and m.role == 'agent'), "")

    def show_again(self):
        """Something beside the conversation changed, such as whether it can be read aloud."""
        self._tell()

    def stop(self):
        """Cut the answer off."""
        if self._process:
            self._stopped = True
            self._process.kill()
            self._process.waitForFinished(1000)

    def answer(self, number: int, yes: bool):
        """Yes or no to something the agent wants to do."""
        ask = next((m for m in self.talk.messages if m.id == number and m.role == 'ask' and m.state == 'open'), None)
        if not ask:
            return
        ask.state = 'yes' if yes else 'no'
        command = " ".join(ask.words)
        if yes:
            result = self._commands.run(ask.words)
            self._add('note', result['text'])
            self.talk.news.append(f"[The person said yes to: {command}. The dashboard: {result['text']}]")
        else:
            self.talk.news.append(f"[The person said no to: {command}]")
        self._tell()

    def undo(self, number: int):
        """Take a change back, as long as it is the last one."""
        done = next((m for m in self.talk.messages if m.id == number and m.change), None)
        if done and done.change == self._commands.last_change:
            result = self._commands.run(['undo'])
            self._add('note', result['text'])
            self.talk.news.append(f"[The person pressed Undo. The dashboard: {result['text']}]")

    # -- what the agent asks -----------------------------------------------------------------
    def from_agent(self, words: list[str]) -> dict:
        """Everything an agent asks of the dashboard comes through here: see the rules at the top of this file."""
        if not self.busy:
            return {'ok': False, 'text': "Nobody is asking you anything now.", 'data': None}
        self._silence.start()
        self.doing = " ".join(words)[:60]
        self._tell()
        if [w.lower() for w in words[:2]] == ['show', 'calendar'] and not self.may_read_calendar():
            return {'ok': False, 'data': None, 'text': NO_CALENDAR}
        self.talk.events |= [w.lower() for w in words[:2]] == ['show', 'calendar']
        if self._commands.needs_yes(words):
            if any(m.state == 'open' and m.words == words for m in self.talk.messages):
                return {'ok': True, 'text': "The person already sees a button for this and hasn't answered yet.", 'data': None}
            if sum(m.state == 'open' for m in self.talk.messages) >= MOST_ASKS:
                return {'ok': False, 'text': "Too many questions are open. Wait for the person to answer.", 'data': None}
            self._add('ask', self._commands.about(words), state='open', words=list(words))
            return {'ok': True, 'data': None,
                    'text': "This needs the person's yes. They now see a button for it. It has not been done."}
        before = self._commands.last_change
        result = self._commands.run(words)
        if result['ok'] and self._commands.last_change not in (before, 0) and words[0].lower() != 'undo':
            self._add('did', result['text'], change=self._commands.last_change)
        return result

    # -- the program ----------------------------------------------------------------------------
    def _start(self, prompt: str, session: str):
        os.makedirs(agents.WORK, mode=0o700, exist_ok=True)
        try:
            command, given = self.agents[self.agent].command(prompt, session)
        except OSError as e:
            logger.error("Could not prepare %s: %s", self.agent, e)
            self._add('note', "That didn't start. The dashboard's log says why.")
            return
        self._failed, self._rest, self._fresh, self._stopped, self.doing = "", b"", False, False, ""
        process = self._process = QProcess(self)
        environment = QProcessEnvironment()
        for name, value in agents.environment().items():
            environment.insert(name, value)
        process.setProcessEnvironment(environment)
        process.setWorkingDirectory(agents.WORK)
        process.readyReadStandardOutput.connect(self._read)
        process.finished.connect(self._ended)
        process.errorOccurred.connect(
            lambda error: error == QProcess.ProcessError.FailedToStart and self._ended(-1))
        self._silence.start()
        process.start(command[0], command[1:])
        if self._process is process:      # It may have failed at once
            process.write(given.encode())
            process.closeWriteChannel()
        self._tell()

    def _read(self):
        if not self._process:
            return
        self._silence.start()
        *lines, self._rest = (self._rest + bytes(self._process.readAllStandardOutput())).split(b"\n")
        for line in lines:
            self._take(line)

    def _take(self, line: bytes):
        try:
            message = json.loads(line)
            step = self.agents[self.agent].read(message) if isinstance(message, dict) else agents.Step()
        except (ValueError, AttributeError, TypeError):
            return        # A line meant for people
        if step.session:
            self.talk.session = step.session
        self._failed = step.failed or self._failed
        self._fresh = self._fresh or step.fresh
        if not step.text or not self._current and not step.text.strip():
            return
        if self._current is None:
            self._current = self._add('agent', step.text.lstrip())
        else:
            self._current.text += ("\n\n" if self._fresh else "") + step.text
        self._fresh = False
        self._tell()

    def _too_quiet(self):
        self.stop()
        self._add('note', "It took too long, so I stopped it. Try once more.")

    def _ended(self, code: int, *_):
        process = self._process
        if process is None:
            return
        self._read()
        self._take(self._rest)
        self._process, self._rest, self.doing = None, b"", ""
        self._silence.stop()
        name = self.agents[self.agent].name
        said = bytes(process.readAllStandardError()).decode(errors='replace')
        answered = next((m.role for m in reversed(self.talk.messages) if m.role in ('agent', 'you')), "") == 'agent'
        if self._stopped:
            self._add('note', "Stopped")
        elif self._failed or code or not answered:
            logger.error("%s ended with %s: %s %s", name, code, self._failed, said[-800:])
            self._add('note', f"{name} didn't answer" + (f": {self._failed[:200]}" if self._failed else ". The dashboard's log says why."))
        self._current = None
        process.deleteLater()
        self._tell()
        last = self.talk.messages[-1] if self.talk.messages else None
        if last and last.role == 'agent':       # Nothing went wrong after it
            self.answered.emit(last.id)
