"""
Every command in one table: finding the one that was typed, running it, and what an agent needs a person's yes for.
"""

import json
import logging
from contextlib import suppress
from dataclasses import asdict

import orders
from approved import Ask
from options import OPTIONS, value_of
from pagebook import sheet_of
from refusal import Refused, whole
from views import asks
from views import read as read_view
from wording import breakable

from .assisting import Assisting
from .changes import Changes
from .descriptions import Descriptions
from .pages import Pages
from .server import Server
from .settings import Settings
from .sound import REMOTE_ACTIONS, Sound
from .topic import BUTTONS, Command, Topic, timer_seconds
from .watching import Watching

logger = logging.getLogger(__name__)

LONGEST_LOGGED = 200        # Characters of a command
# Settings an agent can't change by itself, as they send or tell things to others
ASKS = ('voice.server', 'voice.appointments', 'assistant.logins', 'services.check_list')
SECTIONS = ('system', 'containers', 'network', 'weather', 'markets', 'crypto_news', 'news', 'logs', 'remote', 'usage', 'timer',
            'note', 'sites', 'calendar')
PAIRS = ('page', 'group', 'view', 'order', 'voice', 'hearing', 'music', 'why')       # Two words make their name
USUAL = {'page': 'list', 'group': 'list', 'view': 'blocks', 'order': 'list'}         # What the first word means by itself, also with an s


class Commands(Topic):
    """Runs what is typed, or what an agent asks, on the thread of the screen."""

    def __init__(self, app):
        """app: the main window."""
        self.changes = Changes(app)
        super().__init__(self, app)
        self._views, self._watching, self._server = (topic(self, app) for topic in (Descriptions, Watching, Server))
        self.table: dict[str, Command] = {}
        for topic in (self, Pages(self, app), self._views, self._watching, Settings(self, app), Assisting(self, app), Sound(self, app), self._server):
            for row in topic.rows():
                command = Command(*row)
                words = command.usage.split()
                self.table[" ".join(words[:2]) if words[0] in PAIRS else words[0]] = command

    def rows(self) -> list[tuple]:
        """What is about the commands themselves, or about everything."""
        return [
            ('read', "help", "This list", self._help),
            ('read', "status", "How the server is doing, and what the screen shows", self._status),
            ('read', "checkup", "What this machine offers the dashboard, and how to add what is missing", self._checkup),
            ('read', f"show <{'|'.join(SECTIONS)}>", "What the dashboard knows about something", self._show),
            ('change', "undo", "Take back the last change made with a command", self.changes.take_back),
        ]

    # -- running -------------------------------------------------------------------
    def find(self, words: list[str]) -> tuple[Command, list[str]]:
        """The command and what follows it."""
        if not words:
            words = ['help']
        alone = words[0].removesuffix('s') if len(words) == 1 else ""
        if alone in USUAL:
            words = [alone, USUAL[alone]]
        for size in (2, 1):
            command = self.table.get(" ".join(words[:size]).lower())
            if command and len(words) >= size:
                return command, words[size:]
        if words[0] in USUAL and len(words) > 1:
            raise Refused(f"There is no “{words[0]} {words[1]}”. There is {words[0]} "
                          f"{', '.join(n.split()[1] for n in self.table if n.startswith(f'{words[0]} '))}.")
        raise Refused(f"There is no command “{words[0]}”. “nucdash help” lists them all.")

    def run(self, words: list[str]) -> dict:
        """{'ok', 'text', 'data'}: text is for people, data for programs."""
        try:
            command, rest = self.find(words)
            self._count(command, rest, "nucdash ")
            if not all(whole(w) for w in words):
                raise Refused("There is a broken character in that.")
            if command.level != 'read':
                logger.info("Command: %s", " ".join(" ".join(words).split())[:LONGEST_LOGGED])
            text, data = command.run(*rest)
            return {'ok': True, 'text': text, 'data': data}
        except Refused as e:
            return {'ok': False, 'text': str(e), 'data': None}

    @staticmethod
    def _count(command: Command, rest: list[str], before: str = ""):
        """Refused when more or fewer words follow than its usage says. before: what stands before the usage then."""
        usage = command.usage
        least = usage.count("<")
        most = None if "..." in usage or usage.startswith('container') else least + usage.count("[")
        if usage.startswith('page move'):
            least, most = 2, 3
        elif usage.startswith('service'):
            least = most = 2
        if len(rest) < least or most is not None and len(rest) > most:
            raise Refused(f"Use it like this: {before}{usage}")

    @property
    def last_change(self) -> int:
        """The number of the change that undo would take back; 0 when there is none."""
        return self.changes.last.number if self.changes.last else 0

    def needs_yes(self, words: list[str]) -> bool:
        """An agent can't do this by itself: it acts on the server, or sends the dashboard to an address of its choosing."""
        try:
            command, rest = self.find(words)
        except Refused:
            return False       # run() will say what is wrong
        if command.level == 'act' or command.asks or self._silences(command, rest):
            return True
        return command is self.table['set'] and bool(rest) and rest[0] in OPTIONS \
            and (OPTIONS[rest[0]].line is not None or rest[0] in ASKS)

    def _silences(self, command: Command, rest: list[str]) -> list[str]:
        """The orders that stop along with the commands on this page, as they share a yes."""
        if command is not self.table['view forbid'] or len(rest) != 1:
            return []
        try:
            there = asks(read_view(self._views.view(rest[0]).blocks))
        except Refused:
            return []
        return [o.name for o in self._app.standing_orders() if o.ask and o.ask in there]

    def undo_needs_person(self, words: list[str]) -> bool:
        """Whether this is an undo that would do what an agent needs a yes for."""
        if [w.lower() for w in words] != ['undo'] or not self.changes.last:
            return False
        last = self.changes.last
        keys = [f"{section}.{key}" for section, key in last.changes]
        return last.asks or 'assistant.orders' in keys or any(k in ASKS or k in OPTIONS and OPTIONS[k].line is not None for k in keys)

    def to_read(self, words: list[str]) -> list[Ask]:
        """The commands a person has to read before a yes to this. Refused when an agent can't ask for it."""
        command, rest = self.find(words)
        if command not in (self.table['view allow'], self.table['order allow']):
            return []
        if len(rest) != 2:
            raise Refused(f"Use it like this: {command.usage}")
        waiting = self._to_allow(command, rest)
        if self._app.approvals.refused(waiting):
            raise Refused("The person said no to this. Don't ask again; they can still tap the block on the page, or open the order, themselves.")
        return waiting

    def run_as_shown(self, words: list[str], shown: list[Ask], question: str = "") -> dict:
        """After a yes in the chat. When it was about commands on a view or of an order, those still have to be what waits there: a mark is only a name.
        question: what stood above the buttons. An order's number may be another one's by now."""
        if shown or question and words[0].lower() == 'order':
            try:
                if question and words[0].lower() == 'order' and self.about(words) != question:
                    raise Refused("That order has changed since, so nothing is done. Ask again.")
                if shown and self._to_allow(*self.find(words)) != shown:
                    raise Refused("It has changed since, so nothing runs. Ask again to see what is there now.")
            except Refused as e:
                return {'ok': False, 'text': str(e), 'data': None}
        return self.run(words)

    def _to_allow(self, command: Command, rest: list[str]) -> list[Ask]:
        return (self._views if command is self.table['view allow'] else self._watching).waiting(*rest)

    def said_no(self, shown: list[Ask]):
        """A person refused these to an agent."""
        if shown:
            with suppress(Refused):         # It says so in the log
                self._app.approvals.refuse(shown)

    def about(self, words: list[str]) -> str:
        """What this command does, in words for a person. Of an order also which one, as a number says little."""
        command, rest = self.find(words)
        if words[0].lower() == 'order' and '<number>' in command.usage and rest:
            order = self._watching.order(rest[0])
            return f"{command.about}: “{order.name}” ({orders.words(order)})"
        stops = self._silences(command, rest)
        if stops:
            return f"{command.about}. This also stops what I watch: {', '.join(stops)}"
        return command.about

    def button_problem(self, words) -> str | None:
        """Why a button on a view can't do this; None when it can. What is off now, such as a TV, may be on later."""
        try:
            if not isinstance(words, list) or not words or not all(isinstance(w, str) for w in words):
                raise Refused("A button takes a command as a list of words.")
            command, rest = self.find(words)
            name = next(n for n, c in self.table.items() if c is command)
            if name not in BUTTONS:
                raise Refused(f"A button can't do “{name}”. It can do {', '.join(BUTTONS)}.")
            self._count(command, rest)
            if name == 'page open':
                if not sheet_of(rest[0]):
                    self._book.ask(rest[0])
            elif name == 'timer' and rest[0].lower() not in ('add', 'pause', 'resume', 'stop'):
                timer_seconds(rest[0])
            elif name == 'remote' and rest[1] not in REMOTE_ACTIONS:
                raise Refused(f"Choose from {', '.join(REMOTE_ACTIONS)}.")
            elif name == 'container':
                self._server.container_id(rest[0], " ".join(rest[1:]))
            elif name == 'service':
                self._server.watched(*rest)
        except Refused as e:
            return str(e)
        return None

    def question(self, words: list[str]) -> tuple[str, str, str] | None:
        """What to ask a person before a button does this, in full, and the word to agree with; None when it needs no question."""
        command, rest = self.find(words)
        if command.level != 'act':
            return None
        if command is self.table['cleanup']:
            return "Clean up Docker?", "The button removes image layers and build files that Docker no longer uses.", "Clean up"
        kind = 'container' if command is self.table['container'] else 'service'
        name, action = ' '.join(rest[1:]), rest[0].capitalize()
        # The title is one line, so the text under it has the whole name, with places to break it
        said = {'Start': "starts", 'Stop': "stops", 'Restart': "restarts"}[action]
        return f"{action} the {kind} {name}?", f"The button {said} {breakable(name)}.", action

    # -- looking -------------------------------------------------------------------
    def _help(self):
        wide = max(len(c.usage) for c in self.table.values()) + 2
        return "\n".join(f"{c.usage:<{wide}}{c.about}" for c in self.table.values()), [
            {'command': name, 'level': c.level, 'usage': c.usage, 'about': c.about} for name, c in self.table.items()]

    def _status(self):
        state = self._state()
        system, page = state['system'], self._book.ids[state['kiosk_page']]
        findings = self._app.findings()
        data = {'findings': findings, 'page': page, 'paused': value_of(self._config, 'display.paused'), 'system': system}
        lines = findings or ["Everything is running normally"]
        return "\n".join([*lines, f"On screen: {self._book.name(page)}" + (", paused" if data['paused'] else "")]), data

    def _checkup(self):
        checks = self._app.checkup()
        return "\n".join(f"{'yes' if c.there else 'no ':3} {c.name}: {c.words}" for c in checks), [asdict(c) for c in checks]

    def _show(self, section):
        if section not in SECTIONS:
            raise Refused(f"There is no “{section}”. Choose from {', '.join(SECTIONS)}.")
        data = self._state()[section]
        return json.dumps(data, indent=2, ensure_ascii=False), data
