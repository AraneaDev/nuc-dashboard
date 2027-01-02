"""
Words and numbers for the pages and the phone: sizes, ages, prices, weather, and what a
DataWorker snapshot says about disks and temperature. Nothing here needs a screen.
"""

import re
import time
from datetime import date, datetime


def day_text(day: date) -> str:
    """Saturday 2 January."""
    return f"{day:%A} {day.day} {day:%B}"


def breakable(text: str) -> str:
    """With places in long words where a line may end, which don't show."""
    return re.sub(r"(\S{20})(?=\S)", "\\1\u200b", text)


def fmt_bytes(n: float, digits: int = 1) -> str:
    """In steps of 1000, as disks and networks are sold. digits only counts from MB up."""
    n = float(n or 0)
    unit = "B"
    for bigger in ("KB", "MB", "GB", "TB", "PB"):
        if abs(n) < 1000:
            break
        n, unit = n / 1000, bigger
    return f"{n:.{0 if unit in ('B', 'KB') else digits}f} {unit}"


def fmt_size(n: float) -> str:
    """ "1.2 GB", but "429 MB": beyond a hundred the decimal says nothing."""
    number, unit = fmt_bytes(n).split()
    return f"{float(number):.0f} {unit}" if abs(float(number)) >= 100 or number.endswith(".0") else f"{number} {unit}"


def fmt_rate(bytes_per_s: float) -> str:
    """ "1.2 MB/s"."""
    return fmt_bytes(bytes_per_s) + "/s"


def fmt_duration(seconds: float) -> str:
    """The two largest units: "3 days, 4 h", "2 h 5 min" or "7 min"."""
    seconds = int(seconds or 0)
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    if days:
        return f"{days} day{'s' if days != 1 else ''}, {hours} h"
    if hours:
        return f"{hours} h {minutes} min"
    return f"{minutes} min"


def fmt_ago(ts) -> str:
    """ "5 min ago", "yesterday" or "on 3 Jan", for a unix timestamp or datetime."""
    if not ts:
        return ""
    if isinstance(ts, datetime):
        ts = ts.timestamp()
    delta = max(0, time.time() - float(ts))
    if delta < 90:
        return "just now"
    if delta < 3600:
        return f"{int(delta // 60)} min ago"
    if delta < 86400:
        return f"{int(delta // 3600)} h ago"
    if delta < 7 * 86400:
        days = int(delta // 86400)
        return "yesterday" if days == 1 else f"{days} days ago"
    when = datetime.fromtimestamp(float(ts))
    return f"on {when.day} {when.strftime('%b')}"


# Seconds after which a source is worth calling old: several missed refreshes
ALL_FINE = "Everything is running normally"
STALE_AFTER = {'weather': 2 * 3600, 'news': 3600, 'crypto': 1800, 'crypto_news': 3600, 'fx': 6 * 3600}


def stale_note(data: dict, source: str) -> str:
    """ "Last updated 3 h ago" once a source has missed several refreshes, else ""."""
    at = (data.get('updated_at') or {}).get(source)
    if not at or time.time() - at < STALE_AFTER[source]:
        return ""
    return f"Last updated {fmt_ago(at)}"


def since_start(values) -> list:
    """The rolling buffers start full of zeros; leave those out instead of drawing a flat line."""
    values = list(values or [])
    first = next((i for i, v in enumerate(values) if v), len(values))
    return [None] * first + values[first:]


def updates_text(updates: dict | None, short: bool = False) -> str:
    """ "14 updates waiting, reboot needed to finish earlier ones", or "" when apt can't say."""
    updates = updates or {}
    count, parts = updates.get('count'), []
    if count is not None:
        parts.append(f"{count} update{'s' if count != 1 else ''} waiting" if count else "Up to date")
    if updates.get('reboot'):
        parts.append("reboot needed" if short else "reboot needed to finish earlier ones")
    return ", ".join(parts)


def context_line(data: dict) -> str:
    """What stands under the verdict on Home: uptime, and updates when something is waiting."""
    parts = [f"Up {fmt_duration(data.get('uptime'))}"]
    updates = data.get('updates') or {}
    if updates.get('reboot'):
        parts.append("reboot needed to finish updates")
    elif updates.get('count'):
        parts.append(updates_text(updates))
    return ", ".join(parts)


def compact_eur(n) -> str:
    """ "€1.2T", for market caps and volumes."""
    n = float(n or 0)
    for unit, div in (("T", 1e12), ("B", 1e9), ("M", 1e6), ("K", 1e3)):
        if n >= div:
            return f"€{n / div:.1f}{unit}"
    return f"€{n:.0f}"


def fmt_price(value: float | None) -> str:
    """Euros: whole above a thousand, four decimals below one."""
    if value is None:
        return "–"
    if value >= 1000:
        return f"€{value:,.0f}"
    if value >= 1:
        return f"€{value:,.2f}"
    return f"€{value:.4f}"


# What the weather codes of the WMO mean
WMO = {
    0: "Clear sky", 1: "Mostly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Fog", 48: "Freezing fog",
    51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle",
    56: "Freezing drizzle", 57: "Freezing drizzle",
    61: "Light rain", 63: "Rain", 65: "Heavy rain",
    66: "Freezing rain", 67: "Freezing rain",
    71: "Light snow", 73: "Snow", 75: "Heavy snow", 77: "Snow grains",
    80: "Rain showers", 81: "Rain showers", 82: "Heavy showers",
    85: "Snow showers", 86: "Snow showers",
    95: "Thunderstorm", 96: "Thunderstorm, hail", 99: "Thunderstorm, hail",
}

# Weather code -> icon in assets/img/weather
WEATHER_ICONS = [
    ({0, 1}, "clear"), ({2}, "partly"), ({3}, "cloud"), ({45, 48}, "fog"),
    ({51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82}, "rain"),
    ({71, 73, 75, 77, 85, 86}, "snow"), ({95, 96, 99}, "storm"),
]


def weather_icon(code, night: bool = False) -> str:
    """Icon name for a WMO weather code."""
    try:
        code = int(code)
    except (TypeError, ValueError):
        return "cloud"
    name = next((icon for codes, icon in WEATHER_ICONS if code in codes), "cloud")
    return "night" if name == "clear" and night else name


COMPASS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]


def weather_text(code) -> str:
    """A WMO weather code in words."""
    try:
        return WMO.get(int(code), "–")
    except (TypeError, ValueError):
        return "–"


def degrees(value: float) -> str:
    """A temperature, in whole degrees. Just under zero is 0°, not -0°."""
    return f"{round(value)}°"


def day_temps(daily: dict, day: int) -> str:
    """The high and low of a day in the forecast, with a dash where the forecast leaves one out."""
    values = [(daily.get(key) or [])[day:day + 1] for key in ('temperature_2m_max', 'temperature_2m_min')]
    return " ".join(degrees(v[0]) if v and v[0] is not None else "–" for v in values)


def wind_text(weather: dict, alone: bool = True) -> str:
    """ "Wind 22 km/h SW", in the unit of the forecast. alone: False when it goes on after a comma."""
    now = weather.get('current_weather') or {}
    unit = "mph" if (weather.get('current_weather_units') or {}).get('windspeed', "").startswith("mp") else "km/h"
    return f"{'W' if alone else 'w'}ind {now.get('windspeed') or 0:.0f} {unit} {compass(now.get('winddirection'))}".rstrip()


def freezing(weather: dict) -> float:
    """The temperature at which water freezes, in the unit of the forecast."""
    return 32 if (weather.get('hourly_units') or {}).get('temperature_2m') == "°F" else 0


def compass(degrees) -> str:
    """Where the wind comes from, as one of eight letters; "" when unknown."""
    try:
        return COMPASS[int((float(degrees) + 22.5) // 45) % 8]
    except (TypeError, ValueError):
        return ""


REMOTE_FSTYPES = {'cifs', 'smb3', 'smbfs', 'nfs', 'nfs4', 'sshfs', 'fuse.sshfs', 'fuse.rclone', 'davfs', '9p'}


def is_remote(disk: dict) -> bool:
    """Network shares (NAS, NFS, SSHFS): shown, but not part of this machine's health."""
    device = disk.get('device') or ''
    return (disk.get('fstype') or '').lower() in REMOTE_FSTYPES \
        or device.startswith('//') or (':' in device and not device.startswith('/'))


def real_disks(disk_detailed) -> list[dict]:
    """Deduplicated disks worth showing (skips tiny boot partitions) with a friendly name.

    Each disk gets 'remote': True when it is a network share.
    """
    seen, disks = set(), []
    for d in disk_detailed or []:
        mount = d.get('mountpoint') or d.get('mount') or '/'
        if mount in seen or (d.get('total') or 0) < 5e9:
            continue
        seen.add(mount)
        if mount == '/':
            name = "System disk"
        else:
            tail = mount.rstrip('/').rsplit('/', 1)[-1]
            name = tail.upper() if len(tail) <= 4 else tail.capitalize()
        disks.append({**d, 'mountpoint': mount, 'name': name, 'remote': is_remote(d)})
    return disks


def disk_tone(percent: float) -> str | None:
    """Amber from 80% full, red from 90%."""
    if percent >= 90:
        return 'fault'
    if percent >= 80:
        return 'warn'
    return None


def busiest(programs: list[dict] | None, resting: bool = False) -> list[dict]:
    """By processor and then by memory. resting: also those that use neither."""
    return sorted((p for p in programs or [] if resting or p.get('cpu_percent') or p.get('memory_percent')),
                  key=lambda p: (p.get('cpu_percent') or 0, p.get('memory_percent') or 0), reverse=True)


def memory_text(program: dict, ram: dict) -> str:
    """How much of the memory a program has."""
    return fmt_bytes((program.get('memory_percent') or 0) / 100 * (ram.get('total') or 0), 0)


def max_temp(temps) -> float:
    """The hottest sensor in °C; 0 without any."""
    vals = [t for t in (temps or []) if isinstance(t, (int, float))]
    return max(vals) if vals else 0.0


# ------------------------------------------------------------------------------------------- the journal
DENIED = re.compile(r'apparmor="DENIED" operation="(\w+)".*? profile="([^"]+)"(?:.*? name="([^"]+)")?')
BLOCKED = re.compile(r"\[UFW BLOCK\] IN=(\w*).*? SRC=(\S+) DST=(\S+)(?:.*? DPT=(\d+))?")
STAMP = re.compile(r"^audit: type=\d+ audit\([\d.:]+\): ")
COUNTED = re.compile(r"0x[0-9a-f]+|\d+", re.IGNORECASE)


def plain_log(message: str) -> str:
    """A line of the journal on one line, with the two the kernel repeats most in words."""
    message = " ".join((message or "").split())
    denied, blocked = DENIED.search(message), BLOCKED.search(message)
    if denied:
        doing, program, file = denied.groups()
        return f"AppArmor kept “{program}” from {file}" if file else f"AppArmor stopped “{program}”: {doing}"
    if blocked:
        card, source, to, port = blocked.groups()
        return f"Firewall blocked {source}" + (f" on port {port}" if port else f" to {to}") + (f", {card}" if card else "")
    return STAMP.sub("", message)


def group_logs(entries: list[dict]) -> list[list[dict]]:
    """Lines that say the same apart from their numbers go together, newest first, where the newest of them stood."""
    found = {}
    for entry in entries:
        words = plain_log(entry.get('message'))
        # An address is what such a line is about, so there the numbers count
        shape = words if words.startswith("Firewall blocked") else COUNTED.sub("#", words)
        found.setdefault((entry.get('source'), entry.get('level'), shape), []).append(entry)
    return list(found.values())
