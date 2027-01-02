"""
Standing orders: what a person asked to keep an eye on. An agent turns the sentence into a rule once, and from then on
the dashboard judges it by itself, the same way each time.

An order compares one reading, or what an approved command says, with a limit or a word. The list is in the config. Here
it is checked, put in words and judged; Orders keeps when each went off, so nothing is said twice.
"""

import hashlib
import json
import logging
import math
import re
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass

import readings
from approved import Ask
from files import kept, write_private
from pagebook import time_text
from refusal import Refused, whole
from views import LONGEST_COMMAND, MOST_FOLDERS, first_number, read_ask

logger = logging.getLogger(__name__)

FILE = kept("orders.json")
HIDDEN = "Something you asked me to watch"        # In place of its name while the screen is locked
MOST_ORDERS, LONGEST_NAME, LONGEST_TEXT, LONGEST_SHOWN = 10, 60, 60, 60
LATEST_S, CALM_S = 86400, 300       # How long something may have to be so, and how long it is quiet at least before it is over
LOOK_S, BLIND_S, SURE_S = 30, 86400, 600        # Between two looks; without an answer before that is said, also since the start
GAP_S = 600         # So long the dashboard may be off for “for” to count on
FIELDS = ('name', 'read', 'command', 'folders', 'every', 'when', 'for', 'loud')
SIZES = {'': 1, '%': 1, '°': 1, '°c': 1, 'ms': 1, 'kb': 1e3, 'mb': 1e6, 'gb': 1e9, 'tb': 1e12, 'kb/s': 1e3, 'mb/s': 1e6, 'gb/s': 1e9}
LISTS = ('containers', 'processes', 'failed-services')     # Readings with lines: only empty or not
BROKEN = "This order doesn't work any more."


@dataclass(frozen=True)
class Order:
    """One of them, ready to judge."""

    id: int
    name: str                       # Said when it goes off
    read: str = ""                  # A reading, or
    ask: Ask | None = None          # a command
    test: str = ""                  # over, under, is or not
    limit: float = 0
    text: str = ""                  # For is and not; "" stands for empty
    hold: int = 0                   # Seconds that it has to be so
    loud: bool = False
    paused: bool = False
    wrong: str = ""                 # Why it can't be judged at all

    @property
    def print(self) -> str:
        """The same as long as the rule is."""
        rule = [self.read, self.ask and self.ask.print, self.test, self.limit, self.text, self.hold]
        return hashlib.sha256(json.dumps(rule).encode()).hexdigest()[:16]


# ------------------------------------------------------------------------------------ the rule
def amount(text: str) -> float | None:
    """A number with maybe a unit: 80, 80%, 500 GB, 2 MB/s."""
    found = re.fullmatch(r"€?\s*(-?[0-9]{1,15}(?:\.[0-9]{1,6})?)\s*(\D*)", text.strip())
    size = SIZES.get(found[2].strip().lower()) if found else None
    return float(found[1]) * size if size else None


def _when(text, read: str) -> tuple[dict, str]:
    """The test in “over 80”, and what is wrong with it. read: the reading, "" for a command."""
    way = "“when” is “over 80”, “under 500 GB”, “is running”, “is not running”, “is empty” or “is not empty”."
    found = re.fullmatch(r"(over|under|is not|is)\s+(.+)", " ".join(text.split()), re.IGNORECASE) if isinstance(text, str) else None
    if not found or len(text) > LONGEST_TEXT or not whole(text):
        return {}, way
    test, rest = found[1].lower(), found[2]
    kind = readings.split(read)[0]
    if test in ('over', 'under'):
        number = amount(rest)
        if number is None or not math.isfinite(number):
            return {}, f"“{test}” needs a number, such as 80, 80% or 500 GB."
        if kind and kind not in readings.NUMBERS:
            return {}, f"“{read[:40]}” has no number, so it takes “is” and “is not” in place of “over” and “under”."
        return {'test': test, 'limit': number}, ""
    wanted = "" if rest.lower() == 'empty' else rest
    if kind in LISTS and wanted:
        return {}, f"“{kind}” is a list, so it only takes “is empty” and “is not empty”."
    if kind in readings.NUMBERS and kind != 'ping':
        return {}, f"“{read[:40]}” is a number, so it takes “over” and “under”."
    return {'test': 'not' if test == 'is not' else 'is', 'text': wanted}, ""


def _hold(text) -> int | None:
    found = re.fullmatch(r"0|([0-9]{1,4})([mh])", text) if isinstance(text, str) else None
    seconds = int(found[1]) * (60 if found[2] == 'm' else 3600) if found and found[1] else 0
    return seconds if found and seconds <= LATEST_S else None


def _order(entry: dict, reads: Callable[[object], str | None]) -> tuple[dict, list[str]]:
    """The parts of an Order, and everything that is wrong. reads: what is wrong with a reading."""
    found, problems = {}, []
    name = entry.get('name')
    if isinstance(name, str) and 0 < len(name.strip()) <= LONGEST_NAME and whole(name) and name.strip().isprintable():
        found['name'] = name.strip()
    else:
        problems.append(f"“name” is what I say when it goes off, in at most {LONGEST_NAME} characters.")
    if ('read' in entry) == ('command' in entry):
        problems.append("Give one of “read” and “command”.")
    elif 'command' in entry:
        found['ask'], wrong = read_ask(entry)
        problems += wrong
    else:
        wrong = "Who logged in is private, so it can't be watched." if entry['read'] == 'logins' else reads(entry['read'])
        problems += [wrong] if wrong else [f"“{k}” only goes with a “command”." for k in ('every', 'folders') if k in entry]
        found['read'] = "" if wrong else entry['read']
    test, wrong = _when(entry.get('when'), found.get('read', ""))
    found.update(test)
    problems += [wrong] if wrong else []
    found['hold'] = _hold(entry.get('for', "0" if 'command' in entry else "5m"))
    if found['hold'] is None:
        problems.append("“for” is how long it has to be so: “0”, or a time from “1m” to “24h”.")
    found['loud'] = entry.get('loud', False)
    if not isinstance(found['loud'], bool):
        problems.append("“loud” is true or false.")
    return found, problems


def check(text: str, data: dict) -> dict:
    """An order as the config keeps it, without a number. Refused with every problem on a line of its own."""
    try:
        entry = json.loads(text)
    except (ValueError, TypeError, RecursionError):
        entry = None
    if not isinstance(entry, dict):
        raise Refused("An order is one JSON object. “order rules” has an example.")
    problems = [f"“{str(k)[:30]}” means nothing here. An order has {', '.join(FIELDS)}." for k in entry if k not in FIELDS]
    found, wrong = _order(entry, lambda r: readings.problem(r, data))
    problems += wrong
    if 'command' in entry and data.get('no_commands') != "":
        problems.append(data.get('no_commands') or "Whether commands can run here isn't known yet. Try again in a moment.")
    if problems:
        raise Refused("\n".join(problems))
    source = {'command': entry['command'], 'folders': list(found['ask'].folders), 'every': entry.get('every', "10m")} if found.get('ask') else {'read': entry['read']}
    return {'name': found['name'], **source, 'when': " ".join(entry['when'].split()), 'for': entry.get('for', "0" if 'command' in entry else "5m"), 'loud': found['loud']}


def numbers(entries) -> list[int]:
    """The number of each in the config. One without a good number gets one below zero, by its place, so it can be removed."""
    found, taken = [], set()
    for entry in entries if isinstance(entries, list) else ():
        number = entry.get('id') if isinstance(entry, dict) else None
        if type(number) is not int or number <= 0 or number in taken:
            number = min(taken | {0}) - 1
        taken.add(number)
        found.append(number)
    return found


def read(entries) -> list[Order]:
    """The ones in the config. One that makes no sense any more says so; it never raises."""
    def known(reading):
        right = isinstance(reading, str) and len(reading) <= readings.LONGEST and readings.split(reading)[0] in readings.KINDS
        return None if right else BROKEN

    orders = []
    for number, entry in list(zip(numbers(entries), entries if isinstance(entries, list) else (), strict=True))[:MOST_ORDERS]:
        entry = entry if isinstance(entry, dict) else {}
        found, problems = _order(entry, known)
        if problems or number < 0:
            orders.append(Order(number, found.get('name', "An order"), wrong=BROKEN))
        else:
            orders.append(Order(number, paused=entry.get('paused') is True, **found))
    return orders


def asks(orders: Iterable[Order]) -> list[Ask]:
    """The commands of those that are watched."""
    return list(dict.fromkeys(o.ask for o in orders if o.ask and not o.paused))


def wanted(orders: Iterable[Order]) -> set[str]:
    """What they need from a program."""
    return {o.read for o in orders if o.read and not o.paused and readings.KINDS[readings.split(o.read)[0]].probed}


# ------------------------------------------------------------------------------------ now
def _value(order: Order, data: dict) -> readings.Value:
    if order.wrong:
        return readings.Value(state='failed', text=order.wrong)
    if order.read:
        return readings.value(order.read, data)
    if data.get('no_commands'):
        return readings.Value(state='failed', text=data['no_commands'])
    return (data.get('outputs') or {}).get(order.ask, readings.WAITING)


def waits(order: Order, data: dict) -> bool:
    """Whether its command has no yes."""
    return bool(order.ask) and _value(order, data).state == 'asks'


def judge(order: Order, data: dict) -> bool | None:
    """Whether it is so now. None when that can't be told: what it is about is gone, or there is no answer."""
    found = _value(order, data)
    if found.state != 'ok':
        return None
    if order.test in ('over', 'under'):
        number = found.number
        if order.ask:
            said = first_number(found.lines)
            number = float(said) if said else None
        if number is None:
            return None
        return number > order.limit if order.test == 'over' else number < order.limit
    now = (found.text or next(iter(found.lines), "")).strip()
    return (now.casefold() == order.text.casefold()) == (order.test == 'is')


def shown(order: Order, data: dict) -> str:
    """What it is now, for a person."""
    found = _value(order, data)
    if found.state in ('waiting', 'asks'):
        return "no figures yet" if found.state == 'waiting' else "Waiting for your yes"
    return (found.text or next(iter(found.lines), "") or ("nothing" if found.state == 'ok' else "no answer"))[:LONGEST_SHOWN]


def _rule(order: Order) -> str:
    kind = readings.split(order.read)[0]
    if order.test in ('over', 'under'):
        rule = f"{order.test} {readings.KINDS[kind].show(order.limit) if kind else f'{order.limit:.15g}'}"
    else:
        rule = ("not " if order.test == 'not' else "") + (f"“{order.text}”" if order.text else "empty")
    return rule + (f" for {time_text(order.hold)}" if order.hold else "")


def words(order: Order) -> str:
    """The rule in words."""
    if order.wrong:
        return order.wrong
    about = readings.label(order.read) if order.read else "A command"
    return f"{about}: {_rule(order)}" + (f", every {time_text(order.ask.every)}" if order.ask else "") + (", aloud" if order.loud else "")


def reason(order: Order, data: dict) -> str:
    """Why it went off, for under its name."""
    rule = _rule(order) if order.ask else f"{readings.label(order.read)}: {_rule(order)}"
    return f"{rule[:1].upper()}{rule[1:]}. Now {shown(order, data)}."


def rules(data: dict) -> str:
    """How to write an order on this machine, for an agent and for people."""
    there = {k: v for k, v in readings.offered(data).items() if k != 'logins'}
    busy = {'name': "The processor is very busy", 'read': "cpu", 'when': "over 90", 'for': "10m"}
    backup = {'name': "No new backup in two days", 'command': "find /mnt/nas/Backups -type f -mtime -2 | wc -l", 'folders': ["/mnt/nas/Backups"],
              'every': "1h", 'when': "under 1", 'loud': True}
    missing = data.get('no_commands')
    return "\n".join([
        "An order is a rule that the dashboard checks by itself from then on. Give “order add” one JSON object:", f"  {json.dumps(busy)}", f"  {json.dumps(backup)}",
        f"  name   what the dashboard says when it goes off, as a short sentence of at most {LONGEST_NAME} characters",
        "  read   a reading, from the list below",
        "  when   “over 80”, “under 500 GB”, “is running”, “is not running”, “is empty” or “is not empty”. Capitals don't matter",
        "  for    how long it has to be so: 0, or 1m to 24h. 5m when you leave it out, and 0 with a command",
        "  loud   true: also a message on the screen, aloud and on the dark screen. Only when the person asks for that",
        *([f"  command, folders, every   in place of read: one line for /bin/sh of at most {LONGEST_COMMAND} plain characters, at most {MOST_FOLDERS} folders it may "
           "read, and a time from 1m to 24h. “over” and “under” take the first number of the output, “is” its first line. End with 0 when there is nothing to find. "
           "“view blocks” tells what the closed box has. It waits for a person's yes, and what it says stays private for you"]
          if missing == "" else [f"  A command can't run here: {missing}" if missing else "  Whether commands can run here isn't known yet"]),
        f"At most {MOST_ORDERS} orders. Use a reading when there is one. The readings:",
        *(f"  {kind}{f' <{readings.KINDS[kind].thing}>' if names else ''}  {about}{': ' + ', '.join(names) if names else ''}"
          + ("  (a number)" if kind in readings.NUMBERS else "  (a list: empty or not)" if kind in LISTS else "") for kind, (about, names) in there.items())])


# ------------------------------------------------------------------------------------ watching
class Orders:
    """Remembers what went off, over a restart too. Not what a command said."""

    def __init__(self, path: str | None = None, clock: Callable[[], float] = time.time):
        self._path, self._clock = path or FILE, clock
        self._kept: dict[str, dict] = {}            # By number: the rule's print, since when it is off, and since when it can't be told
        self._turning: dict[int, float] = {}        # Since when it is the other way round
        self._unseen: dict[int, float] = {}         # Since when it can't be told, as far as this run knows
        self._before: dict[int, tuple[float, float]] = {}     # The same from before a restart, with when the dashboard stopped
        self._last, self._looked = None, -math.inf
        try:
            with open(self._path) as f:
                found = json.load(f)
            self._kept = {str(k): {'print': str(v['print']), 'off': self._time(v['off']), 'blind': self._time(v['blind'])} for k, v in found.items()}
            self._before = {int(k): (self._time(v['turning']), self._time(v['left'])) for k, v in found.items() if v.get('turning') and v.get('left')}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError, KeyError, TypeError) as e:
            logger.error(f"Could not read which orders went off: {type(e).__name__}")

    @staticmethod
    def _time(value) -> float | None:
        return None if value is None else float(value)

    def close(self):
        """The dashboard ends. What was on its way counts on when it is back soon."""
        now = self._clock()
        on_its_way = {**self._before, **{n: (since, now) for n, since in self._turning.items()}}
        self._keep({k: {**v, 'turning': on_its_way[int(k)][0], 'left': on_its_way[int(k)][1]} if int(k) in on_its_way else v
                    for k, v in self._kept.items()})

    def off(self, number: int) -> float | None:
        """Since when it is so."""
        return self._kept.get(str(number), {}).get('off')

    def blind(self, number: int) -> bool:
        """Whether it can't be told for a day already."""
        now, since = self._clock(), self._kept.get(str(number), {}).get('blind')
        return since is not None and now - since >= BLIND_S and now - self._unseen.get(number, now) >= SURE_S

    def look(self, orders: list[Order], data: dict) -> list[Order]:
        """Judge them all. Gives the ones that went off just now."""
        now = self._clock()
        if orders == self._last and 0 <= now - self._looked < LOOK_S:
            return []
        self._last, self._looked = list(orders), now
        kept, went = {}, []
        for order in orders:
            if order.wrong or order.paused:
                self._forget(order.id)
                continue
            state = self._kept.get(str(order.id))
            if not state or state['print'] != order.print:
                state = {'print': order.print, 'off': None, 'blind': None}
                self._forget(order.id)
            kept[str(order.id)] = state = dict(state)
            if self._judge(order, state, data, now):
                went.append(order)
        self._keep(kept)
        return went

    def _forget(self, number: int):
        for known in (self._turning, self._unseen, self._before):
            known.pop(number, None)

    def _judge(self, order: Order, state: dict, data: dict, now: float) -> bool:
        so = judge(order, data)
        if so is None:
            self._turning.pop(order.id, None)
            if waits(order, data):
                state['off'] = state['blind'] = None        # Nobody looks any more
                self._unseen.pop(order.id, None)
            else:
                state['blind'] = now if state['blind'] is None else state['blind']
                self._unseen.setdefault(order.id, now)
            return False
        state['blind'] = None
        self._unseen.pop(order.id, None)
        since, left = self._before.pop(order.id, (now, now))
        if so == (state['off'] is not None):        # As it was
            self._turning.pop(order.id, None)
            return False
        since = self._turning.setdefault(order.id, since if since <= left <= now <= left + GAP_S else now)
        if now - since < (order.hold if so else max(order.hold, CALM_S)):
            return False
        del self._turning[order.id]
        state['off'] = now if so else None
        return so

    def _keep(self, kept: dict):
        if kept == self._kept:
            return
        self._kept = kept
        try:
            write_private(self._path, kept)
        except OSError as e:
            logger.error(f"Could not keep which orders went off: {type(e).__name__}")
