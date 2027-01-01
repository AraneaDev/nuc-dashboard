"""
Why something goes wrong: what the dashboard gathers about it, how an agent is asked, and what its answer may be.

Per kind of problem the most telling things go in a file. The rest stands in a numbered list, out of which the agent may
pick a few. It answers with numbers and words from our lists, so it can't name anything to fetch or to do by itself.
"""

import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import folders
from context import fenced
from orders import Order, reason
from readings import split
from ui.board.home import figure_values
from ui.board.status import SERVICE_NAMES
from ui.board.wording import fmt_bytes, fmt_duration, fmt_rate, real_disks

logger = logging.getLogger(__name__)

LONGEST_ITEM, LONGEST_LOG, LONGEST_FILE, LONGEST_CAUSE = 3000, 6000, 16000, 300        # Characters
MOST_ITEMS, MOST_PICKED, MOST_LINES = 30, 3, 15
LOG_LINES = 60
LONGEST_LINE = 500      # Strangers can have a web server write lines without end, and those take a search for passwords minutes
DAY = 86400
UNREAD = "(could not be read)"
FIGURES = {'cpu': "The processor was very busy", 'ram': "The memory was nearly full", 'temp': "The processor was running hot"}


@dataclass(frozen=True)
class Item:
    """One thing to look at. get takes a moment: never on the screen's thread."""

    title: str
    get: Callable[[], str]
    log: bool = False       # Its end matters most


@dataclass
class World:
    """Where everything comes from, as it was when the look began."""

    data: dict                                  # A snapshot of the DataWorker
    db: Any
    docker: Any
    net: Any
    limits: dict                                # The config section 'alerts'
    orders: list[Order]
    secret: Callable[[Order], bool]             # Whether an agent may not know how an order stands


@dataclass
class Case:
    """A problem, with what may explain it."""

    key: str
    problem: str
    facts: str = ""
    first: list[Item] = field(default_factory=list)
    more: list[Item] = field(default_factory=list)
    choices: dict[str, tuple[tuple[str, ...], str, str]] = field(default_factory=dict)    # Word -> the command, what it does, the button


@dataclass(frozen=True)
class Answer:
    """What an agent made of it: a cause, or the numbers of what else it wants to see."""

    cause: str = ""
    sure: bool = False
    choice: str = ""
    more: tuple[int, ...] = ()


# ------------------------------------------------------------------------------------ things to look at
def _clock(at: float) -> str:
    then = datetime.fromtimestamp(at)
    return f"{then:%H:%M}" if then.date() == datetime.now().date() else f"{then:%a %H:%M}"


def _programs(db, at: float, by: int = 1) -> str:
    """by: 1 for the processor first, 2 for the memory."""
    found = sorted(db.busiest(at), key=lambda p: -p[by])[:MOST_LINES]
    return "\n".join(f"{name}: {cpu:.0f}% processor, at most {peak:.0f}%, {ram:.0f}% memory" for name, cpu, ram, peak in found)


def _containers(db, at: float) -> str:
    return "\n".join(f"{name}: processor {cpu:.0f}%, memory {fmt_bytes(mb * 1048576)}" for name, cpu, mb in db.containers_around(at)[:MOST_LINES])


def _figures(db, at: float) -> str:
    return "\n".join(f"{_clock(r['at'])}  processor {r['cpu']:.0f}%, at most {r['peak']:.0f}%, memory {r['ram']:.0f}%, {r['temp'] or 0:.0f}°, "
                     f"down {fmt_rate(r['down'] or 0)}, up {fmt_rate(r['up'] or 0)}" for r in db.figures_around(at))


def _internet(db, at: float) -> str:
    return "\n".join(f"{_clock(r['at'])}  no answer {r['missed']} of {r['asked']} times" + (f", else {r['ms']:.0f} ms" if r['ms'] else "")
                     for r in db.pings_around(at))


def _alerts(db, at: float) -> str:
    return "\n".join(f"{text}, {count} times, last {_clock(last)}" if count > 1 else f"{text}, {_clock(last)}" for text, count, last in db.alerts_before(at)[:MOST_LINES])


def _memory_days(db, name: str) -> str:
    return "\n".join(f"{day}  memory {fmt_bytes(mb * 1048576)}, processor {cpu:.0f}%" for day, mb, cpu in db.container_days(name))


def _room(db, mount: str) -> str:
    days = db.get_disk_room(14).get(mount) or []
    return "\n".join(f"{day}  {fmt_bytes(free)} left of {fmt_bytes(total)}" for day, free, total in days)


def _folders(db, mount: str) -> str:
    days = db.get_folders(mount)
    if not days:
        return "The folders on this disk weren't measured yet. That happens at night, once a disk is mostly full."
    last, now = days[-1]
    lines = []
    for day, before in days[:-1][:1] + days[1:-1][-1:]:         # The oldest, and the one before the last
        lines.append(f"Between {day} and {last}:")
        lines += [f"{path}: {'+' if size > 0 else '-'}{fmt_bytes(abs(size))}" for path, size in folders.grown(mount, before, now)[:MOST_LINES]] or ["nothing changed"]
    if not lines:
        largest = sorted((f for f in now.sizes.items() if f[0] != mount), key=lambda f: -f[1])
        lines = ["Measured only once, so what grew isn't known. The largest:", *(f"{path}: {fmt_bytes(size)}" for path, size in largest[:MOST_LINES])]
    return "\n".join(lines) + ("\nSome folders couldn't be read, so they are missing here." if any(m.partly for _, m in days) else "")


def _docker_use(docker) -> str:
    return "\n".join(f"{what}: {fmt_bytes(size)}" for what, size in docker.usage().items())


def _stopped(data: dict) -> str:
    return "\n".join(f"{c['name']}: {c.get('status')}" for c in data.get('containers') or [] if c.get('status') != 'running') or "All of them run"


class _Shelf:
    """Everything there is to look at around one moment."""

    def __init__(self, world: World, at: float):
        w, db, data = world, world.db, world.data
        when, before = _clock(at), at - DAY
        self.programs = Item(f"The busiest programs around {when} (100% is one core)", lambda: _programs(db, at))
        self.hungry = Item(f"The programs that used the most memory around {when}", lambda: _programs(db, at, 2))
        self.containers = Item(f"The containers around {when}", lambda: _containers(db, at))
        self.figures = Item(f"The server in the hours around {when}", lambda: _figures(db, at))
        self.internet = Item(f"The internet connection in the hours around {when}", lambda: _internet(db, at))
        self.alerts = Item("The alerts of the day before it", lambda: _alerts(db, at))
        self.stopped = Item("The containers that don't run now", lambda: _stopped(data))
        self.docker = Item("What Docker uses on the system disk", lambda: _docker_use(w.docker))
        mounts = [d['mountpoint'] for d in real_disks(data.get('disk_detailed'))]
        self.room = {m: Item(f"The room on {m} for each day", lambda m=m: _room(db, m)) for m in mounts}
        self.folders = {m: Item(f"The folders that grew on {m}", lambda m=m: _folders(db, m)) for m in mounts}
        names = [c['name'] for c in data.get('containers') or [] if c.get('name')]
        self.memory = {n: Item(f"The memory of {n} for each day", lambda n=n: _memory_days(db, n)) for n in names}
        self.logs = {n: Item(f"The end of the log of {n}", lambda n=n: without_logins(w.docker.get_container_logs(n, tail=LOG_LINES), VISITOR), True) for n in names}
        watched = [n for n in data.get('services') or {} if n != 'database']
        self.journals = {n: Item(f"The end of the log of {n} (a system service)", lambda n=n: without_logins(w.net.service_log(n, LOG_LINES)), True) for n in watched}
        self._rest = [self.programs, self.containers, self.figures, Item("The busiest programs at the same time the day before", lambda: _programs(db, before)),
                      Item("The containers at the same time the day before", lambda: _containers(db, before)), self.alerts, self.internet, self.stopped,
                      *self.room.values(), *self.folders.values(), self.docker, *self.journals.values()]
        busy = {c.get('name'): c.get('cpu_perc') or 0 for c in data.get('containers') or []}
        self._rest += [self.logs[n] for n in sorted(names, key=lambda n: -busy[n])]

    def besides(self, first: list[Item]) -> list[Item]:
        """What is left to choose from."""
        there = {i.title for i in first}
        return [i for i in self._rest if i.title not in there][:MOST_ITEMS]


# ------------------------------------------------------------------------------------ what goes with a problem
def case(key: str, at: float, world: World) -> Case | None:
    """What may explain this, looked at from that moment. None for what has no cause to look for, isn't there any more or is private."""
    shelf = _Shelf(world, at)
    kind, _, name = key.partition(":")
    found = _ordered(name, at, world, shelf) if kind == 'order' else _about(kind, name, at, world, shelf)
    if found:
        found.key = key
        now = ", ".join(f"{label}: {value}" for value, _tone, label in figure_values(world.data, world.limits).values())
        found.facts = f"{found.facts}\nIt was about {_clock(at)}. The server now: {now}".strip()
        found.more = shelf.besides(found.first)
    return found


def _about(kind: str, name: str, at: float, world: World, shelf: _Shelf) -> Case | None:
    data = world.data
    if kind in FIGURES and not name:
        return Case("", FIGURES[kind], "", [shelf.hungry if kind == 'ram' else shelf.programs, shelf.containers, shelf.figures, shelf.alerts])
    if kind == 'disk':
        return _disk(name or "/", shelf)
    if kind in ('container', 'restarts', 'memory'):
        return _container(kind, name, data, shelf)
    if kind == 'service' and name in shelf.journals:
        label = SERVICE_NAMES.get(name, name)
        return Case("", f"{label} is not running", f"The systemd service {name} {'is active again' if data['services'][name] else 'is not active'}.",
                    [shelf.journals[name], shelf.alerts], choices={'restart': (('service', 'restart', name), f"restart the service {name}", f"Restart {label}")})
    site = next((s for s in data.get('sites') or [] if s['name'] == name), None) if kind == 'site' else None
    if site:
        since = site.get('since') if site['up'] is False else 0
        facts = f"What the dashboard got: {site.get('why') or 'an answer, so it is up now'}." + (f" Down for {fmt_duration(at - since)}." if since else "")
        return Case("", f"The website {name} can't be reached", facts, [shelf.internet, shelf.stopped, shelf.alerts])
    return None


def _disk(mount: str, shelf: _Shelf) -> Case | None:
    if mount not in shelf.room:
        return None
    first = [shelf.room[mount], shelf.folders[mount]]
    if mount != "/":
        return Case("", f"The disk {mount} is getting full", "", first)
    return Case("", "The system disk is getting full", "", [*first, shelf.docker], choices={
        'cleanup': (('cleanup',), "remove image layers and build files that Docker no longer uses", "Clean up Docker")})


def _container(kind: str, name: str, data: dict, shelf: _Shelf) -> Case | None:
    c = next((c for c in data.get('containers') or [] if c.get('name') == name), None)
    if not c:
        return None
    runs = c.get('status') == 'running'
    word = 'restart' if runs else 'start'
    facts = f"The container {name} runs the image {c.get('image')}. It is {'running' if runs else 'stopped'} now, restarted {c.get('restarts', 0)} times" \
        + ("." if runs else f" and ended with code {c.get('exit_code')}.")
    problem = {'container': f"{name} stopped by itself", 'restarts': f"{name} keeps restarting", 'memory': f"{name} keeps using more memory"}[kind]
    first = [shelf.memory[name], shelf.logs[name]] if kind == 'memory' else [shelf.logs[name], shelf.memory[name], shelf.alerts]
    return Case("", problem, facts, first, choices={word: (('container', word, name), f"{word} the container {name}", f"{word.capitalize()} {name}")})


SAME = {'cpu': 'cpu', 'load': 'cpu', 'container-cpu': 'cpu', 'processes': 'cpu', 'ram': 'ram', 'temp': 'temp', 'sensor': 'temp', 'disk': 'disk', 'disk-free': 'disk',
        'container': 'container', 'container-memory': 'memory', 'site': 'site', 'service': 'service'}


def _ordered(number: str, at: float, world: World, shelf: _Shelf) -> Case | None:
    """By what the order watches."""
    order = next((o for o in world.orders if str(o.id) == number), None)
    if not order or order.wrong or world.secret(order):
        return None
    kind, name = split(order.read)
    about = SAME.get(kind, "")
    found = _about(about, "" if about in FIGURES else name, at, world, shelf) if about else None
    if order.ask:
        said = (world.data.get('outputs') or {}).get(order.ask)
        found = Case("", "", "", [Item("What the command of this order said", lambda: "\n".join(said.lines) if said else ""), shelf.figures, shelf.alerts])
    elif not found:
        found = Case("", "", "", [shelf.internet, shelf.figures, shelf.alerts] if kind in ('ping', 'down', 'up') else [shelf.figures, shelf.alerts, shelf.stopped])
    found.problem = f"Someone asked to hear about this: {order.name}"
    found.facts = f"{reason(order, world.data)} {found.facts}".strip()
    return found


# ------------------------------------------------------------------------------------ the file
def _shorter(line: str) -> str:
    if len(line) <= LONGEST_LINE + 1:
        return line
    # A password in an address is known by the @ behind it, which may be gone now
    return re.sub(r"(://[^\s/:@]*:)[^\s/@]*$", r"\1***", line[:LONGEST_LINE]) + "…"


def redact(log: str) -> str:
    """A log without what looks like a password or a key: it goes to the company that runs the agent."""
    log = "\n".join(map(_shorter, log.split("\n")))
    log = re.sub(r"(?i)(?<![a-z0-9_.-])([a-z0-9_.-]*(?:passw(?:or)?d|passwd|pwd|secret|token|api[_-]?key|authorization|credential)[a-z0-9_.-]*[\"']?\s*[=:]\s*)"
                 r"(?:(?:bearer|basic)\s+)?[\"']?[^\s\"',;&]+", r"\1***", log)
    return re.sub(r"(://[^\s/:@]*:)[^\s/@]+@", r"\1***@", log)


LOGIN = re.compile(r"(?i)\b(accepted|failed) \S+ for |invalid user|session (opened|closed)|(new|removed) session|session \d+ (of user|logged out)|authenticati|"
                   r"(connection|disconnected|disconnect|postponed|maximum).* (from|by|for) |user=")


# In a container a login that fails is often the cause: a program that can't get into its database
VISITOR = re.compile(r"(?i)\b(accepted|failed) (password|publickey|none|keyboard-interactive\S*) for |\bsession (opened|closed) for user ")


def without_logins(log, what: re.Pattern = LOGIN) -> str:
    """A log without the lines about who logged in from where, and how many those were."""
    lines = [_shorter(line) for line in str(log or "").splitlines()]
    kept = [line for line in lines if not what.search(line)]
    return "\n".join([*([f"({len(lines) - len(kept)} lines about logins are left out)"] if len(kept) < len(lines) else []), *kept])


def gather(items: list[Item]) -> list[tuple[str, str]]:
    """Look at these, off the screen's thread. Gives each title with what there is to read."""
    found = []
    for item in items:
        try:
            text = redact(str(item.get() or "")).strip() or "(nothing)"
        except Exception as e:
            logger.warning(f"Something to look at could not be read: {type(e).__name__}")
            text = UNREAD
        found.append((item.title, text[-LONGEST_LOG:] if item.log else text[:LONGEST_ITEM]))
    return found


def file_of(case: Case, parts: list[tuple[str, str]]) -> str:
    """One text out of what was gathered. When it is too long the longest parts give in, so each keeps something."""
    texts, logs = [text for _, text in parts], [i.title for i in [*case.first, *case.more] if i.log]
    head = f"{case.facts}\n"
    room = LONGEST_FILE - len(head) - sum(len(title) + 10 for title, _ in parts)
    while sum(map(len, texts)) > max(room, 0) and any(texts):
        longest = max(range(len(texts)), key=lambda i: len(texts[i]))
        keep = len(texts[longest]) * 3 // 4
        texts[longest] = texts[longest][-keep:] if parts[longest][0] in logs and keep else texts[longest][:keep]
    return (head + "\n".join(f"== {title} ==\n{text}\n" for (title, _), text in zip(parts, texts, strict=True)))[:LONGEST_FILE]


# ------------------------------------------------------------------------------------ asking
def question(case: Case, file: str, last: bool, memory: str = "") -> str:
    """last: it has to conclude now. Otherwise it may ask for more, by number."""
    choices = "\n".join(f"- {word}: {what}" for word, (_, what, _) in case.choices.items())
    wants = "" if last or not case.more else (
        f"\nWhen this doesn't show the cause and something in this list may, answer with only its numbers, at most {MOST_PICKED}: "
        '{"more": [1, 2]}\n' + "\n".join(f"{n}. {' '.join(item.title.split())}" for n, item in enumerate(case.more, 1)) + "\n")
    return (f"This is wrong on the server: {case.problem}\n{memory}\nWhat the dashboard knows:\n{fenced(file)}\n"
            "Say in one or two short sentences, together at most 220 characters, what most likely caused it. Name the program, container or folder. "
            "When the facts don't show a cause, say only what they do show, and set sure to false.\n"
            f"Then choose what would help, or none.\n{choices}\n- none: nothing here helps\n{wants}"
            'Answer with only this JSON: {"cause": "...", "sure": true, "choice": "..."}')


def read_answer(text: str, case: Case, last: bool) -> Answer | None:
    """None when the answer is no use. Only numbers and words that were offered count."""
    found = re.search(r"\{.*\}", text, re.S)
    try:
        said = json.loads(found[0]) if found else {}
    except (ValueError, RecursionError):
        return None
    if not last and isinstance(said.get('more'), list):
        numbers = [int(n) for n in said['more'] if type(n) is int or isinstance(n, str) and re.fullmatch("[0-9]{1,3}", n)]
        picked = tuple(dict.fromkeys(n for n in numbers if 1 <= n <= len(case.more)))[:MOST_PICKED]
        if picked:
            return Answer(more=picked)
    cause = " ".join(said['cause'].split()) if isinstance(said.get('cause'), str) else ""
    if not cause:
        return None
    choice = said.get('choice')
    return Answer(cause if len(cause) <= LONGEST_CAUSE else cause[:LONGEST_CAUSE - 1] + "…", said.get('sure') is True,
                  choice if isinstance(choice, str) and choice in case.choices else "")
