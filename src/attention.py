"""
What the dashboard points out by itself: trends, loose ends and practical matters.

Plain rules decide whether something is worth saying, so it costs nothing and is the same every time. At most a few new
ones a day, each until it is over or someone puts it away; "Not again" silences a kind for good. An agent only looks into
what went wrong, with the facts that are gathered here, and what it finds is shown next to the problem.
"""

import json
import logging
import os
import re
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime
from itertools import pairwise

from PyQt6.QtCore import QObject, pyqtSignal

from files import kept, write_private
from wording import degrees, fmt_bytes, freezing, real_disks

logger = logging.getLogger(__name__)

ATTENTION_FILE = kept("attention.json")
NEW_A_DAY, LOOKS_A_DAY, LOOKS_A_KIND = 3, 5, 3       # Five websites that go down together leave two looks for something else
AWAY_S = 3 * 86400              # How long "Not now" keeps something away
FOUND_S = 24 * 3600             # How long what an agent found stays, at most
AGAIN_S = 6 * 3600              # Before the same problem is looked into by itself once more
LOOK_EVERY_S, TRENDS_EVERY_S = 60, 1800
UPDATES_DAYS, REBOOT_DAYS, FULL_DAYS, CERTIFICATE_DAYS = 14, 3, 30, 21
PACE_DAYS, LEAST_DAYS = 14, 4       # The pace at which a disk fills: over the last two weeks, and never of fewer days
LITTLE, VERY_LITTLE = 0.10, 0.05    # The share of a disk that is free, for it to count as little
ROOM_GB, LOW_ROOM_GB = 500, 100     # And what that has to be less than
READ_ONLY = ('iso9660', 'udf', 'erofs')     # A disc is always full
ALARM_AGAIN_S = 86400 - 60
RESTARTS = 3
FINE_EXITS = (0, 130, 137, 143)     # Ended by itself, or because someone stopped it
SETTLE_S = 10                   # Many containers are thrown away right after their work, whatever code they end with
# Those of a build or a job come and go, and end with any code
PASSING = re.compile(r"buildx_buildkit_|(FORGEJO|GITEA)-ACTIONS-TASK-|runner-.+-project-\d+-concurrent-")


@dataclass(frozen=True)
class Remark:
    """Something worth pointing out."""

    key: str                    # Its kind and what it is about: "memory:postgres"
    text: str
    why: str = ""
    page: str = ""              # Where to look
    does: tuple = ()            # A command that helps
    label: str = ""             # What the button for that says
    tone: str = ""              # '' for a tip, 'warn' or 'fault'
    private: bool = False       # From the calendar: not for an agent
    cause: str = ""             # What an agent is sure of
    secret: bool = False        # Out of a command that only the person may read: never for an agent


@dataclass
class Facts:
    """What takes a moment to find out, gathered on a side thread."""

    disk: list = None           # DatabaseManager.get_disk_days()
    memory: dict = None         # DatabaseManager.get_container_memory()
    certificate: float = 0      # When the phone app's certificate ends, unix time
    room: dict = None           # DatabaseManager.get_disk_room()


# ------------------------------------------------------------------------------------ the rules
def _days(count: float) -> str:
    count = round(count)
    return "a day" if count <= 1 else f"{count} days" if count < 14 else f"{round(count / 7)} weeks"


def filling_disk(days: list) -> Remark | None:
    """A straight line through the last days that reaches the top within a month."""
    if not days or len(days) < 4:
        return None
    first = date.fromisoformat(days[0][0])
    points = [((date.fromisoformat(d) - first).days, full) for d, full in days]
    middle_x, middle_y = (sum(p[i] for p in points) / len(points) for i in (0, 1))
    across = sum((x - middle_x) ** 2 for x, _ in points)
    growth = sum((x - middle_x) * (y - middle_y) for x, y in points) / across if across else 0
    now = points[-1][1]
    if growth < 0.15 or now < points[0][1] + 1 or (100 - now) / growth > FULL_DAYS:
        return None
    return Remark("disk:/", f"The system disk will be full in about {_days((100 - now) / growth)}",
                  f"It went from {points[0][1]:.0f}% to {now:.0f}% in {_days(points[-1][0])}.", 'system',
                  ('cleanup',), "Clean up Docker", 'warn')


def _size(count: float) -> str:
    return fmt_bytes(count, 1 if count >= 1e12 else 0).replace(".0 ", " ")


def full_in(days: list, free: float) -> tuple[float, float, float] | None:
    """At the pace of the last two weeks: in how many days a disk is full, what was added, and in how many days that was.
    None when that is over a month away or can't be told. days: as get_disk_room gives them; free: what is left now."""
    if not days:
        return None
    last, total = date.fromisoformat(days[-1][0]), days[-1][2]
    points = [((date.fromisoformat(d) - last).days, left) for d, left, size in days if abs(size - total) < total / 100]     # Else it was replaced
    points = [p for p in points if p[0] > -PACE_DAYS]
    if len(points) < LEAST_DAYS or sum(b[1] < a[1] for a, b in pairwise(points)) < 2:       # One large copy is no pace
        return None
    middle_x, middle_y = (sum(p[i] for p in points) / len(points) for i in (0, 1))
    pace = -sum((x - middle_x) * (y - middle_y) for x, y in points) / sum((x - middle_x) ** 2 for x, _ in points)
    added = points[0][1] - points[-1][1]
    if pace <= 0 or added <= 0 or free / pace > FULL_DAYS:
        return None
    return free / pace, added, points[-1][0] - points[0][0]


def other_disks(disk_detailed: list | None) -> list[dict]:
    """All but the system disk, which has a limit of its own. Folders of one NAS that share their room count once."""
    found, seen = [], set()
    for disk in real_disks(disk_detailed):
        same = (disk['total'], round(disk['free'] / 1e9)) if disk['remote'] else disk['mountpoint']
        if disk['mountpoint'] != '/' and disk.get('fstype') not in READ_ONLY and same not in seen:
            seen.add(same)
            found.append(disk)
    return found


def room_tone(disk: dict, limits: dict) -> str:
    """'fault', 'warn' or ''. It has to be little in itself and little of the whole: 5% of a large NAS is a lot."""
    share, left = disk['free'] / disk['total'], disk['free'] / 1e9
    if share < VERY_LITTLE and left < limits.get('low_room_gb', LOW_ROOM_GB):
        return 'fault'
    return 'warn' if share < LITTLE and left < limits.get('room_gb', ROOM_GB) else ""


def little_room(disk_detailed: list | None, days: dict | None, limits: dict) -> list[Remark]:
    """Disks that are nearly full, or soon will be. One that is off isn't in the list, so nothing is said about it."""
    found = []
    for disk in other_disks(disk_detailed):
        tone, soon = room_tone(disk, limits), full_in((days or {}).get(disk['mountpoint']), disk['free'])
        if not tone and not soon:
            continue
        name, left = disk['name'], f"{_size(disk['free'])} is left of {_size(disk['total'])}."
        full = "is nearly full" if tone == 'fault' else f"will be full in about {_days(soon[0])}" if soon else "is getting full"
        why = f"{_size(soon[1])} was added in {_days(soon[2])}. {left}" if soon else left
        found.append(Remark(f"disk:{disk['mountpoint']}", f"{name} {full}", why, 'system', tone=tone or 'warn'))
    return found


def growing_memory(memory: dict) -> list[Remark]:
    """Containers whose memory only went up over the last day, and by a lot."""
    found = []
    for name, parts in (memory or {}).items():
        if parts[-1] - parts[0] >= 200 and parts[-1] >= parts[0] * 1.5 and all(b >= a * 0.98 for a, b in pairwise(parts)):
            found.append(Remark(f"memory:{name}", f"{name} keeps using more memory",
                                f"From {parts[0]:.0f} to {parts[-1]:.0f} MB in a day, without going down. A restart gives it back.",
                                'containers', ('container', 'restart', name), f"Restart {name}", 'warn'))
    return found


def loose_ends(updates: dict, since: dict, facts: Facts, now: float) -> list[Remark]:
    """Updates, a reboot and the certificate. since: when updates and a reboot began to wait."""
    found, waited = [], {k: (now - since[k]) / 86400 for k in ('updates', 'reboot') if since.get(k)}
    if updates.get('reboot') and waited.get('reboot', 0) >= REBOOT_DAYS:
        found.append(Remark("reboot", "The server is waiting for a reboot", f"Updates have needed one for {_days(waited['reboot'])}.",
                            'controls'))
    elif updates.get('count') and waited.get('updates', 0) >= UPDATES_DAYS:
        count = updates['count']
        found.append(Remark("updates", f"{count} update{'s have' if count > 1 else ' has'} waited for {_days(waited['updates'])}",
                            "They install in the background.", 'controls', ('update',), "Install them"))
    left = (facts.certificate - now) / 86400
    if facts.certificate and left <= CERTIFICATE_DAYS:
        found.append(Remark("certificate", "The phone app's certificate ends " + (f"in {_days(left)}" if left > 0 else "now"),
                            "Run scripts/make-certs.sh on the server and restart the dashboard. Phones don't need anything new.", "",
                            tone='warn'))
    return found


def weather_and_day(weather: dict, events: list, now: float) -> list[Remark]:
    """Rain around an appointment, and the first frost of a night."""
    hourly, here, found = weather.get('hourly') or {}, datetime.fromtimestamp(now), []
    rain, cold = hourly.get('precipitation_probability') or [], hourly.get('temperature_2m') or []
    midnight = datetime.combine(here.date(), datetime.min.time()).timestamp()
    for e in sorted(events or [], key=lambda e: e['start']):
        hour = int((e['start'] - midnight) // 3600)
        if e['whole'] or not now + 900 < e['start'] < now + 10 * 3600 or hour >= len(rain):
            continue
        chance = max(c or 0 for c in rain[max(0, hour - 1):hour + 1])
        if chance >= 60:
            found.append(Remark(f"rain:{e['start']:.0f}", f"Rain is likely around “{e['title']}”",
                                f"{chance}% chance just before {datetime.fromtimestamp(e['start']):%H:%M}.", 'home', private=True))
            break
    night = [t for t in cold[here.hour:here.hour + 14] if t is not None]
    if here.hour >= 17 and night and min(night) <= freezing(weather) - 1:
        found.append(Remark(f"frost:{here.date()}", f"It freezes tonight, down to {degrees(min(night))}", "Something for the car or the plants?", 'home'))
    return found


def certificate_end(path: str) -> float:
    """When a certificate ends; 0 when there is none."""
    try:
        with open(path, 'rb') as f:
            from cryptography import x509  # Only for this, once in a while
            return x509.load_pem_x509_certificate(f.read()).not_valid_after_utc.timestamp()
    except (OSError, ValueError):
        return 0


# -------------------------------------------------------------------------------- remembering them
class Attention(QObject):
    """Holds what is worth saying now. Runs on the thread of the screen."""

    changed = pyqtSignal()
    crashed = pyqtSignal(str, str)      # A container stopped by itself: its id and name
    low = pyqtSignal(str)               # A disk is nearly full, as an alert words it. Also with remarks off

    def __init__(self, path: str = ATTENTION_FILE, enabled: Callable[[], bool] = lambda: True, parent=None, clock=time.time,
                 limits: Callable[[], dict] = dict):
        """limits: gives the config section 'alerts'."""
        super().__init__(parent)
        self._path, self._enabled, self._clock, self._limits = path, enabled, clock, limits
        self.facts = Facts()
        self._remarks: list[Remark] = []
        self._ordered: list[Remark] = []            # What people asked to hear about
        self._problems: dict[str, tuple[Remark, float]] = {}        # What was looked into, and when
        self._causes: dict[str, tuple[str, tuple, str]] = {}        # By key: what was found out, and what helps
        self._looked_at: dict[str, float] = {}
        self._containers: dict[str, dict] = {}      # As they were at the last look
        self._restarts: dict[str, tuple[str, int]] = {}     # By name: the day, and how many restarts it began with
        self._stopped: dict[str, float] = {}        # Containers that just stopped, and when
        self._handled: dict[str, float] = {}        # Containers someone here stops or starts
        self._last_look = self._last_facts = 0.0
        self._kept = {'muted': [], 'away': {}, 'told': {}, 'since': {}, 'looks': [], 'briefed': "", 'low': {}}
        try:
            with open(path) as f:
                found = json.load(f)
            self._kept.update({k: found[k] for k, usual in self._kept.items() if isinstance(found.get(k), type(usual))})
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError) as e:
            logger.error(f"Could not read what was pointed out before: {type(e).__name__}")

    def _save(self):
        try:
            write_private(self._path, self._kept)
        except OSError as e:
            logger.error(f"Could not keep what was pointed out: {e}")

    # -- what there is to say ---------------------------------------------------------------------
    def all(self) -> list[Remark]:
        """Problems first, then what people asked for, which goes on when they don't want to hear anything else."""
        ordered = [r for r in self._ordered if not self.silent(r.key)]
        found = [*(r for r, _ in self._problems.values()), *ordered, *self._remarks] if self._enabled() else ordered
        return [self._with_cause(r) for r in found] if self._causes else found

    def _with_cause(self, remark: Remark) -> Remark:
        cause, does, label = self._causes.get(remark.key, ("", (), ""))
        return replace(remark, cause=cause, does=does or remark.does, label=label if does else remark.label) if cause else remark

    def explain(self, key: str, cause: str = "", does: tuple = (), label: str = ""):
        """What lies behind this one; without a cause: forget it."""
        before = self._causes.pop(key, None)
        if cause:
            self._causes[key] = cause, tuple(does), label
        if cause or before:
            self.changed.emit()

    def ordered(self, remarks: list[Remark]):
        """The standing orders that went off."""
        if remarks != self._ordered:
            self._ordered = remarks
            self.changed.emit()

    def welcome(self, key: str):
        """Something new under this name: what was put away before was something else."""
        if self._kept['away'].pop(key, None):
            self._save()

    @property
    def current(self) -> Remark | None:
        """The one to show."""
        return next(iter(self.all()), None)

    @property
    def muted(self) -> list[str]:
        """The kinds nobody wants to hear about."""
        return list(self._kept['muted'])

    def mute(self, key: str, on: bool = True):
        """Not again, or after all."""
        rest = [k for k in self._kept['muted'] if k != key]
        self._kept['muted'] = [*rest, key] if on else rest
        self._put_out(key)

    def put_away(self, key: str):
        """Not now."""
        self._kept['away'][key] = self._clock() + AWAY_S
        self._put_out(key)

    def _put_out(self, key: str):
        def gone(k: str) -> bool:
            return key in (k, k.partition(":")[0])

        self._problems = {k: p for k, p in self._problems.items() if not gone(k)}
        self._remarks = [r for r in self._remarks if not gone(r.key)]
        self._last_look = 0
        self._save()
        self.changed.emit()

    def silent(self, key: str) -> bool:
        """Whether someone put this away. Muting "rain" also covers "rain:123"."""
        muted = self._kept['muted']
        return key in muted or key.partition(":")[0] in muted or self._kept['away'].get(key, 0) > self._clock()

    # -- looking around -----------------------------------------------------------------------------
    @property
    def wants_facts(self) -> bool:
        """Whether it is time to gather Facts again."""
        return self._enabled() and self._clock() - self._last_facts >= TRENDS_EVERY_S

    def expect_facts(self):
        """They are being gathered."""
        self._last_facts = self._clock()

    def learn(self, facts: Facts):
        """They came in."""
        self.facts, self._last_look = facts, 0

    def look(self, data: dict):
        """data: a snapshot of the DataWorker."""
        self._watch_containers(data.get('containers') or [])
        now = self._clock()
        if now - self._last_look < LOOK_EVERY_S:
            return
        self._last_look = now
        self._count_waiting(data.get('updates') or {}, now)
        disks = [r for r in little_room(data.get('disk_detailed'), self.facts.room, self._limits()) if not self.silent(r.key)]
        self._warn_of([r.key for r in disks if r.tone == 'fault'], data, now)
        found = [*sorted(disks, key=lambda r: r.tone != 'fault'), filling_disk(self.facts.disk), *growing_memory(self.facts.memory),
                 *self._restarting(data.get('containers') or []),
                 *loose_ends(data.get('updates') or {}, self._kept['since'], self.facts, now),
                 *weather_and_day(data.get('weather') or {}, (data.get('calendar') or {}).get('events') or [], now)]
        self._admit([r for r in found if r and not self.silent(r.key)], now)

    def _warn_of(self, full: list[str], data: dict, now: float):
        """An alert once a day for each, also over a restart."""
        for disk in other_disks(data.get('disk_detailed')):
            key = f"disk:{disk['mountpoint']}"
            if key in full and now - self._kept['low'].get(key, 0) >= ALARM_AGAIN_S:
                self._kept['low'][key] = now
                self._save()
                self.low.emit(f"DISK LOW: {disk['name']}, {_size(disk['free'])} left")

    def _admit(self, found: list[Remark], now: float):
        """New ones only while there is room for them today. What is wrong always gets in."""
        told, today = self._kept['told'], str(date.fromtimestamp(now))
        room = NEW_A_DAY - sum(day == today for day in told.values())
        shown = []
        for r in found:
            if r.key not in told and r.tone != 'fault':
                if room <= 0:
                    continue
                told[r.key] = today
                room -= 1
            shown.append(r)
        old = str(date.fromtimestamp(now - 30 * 86400))
        self._kept['told'] = {k: day for k, day in told.items() if day > old}
        self._kept['away'] = {k: at for k, at in self._kept['away'].items() if at > now}
        problems = {k: p for k, p in self._problems.items() if now - p[1] < FOUND_S}
        if shown != self._remarks or problems != self._problems:
            self._remarks, self._problems = shown, problems
            self._save()
            self.changed.emit()

    def _count_waiting(self, updates: dict, now: float):
        since = self._kept['since']
        for key, waits in (('updates', bool(updates.get('count'))), ('reboot', bool(updates.get('reboot')))):
            if waits and key not in since:
                since[key] = now
                self._save()
            elif not waits and key in since and updates:
                del since[key]
                self._save()

    # -- containers ------------------------------------------------------------------------------------
    def handled(self, container: str):
        """Someone here does something to this container, so what it does next is no surprise. "" for all of them."""
        self._handled[container] = self._clock()

    def _watch_containers(self, containers: list[dict]):
        now = self._clock()
        for c in containers:
            if self._fell_over(c, now):
                self._stopped[c['id']] = now
            elif c['status'] == 'running' and f"container:{c['name']}" in self._problems:
                self.solved(f"container:{c['name']}")
        if not containers:          # None at all: more likely Docker didn't answer
            return
        self._containers = {c['id']: c for c in containers}
        for container, at in list(self._stopped.items()):
            c = self._containers.get(container)
            if not c or c['status'] != 'exited':
                del self._stopped[container]        # It was thrown away after its work, or runs again
            elif now - at >= SETTLE_S:
                del self._stopped[container]
                self.crashed.emit(container, c['name'])
        names = {f"container:{c['name']}" for c in containers}
        for key in [k for k in self._problems if k.startswith("container:") and k not in names]:
            self.solved(key)

    def _fell_over(self, c: dict, now: float) -> bool:
        """Whether it just stopped with an error, and nobody asked for that here."""
        before = self._containers.get(c['id'])
        ours = max(self._handled.get(c['id'], 0), self._handled.get("", 0)) > now - 120
        return bool(before) and before['status'] == 'running' and c['status'] == 'exited' and not ours \
            and c.get('exit_code') not in FINE_EXITS and not PASSING.match(c['name'])

    def _restarting(self, containers: list[dict]) -> list[Remark]:
        today, found = str(date.fromtimestamp(self._clock())), []
        for c in containers:
            count = c.get('restarts')
            if not isinstance(count, int):
                continue
            day, first = self._restarts.get(c['name'], ("", count))
            if day != today or count < first:       # Made anew, it counts from zero
                self._restarts[c['name']] = today, count
            elif count - first >= RESTARTS:
                found.append(Remark(f"restarts:{c['name']}", f"{c['name']} restarted {count - first} times today",
                                    "Docker keeps starting it again. Its log may say why.", 'containers', tone='warn'))
        return found

    # -- what went wrong ----------------------------------------------------------------------------------
    def may_look_into(self, key: str) -> bool:
        """Whether an agent should be asked about this; counts it when so."""
        now = self._clock()
        looks = [at for at in self._kept['looks'] if at > now - 86400]
        alike = [k for k, at in self._looked_at.items() if k.partition(":")[0] == key.partition(":")[0] and at > now - 86400]
        if len(alike) >= LOOKS_A_KIND and key not in alike:
            return False
        if not self._enabled() or self.silent(key) or len(looks) >= LOOKS_A_DAY or now - self._looked_at.get(key, 0) < AGAIN_S:
            return False
        self._looked_at[key] = now
        self._kept['looks'] = [*looks, now]
        self._save()
        return True

    def report(self, problem: Remark):
        """Something is wrong, or more is known about it."""
        if not self.silent(problem.key):
            self._problems[problem.key] = problem, self._clock()
            self.changed.emit()

    def solved(self, key: str):
        """It is over."""
        if self._problems.pop(key, None):
            self.changed.emit()

    # -- the briefing ----------------------------------------------------------------------------------------
    @property
    def briefed(self) -> str:
        """The last day that had its briefing."""
        return self._kept['briefed']

    def note_briefing(self, day: str):
        """This day had it."""
        self._kept['briefed'] = day
        self._save()

    def snapshot(self) -> dict | None:
        """The current remark for the pages, as a dict: why is the cause where there is one, plain what the rule says."""
        now = self.current
        return {**asdict(now), 'why': now.cause or now.why, 'plain': now.why} if now else None


def certificate_file() -> str:
    """The phone app's certificate."""
    return os.path.join(kept("certs"), "cert.pem")
