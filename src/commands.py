"""
Everything the dashboard can be told to do in words. The command line and the chat use these.

Commands run in the dashboard itself, on the thread of the screen, so a change shows at once. Each has a level:
'read' looks, 'change' alters the look or the settings and can be undone, 'act' does something to the server.
An agent in the chat needs a person's yes for the last kind; see needs_yes().
"""

import json
import logging
import re
import time
from collections import deque, namedtuple
from contextlib import suppress
from dataclasses import asdict
from datetime import date, datetime, timedelta

from PyQt6.QtCore import QTimer

import orders
from approved import Ask, mark
from approved import about as explain
from context import fenced
from finder import SAME_S
from options import OPTIONS, option, switch, value_of, value_text
from outputs import MOST_COMMANDS
from pagebook import LAYOUTS, SERVER, SHEETS, WIDGETS, Refused, parse_time, sheet_of, time_text, whole
from readings import offered
from reminders import USE, read_when, when_words
from ui.board.wording import breakable
from ui.dialogs import KINDS, kind_name
from views import PRIVATE, asks, check, kept, rules, sketch
from views import read as read_view
from voices import choices

logger = logging.getLogger(__name__)

Command = namedtuple('Command', "level usage about run")
# changes: {(section, key): (before, after)} in the config; back: for what lives elsewhere, takes it back itself
# asks: an agent may not take it back, as doing the opposite needs a yes
Undo = namedtuple('Undo', "number what changes back asks", defaults=(None, False))
MOST_UNDO = 30
LONGEST_LOGGED = 200        # Characters of a command
# Settings an agent can't change by itself, as they send or tell things to others
ASKS = ('voice.server', 'voice.appointments', 'assistant.logins', 'services.check_list')
# What a button on a view may do. The ones that act on the server ask first, whoever made the button
BUTTONS = ('page open', 'remote', 'music play', 'music shuffle', 'timer', 'dark', 'speedtest', 'briefing', 'container', 'service', 'cleanup')
CONTAINER_ACTIONS, REMOTE_ACTIONS = ('start', 'stop', 'restart'), ('play-pause', 'next', 'previous', 'stop', 'volume', 'station')
SECTIONS = ('system', 'containers', 'network', 'weather', 'markets', 'crypto_news', 'news', 'logs', 'remote', 'usage', 'timer',
            'note', 'sites', 'calendar')


def _differences(before: dict, after: dict) -> dict:
    """What changed between two configs, per section and key. None stands for not there."""
    found = {}
    for section in {**before, **after}:
        old, new = before.get(section) or {}, after.get(section) or {}
        if isinstance(old, dict) and isinstance(new, dict):
            found.update({(section, k): (old.get(k), new.get(k)) for k in {**old, **new} if old.get(k) != new.get(k)})
    return found


class Commands:
    """Runs what is typed, or what an agent asks, on the thread of the screen."""

    def __init__(self, app):
        """app: the main window."""
        self._app = app
        self._config, self._book = app.config, app.book
        self._undo: deque[Undo] = deque(maxlen=MOST_UNDO)
        self._changes = 0
        table = [
            ('read', "help", "This list", self._help),
            ('read', "status", "How the server is doing, and what the screen shows", self._status),
            ('read', "checkup", "What this machine offers the dashboard, and how to add what is missing", self._checkup),
            ('read', f"show <{'|'.join(SECTIONS)}>", "What the dashboard knows about something", self._show),
            ('read', "page list", "The pages: order, time, main page, hidden ones", self._page_list),
            ('change', "page open <page>", "Put a page on the screen, or the controls", self._page_open),
            ('change', "page time <page> <30s|5m|1h|usual|never>", "How long a page stays; never: only when opened", self._page_time),
            ('change', "page move <page> <place|before page|after page>", "Another place in the order; a group can stand for its pages", self._page_move),
            ('change', "page group <page> <group|none>", "Keep a page in a group, or in the bar itself", self._page_group),
            ('change', "page show <page>", "Put a hidden page back", self._page_show),
            ('change', "page hide <page>", "Keep a page out of the bar and the rotation", self._page_hide),
            ('change', "page main <page>", "The page to start with and to come back to", self._page_main),
            ('change', "page between <on|off>", "Show the main page between all others", self._page_between),
            ('read', "group list", "The groups in the bar: pages that share one name there", self._group_list),
            ('change', "group add <name> [page...]", "Make a group with these pages; one word for the name, or quotes", self._group_add),
            ('change', "group name <group> <name>", "Another name for a group", self._group_name),
            ('change', "group remove <group>", "Take a group away; its pages go back in the bar", self._group_remove),
            ('read', "widgets", "The widgets and layouts for pages of your own, and what is on them", self._widgets),
            ('change', "page add <name> [layout] [widget] [widget] [widget] [widget]",
             "Make a page; one word for the name, or quotes", self._page_add),
            ('change', "page put <page> <place> <widget|empty>", "A widget in a place of a page of your own, from 1", self._page_put),
            ('change', "page layout <page> <layout>", "Another layout for a page of your own", self._page_layout),
            ('change', "page name <page> <name>", "Another name for a page of your own", self._page_name),
            ('change', "page remove <page>", "Delete a page of your own", self._page_remove),
            ('read', "view blocks", "How to describe a page of your own design, with everything it can show here", self._view_blocks),
            ('read', "view check <json>", "Whether a description fits, and what the page would look like", self._view_check),
            ('change', "view make <json>", "Make a page from a description", self._view_make),
            ('change', "view change <page> <json>", "Another description for such a page", self._view_change),
            ('read', "view show <page>", "The description of a page", self._view_show),
            ('act', "view allow <page> <mark>", "Let the commands on a page run from now on", self._view_allow),
            ('change', "view forbid <page>", "No longer run the commands on a page", self._view_forbid),
            ('read', "view values <page>", "What such a page shows now", self._view_values),
            ('read', "order rules", "How to ask for something to be watched from now on", self._order_rules),
            ('read', "order list", "What people asked to keep an eye on, with numbers, and how it stands", self._order_list),
            ('change', "order add <json>", "Keep an eye on something from now on", self._order_add),
            ('change', "order change <number> <json>", "Change an order", self._order_change),
            ('change', "order pause <number> [on|off]", "Pause an order; off: go on", self._order_pause),
            ('change', "order loud <number> [on|off]", "Say an order aloud too when it goes off; off: quietly", self._order_loud),
            ('change', "order remove <number>", "Remove an order", self._order_remove),
            ('act', "order allow <number> <mark>", "Let the command of an order run from now on", self._order_allow),
            ('read', "get [setting]", "All settings, or one", self._get),
            ('change', "set <setting> <value...>", "Change a setting", self._set),
            ('change', "reset <setting>", "Back to the standard value", self._reset),
            ('change', "undo", "Take back the last change made with a command", self._take_back),
            ('change', "dark", "Darken the screen until someone touches it", self._dark),
            ('change', "remote <device> <play-pause|next|previous|stop|volume|station> [value...]",
             "Control a TV or speaker; volume takes 0 to 100, station a name from “show remote”", self._remote),
            ('change', "timer <5m|1h30m|add|pause|resume|stop> [time]", "Run the timer; a bare number is minutes, “add 2m” gives it more",
             self._timer),
            ('change', "note <text...>", "Write the note, in place of what is there; “note empty” clears it", self._note),
            ('change', "remind <when...> <text...>",
             "Remind the person: “remind tomorrow 8:00 Bins out”, “remind in 20m Tea”, “remind every thursday 19:00 Bins”", self._remind),
            ('read', "reminders", "The reminders, with their numbers", self._reminders),
            ('change', "reminder <done|later|remove> <number> [time]", "Answer a reminder or remove it; later takes a time such as 1h",
             self._reminder),
            ('read', "memory", "What the person asked to remember, with numbers", self._memory),
            ('change', "remember <text...>", "Remember something about the person or the server from now on", self._remember),
            ('change', "forget <number>", "Forget one of those", self._forget),
            ('read', "remarks", "What the dashboard points out, and what it keeps quiet about", self._remarks),
            ('read', "why", "Causes that were found, and what one can ask about", self._why),
            ('read', "why facts <about...> [[day] time]", "What may explain it: programs, containers, logs and folders around that time", self._why_facts),
            ('change', "why look <about...>", "Let the AI agent look for the cause of something, and show it on the screen", self._why_look),
            ('change', "mute <kind> [on|off]", "No longer point something out; “mute disk off” for after all", self._mute),
            ('change', "briefing", "Show the morning briefing now", self._briefing),
            ('read', "voice", "How the voice stands, and the ones to choose from", self._voice),
            ('change', "voice test", "Let the chosen voice say something", self._voice_test),
            ('act', "voice install", "Download what the chosen voice needs", self._voice_install),
            ('read', "hearing", "Whether phones can talk to the dashboard", self._hearing),
            ('act', "hearing install", "Download what it takes to understand speech", self._hearing_install),
            ('read', "music", "Your own music: how many songs there are, and where they come from", self._music),
            ('read', "music find <words...>", "Look for artists, albums and songs", self._music_find),
            ('change', "music play <words...>", "Play an artist, an album or a song on this machine's speaker", self._music_play),
            ('change', "music shuffle [words...]", "The same in any order; without words, everything", self._music_shuffle),
            ('change', "music look", "Look for new music in the folders now", self._music_look),
            ('change', "speedtest", "Measure the internet connection", self._speedtest),
            ('act', "backup", "Make a backup of the settings in the folder for it", self._backup),
            ('act', "container <start|stop|restart> <name>", "Start, stop or restart a container", self._container),
            ('act', "service restart <name>", "Restart one of the services the dashboard watches", self._service),
            ('act', "cleanup", "Remove image layers and build files that Docker no longer uses", self._cleanup),
            ('act', "update", "Install system updates", self._update),
            ('act', "restart <dashboard|docker>", "Restart the dashboard or Docker", self._restart),
        ]
        self.table = {}
        for level, usage, about, run in table:
            words = usage.split()
            name = " ".join(words[:2]) if words[0] in ('page', 'group', 'view', 'order', 'voice', 'hearing', 'music', 'why') else words[0]
            self.table[name] = Command(level, usage, about, run)

    # -- running -------------------------------------------------------------------
    def find(self, words: list[str]) -> tuple[Command, list[str]]:
        """The command and what follows it."""
        if not words:
            words = ['help']
        if words == ['page'] or words == ['pages']:
            words = ['page', 'list']
        if words == ['group'] or words == ['groups']:
            words = ['group', 'list']
        if words == ['view'] or words == ['views']:
            words = ['view', 'blocks']
        if words == ['order'] or words == ['orders']:
            words = ['order', 'list']
        for size in (2, 1):
            command = self.table.get(" ".join(words[:size]).lower())
            if command and len(words) >= size:
                return command, words[size:]
        if words[0] in ('page', 'group', 'view', 'order') and len(words) > 1:
            raise Refused(f"There is no “{words[0]} {words[1]}”. There is {words[0]} "
                          f"{', '.join(n.split()[1] for n in self.table if n.startswith(f'{words[0]} '))}.")
        raise Refused(f"There is no command “{words[0]}”. “nucdash help” lists them all.")

    def run(self, words: list[str]) -> dict:
        """{'ok', 'text', 'data'}: text is for people, data for programs."""
        try:
            command, rest = self.find(words)
            least, most = self._counts(command)
            if len(rest) < least or most is not None and len(rest) > most:
                raise Refused(f"Use it like this: nucdash {command.usage}")
            if not all(whole(w) for w in words):
                raise Refused("There is a broken character in that.")
            if command.level != 'read':
                logger.info("Command: %s", " ".join(" ".join(words).split())[:LONGEST_LOGGED])
            text, data = command.run(*rest)
            return {'ok': True, 'text': text, 'data': data}
        except Refused as e:
            return {'ok': False, 'text': str(e), 'data': None}

    @property
    def last_change(self) -> int:
        """The number of the change that undo would take back; 0 when there is none."""
        return self._undo[-1].number if self._undo else 0

    def needs_yes(self, words: list[str]) -> bool:
        """An agent can't do this by itself: it acts on the server, or sends the dashboard to an address of its choosing."""
        try:
            command, rest = self.find(words)
        except Refused:
            return False       # run() will say what is wrong
        # What is remembered speaks to every agent from then on, and silence can hide something
        asks_for = (self._remember, self._mute, self._order_change, self._order_pause, self._order_loud, self._order_remove)
        if command.level == 'act' or command.run in asks_for or self._silences(command, rest):
            return True
        return command.run == self._set and bool(rest) and rest[0] in OPTIONS \
            and (OPTIONS[rest[0]].line is not None or rest[0] in ASKS)

    def _silences(self, command: Command, rest: list[str]) -> list[str]:
        """The orders that stop along with the commands on this page, as they share a yes."""
        if command.run != self._view_forbid or len(rest) != 1:
            return []
        try:
            there = asks(read_view(self._view(rest[0]).blocks))
        except Refused:
            return []
        return [o.name for o in self._app.standing_orders() if o.ask and o.ask in there]

    def undo_needs_person(self, words: list[str]) -> bool:
        """Whether this is an undo that would do what an agent needs a yes for."""
        if [w.lower() for w in words] != ['undo'] or not self._undo:
            return False
        last = self._undo[-1]
        keys = [f"{section}.{key}" for section, key in last.changes]
        return last.asks or 'assistant.orders' in keys or any(k in ASKS or k in OPTIONS and OPTIONS[k].line is not None for k in keys)

    def to_read(self, words: list[str]) -> list[Ask]:
        """The commands a person has to read before a yes to this. Refused when an agent can't ask for it."""
        command, rest = self.find(words)
        if command.run not in (self._view_allow, self._order_allow):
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
        return (self._waiting if command.run == self._view_allow else self._order_waiting)(*rest)

    def said_no(self, shown: list[Ask]):
        """A person refused these to an agent."""
        if shown:
            with suppress(Refused):         # It says so in the log
                self._app.approvals.refuse(shown)

    def about(self, words: list[str]) -> str:
        """What this command does, in words for a person. Of an order also which one, as a number says little."""
        command, rest = self.find(words)
        if words[0].lower() == 'order' and '<number>' in command.usage and rest:
            order = self._order(rest[0])
            return f"{command.about}: “{order.name}” ({orders.words(order)})"
        stops = self._silences(command, rest)
        if stops:
            return f"{command.about}. This also stops what I watch: {', '.join(stops)}"
        return command.about

    @staticmethod
    def _counts(command: Command) -> tuple[int, int | None]:
        """How many words may follow, read from the usage."""
        if command.usage.startswith('page move'):
            return 2, 3
        if command.usage.startswith('service'):
            return 2, 2
        usage = command.usage
        least = usage.count("<")
        return least, None if "..." in usage or usage.startswith('container') else least + usage.count("[")

    def _change(self, what: str, change):
        """Do something to the config, put it on the screen and remember how it was."""
        before = self._config.snapshot()
        try:
            change()
        except Refused:         # Maybe halfway
            for (section, key), (old, _) in _differences(before, self._config.snapshot()).items():
                self._config.put_back(section, key, old)
            raise
        changes = _differences(before, self._config.snapshot())
        if not changes:
            return f"Nothing to change. {what}", None
        self._store(changes)
        self._changes += 1
        self._undo.append(Undo(self._changes, what, changes))
        return what, None

    def _store(self, changes: dict):
        if not self._config.save():
            for (section, key), (old, _) in changes.items():
                self._config.put_back(section, key, old)
            raise Refused("The settings couldn't be saved, so nothing changed. The log says why.")
        self._app.apply_settings()

    def _take_back(self):
        if not self._undo:
            raise Refused("There is nothing to undo. Only changes made with a command since the dashboard started can be.")
        last = self._undo[-1]
        if last.back:
            self._undo.pop()
            last.back()
            return f"Undone: {last.what}", None
        now = self._config.snapshot()
        if any((now.get(section) or {}).get(key) != after for (section, key), (_, after) in last.changes.items()):
            self._undo.pop()
            raise Refused(f"Not undone, because it was changed again on the screen since: {last.what}")
        for (section, key), (old, _) in last.changes.items():
            self._config.put_back(section, key, old)
        self._store({place: (after, old) for place, (old, after) in last.changes.items()})
        self._undo.pop()
        return f"Undone: {last.what}", None

    # -- looking -------------------------------------------------------------------
    def _help(self):
        wide = max(len(c.usage) for c in self.table.values()) + 2
        return "\n".join(f"{c.usage:<{wide}}{c.about}" for c in self.table.values()), [
            {'command': name, 'level': c.level, 'usage': c.usage, 'about': c.about} for name, c in self.table.items()]

    def _state(self) -> dict:
        state = self._app.remote_state()
        if not state['ready']:
            raise Refused("The dashboard is still starting. Try again in a moment.")
        return state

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

    # -- pages -----------------------------------------------------------------------
    def _page_list(self):
        book, hidden = self._book, self._book.hidden
        groups = {p: g for g in book.groups for p in g.pages}
        rows = [{'id': p, 'name': book.name(p), 'seconds': book.seconds(p), 'main': p == book.main, 'hidden': p in hidden,
                 'group': groups[p].id if p in groups else None}
                for p in book.order]
        notes = ["main" if r['main'] else "hidden" if r['hidden'] else f"under {groups[r['id']].name}" if r['group'] else "" for r in rows]
        text = [f"{i:>2}  {r['id']:<12}{time_text(r['seconds']):<14}{note}" for i, (r, note) in enumerate(zip(rows, notes, strict=True), 1)]
        if book.between:
            text.append("The main page comes back between all others.")
        return "\n".join(line.rstrip() for line in text), {'pages': rows, 'between': book.between}

    def _page_open(self, page):
        if sheet := sheet_of(page):
            if self._app.lock_screen.is_open:
                raise Refused("The dashboard is locked. Unlock it on its screen.")
            self._app.light()
            QTimer.singleShot(0, lambda: self._app.show_page(sheet))       # It returns only when the sheet closes
            return f"{SHEETS[sheet]} is on the screen", None
        page = self._book.ask(page)
        self._app.show_page(page)
        return f"{self._book.name(page)} is on the screen", None

    def _page_time(self, page, time):
        page, seconds = self._book.ask(page), parse_time(time)
        name = self._book.name(page)
        shown = self._book.usual_seconds(page) if seconds is None else seconds
        return self._change(f"{name} stays for {time_text(shown)}" if shown else f"{name} only shows when someone opens it",
                            lambda: self._book.set_time(page, seconds))

    def _page_move(self, page, place, beside=None):
        book = self._book
        group = None if book.find(page) else book.find_group(page)       # A page comes first when both are called that
        page, moving = (group.id, group.pages) if group else (book.ask(page), ())
        if place.isdecimal() and beside is None:
            place = int(place)
        elif place in ('before', 'after') and beside:
            near = None if book.find(beside) else book.find_group(beside)
            if near and near.pages:
                beside = near.pages[0 if place == 'before' else -1]
            beside = book.ask(beside)
            if beside == page:
                raise Refused("Choose another page to put it next to.")
            if beside in moving:
                raise Refused(f"{book.name(beside)} is under {group.name} itself.")
            others = [p for p in book.order if p != page and p not in moving]
            place = others.index(beside) + (1 if place == 'before' else 2)
        else:
            raise Refused("Say where: a number, or before or after another page.")
        order = book.moved(page, place)
        if group:
            what = f"{group.name} now begins at number {1 + order.index(moving[0])}" if moving else f"Nothing is under {group.name}"
        else:
            what = f"{book.name(page)} is now number {order.index(page) + 1}"
        return self._change(what, lambda: book.move(page, place))

    def _page_group(self, page, group):
        page, word = self._book.ask(page), group.lower()
        # “on” and “off” are from when Server was the only one
        group = None if word in ('none', 'off') else self._book.ask_group(SERVER if word == 'on' else group)
        return self._change(f"{self._book.name(page)} is {f'under {group.name}' if group else 'in the bar itself'}",
                            lambda: self._book.set_group(page, group and group.id))

    def _page_show(self, page):
        page = self._book.ask(page)
        return self._change(f"{self._book.name(page)} is in the bar", lambda: self._book.set_hidden(page, False))

    def _page_hide(self, page):
        page = self._book.ask(page)
        return self._change(f"{self._book.name(page)} is hidden", lambda: self._book.set_hidden(page, True))

    def _page_main(self, page):
        page = self._book.ask(page)
        return self._change(f"{self._book.name(page)} is the main page", lambda: self._book.set_main(page))

    def _page_between(self, on):
        on = switch(on)
        return self._change("The main page comes back between all others" if on else "The pages follow each other",
                            lambda: self._book.set_between(on))

    # -- groups ----------------------------------------------------------------------
    def _group_list(self):
        book = self._book
        rows = [{'id': g.id, 'name': g.name, 'pages': list(g.pages)} for g in book.groups]
        text = [f"{r['id']:<16}{r['name']}: {', '.join(r['pages']) or 'nothing yet'}" for r in rows]
        return "\n".join(text) or "There are no groups. “group add” makes one.", {'groups': rows}

    def _group_add(self, name, *pages):
        pages = list(dict.fromkeys(self._book.ask(p) for p in pages))
        names = [self._book.name(p) for p in pages]
        inside = f" with {' and '.join(filter(None, [', '.join(names[:-1]), names[-1]]))}" if names else ""
        return self._change(f"{' '.join(name.split())} is a new group{inside}", lambda: self._book.add_group(name, pages))

    def _group_name(self, group, name):
        group = self._book.ask_group(group)
        return self._change(f"{group.name} is now called {' '.join(name.split())}", lambda: self._book.rename_group(group.id, name))

    def _group_remove(self, group):
        group = self._book.ask_group(group)
        return self._change(f"{group.name} is no longer a group{'; its pages are in the bar' if group.pages else ''}", lambda: self._book.remove_group(group.id))

    # -- pages people make ----------------------------------------------------------------
    def _widgets(self):
        own = [{'id': p.id, 'name': p.name, 'layout': p.layout or 'view', 'widgets': list(p.widgets)} for p in self._book.own]
        lines = ["Widgets:", *(f"  {k:<12}{name}" for k, name in WIDGETS.items()), "Layouts:",
                 *(f"  {k:<12}{la.name}, {len(la.places)} place{'s' * (len(la.places) > 1)}" for k, la in LAYOUTS.items())]
        if own:
            lines += ["Your pages:", *(f"  {p['id']:<12}{p['layout']}: {', '.join(w or 'empty' for w in p['widgets'])}" if p['layout'] != 'view' else
                                         f"  {p['id']:<12}a view, see “view show {p['id']}”" for p in own)]
        return "\n".join(lines), {'widgets': WIDGETS, 'layouts': {k: la.name for k, la in LAYOUTS.items()}, 'pages': own}

    @staticmethod
    def _widget(word: str) -> str:
        return "" if word.lower() == 'empty' else word.lower()

    def _page_add(self, name, layout='large-two', *widgets):
        layout, widgets = layout.lower(), [self._widget(w) for w in widgets]
        name = self._book.check_new(name, layout, widgets)
        return self._change(f"{name} is a new page", lambda: self._book.add(name, layout, widgets))

    def _page_put(self, page, place, widget):
        own, widget = self._book.ask_own(page), self._widget(widget)
        if not place.isdecimal():
            raise Refused("Give the place as a number, counted from 1.")
        shown = WIDGETS.get(widget, widget or "Nothing")
        return self._change(f"{shown} is in place {place} of {own.name}", lambda: self._book.put(own.id, int(place), widget))

    def _page_layout(self, page, layout):
        own, layout = self._book.ask_own(page), layout.lower()
        shown = LAYOUTS[layout].name.lower() if layout in LAYOUTS else layout
        return self._change(f"{own.name} has the layout {shown}", lambda: self._book.set_layout(own.id, layout))

    def _page_name(self, page, name):
        own = self._book.ask_own(page)
        return self._change(f"{own.name} is now called {' '.join(name.split())}", lambda: self._book.rename(own.id, name))

    def _page_remove(self, page):
        own = self._book.ask_own(page)
        return self._change(f"{own.name} is deleted", lambda: self._book.remove(own.id))

    # -- pages from a description ---------------------------------------------------------
    def _data(self) -> dict:
        self._state()           # Refused while it is still starting
        return self._app.last_data or {}

    def _view(self, page: str):
        page = self._book.pages[self._book.ask(page)]
        if not page.blocks:
            raise Refused(f"{page.name} isn't a view. “widgets” has the other pages of your own.")
        return page

    def _view_blocks(self):
        there = offered(self._data())
        return rules(self._data()), {'readings': {kind: {'about': about, 'names': names} for kind, (about, names) in there.items()},
                                     'widgets': WIDGETS, 'buttons': list(BUTTONS)}

    def _view_check(self, text):
        view, note = check(text, self._data(), self.button_problem), ""
        try:
            self._book.check_view(view.name, view.group)
            self._check_commands(view.blocks)
        except Refused as e:
            note = f"\nAs a new page it can't be made yet: {e}"
        return f"This fits:\n{sketch(view)}{note}", None

    def _view_make(self, text):
        view, book = check(text, self._data(), self.button_problem), self._book
        blocks, name = kept(text, self._data(), self.button_problem), book.check_view(view.name, view.group)
        group = book.find_group(view.group) if view.group else None
        under = f" under {group.name if group else ' '.join(view.group.split())}" if view.group else ""
        self._check_commands(view.blocks)
        text, data = self._change(f"{name} is a new page{under}", lambda: book.add_view(name, blocks, view.group))
        self._app.show_page(book.own[-1].id)
        return text + self._waits(book.own[-1].id), data

    def _view_change(self, page, text):
        own, book = self._book.ask_own(page), self._book
        view, blocks = check(text, self._data(), self.button_problem), kept(text, self._data(), self.button_problem)
        self._check_commands(view.blocks, own.id)
        text, data = self._change(f"{own.name} is changed", lambda: book.set_view(own.id, view.name, blocks, view.group))
        self._app.show_page(own.id)
        return text + self._waits(own.id), data

    def _check_commands(self, blocks, instead_of: str = ""):
        """All views together have a limit, as the commands run one after the other."""
        there = {ask for page in self._book.own if page.blocks and page.id != instead_of for ask in asks(read_view(page.blocks))}
        self._check_room(asks(blocks), there | {o.ask for o in self._app.standing_orders() if o.ask})

    @staticmethod
    def _check_room(new: list[Ask], there: set[Ask]):
        if new and len({*there, *new}) > MOST_COMMANDS:
            raise Refused(f"All views and orders together have room for {MOST_COMMANDS} commands, and {len(there)} are there already.")

    def _pending(self, page: str) -> list[Ask]:
        return [ask for ask in asks(read_view(self._view(page).blocks)) if not self._app.approvals.allowed(ask)]

    def _waits(self, page: str) -> str:
        """On a line of its own, for whoever made the page."""
        waiting = self._pending(page)
        many = f"{len(waiting)} commands wait" if len(waiting) > 1 else "1 command waits"
        return f"\n{many} for a person's yes: view allow {page} {mark(waiting)}" if waiting else ""

    def _waiting(self, page: str, of: str) -> list[Ask]:
        """The commands without a yes, when this is their mark."""
        page, waiting = self._view(page), self._pending(page)
        if not waiting:
            raise Refused(f"Nothing on {page.name} waits for a yes.")
        if mark(waiting) != of:
            listed = "\n".join(f"  {ask.command}\n    {explain(ask)}" for ask in waiting)
            raise Refused(f"That isn't what waits on {page.name}, or it has changed since. Now it is:\n{listed}\n"
                          f"If that is fine: view allow {page.id} {mark(waiting)}")
        return waiting

    def _view_allow(self, page, of):
        waiting = self._waiting(page, of)
        self._app.approvals.allow(*waiting)
        return f"{'It runs' if len(waiting) == 1 else 'They run'} from now on. {self._view(page).name} shows the result in a moment", None

    def _view_forbid(self, page):
        page = self._view(page)
        self._app.approvals.forbid(*asks(read_view(page.blocks)))
        return f"No command on {page.name} runs any more", None

    def _view_show(self, page):
        page = self._view(page)
        group = self._book.group_of(page.id)
        view = {'name': page.name, **({'group': group.name} if group else {}), 'blocks': json.loads(page.blocks)}
        return json.dumps(view, indent=2, ensure_ascii=False), view

    def _view_values(self, page):
        found = self._app.view_values(self._view(page).id) if self._data() else []

        def words(value):
            return ", ".join(f"{k} {v}" for k, v in value.items()) if isinstance(value, dict) else value
        return "\n".join(f"{f['title']}: {words(f['value']) if 'value' in f else 'a button'}" for f in found), found

    # -- standing orders ---------------------------------------------------------------------------
    def _orders(self) -> list[dict]:
        kept = self._config.get_nested('assistant', 'orders')
        return list(kept) if isinstance(kept, list) else []

    def _order(self, number: str) -> orders.Order:
        found = next((o for o in self._app.standing_orders() if str(o.id) == number.strip()), None)
        if not found:
            raise Refused(f"There is no order {number[:10]}. “order list” has them.")
        return found

    def _keep_orders(self, what: str, entries: list):
        return self._change(what, lambda: self._config.set_nested('assistant', 'orders', value=entries))

    def _checked_order(self, text: str, instead_of: int = 0) -> dict:
        entry, others = orders.check(text, self._data()), [o for o in self._app.standing_orders() if o.id != instead_of]
        if any(o.name.casefold() == entry['name'].casefold() for o in others):
            raise Refused(f"There is an order “{entry['name']}” already.")
        on_views = {a for page in self._book.own if page.blocks for a in asks(read_view(page.blocks))}
        self._check_room(orders.asks(orders.read([{'id': 1, **entry}])), on_views | {o.ask for o in others if o.ask})
        return entry

    def _order_rules(self):
        return orders.rules(self._data()), None

    def _order_list(self):
        data, rows, lines = self._data(), [], []
        kept = {n: e for n, e in zip(orders.numbers(self._orders()), self._orders(), strict=True) if isinstance(e, dict)}
        for o in self._app.standing_orders():
            secret, off = self._app.is_secret(o), self._app.orders.off(o.id)
            if o.wrong or o.paused or orders.waits(o, data):
                now, state = "", "broken" if o.wrong else "paused" if o.paused else "waits for a person's yes"
            elif secret:
                now, state = PRIVATE, "watching"
            else:
                now = orders.shown(o, data)
                state = f"went off {time.strftime('%d %b %H:%M', time.localtime(off))}" if off else "can't be checked" if self._app.orders.blind(o.id) else "watching"
            describe = {k: v for k, v in kept.get(o.id, {}).items() if k not in ('id', 'paused')}
            rows.append({'number': o.id, 'name': o.name, 'rule': orders.words(o), 'now': now, 'state': state, 'describe': describe})
            lines.append(f"{o.id:>2}  {o.name}\n    {orders.words(o)}. {state[0].upper()}{state[1:]}" + (f", now {now}" if now else ""))
        return "\n".join(lines) or "There are no orders. “order rules” tells how to give one.", rows

    def _order_add(self, text):
        entry, there = self._checked_order(text), self._app.standing_orders()
        if len(there) >= orders.MOST_ORDERS:
            raise Refused(f"There is room for {orders.MOST_ORDERS} orders. Remove one first.")
        number = self._new_number()
        self._app.attention.welcome(f"order:{number}")
        what, data = self._keep_orders(f"I keep an eye on it: {entry['name']}", [*self._orders(), {'id': number, **entry}])
        return f"{what}\n{orders.words(self._order(str(number)))}{self._order_waits(number)}", data

    def _order_change(self, number, text):
        old = self._order(number)
        new = old.id if old.id > 0 else self._new_number()
        entry = {'id': new, **self._checked_order(text, old.id), **({'paused': True} if old.paused else {})}
        if orders.read([entry])[0].print != old.print:
            self._app.attention.welcome(f"order:{new}")
        what, data = self._keep_orders(f"The order is changed: {entry['name']}", self._instead(old.id, entry))
        return f"{what}\n{orders.words(self._order(str(new)))}{self._order_waits(new)}", data

    def _new_number(self) -> int:
        return max([0, *orders.numbers(self._orders())]) + 1

    def _instead(self, number: int, entry: dict | None) -> list:
        """The list with another one in its place, or without it."""
        return [entry if n == number else e for n, e in zip(orders.numbers(self._orders()), self._orders(), strict=True) if entry or n != number]

    def _order_pause(self, number, quiet='on'):
        return self._switch_order(number, 'paused', switch(quiet), "Paused", "Watching again")

    def _order_loud(self, number, loud='on'):
        return self._switch_order(number, 'loud', switch(loud), "Said aloud when it goes off", "Quiet when it goes off")

    def _switch_order(self, number: str, key: str, on: bool, yes: str, no: str):
        """Without checking the rule again: what it is about may be gone for a while."""
        old = self._order(number)
        if old.wrong:
            raise Refused(f"{old.wrong} Change it or remove it.")
        entry = self._orders()[orders.numbers(self._orders()).index(old.id)]
        return self._keep_orders(f"{yes if on else no}: {old.name}", self._instead(old.id, {**entry, key: on}))

    def _order_remove(self, number):
        old = self._order(number)
        return self._keep_orders(f"I no longer keep an eye on it: {old.name}", self._instead(old.id, None))

    def _order_waits(self, number: int) -> str:
        """On a line of its own, for whoever gave the order."""
        ask = self._order(str(number)).ask
        return "" if not ask or self._app.approvals.allowed(ask) else f"\nIts command waits for a person's yes: order allow {number} {mark([ask])}"

    def _order_waiting(self, number: str, of: str) -> list[Ask]:
        """Its command, when that has no yes and this is its mark."""
        order = self._order(number)
        if not order.ask or self._app.approvals.allowed(order.ask):
            raise Refused(f"Nothing in “{order.name}” waits for a yes.")
        if mark([order.ask]) != of:
            raise Refused(f"That isn't what waits, or it has changed since. Now it is:\n  {order.ask.command}\n    {explain(order.ask)}\n"
                          f"If that is fine: order allow {order.id} {mark([order.ask])}")
        return [order.ask]

    def _order_allow(self, number, of):
        self._app.approvals.allow(*self._order_waiting(number, of))
        return "It runs from now on", None

    def button_problem(self, words) -> str | None:
        """Why a button on a view can't do this; None when it can. What is off now, such as a TV, may be on later."""
        try:
            if not isinstance(words, list) or not words or not all(isinstance(w, str) for w in words):
                raise Refused("A button takes a command as a list of words.")
            command, rest = self.find(words)
            name = next(n for n, c in self.table.items() if c is command)
            if name not in BUTTONS:
                raise Refused(f"A button can't do “{name}”. It can do {', '.join(BUTTONS)}.")
            least, most = self._counts(command)
            if len(rest) < least or most is not None and len(rest) > most:
                raise Refused(f"Use it like this: {command.usage}")
            if name == 'page open':
                if not sheet_of(rest[0]):
                    self._book.ask(rest[0])
            elif name == 'timer' and rest[0].lower() not in ('add', 'pause', 'resume', 'stop'):
                self._timer_seconds(rest[0])
            elif name == 'remote' and rest[1] not in REMOTE_ACTIONS:
                raise Refused(f"Choose from {', '.join(REMOTE_ACTIONS)}.")
            elif name == 'container':
                self._container_id(rest[0], " ".join(rest[1:]))
            elif name == 'service':
                self._watched(*rest)
        except Refused as e:
            return str(e)
        return None

    def question(self, words: list[str]) -> tuple[str, str, str] | None:
        """What to ask a person before a button does this, in full, and the word to agree with; None when it needs no question."""
        command, rest = self.find(words)
        if command.level != 'act':
            return None
        if command.run == self._cleanup:
            return "Clean up Docker?", "The button removes image layers and build files that Docker no longer uses.", "Clean up"
        kind = 'container' if command.run == self._container else 'service'
        name, action = ' '.join(rest[1:]), rest[0].capitalize()
        # The title is one line, so the text under it has the whole name, with places to break it
        said = {'Start': "starts", 'Stop': "stops", 'Restart': "restarts"}[action]
        return f"{action} the {kind} {name}?", f"The button {said} {breakable(name)}.", action

    # -- settings -----------------------------------------------------------------------
    def _get(self, key=None):
        if key:
            value = value_of(self._config, key)
            return "\n".join(value) if option(key).line else value_text(value), value
        values = {k: value_of(self._config, k) for k in OPTIONS}
        lines = [f"{k:<34}{f'{len(v)} lines' if OPTIONS[k].line else value_text(v) or '–':<34}{OPTIONS[k].about}, {OPTIONS[k].limits}"
                 for k, v in values.items()]
        return "\n".join(lines), {k: {'value': v, 'about': OPTIONS[k].about, 'limits': OPTIONS[k].limits}
                                  for k, v in values.items()}

    def _set(self, key, *words):
        value = option(key).read(list(words))
        shown = f"{len(value)} lines" if option(key).line else value_text(value)
        return self._change(f"{key} is {shown}", lambda: self._config.set_nested(*key.split("."), value=value))

    def _reset(self, key):
        usual = option(key).usual
        section, name = key.split(".")
        # A list isn't written down, so the standard one can improve with the dashboard
        return self._change(f"{key} is back to the standard" + ("" if isinstance(usual, list) else f": {value_text(usual)}"),
                            lambda: self._config.put_back(section, name, None if isinstance(usual, list) else usual))

    # -- doing ---------------------------------------------------------------------------
    def _dark(self):
        self._app.darken()
        return "The screen is dark until someone touches it", None

    def _timer(self, what, time=None):
        desk, what = self._app.desk, what.lower()
        if time is not None and what != 'add' or what == 'add' and time is None:
            raise Refused("Use it like this: nucdash timer 5m, or nucdash timer add 2m")
        if what in ('pause', 'resume', 'stop'):
            {'pause': desk.pause, 'resume': desk.resume, 'stop': desk.stop_timer}[what]()
            return {'pause': "The timer waits", 'resume': "The timer runs again", 'stop': "The timer is off"}[what], None
        seconds = self._timer_seconds(time or what)
        (desk.add_time if time else desk.run_timer)(seconds)
        return f"The timer has {time_text(round(desk.left))} to go", desk.snapshot()['timer']

    @staticmethod
    def _timer_seconds(text: str) -> int:
        """Minutes when it is just a number; "1h30m" also counts."""
        text = text.lower()
        parts = re.findall(r"[0-9]{1,6}[a-z]*", text)
        if not parts or "".join(parts) != text:
            raise Refused(f"“{text}” is not a time. Use something like 30s, 5m or 1h.")
        return int(text) * 60 if text.isdecimal() else sum(parse_time(p) for p in parts)

    def _note(self, *words):
        desk, text = self._app.desk, " ".join(words)
        text, before = "" if text.lower() == 'empty' else text, desk.note
        desk.write(text)
        if desk.note == before:
            return "Nothing to change on the note", None

        def back():
            if desk.note != text.strip():
                raise Refused("Not undone, because the note was changed again since.")
            desk.write(before)
        what = "The note is written" if text else "The note is empty"
        return self._did(what, back)

    def _did(self, what: str, back, asks: bool = False) -> tuple[str, None]:
        """Remember how to take this back. It isn't in the config."""
        self._changes += 1
        self._undo.append(Undo(self._changes, what, {}, back, asks))
        return what, None

    # -- reminders and what the assistant knows ------------------------------------------------
    def _remind(self, *words):
        now, reminders = time.time(), self._app.reminders
        at, every, text = read_when(list(words), now)
        new = reminders.add(" ".join(text), at, every)
        return self._did(f"I will remind you {when_words(at, now, every)}: {new['text']}", lambda: reminders.remove(new['id']))

    def _reminders(self):
        now, found = time.time(), self._app.reminders.all()
        rows = [{'id': r['id'], 'text': r['text'], 'when': when_words(r['at'], now, r['every']), 'due': r['due']} for r in found]
        lines = [f"{r['id']:>3}  {'now, ' if r['due'] else ''}{r['when']}  {r['text']}" for r in rows]
        return "\n".join(lines) or "There are no reminders. " + USE, rows

    def _reminder(self, action, number, time=None):
        reminders = self._app.reminders
        before = next((r for r in reminders.all() if str(r['id']) == number), None)
        if action not in ('done', 'later', 'remove') or (action == 'later') != (time is not None):
            raise Refused("Use it like this: nucdash reminder done 3, or nucdash reminder later 3 1h")
        if not before:
            raise Refused(f"There is no reminder {number}. “nucdash reminders” lists them.")
        if action == 'later':
            reminders.later(number, self._timer_seconds(time))
        else:
            (reminders.done if action == 'done' else reminders.remove)(number)
        said = {'done': "Done", 'later': f"Later, in {time_text(self._timer_seconds(time)) if time else ''}", 'remove': "Removed"}[action]
        return self._did(f"{said}: {before['text']}", lambda: reminders.put_back(before))

    def _memory(self):
        lines = self._app.memory.all()
        return "\n".join(f"{i:>3}  {line}" for i, line in enumerate(lines, 1)) or "Nothing was asked to be remembered.", lines

    def _remember(self, *words):
        memory = self._app.memory
        before, text = memory.all(), " ".join(words)
        memory.add(text)
        return self._did(f"I will remember: {text}", lambda: memory.keep(before))

    def _forget(self, number):
        memory = self._app.memory
        before = memory.all()
        gone = memory.forget(int(number) if number.isdecimal() else 0)
        return self._did(f"Forgotten: {gone}", lambda: memory.keep(before))

    def _remarks(self):
        attention = self._app.attention
        # An agent may be asking, and those from the calendar aren't always for it
        rows = [{'kind': r.key, 'text': r.text, 'why': f"{r.why} {r.cause}".strip()} for r in attention.all() if not r.private and not r.secret]
        lines = [f"{r['kind']}: {r['text']}. {r['why']}" for r in rows] or ["There is nothing to point out."]
        if attention.muted:
            lines.append(f"Quiet about: {', '.join(attention.muted)}")
        return "\n".join(lines), {'remarks': rows, 'muted': attention.muted}

    def _private(self, key: str) -> bool:
        """About an order that an agent may not know of."""
        return any(f"order:{o.id}" == key and self._app.is_secret(o) for o in self._app.standing_orders())

    @staticmethod
    def _moment(words: tuple[str, ...]) -> tuple[tuple[str, ...], float | None]:
        """A time at the end, with maybe a day before it, taken off."""
        if len(words) < 2 or not re.fullmatch(r"\d{1,2}:\d{2}", words[-1]):
            return words, None
        rest, now, day = words[:-1], datetime.now(), None
        if len(rest) > 1 and rest[-1].lower() in ('today', 'yesterday'):
            day, rest = now.date() - timedelta(days=rest[-1].lower() == 'yesterday'), rest[:-1]
        try:
            if len(rest) > 1 and re.fullmatch(r"\d{4}-\d\d-\d\d", rest[-1]):
                day, rest = date.fromisoformat(rest[-1]), rest[:-1]
            at = datetime.combine(day or now.date(), datetime.strptime(words[-1], "%H:%M").time())
        except ValueError:
            raise Refused("That is no time. Give it like this: 15:00, yesterday 15:00 or 2027-01-31 15:00.") from None
        if not day and at > now:
            at -= timedelta(days=1)
        if at > now or now - at > timedelta(days=3):
            raise Refused("Choose a moment in the last three days: programs are kept no longer.")
        return rest, at.timestamp()

    def _why(self):
        found = [f for f in self._app.assistant.finder.found() if not self._private(f.key)]
        rows = [{'about': f.key, 'at': f.at, 'busy': f.busy, 'cause': f.cause, 'sure': f.sure} for f in found]
        lines = [f"{f.key}{self._when(f)}: " + ("looking into it" if f.busy else f"{'likely' if f.sure else 'not clear'}: {f.cause}" if f.cause else "no cause found")
                 for f in found]
        return "\n".join([*(lines or ["Nobody looked for a cause lately."]), self._askable()]), {'found': rows}

    @staticmethod
    def _when(found) -> str:
        """Only for a look at the past."""
        return f" on {time.strftime('%d %b at %H:%M', time.localtime(found.at))}" if (found.done_at or time.time()) - found.at > SAME_S else ""

    def _askable(self) -> str:
        data = self._data()
        names = ['cpu', 'ram', 'temp', *(f"disk:{d['mountpoint']}" for d in data.get('disk_detailed') or []),
                 *(f"order:{o.id}" for o in self._app.standing_orders() if not self._app.is_secret(o)), *(f"site:{s['name']}" for s in data.get('sites') or []),
                 *(f"service:{s}" for s in data.get('services') or {} if s != 'database')]
        return f"One can ask about: {', '.join(names)}, and container:<name>, memory:<name> or restarts:<name> for a container."

    def _why_about(self, words: tuple[str, ...]) -> str:
        key = " ".join(words)
        if self._private(key):
            raise Refused("That order is private, so there is nothing to tell about it.")
        return key

    def _why_facts(self, *words):
        words, at = self._moment(words)
        key = self._why_about(words)
        text = self._app.assistant.finder.facts(key, at)
        if text == "":
            raise Refused(f"There is nothing to look into under “{key[:40]}”. {self._askable()}")
        return (fenced(text), {'facts': text}) if text else ("This is being gathered. Give the same command again in a few seconds.", None)

    def _why_look(self, *words):
        key, finder = self._why_about(words), self._app.assistant.finder
        if not finder.can(key):
            raise Refused("There is no AI agent to ask, or it may not help." if not self._app.assistant.errands.possible
                          else f"There is nothing to look into under “{key[:40]}”. {self._askable()}")
        finder.look(key)
        found = finder.state(key)
        return ("Somebody is looking into it. “why” tells what came out." if found.busy else f"{'Likely' if found.sure else 'Not clear'}: {found.cause}"), None

    def _mute(self, kind, quiet='on'):
        attention, quiet, kind = self._app.attention, switch(quiet), kind.partition(":")[0].lower() + "".join(kind.partition(":")[1:])
        if kind.partition(":")[0] not in KINDS:
            raise Refused(f"There is no kind “{kind}”. Choose from {', '.join(KINDS)}.")
        if (kind in attention.muted) == quiet:
            return "That is so already", None
        attention.mute(kind, quiet)
        return self._did(f"{kind_name(kind)}: {'no longer pointed out' if quiet else 'pointed out again'}",
                         lambda: attention.mute(kind, not quiet), asks=True)

    def _briefing(self):
        self._app.light()
        QTimer.singleShot(0, self._app.assistant.open_briefing)       # The sheet returns only when it closes
        return "The briefing is on the screen", None

    def _music_there(self):
        library = self._app.library
        if not library.enabled:
            raise Refused("Your own music is off. Turn it on in Settings, Music, or with “nucdash set music.enabled on”"
                          + ("." if library.shelves else ", and give it a folder there or with “set music.folders”."))
        return library

    def _music(self):
        library = self._app.library
        text = [library.state] + [f"{name}: {path}" for name, path in library.shelves]
        return "\n".join(text), {'state': library.state, 'songs': library.count, 'enabled': library.enabled, 'folders': [n for n, _ in library.shelves]}

    def _music_find(self, *words):
        rows = self._music_there().browse(('search', " ".join(words))).rows
        if not rows:
            raise Refused(f"There is nothing like “{' '.join(words)}”.")
        return "\n".join(f"{r.name} ({r.note})" if r.note else r.name for r in rows[:30]), [{'name': r.name, 'about': r.note} for r in rows[:30]]

    def _music_play(self, *words, shuffle=False):
        library, words = self._music_there(), " ".join(words)
        name = library.match(words)[0] if words else "everything"
        count = self._app.play_music(('search', words) if words else (), 0, shuffle)
        if not count:
            raise Refused(f"There is nothing like “{words}”." if words else "There is no music yet.")
        return f"{'Shuffling' if shuffle else 'Playing'} {name}" + (f", {count:,} songs" if count > 1 else ""), None

    def _music_shuffle(self, *words):
        return self._music_play(*words, shuffle=True)

    def _music_look(self):
        self._music_there().look()
        return "Looking. “nucdash music” says how it stands.", None

    def _voice(self):
        voice = self._app.voice
        engine = voice.chosen.engine
        names = choices(engine, voice.folder)
        text = [voice.state] + ([f"Voices of {engine}: {', '.join(names)}"] if names else [])
        return "\n".join(text), {'state': voice.state, 'ready': voice.ready, 'engine': engine, 'voice': voice.chosen.voice, 'voices': names}

    def _voice_test(self):
        if not self._app.voice.ready:
            raise Refused("The voice isn't there yet. “nucdash voice install” downloads it.")
        self._app.voice.sample()
        return "Listen…", None

    def _voice_install(self):
        self._app.voice.install()
        return "Downloading. That can take some minutes; “nucdash voice” says how it stands.", None

    def _hearing(self):
        hearing = self._app.hearing
        return hearing.state, {'state': hearing.state, 'ready': hearing.ready, 'enabled': hearing.enabled}

    def _hearing_install(self):
        self._app.hearing.install()
        return "Downloading. That can take some minutes; “nucdash hearing” says how it stands.", None

    def _speedtest(self):
        self._app.run_speedtest()
        return "The speed test is running. The result comes on the Network page.", None

    def _container_id(self, action: str, name: str) -> str:
        if action not in CONTAINER_ACTIONS:
            raise Refused("Choose start, stop or restart.")
        containers = {c['name']: c['id'] for c in self._state()['containers']}
        if name not in containers:
            raise Refused(f"There is no container “{name}”. “nucdash show containers” lists them.")
        return containers[name]

    def _container(self, action, *name):
        name = " ".join(name)
        container = self._container_id(action, name)
        actions = {'start': (self._app.start_container, "Starting"), 'stop': (self._app.stop_container, "Stopping"),
                   'restart': (self._app.restart_container, "Restarting")}
        run, word = actions[action]
        run(container)
        return f"{word} {name}. The screen says when it's done.", None

    def _remote(self, device, action, *value):
        state, value = self._state()['remote'], " ".join(value)
        found = next((d for d in state['devices'] if device.lower() in (d['name'].lower(), d['id'].lower())), None)
        if not found:
            names = ", ".join(f"“{d['name']}”" for d in state['devices'])
            raise Refused(f"There is no “{device}” that is on. " + (f"There is {names}." if names else "Nothing is on now."))
        if action not in REMOTE_ACTIONS:
            raise Refused("Choose play-pause, next, previous, stop, volume or station.")
        if action == 'volume' and not (value.isascii() and value.isdigit() and int(value) <= 100):
            raise Refused("Give a volume from 0 to 100.")
        if action == 'station':
            names = {s['name'].lower(): s['name'] for s in state['stations']}
            if value.lower() not in names:
                raise Refused(f"There is no station “{value}”. Choose from {', '.join(names.values())}.")
            value = names[value.lower()]
        self._app.control_device(found['id'], action, value)
        return f"{found['name']}: {action} {value}".rstrip(), None

    def _watched(self, action: str, name: str):
        """Refused unless this is a service that may be restarted."""
        services = self._app.config.get_nested('services', 'check_list') or [s for s in self._state_services() if s != 'database']
        if action != 'restart' or name not in services:
            raise Refused(f"Use service restart with one of {', '.join(services)}.")

    def _service(self, action, name):
        self._watched(action, name)
        self._app.restart_service(name)
        return f"Restarting {name}. The screen says when it's done.", None

    def _state_services(self) -> dict:
        return (self._app.bridge.get_data() or {}).get('services') or {}

    def _backup(self):
        def done(found):
            self._app.tell(str(found) if isinstance(found, Refused) else "Made a backup", alarm=isinstance(found, Refused))
        self._app.backups.make(done)
        return f"Making a backup in {self._app.backups.folder}. The screen says when it's done.", None

    def _cleanup(self):
        self._app.clean_up_docker()
        return "Cleaning up Docker. The screen says how much it gave.", None

    def _update(self):
        self._app.start_system_update()
        return "Installing updates. The screen says when it's done.", None

    def _restart(self, what):
        if what == 'docker':
            self._app.restart_docker()
            return "Restarting Docker. The screen says when it's done.", None
        if what != 'dashboard':
            raise Refused("Choose dashboard or docker.")
        self._app.restart_soon()
        return "The dashboard restarts", None
