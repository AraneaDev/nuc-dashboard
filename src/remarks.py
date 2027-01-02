"""
The rules for what is worth pointing out: trends, loose ends and practical matters. Each gives remarks; whether they show is up to
Attention.
"""

import os
from dataclasses import dataclass
from datetime import date, datetime
from itertools import pairwise

from calendars import day_start
from files import kept
from wording import degrees, fmt_bytes, freezing, real_disks

UPDATES_DAYS, REBOOT_DAYS, FULL_DAYS, CERTIFICATE_DAYS = 14, 3, 30, 21
PACE_DAYS, LEAST_DAYS = 14, 4       # The pace at which a disk fills: over the last two weeks, and never of fewer days
LITTLE, VERY_LITTLE = 0.10, 0.05    # The share of a disk that is free, for it to count as little
ROOM_GB, LOW_ROOM_GB = 500, 100     # And what that has to be less than
READ_ONLY = ('iso9660', 'udf', 'erofs')     # A disc is always full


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
    midnight = day_start(here.date())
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


def certificate_file() -> str:
    """The phone app's certificate."""
    return os.path.join(kept("certs"), "cert.pem")
