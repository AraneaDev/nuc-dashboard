"""
Every setting there is, with its limits: what the command line may change, and how it is checked.
The Settings sheet offers the same ones; a test keeps the limits equal.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from logic.coins import MOST as MOST_COINS
from logic.coins import RATE, USUAL
from logic.news import FEEDS, feed_line, parse_feed
from logic.radio import MOST, STATIONS, parse_station, station_line
from logic.shelves import MOST_SHELVES, parse_shelf
from logic.sites import MOST as MOST_SITES
from logic.sites import parse_site
from pagelist import USUAL_SECONDS
from refusal import Refused
from voices import ENGINES

FIGURE_KEYS = ('cpu', 'ram', 'disk', 'containers', 'heat', 'down', 'up', 'connections', 'updates')
ON, OFF = ('on', 'yes', 'true', '1'), ('off', 'no', 'false', '0')


def switch(text: str) -> bool:
    """On or off, in any of the ways people type it."""
    text = text.lower()
    if text not in ON + OFF:
        raise Refused(f"“{text}” should be on or off.")
    return text in ON


@dataclass(frozen=True)
class Option:
    """One setting: what it is, its usual value and what it may be."""

    about: str
    usual: Any
    low: float = 0
    high: float = 0
    choices: tuple = ()
    count: int = 0                        # For a list: exactly this many
    word: str = ""                         # What it, or each of a list, has to look like
    line: Callable | None = None          # For a list of lines: gives None for one that isn't right
    needs: str = "an address that starts with http"      # What follows the name in such a line

    @property
    def limits(self) -> str:
        """What is allowed, in words."""
        if isinstance(self.usual, bool):
            return "on or off"
        if isinstance(self.usual, list):
            return ("any of " if len(self.choices) != self.count else "") + ", ".join(self.choices) if self.choices else "a list"
        if self.word and "http" in self.word:
            return "an address that starts with http"
        return " or ".join(self.choices) if self.choices else f"{self.low} to {self.high}" if self.high else "text"

    def read(self, words: list[str]):
        """The value someone typed, checked."""
        if isinstance(self.usual, list):
            return self._read_list(words)
        text = " ".join(words).strip()
        if isinstance(self.usual, bool):
            return switch(text)
        if isinstance(self.usual, (int, float)):
            try:
                value = type(self.usual)(text)
            except ValueError:
                raise Refused(f"“{text}” is not a number. It should be {self.limits}.") from None
            if not self.low <= value <= self.high:
                raise Refused(f"{text} is out of range. It should be {self.limits}.")
            return value
        if not text or self.choices and text not in self.choices or self.word and not re.fullmatch(self.word, text):
            raise Refused(f"“{text}” won't do. It should be {self.limits}.")
        return text

    def _read_list(self, words):
        if self.line:
            items = [w.strip() for w in words if w.strip()]
            wrong = next((w for w in items if not self.line(w)), None)
            if wrong:
                raise Refused(f"“{wrong}” needs a name and then {self.needs}.")
        else:
            items = list(dict.fromkeys(w.strip() for word in words for w in word.split(",") if w.strip()))
        if self.choices:
            wrong = next((w for w in items if w not in self.choices), None)
            if wrong:
                raise Refused(f"There is no “{wrong}”. Choose from {', '.join(self.choices)}.")
        wrong = next((w for w in items if self.word and not re.fullmatch(self.word, w)), None)
        if wrong:
            raise Refused(f"“{wrong}” won't do.")
        if not items:
            raise Refused("Give at least one. To go back to the standard, use reset.")
        if self.count and len(items) != self.count:
            raise Refused(f"Give exactly {self.count}, without doubles.")
        if self.high and len(items) > self.high:
            raise Refused(f"At most {self.high} fit.")
        return items


OPTIONS = {
    'alerts.cpu_threshold': Option("Processor busier than this gives an alert (%)", 90, 50, 100),
    'alerts.ram_threshold': Option("Memory fuller than this gives an alert (%)", 95, 50, 100),
    'alerts.disk_threshold': Option("System disk fuller than this gives an alert (%)", 90, 50, 100),
    'alerts.room_gb': Option("Another disk with less room than this, and under 10% free, gives a remark (GB)", 500, 10, 5000),
    'alerts.low_room_gb': Option("Another disk with less room than this, and under 5% free, gives an alert (GB)", 100, 5, 1000),
    'alerts.temp_threshold': Option("Processor hotter than this gives an alert (°C)", 85, 60, 100),
    'alerts.cooldown_seconds': Option("Wait before repeating the same alert", 300, 60, 1800),
    'display.rotation_interval': Option("Seconds a page stays when it has no time of its own", USUAL_SECONDS, 10, 300),
    'display.story_seconds': Option("Seconds each news story stays", 30, 10, 300),
    'display.hold_minutes': Option("Minutes a page stays after a touch", 60, 1, 240),
    'display.paused': Option("Pages don't turn by themselves", False),
    'ui.text_size': Option("Size of the text", 'normal', choices=('normal', 'large')),
    'ui.figures': Option("The four figures on Home, in order", ['cpu', 'ram', 'disk', 'containers'], choices=FIGURE_KEYS, count=4),
    'ui.quotes': Option("Order of the quotes on Markets: the coins and eurusd", [*USUAL, RATE], high=MOST_COINS + 1),
    'ui.containers': Option("Names of containers to put first", []),
    'night.enabled': Option("The screen goes dark at night", True),
    'night.start': Option("Hour the night starts", 23, 0, 23),
    'night.end': Option("Hour the night ends", 7, 0, 23),
    'night.idle_minutes': Option("Minutes without a touch before it goes dark", 10, 1, 120),
    'assistant.remarks': Option("Point out by itself what is worth a look", True),
    'assistant.briefing': Option("A briefing at the first touch in the morning", True),
    'assistant.ai': Option("The chosen agent writes along with the briefing and looks into problems", True),
    'assistant.logins': Option("Let the assistant read who logged in on this machine, on a view that shows it", False),
    'reminders.before': Option("Minutes an appointment is told ahead; 0 for not at all", 30, 0, 240),
    'hearing.enabled': Option("Let paired phones talk to the dashboard; a model on this machine writes down what they say", False),
    'voice.enabled': Option("Say reminders, the briefing, a finished timer and urgent alerts aloud", False),
    'voice.muted': Option("Keep the voice silent for now", False),
    'voice.engine': Option("What speaks: a model on this machine, or a speech server elsewhere", 'kokoro', choices=tuple(ENGINES)),
    'voice.voice': Option("Which voice, such as bm_george", 'bm_george', word=r"[\w.\-]{1,80}"),
    'voice.name': Option("What the voice calls itself", "", word=r"[^\W\d_][^\W\d_ '.\-]{0,19}"),
    'voice.server': Option("Address of a speech server, for the engine “server”", "", word=r"https?://\S{1,300}"),
    'voice.volume': Option("How loud the voice is, within the volume of the system (%)", 90, 5, 100),
    'voice.appointments': Option("Say appointments aloud as well, for anyone in the room to hear", False),
    'throttle.weather_seconds': Option("Seconds between weather updates", 1800, 300, 7200),
    'throttle.crypto_seconds': Option("Seconds between crypto prices", 300, 60, 1800),
    'throttle.news_seconds': Option("Seconds between news updates", 600, 300, 3600),
    'throttle.fx_seconds': Option("Seconds between euro rates", 3600, 600, 7200),
    'throttle.container_stats_seconds': Option("Seconds between container figures", 10, 5, 60),
    'location.name': Option("Name of the place for the weather", ""),
    'location.latitude': Option("Latitude for the weather", 0.0, -90, 90),
    'location.longitude': Option("Longitude for the weather", 0.0, -180, 180),
    'location.units': Option("Celsius and km/h, or Fahrenheit and mph", 'metric', choices=('metric', 'imperial')),
    'crypto.coins': Option("Coins to follow, by name (bitcoin) or ticker (BTC)", list(USUAL), high=MOST_COINS),
    'news.feeds': Option("News feeds: each “tech Wired https://…”", [feed_line(f) for f in FEEDS], line=parse_feed),
    'radio.stations': Option("Radio stations: each “FIP https://…”", [station_line(s) for s in STATIONS], high=MOST,
                             line=parse_station),
    'music.enabled': Option("Play your own music on this machine's speaker", False),
    'music.folders': Option("Folders with your music: each “Albums /mnt/nas/Music/Albums”", [], high=MOST_SHELVES, line=parse_shelf,
                            needs="a path that starts with /"),
    'music.skip': Option("Names of folders in them to leave out", [], high=20, word=r"[^/]{1,60}"),
    'services.check_list': Option("Services that give an alert when they stop, by their systemd name", ['docker', 'ssh'], high=20,
                                  word=r"[\w@][\w@.:\-]*"),
    'photos.seconds': Option("Seconds each photo stays", 60, 10, 3600),
    'sites.list': Option("Websites to watch: each “My site https://…”", [], high=MOST_SITES, line=parse_site),
}


def option(key: str) -> Option:
    """Refused for one that doesn't exist, with a hint at the one that was meant."""
    if key not in OPTIONS:
        near = [k for k in OPTIONS if key and key.lower() in k]
        raise Refused(f"There is no setting “{key}”." + (f" Did you mean {' or '.join(near[:3])}?" if near else
                                                         " “nucdash get” lists them all."))
    return OPTIONS[key]


def value_of(config, key: str):
    """What the config says, or else the usual value."""
    value = config.get_nested(*key.split("."))
    return option(key).usual if value is None or value == [] else value


def is_over(limits: dict | None, figure: str, value: float) -> bool:
    """Whether cpu, ram or temp is at its limit or past it. limits: the config section 'alerts', as far as somebody chose."""
    key = f'{figure}_threshold'
    return value >= (limits or {}).get(key, OPTIONS[f'alerts.{key}'].usual)


def value_text(value) -> str:
    """The way the command line shows a value."""
    if isinstance(value, bool):
        return "on" if value else "off"
    return ", ".join(value) if isinstance(value, list) else str(value)
