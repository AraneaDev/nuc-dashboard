"""
Radio stations for the Media page: the standard ones, and finding others. In the config a line is a name and an address.
"""

import logging
import re

import requests

from theme import HIGHLIGHT, TEXT
from version import VERSION

logger = logging.getLogger(__name__)

SOMA, SOMA_LOGO = "https://ice2.somafm.com/{}-128-mp3", "https://somafm.com/img3/{}-400.jpg"

# What anyone can listen to, wherever they live
STATIONS = [
    ("Radio Paradise", "https://stream.radioparadise.com/mp3-128"),
    ("BBC World Service", "https://stream.live.vc.bbcmedia.co.uk/bbc_world_service"),
    ("NPR", "https://npr-ice.streamguys1.com/live.mp3"),
    ("FIP", "https://icecast.radiofrance.fr/fip-midfi.mp3"),
    ("FIP Jazz", "https://icecast.radiofrance.fr/fipjazz-midfi.mp3"),
    ("Swiss Classic", "https://stream.srg-ssr.ch/m/rsc_de/mp3_128"),
    ("Groove Salad", SOMA.format("groovesalad")),
    ("Drone Zone", SOMA.format("dronezone")),
    ("Indie Pop Rocks", SOMA.format("indiepop")),
    ("Secret Agent", SOMA.format("secretagent")),
    ("Lush", SOMA.format("lush")),
    ("Deep Space One", SOMA.format("deepspaceone")),
    ("Sonic Universe", SOMA.format("sonicuniverse")),
    ("Boot Liquor", SOMA.format("bootliquor")),
]
# The standard list until 1.0; upgrade.py writes it down for who had it
DUTCH = [
    ("NPO Radio 2", "https://icecast.omroep.nl/radio2-bb-mp3"),
    ("NPO 3FM", "https://icecast.omroep.nl/3fm-bb-mp3"),
    ("Radio 538", "https://playerservices.streamtheworld.com/api/livestream-redirect/RADIO538.mp3"),
    ("Qmusic", "https://stream.qmusic.nl/qmusic/mp3"),
    ("Sky Radio", "https://playerservices.streamtheworld.com/api/livestream-redirect/SKYRADIO.mp3"),
    ("NPO Radio 1", "https://icecast.omroep.nl/radio1-bb-mp3"),
    ("BNR Nieuwsradio", "https://stream.bnr.nl/bnr_mp3_128_20"),
    ("BBC World Service", "https://stream.live.vc.bbcmedia.co.uk/bbc_world_service"),
    ("NPO Klassiek", "https://icecast.omroep.nl/radio4-bb-mp3"),
    ("Groove Salad", "https://ice2.somafm.com/groovesalad-128-mp3"),
    ("Drone Zone", "https://ice2.somafm.com/dronezone-128-mp3"),
    ("KINK", "https://playerservices.streamtheworld.com/api/livestream-redirect/KINK.mp3"),
    ("Radio Veronica", "https://playerservices.streamtheworld.com/api/livestream-redirect/VERONICA.mp3"),
    ("Arrow Classic Rock", "https://stream.player.arrow.nl/arrowcr"),
]
MOST = 15  # What fits on the page
DIRECTORY = "https://all.api.radio-browser.info/json/stations/search"
PLAYABLE = {'MP3', 'AAC', 'AAC+'}       # What every cast device plays
LONGEST = 40
SHOWN = 8       # Of what was found

NPO = "https://www.{}.nl/apple-touch-icon.png"
LOGOS = {
    "NPO Radio 2": NPO.format("nporadio2"),
    "NPO 3FM": NPO.format("npo3fm"),
    "NPO Radio 1": NPO.format("nporadio1"),
    "NPO Klassiek": NPO.format("npoklassiek"),
    "Radio 538": "https://lh6.ggpht.com/Erk3qAjj5KgecFCC0FNjYfdjUI1foRAs980wR5AdxKDEPUOWs-KV9sLV0fbNLszc4wo=w300",
    "Qmusic": "https://cdn-profiles.tunein.com/s87683/images/logod.png",
    "Sky Radio": "https://ctfimages.talparad.io/THnBtZH5I5RABCOp9WPpI/0d5fa4e65d6fd1e3e9d349088fecaed3/"
                 "Sky_radio_-_512x512.jpg",
    "BBC World Service": "https://www.celsoazevedo.com/files/2026/bbc-world-service.png",
    "Groove Salad": SOMA_LOGO.format("groovesalad"),
    "Drone Zone": SOMA_LOGO.format("dronezone"),
    "Indie Pop Rocks": SOMA_LOGO.format("indiepop"),
    "Secret Agent": SOMA_LOGO.format("secretagent"),
    "Lush": SOMA_LOGO.format("lush"),
    "Deep Space One": SOMA_LOGO.format("deepspaceone"),
    "Sonic Universe": SOMA_LOGO.format("sonicuniverse"),
    "Boot Liquor": SOMA_LOGO.format("bootliquor"),
    "KINK": "https://kink.nl/static/apple-touch-icon.png",
    "Radio Veronica": "https://cmde4gpbhib.b-cdn.net/w_320,h_320,q_85/4k3hucsw1kfn-radio-veronica-programma-thumbnail.jpg",
}
# Names too long to stand under a tile
SHORT = {"Radio Veronica": "Veronica", "BNR Nieuwsradio": "BNR", "BBC World Service": "BBC World",
         "Arrow Classic Rock": "Arrow Rock", "NPO Radio 1": "Radio 1", "NPO Radio 2": "Radio 2",
         "NPO Klassiek": "Klassiek", "Groove Salad": "Groove", "Radio Paradise": "Paradise", "Indie Pop Rocks": "Indie Pop",
         "Deep Space One": "Deep Space", "Sonic Universe": "Sonic"}
# Stations without a usable logo: short name, paper, ink
LETTERS = {"Radio Paradise": ("RP", HIGHLIGHT, TEXT), "NPR": ("npr", "#1d2a4d", "#ffffff"), "FIP": ("fip", "#e2007a", "#ffffff"),
           "FIP Jazz": ("fip jazz", "#7a2d8f", "#ffffff"), "Swiss Classic": ("SC", "#8f1d1d", "#ffffff"),
           "BNR Nieuwsradio": ("BNR", "#ffd200", "#111111"), "Arrow Classic Rock": ("ARROW", "#c8102e", "#ffffff")}


def station_line(station) -> str:
    """The way the config writes a station down."""
    return " ".join(station)


def parse_station(line: str) -> tuple[str, str] | None:
    """Its name and address; None for a line that isn't right."""
    name, _, url = line.strip().rpartition(" ")
    return (name.strip(), url) if name.strip() and url.startswith(("http://", "https://")) else None


def stations(lines=None) -> list[tuple[str, str]]:
    """The stations on the page; no lines means the standard list."""
    return ([s for s in map(parse_station, lines or []) if s] or STATIONS)[:MOST]


def _tidy(name: str) -> str:
    """The name without the signs around it and the words some stations add to be found more often."""
    name = re.sub(r"\s+", " ", name).strip(" -#*_|~.")
    if len(name) > 26:
        name = re.split(r" [-|#–•]+ | -+$", name)[0]
    return name if len(name) <= LONGEST else name[:LONGEST].rsplit(" ", 1)[0].rstrip(" ,-")


def find_stations(words: str, get=requests.get) -> list[dict]:
    """Stations with this name or this kind of music, the best known first: name, where (country and quality) and url."""
    found, seen = [], set()
    for how in ('name', 'tag'):
        try:
            answer = get(DIRECTORY, timeout=10, headers={'User-Agent': f"NUC-Dashboard/{VERSION}"}, params={
                how: words.strip().lower() if how == 'tag' else words.strip(), 'limit': 30, 'hidebroken': 'true',
                'order': 'clickcount', 'reverse': 'true'})
            answer.raise_for_status()
            stations = answer.json()
        except (requests.RequestException, ValueError) as e:
            logger.warning(f"The list of stations didn't answer: {type(e).__name__}")
            continue
        for s in stations:
            name = _tidy(s.get('name') or "")
            url = (s.get('url_resolved') or s.get('url') or "").strip()
            if s.get('codec') not in PLAYABLE or " " in url or not parse_station(f"{name} {url}") or name.lower() in seen:
                continue
            seen.add(name.lower())
            quality = f"{s['bitrate']} kbps" if s.get('bitrate') else ""
            found.append({'name': name, 'where': ", ".join(filter(None, ((s.get('country') or "").removeprefix("The "), quality))), 'url': url})
        if len(found) >= SHOWN:
            break
    return found[:SHOWN]


def content_type(url: str) -> str:
    """What a TV wants to know about a stream before it plays it."""
    if ".m3u8" in url:
        return "application/x-mpegURL"
    return "audio/aac" if "aac" in url.rsplit("/", 1)[-1].lower() else "audio/mpeg"


def letters(name: str) -> tuple[str, str, str]:
    """What stands in for a logo: a few letters, the tile's colour and the ink."""
    return LETTERS.get(name) or ("".join(w[0] for w in name.split()[:3]).upper(), HIGHLIGHT, TEXT)
