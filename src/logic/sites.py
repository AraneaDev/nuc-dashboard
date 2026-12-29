"""
Are your websites up? A look at each address every minute, on a side thread.

A site is down when it doesn't answer, says that it is broken, or can't find the page. "Log in first" counts as up.
One miss is not enough: a site is only called down after two in a row.
"""

import ipaddress
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from urllib.parse import urlsplit

import requests

logger = logging.getLogger(__name__)

EVERY, PATIENCE = 60, 10       # Seconds
MOST = 10                      # As many as fit the sheet
LONGEST_NAME = 24
MISSES = 2
ANSWERS = {401, 402, 403, 405, 406, 407, 429}      # It is there, only not for us
HEADERS = {'User-Agent': "Mozilla/5.0 (X11; Linux x86_64) uptime check"}


def parse_site(line) -> tuple[str, str] | None:
    """ "My site https://example.org" as a name and an address; None when it isn't one."""
    if not isinstance(line, str):
        return None
    name, _, url = " ".join(line.split()).rpartition(" ")
    try:
        parts = urlsplit(url)
        good = parts.scheme in ('http', 'https') and parts.hostname and not parts.username and (parts.port is None or parts.port)
    except ValueError:
        return None
    return (name[:LONGEST_NAME].strip(), url) if name and good else None


def read_sites(lines) -> list[tuple[str, str]]:
    """The sites in the config, each address once."""
    found = [s for s in map(parse_site, lines if isinstance(lines, list) else []) if s]
    return list({url: (name, url) for name, url in found}.values())[:MOST]


def site_line(site: tuple[str, str]) -> str:
    """The way the config writes a site down."""
    return f"{site[0]} {site[1]}"


def is_near(url: str) -> bool:
    """On this machine or the home network: reachable without the internet, and often with a certificate of its own."""
    host = urlsplit(url).hostname or ""
    try:
        return not ipaddress.ip_address(host).is_global
    except ValueError:
        return "." not in host or host.endswith((".local", ".lan", ".home", ".internal", ".home.arpa"))


@dataclass(frozen=True)
class Site:
    """A website, and how it was the last time."""

    name: str
    url: str
    up: bool | None = None         # None: not known (yet)
    ms: int | None = None          # How long the answer took
    why: str = ""                  # What is wrong
    since: float = 0               # When it went up or down
    misses: int = 0


def look(url: str) -> tuple[bool, int | None, str]:
    """Whether it answers, in how many milliseconds, and else what is wrong."""
    try:
        # Only the head of the answer is read; for our own network the certificate doesn't matter
        with requests.get(url, headers=HEADERS, timeout=PATIENCE, stream=True, verify=not is_near(url)) as answer:
            code, ms = answer.status_code, round(answer.elapsed.total_seconds() * 1000)
    except requests.exceptions.SSLError:
        return False, None, "its certificate isn't valid"
    except requests.exceptions.Timeout:
        return False, None, "no answer in time"
    except requests.exceptions.RequestException:
        return False, None, "it can't be reached"
    if code < 400 or code in ANSWERS:
        return True, ms, ""
    return False, ms, "the page isn't there" if code in (404, 410) else f"it gives error {code}"


class SiteMonitor:
    """Looks at the sites, and remembers since when each is up or down."""

    def __init__(self, look=look, clock=time.time):
        self._look, self._clock = look, clock
        self._known: dict[str, Site] = {}
        self._asked: list = []
        self._due = 0.0
        self._lock = threading.Lock()

    def due(self, sites: list[tuple[str, str]]) -> bool:
        """Every minute, and at once when the list changed."""
        return bool(sites) and (time.monotonic() >= self._due or sites != self._asked)

    def snapshot(self, sites: list[tuple[str, str]]) -> list[dict]:
        """As the screens show them, in the order of the list."""
        with self._lock:
            known = dict(self._known)
        return [asdict(Site(name, url) if url not in known else Site(**{**known[url].__dict__, 'name': name})) for name, url in sites]

    def refresh(self, sites: list[tuple[str, str]], online: bool = True) -> list[str]:
        """One round. Returns what is worth a message. Without internet only the home network tells something."""
        self._asked, self._due = list(sites), time.monotonic() + EVERY
        to_ask = [(name, url) for name, url in sites if online or is_near(url)]
        with ThreadPoolExecutor(max_workers=MOST) as pool:
            answers = list(pool.map(lambda s: self._look(s[1]), to_ask))
        messages, found = [], {}
        for (name, url), answer in zip(to_ask, answers, strict=True):
            found[url], message = self._weigh(self._known.get(url) or Site(name, url), name, *answer)
            messages += [message] * bool(message)
        with self._lock:
            self._known = {url: found.get(url) or Site(name, url) for name, url in sites}
        return messages

    def _weigh(self, before: Site, name: str, up: bool, ms, why: str) -> tuple[Site, str]:
        now, url = self._clock(), before.url
        if up:
            back = before.up is False
            return Site(name, url, True, ms, since=before.since if before.up else now), f"{name} is back" if back else ""
        misses = before.misses + 1
        if misses < MISSES:         # Perhaps only a hiccup: it stays as it was
            return Site(name, url, before.up, before.ms, before.why, before.since, misses), ""
        fresh = before.up is not False
        return Site(name, url, False, ms, why, now if fresh else before.since, misses), \
            f"{name} is down: {why}" if fresh else ""
