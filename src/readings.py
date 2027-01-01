"""
Every figure the dashboard knows, by a name: "cpu", "disk /mnt/nas", "container jellyfin". Views are made of these.
Most come out of a snapshot. Probes asks this machine's programs for the others, on threads of its own.

A reading is a kind, and for some kinds the name of what it is about. Only what exists on this machine is offered.
"""

import logging
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from logic import coins, probes
from ui.board.wording import fmt_duration, fmt_price, fmt_rate, fmt_size, max_temp

logger = logging.getLogger(__name__)

LONGEST = 200           # Characters in a reading
MOST_NAMES = 25         # That are told when someone asks for something else
EVERY_S, DRIVE_S, LOOK_S = 30, 3600, 3600         # Between two times; LOOK_S: what there is on this machine
TOO_LONG_S = 10         # Without an answer
MOST_AT_ONCE = 6
LOOKS, SOON_S = 3, 60   # So often it looks for what is missing, and how soon again


@dataclass(frozen=True)
class Value:
    """What a reading is worth now. text is for people and has the unit in it."""

    number: float | None = None
    text: str = ""
    lines: tuple[str, ...] = ()
    tone: str | None = None
    state: str = 'ok'           # Or waiting (no figures yet), gone (it isn't there any more) or failed


@dataclass(frozen=True)
class Kind:
    """One sort of reading."""

    about: str
    label: str                                          # With {} for the name it goes with
    find: Callable[[dict, str], Value | None]           # From a snapshot; None when it isn't known yet
    names: Callable[[dict], list[str]] | None = None    # What it can be about; None: it takes no name
    show: Callable[[float], str] | None = None          # A number as text, for those that give one
    thing: str = ""                                     # What a name stands for
    probed: bool = False                                # Probes looks for it, if this machine can


WAITING = Value(state='waiting')


def _percent(n: float) -> str:
    return f"{n:.0f}%"


def _number(show: Callable[[float], str], get: Callable[[dict], float | None]) -> Callable[[dict, str], Value | None]:
    """A figure that is somewhere in the snapshot."""
    def find(data, _name):
        n = get(data)
        return None if n is None else Value(n, show(n))
    return find


def _ping(data, _name):
    if 'ping' not in data:
        return None
    if not data['ping']:
        return Value(text="no connection", tone='fault')
    n = data.get('ping_latency')
    return None if n is None else Value(n, _ms(n))


def _ms(n: float) -> str:
    return f"{n:.0f} ms"


def _containers(data) -> list[dict]:
    """Stopped ones first, then the busiest."""
    return sorted(data.get('containers') or [], key=lambda c: (c.get('status') == 'running', -(c.get('cpu_perc') or 0), c.get('name') or ""))


def _state_of(container: dict) -> str:
    return "stopped" if container.get('status') == 'exited' else container.get('status') or "stopped"


def _of_container(get: Callable[[dict], Value]) -> Callable[[dict, str], Value | None]:
    def find(data, name):
        return next((get(c) for c in _containers(data) if c.get('name') == name), None)
    return find


def _disk(get: Callable[[dict], Value]) -> Callable[[dict, str], Value | None]:
    def find(data, name):
        return next((get(d) for d in data.get('disk_detailed') or [] if d['mountpoint'] == name), None)
    return find


def _price(data, name):
    n = ((data.get('crypto') or {}).get(name) or {}).get('eur')
    return None if n is None else Value(n, fmt_price(n))


def _usage(data, name):
    left = [limit['left'] for u in data.get('usage') or [] if u['id'] == name for limit in u['limits']]
    return Value(min(left), _left(min(left))) if left else None


def _left(n: float) -> str:
    return f"{n:.0f}% left"


def _site(data, name):
    site = next((s for s in data.get('sites') or [] if s['name'] == name), None)
    if site is None or site['up'] is None:
        return WAITING if site else None
    return Value(text="up") if site['up'] else Value(text="down", tone='fault')


def _lines(key: str, get: Callable[[dict], list[str]]) -> Callable[[dict, str], Value | None]:
    return lambda data, _name: Value(lines=tuple(get(data))) if data.get(key) is not None else None


def _text(key: str, show: Callable = str) -> Callable[[dict, str], Value | None]:
    return lambda data, _name: Value(text=show(data[key])) if data.get(key) is not None else None


def _probed(kind: str) -> Callable[[dict, str], Value | None]:
    return lambda data, name: (data.get('readings') or {}).get(f"{kind} {name}" if name else kind)


def _there(kind: str) -> Callable[[dict], list[str]]:
    return lambda data: (data.get('readable') or {}).get(kind) or []


def _degrees(n: float) -> str:
    return f"{n:.0f}°"


def _public_ip(data, _name):
    ip = data.get('public_ip')
    return Value(text=str(ip)) if ip and ip != "N/A" else None


def _mounts(data) -> list[str]:
    return [d['mountpoint'] for d in data.get('disk_detailed') or []]


def _container_names(data) -> list[str]:
    return sorted(c['name'] for c in data.get('containers') or [] if c.get('name'))


KINDS = {
    'cpu': Kind("How busy the processor is", "Processor", _number(_percent, lambda d: d.get('cpu')), show=_percent),
    'ram': Kind("How full the memory is", "Memory", _number(_percent, lambda d: d['ram']['percent'] if 'ram' in d else None), show=_percent),
    'temp': Kind("The hottest part of the processor, in degrees Celsius", "Temperature",
                 _number(_degrees, lambda d: max_temp(d['temp']) if d.get('temp') else None), show=_degrees),
    'load': Kind("How many programs wanted the processor over the last minute", "Load",
                 _number(lambda n: f"{n:.2f}", lambda d: d['load_avg'][0] if d.get('load_avg') else None), show=lambda n: f"{n:.2f}"),
    'down': Kind("What comes in over the network each second", "Down", _number(fmt_rate, lambda d: d.get('download_speed')), show=fmt_rate),
    'up': Kind("What goes out over the network each second", "Up", _number(fmt_rate, lambda d: d.get('upload_speed')), show=fmt_rate),
    'ping': Kind("How long the internet takes to answer", "Ping", _ping, show=_ms),
    'updates': Kind("How many system updates wait", "Updates",
                    _number(lambda n: f"{n:.0f}", lambda d: (d.get('updates') or {}).get('count')), show=lambda n: f"{n:.0f}"),
    'uptime': Kind("How long this machine is on", "Up for", _text('uptime', fmt_duration)),
    'public-ip': Kind("The address on the internet", "Internet address", _public_ip),
    'price': Kind("The price of a coin you follow, in euros", "{}", _price, lambda d: list(d.get('coins') or []), fmt_price, "coin"),
    'usage': Kind("What is left of the limits of an AI agent", "{}", _usage, lambda d: [u['id'] for u in d.get('usage') or []], _left, "agent"),
    'containers': Kind("Every container and how it does", "Containers", _lines('containers', lambda d: [
        f"{c.get('name', '?')}: {_percent(c.get('cpu_perc') or 0) if c.get('status') == 'running' else _state_of(c)}" for c in _containers(d)])),
    'container': Kind("Whether a container runs", "{}", _of_container(
        lambda c: Value(text=_state_of(c), tone=None if c.get('status') == 'running' else 'fault')), _container_names, thing="container"),
    'container-cpu': Kind("How much of the processor a container takes", "{}, processor", _of_container(
        lambda c: Value(c.get('cpu_perc') or 0, f"{c.get('cpu_perc') or 0:.1f}%")), _container_names, lambda n: f"{n:.1f}%", "container"),
    'container-memory': Kind("How much memory a container takes", "{}, memory", _of_container(
        lambda c: Value(c.get('mem_usage') or 0, fmt_size(c.get('mem_usage') or 0))), _container_names, fmt_size, "container"),
    'processes': Kind("The busiest programs", "Programs", _lines('detailed_processes', lambda d: [
        f"{p.get('name') or '?'}: {_percent(p.get('cpu_percent') or 0)}" for p in d['detailed_processes']])),
    'site': Kind("Whether a website you watch is up", "{}", _site, lambda d: [s['name'] for s in d.get('sites') or []], thing="website"),
    'disk': Kind("How full a disk is", "Disk {}", _disk(lambda d: Value(d['percent'], _percent(d['percent']))), _mounts, _percent, "disk"),
    'disk-free': Kind("How much room a disk has left", "Free on {}", _disk(lambda d: Value(d['free'], fmt_size(d['free']))), _mounts, fmt_size,
                      "disk"),
    'service': Kind("Whether a system service runs", "{}", _probed('service'), _there('service'), thing="service", probed=True),
    'failed-services': Kind("The system services that failed", "Failed services", _probed('failed-services'), probed=True),
    'sensor': Kind("A temperature sensor, in degrees Celsius", "{}", _probed('sensor'), _there('sensor'), _degrees, "sensor", True),
    'drive': Kind("What a drive says of its own health", "Drive {}", _probed('drive'), _there('drive'), thing="drive", probed=True),
    'logins': Kind("Who logged in last on this machine", "Logins", _probed('logins'), probed=True),
}
# Its series in a snapshot, and its name in DatabaseManager.get_metrics_buckets
HISTORIES = {'cpu': ('cpu_history', 'cpu'), 'ram': ('ram_history', 'ram'), 'temp': ('temp_history', 'temp'),
             'down': ('net_download_history', 'download'), 'up': ('net_upload_history', 'upload')}
NUMBERS = frozenset(kind for kind, about in KINDS.items() if about.show)


def split(reading: str) -> tuple[str, str]:
    """The kind, and the name of what it is about."""
    kind, _, name = reading.partition(" ")
    return kind, name


def value(reading: str, data: dict) -> Value:
    """What it is worth in this snapshot. Never raises: a view shows what the others are worth all the same."""
    kind, name = split(reading)
    if kind not in KINDS:
        return Value(state='gone', text=f"There is no reading “{kind[:40]}”")
    if 'cpu' not in data:
        return WAITING           # The first snapshot has yet to come
    try:
        found, names = KINDS[kind].find(data, name), KINDS[kind].names
        if KINDS[kind].probed and kind not in (data.get('readable') or {}):
            return WAITING if data.get('readable') is None else Value(state='gone', text="This machine can't tell")
        if found is None and names and name not in names(data):
            return Value(state='gone', text=f"There is no {KINDS[kind].thing} “{name}” now")
        return found or WAITING
    except (KeyError, TypeError, ValueError, AttributeError, IndexError):
        return Value(state='failed', text="No answer")


def offered(data: dict) -> dict[str, tuple[str, list[str]]]:
    """The kinds that work here: what each is, and the names it can go with (none when it takes no name)."""
    there = {kind: (about.about, about.names(data) if about.names else []) for kind, about in KINDS.items()}
    return {kind: found for kind, found in there.items()
            if (found[1] or not KINDS[kind].names) and (not KINDS[kind].probed or kind in (data.get('readable') or {}))}


def problem(reading, data: dict) -> str | None:
    """Why this can't be read here; None when it can."""
    if not isinstance(reading, str) or not reading or len(reading) > LONGEST:
        return "A reading is a few words, such as “cpu” or “disk /”."
    (kind, name), there = split(reading), offered(data)
    if kind not in there:
        return f"There is no reading “{kind[:40]}” here. Choose from {', '.join(there)}."
    names = there[kind][1]
    if not names:
        return f"“{kind}” takes no name." if " " in reading else None
    if name in names:
        return None
    more = f" and {len(names) - MOST_NAMES} more" if len(names) > MOST_NAMES else ""
    return f"“{kind}” goes with one of these: {', '.join(names[:MOST_NAMES])}{more}."[:LONGEST * 2 + 100]


def label(reading: str) -> str:
    """What people call it."""
    kind, name = split(reading)
    if kind not in KINDS:
        return reading
    return KINDS[kind].label.format(coins.name(name) if kind == 'price' else name.capitalize() if kind == 'usage' else name)


def wanted(blocks) -> set[str]:
    """What the blocks of a view need from a program."""
    return {r for b in blocks for r in b.reads if KINDS[split(r)[0]].probed}


def charted(blocks) -> set[str]:
    """What stands on a chart and has no history of its own."""
    return {r for b in blocks if b.type == 'chart' for r in b.reads if r not in HISTORIES}


def live(reading: str, data: dict) -> list[float | None]:
    """The last ten minutes; empty when nothing was kept."""
    if reading == 'temp':
        return [max_temp(t) or None for t in data.get('temp_history') or []]
    if reading in HISTORIES:
        return list(data.get(HISTORIES[reading][0]) or [])
    return list((data.get('reading_history') or {}).get(reading) or [])


# -- what a program has to tell ------------------------------------------------------------------
def _service(name: str) -> Value:
    state = probes.service(name)
    said = {'active': "running", 'inactive': "stopped"}.get(state, state)
    return Value(text=said, tone=None if state in ('active', 'activating', 'reloading') else 'fault')


def _failed_services(_name: str) -> Value:
    names = probes.failed_services()
    return Value(lines=tuple(names), tone='fault' if names else None)


def _sensor(name: str) -> Value:
    n = probes.sensors()[name]
    return Value(n, _degrees(n))


def _drive(name: str) -> Value:
    healthy, worn = probes.drive(name)
    return Value(text=("healthy" if healthy else "failing") + (f", {worn}% worn" if worn is not None else ""), tone=None if healthy else 'fault')


ASK = {'service': _service, 'failed-services': _failed_services, 'sensor': _sensor, 'drive': _drive,
       'logins': lambda _name: Value(lines=tuple(probes.logins()))}
LOOK = {'service': probes.services, 'failed-services': probes.failed_services, 'sensor': lambda: sorted(probes.sensors()),
        'drive': probes.drives, 'logins': probes.logins}


def look(services: Iterable[str] = (), kinds: Iterable[str] = tuple(LOOK)) -> dict[str, list[str]]:
    """What this machine's programs can tell, with the names each kind can go with. services: also these, if they still exist."""
    there = {}
    for kind in kinds:
        find = LOOK[kind]
        try:
            names = find()
        except probes.Failed:
            continue
        if kind == 'service':
            names = sorted({*names, *(s for s in services if s not in names and probes.known_service(s))})
        there[kind] = names if KINDS[kind].names else []
    return there


class Probes:
    """Keeps the readings that need a program. One that hangs holds up nobody, and isn't asked again until it is done."""

    def __init__(self, now: Callable[[], float] = time.monotonic, there: dict[str, list[str]] | None = None):
        """there: what look() would find; None: look by itself."""
        self._now, self._lock = now, threading.Lock()
        self.there: dict[str, list[str]] | None = there
        self._look_at = now() + LOOK_S if there is not None else 0.0
        self._found: dict[str, tuple[float, Value]] = {}      # When it was asked, and the answer
        self._began: dict[str, float] = {}                    # What is being asked now, since when
        self._wanted: set[str] = set()
        self._services: tuple[str, ...] = ()                  # On the views, also when they stopped and are no longer listed
        self._looks, self._kinds = 0, tuple(LOOK)

    def refresh(self, wanted: Iterable[str]):
        """Ask for what is due. Returns at once."""
        now, wanted = self._now(), set(wanted)
        self._services = tuple(split(r)[1] for r in wanted if split(r)[0] == 'service')
        if now >= self._look_at and '' not in self._began:
            self._look_at = now + LOOK_S
            self._start('', now)
        with self._lock:
            self._wanted = {r for r in wanted if self._can(r)}
            self._found = {r: found for r, found in self._found.items() if r in self._wanted}
            busy = sum(now - at < TOO_LONG_S for r, at in self._began.items() if r)
            due = [r for r in sorted(self._wanted) if r not in self._began and self._due(r) <= now]
        for reading in due[:max(0, MOST_AT_ONCE - busy)]:
            self._start(reading, now)

    def look_again(self):
        """Something was allowed or taken back: look for every kind once more, soon."""
        self._looks, self._kinds, self._look_at = 0, tuple(LOOK), 0.0

    def _can(self, reading: str) -> bool:
        """Only names that were found on this machine ever get to a program."""
        kind, name = split(reading)
        return kind in ASK and kind in (self.there or {}) and (name in self.there[kind] if KINDS[kind].names else reading == kind)

    def _due(self, reading: str) -> float:
        found = self._found.get(reading)
        return found[0] + (DRIVE_S if split(reading)[0] == 'drive' and found[1].state == 'ok' else EVERY_S) if found else 0.0

    def _start(self, reading: str, now: float):
        with self._lock:
            self._began[reading] = now
        threading.Thread(target=self._ask, args=(reading, now), name=f"reading-{split(reading)[0] or 'look'}", daemon=True).start()

    def _look(self, at: float):
        """What fails is tried again soon, as a machine that starts is slow; after a few times it isn't there."""
        there = look(self._services, self._kinds)
        self._looks += 1
        if self._looks >= LOOKS:
            self._kinds = tuple(there)
        elif len(there) < len(LOOK):
            self._look_at = at + SOON_S
        self.there = there

    def _ask(self, reading: str, at: float):
        """On a thread of its own. An empty reading looks at what there is."""
        value = None
        try:
            if not reading:
                self._look(at)
            else:
                kind, name = split(reading)
                value = ASK[kind](name)
        except Exception as e:       # Whatever a program answers, the others go on
            if not isinstance(e, probes.Failed):
                logger.error("No answer for %s: %s", split(reading)[0] or "what there is", type(e).__name__)
            value = Value(state='failed', text="No answer")
        with self._lock:
            self._began.pop(reading, None)
            if reading in self._wanted:
                self._found[reading] = (at, value)

    def snapshot(self) -> dict[str, Value]:
        """What is known of everything that was wanted last."""
        now = self._now()
        with self._lock:
            late = {r for r, at in self._began.items() if now - at >= TOO_LONG_S}
            return {r: Value(state='failed', text="No answer") if r in late else self._found[r][1] if r in self._found else WAITING
                    for r in self._wanted}
