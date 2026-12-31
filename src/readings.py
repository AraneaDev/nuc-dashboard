"""
Every figure the dashboard knows, by a name: "cpu", "disk /mnt/nas", "container jellyfin". Views are made of these.

A reading is a kind, and for some kinds the name of what it is about. Only what exists on this machine is offered.
"""

from collections.abc import Callable
from dataclasses import dataclass

from logic import coins
from ui.board.wording import fmt_bytes, fmt_duration, fmt_price, fmt_rate, max_temp

LONGEST = 200           # Characters in a reading
MOST_NAMES = 25         # That are told when someone asks for something else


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


def _mounts(data) -> list[str]:
    return [d['mountpoint'] for d in data.get('disk_detailed') or []]


def _container_names(data) -> list[str]:
    return sorted(c['name'] for c in data.get('containers') or [] if c.get('name'))


KINDS = {
    'cpu': Kind("How busy the processor is", "Processor", _number(_percent, lambda d: d.get('cpu')), show=_percent),
    'ram': Kind("How full the memory is", "Memory", _number(_percent, lambda d: d['ram']['percent'] if 'ram' in d else None), show=_percent),
    'temp': Kind("The hottest part of the processor, in degrees Celsius", "Temperature",
                 _number(lambda n: f"{n:.0f}°", lambda d: max_temp(d['temp']) if d.get('temp') else None), show=lambda n: f"{n:.0f}°"),
    'load': Kind("How many programs wanted the processor over the last minute", "Load",
                 _number(lambda n: f"{n:.2f}", lambda d: d['load_avg'][0] if d.get('load_avg') else None), show=lambda n: f"{n:.2f}"),
    'down': Kind("What comes in over the network each second", "Down", _number(fmt_rate, lambda d: d.get('download_speed')), show=fmt_rate),
    'up': Kind("What goes out over the network each second", "Up", _number(fmt_rate, lambda d: d.get('upload_speed')), show=fmt_rate),
    'ping': Kind("How long the internet takes to answer", "Ping", _ping, show=_ms),
    'updates': Kind("How many system updates wait", "Updates",
                    _number(lambda n: f"{n:.0f}", lambda d: (d.get('updates') or {}).get('count')), show=lambda n: f"{n:.0f}"),
    'uptime': Kind("How long this machine is on", "Up for", _text('uptime', fmt_duration)),
    'public-ip': Kind("The address on the internet", "Internet address", _text('public_ip')),
    'price': Kind("The price of a coin you follow, in euros", "{}", _price, lambda d: list(d.get('coins') or []), fmt_price, "coin"),
    'usage': Kind("What is left of the limits of an AI agent", "{}", _usage, lambda d: [u['id'] for u in d.get('usage') or []], _left, "agent"),
    'containers': Kind("Every container and how it does", "Containers", _lines('containers', lambda d: [
        f"{c.get('name', '?')}: {_percent(c.get('cpu_perc') or 0) if c.get('status') == 'running' else _state_of(c)}" for c in _containers(d)])),
    'container': Kind("Whether a container runs", "{}", _of_container(
        lambda c: Value(text=_state_of(c), tone=None if c.get('status') == 'running' else 'fault')), _container_names, thing="container"),
    'container-cpu': Kind("How much of the processor a container takes", "{}, processor", _of_container(
        lambda c: Value(c.get('cpu_perc') or 0, f"{c.get('cpu_perc') or 0:.1f}%")), _container_names, lambda n: f"{n:.1f}%", "container"),
    'container-memory': Kind("How much memory a container takes", "{}, memory", _of_container(
        lambda c: Value(c.get('mem_usage') or 0, fmt_bytes(c.get('mem_usage') or 0))), _container_names, fmt_bytes, "container"),
    'processes': Kind("The busiest programs", "Programs", _lines('detailed_processes', lambda d: [
        f"{p.get('name') or '?'}: {_percent(p.get('cpu_percent') or 0)}" for p in d['detailed_processes']])),
    'site': Kind("Whether a website you watch is up", "{}", _site, lambda d: [s['name'] for s in d.get('sites') or []], thing="website"),
    'disk': Kind("How full a disk is", "Disk {}", _disk(lambda d: Value(d['percent'], _percent(d['percent']))), _mounts, _percent, "disk"),
    'disk-free': Kind("How much room a disk has left", "Free on {}", _disk(lambda d: Value(d['free'], fmt_bytes(d['free']))), _mounts, fmt_bytes,
                      "disk"),
}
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
        if found is None and names and name not in names(data):
            return Value(state='gone', text=f"There is no {KINDS[kind].thing} “{name}” now")
        return found or WAITING
    except (KeyError, TypeError, ValueError, AttributeError, IndexError):
        return Value(state='failed', text="No answer")


def offered(data: dict) -> dict[str, tuple[str, list[str]]]:
    """The kinds that work here: what each is, and the names it can go with (none when it takes no name)."""
    there = {kind: (about.about, about.names(data) if about.names else []) for kind, about in KINDS.items()}
    return {kind: found for kind, found in there.items() if found[1] or not KINDS[kind].names}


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
