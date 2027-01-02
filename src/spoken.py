"""
From a spoken sentence to a command: timers, reminders, pages, music and a few questions, in English and Dutch.

Only a sentence that is understood as a whole counts. Anything else gives None and goes to an agent, which can ask back.
Nothing in here restarts or stops a part of the server.
"""

import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from difflib import SequenceMatcher

from moments import DAYS, read_when
from pagelist import SHEETS
from refusal import Refused
from songs import folded

ONES = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
        "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19}
TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
EEN = {"een": 1, "één": 1, "twee": 2, "drie": 3, "vier": 4, "vijf": 5, "zes": 6, "zeven": 7, "acht": 8, "negen": 9, "tien": 10, "elf": 11, "twaalf": 12,
       "dertien": 13, "veertien": 14, "vijftien": 15, "zestien": 16, "zeventien": 17, "achttien": 18, "negentien": 19}
TIEN = {"twintig": 20, "dertig": 30, "veertig": 40, "vijftig": 50, "zestig": 60, "zeventig": 70, "tachtig": 80, "negentig": 90}
NUMBERS = {**ONES, **TENS, **EEN, **TIEN, "hundred": 100, "honderd": 100,
           **{f"{ten}{gap}{one}": t + o for ten, t in TENS.items() for one, o in ONES.items() if o < 10 for gap in " -"},
           **{f"{one}{'ën' if one.endswith('e') else 'en'}{ten}": t + o for ten, t in TIEN.items() for one, o in EEN.items() if o < 10}}
N = rf"\b([0-9]{{1,3}}|{'|'.join(sorted(NUMBERS, key=len, reverse=True))})\b"
UNITS = {'seconds?|seconden?': 's', 'min|minutes?|minuten|minuut': 'm', 'hours?|uur|uren': 'h', 'days?|dag|dagen': 'd'}
DAGEN = ("maandag", "dinsdag", "woensdag", "donderdag", "vrijdag", "zaterdag", "zondag")
DUTCH = re.compile(r"\b(herinner|zet|het|een|om|morgen|vandaag|vanavond|vanmiddag|elke|uur|maak|speel|mij|dat|" + "|".join(DAGEN) + r")\b", re.I)
MONTH = "january|february|april|june|july|august|september|october|november|december|januari|februari|maart|mei|juni|juli|augustus|oktober"
A_DATE = re.compile(rf"\b(?:{MONTH})\b|\b(?:march|may) (?:the )?[0-9]|[0-9](?:st|nd|rd|th)? (?:of )?(?:march|may)\b", re.I)     # Left to an agent
SPAN = r"((?:[0-9]+[smhd])+)"

# When an hour is one after noon
LATE = re.compile(r"\b(?:in the (?:evening|afternoon)|(?:tomorrow|day) (?:evening|afternoon|night)|tonight|this (?:evening|afternoon)|"
                  r"'?s (?:avonds|middags)|van(?:avond|middag)|\w+(?:avond|middag))\b", re.I)
NAME_LIKE = 0.6         # How much the first word has to look like the name of the voice
HELLO = r"(?:hey|hi|hello|ok|okay|hé|hee|hoi|hallo)"
POLITE = r"(?:please|can you|could you|would you|will you|kun je|kan je|wil je|zou je|even|eens|graag|alsjeblieft|alstublieft|now|nu)"
# Said around a timer without meaning anything else
AROUND_TIMER = {"set", "start", "make", "run", "put", "a", "an", "the", "my", "for", "of", "to", "on", "timer", "with", "in", "it",
                "op", "van", "voor", "zet", "zetten", "maak", "een", "de", "mijn", "met"}
PAGES = {'home': "home|start|clock|klok|startpagina", 'remote': "media|music|muziek|radio|remote", 'system': "system|systeem", 'containers': "containers|docker",
         'network': "network|netwerk|internet", 'markets': "markets|crypto|koersen|markten|bitcoin", 'news': "news|nieuws", 'logs': "logs|log|logboek",
         'ai': "ai|a i", 'calendar': "calendar|agenda|kalender|schedule", 'controls': "controls|bediening"}
# Whole sentences that mean one command
PHRASES = (
    (r"(?:how is|hows|how are) (?:the )?(?:server|everything|things|it)(?: doing| going| running)?|"
     r"(?:is )?(?:the )?(?:server|everything) (?:ok|okay|all right|alright|fine)|"
     r"(?:server )?status|hoe (?:gaat|is) het(?: met)?(?: de)? ?(?:server)?|is alles (?:goed|oke|in orde)(?: met de server)?", ['status']),
    (r"undo(?: that| it)?|take (?:that|it) back|maak (?:dat|het) ongedaan|ongedaan maken", ['undo']),
    (r"(?:run |do |start )?(?:a |the )?speed ?test|(?:measure|test) (?:the |my )?(?:internet|connection)(?: speed| connection)?|"
     r"(?:doe )?(?:een )?(?:speedtest|snelheidstest)|"
     r"(?:meet|test) (?:het |de |mijn )?(?:internet|verbinding|internetsnelheid)", ['speedtest']),
    (r"(?:show |read |open |give )?(?:me )?(?:the |my )?(?:morning )?briefing|(?:toon |geef )?(?:me )?(?:de )?(?:ochtend)?briefing", ['briefing']),
    (r"good ?night|(?:turn (?:off )?)?(?:the )?screen off|turn off the screen|(?:go )?dark|"
     r"welterusten|goede ?nacht|slaap lekker|(?:zet |doe )?(?:het )?scherm uit", ['dark']),
    (r"(?:what is|whats|how is|hows) the weather(?: like)?(?: today| outside| now)?|(?:the )?weather|(?:wat is|hoe is) het weer(?: vandaag| buiten)?|"
     r"wat voor weer is het(?: vandaag| buiten)?|(?:het )?weer", ['weather']),
    (r"thanks?(?: you)?(?: very much| so much| a lot)?|dank ?(?:je|u)(?: wel)?|bedankt", ['thanks']),
)
NEXT = r"(?:play |skip to )?(?:the )?next(?: song| one| track)?|skip(?: this| it)?(?: song| one| track)?|(?:speel )?(?:het |de )?volgende?(?: nummer| liedje)?"
BEFORE = r"(?:play |go back to )?(?:the )?previous(?: song| one| track)?|(?:speel )?(?:het |de )?vorige?(?: nummer| liedje)?"
MUSIC = r"(?: (?:the |de )?(?:music|song|radio|it|playing|muziek|playback))?"
PAUSE, GO_ON = rf"(?:pause|pauzeer){MUSIC}", rf"(?:resume|continue|unpause|hervat|ga verder(?: met)?){MUSIC}|play"
STOP = rf"(?:stop|turn off|zet){MUSIC}(?: uit| off)?"
LOUDER = rf"louder|harder|(?:turn|zet){MUSIC} ?(?:up|louder|harder)|turn up{MUSIC}|volume up"
SOFTER = rf"softer|quieter|zachter|(?:turn|zet){MUSIC} ?(?:down|softer|quieter|zachter)|turn down{MUSIC}|volume down"
VOLUME = rf"(?:set |turn |zet )?(?:the |het )?(?:volume|geluid)(?: up| down)? ?(?:to|at|op|naar)? ?{N}(?: ?(?:percent|procent))?"
STEP = 10
PLAY = r"(?:play|put on|speel|draai|zet) (.+?)(?: op| aan)?"
ANYTHING = r"(?:some |a bit of |wat |een beetje )?(?:music|muziek|something|iets)|(?:all )?my music|mijn muziek"


@dataclass
class Around:
    """What there is to talk about."""

    name: str = ""                      # Of the voice
    pages: dict = field(default_factory=dict)       # What people call them, small letters, and their id
    stations: list = field(default_factory=list)
    devices: list = field(default_factory=list)     # Each a Device
    here: str = "here"                  # The one on this machine


def number(word: str) -> int:
    """Written in digits or in letters."""
    return int(word) if word.isdigit() else NUMBERS[word.lower()]


def _sub(pattern: str, by: str | Callable, text: str) -> str:
    return re.sub(pattern, by, text, flags=re.IGNORECASE)


def _is(pattern: str, text: str):
    return re.fullmatch(pattern, " ".join(text.split()), re.IGNORECASE)


def bare(text: str, name: str = "") -> str:
    """Without the name of the voice, a greeting, politeness around it and the sign at the end."""
    text = " ".join(text.replace("’", "'").split()).strip(" .!?,")
    text = _sub(rf"^{HELLO}\b[ ,]*(?=\S)", "", text)
    first, _, rest = text.partition(" ")
    plain = first.strip(",.!?")
    if name and rest and (plain.lower() == name.lower() or first != plain and SequenceMatcher(None, plain.lower(), name.lower()).ratio() >= NAME_LIKE):
        text = rest
    if name:
        text = _sub(rf"(?<=\S)[ ,]+{re.escape(name)}$", "", text)
    for _ in range(3):
        text = _sub(rf"^{POLITE}\b[ ,]*(?=\S)|[ ,]*\b{POLITE}$", "", text).strip(" .!?,")
    return text


def spans(text: str) -> str:
    """How long something takes, in short: "an hour and a half" becomes 1h30m."""
    text = _sub(r"\b(?:an|one|1) hour and a half\b|\b(?:one|1) and a half hours?\b|\banderhalf uur\b", "1h30m", text)
    text = _sub(rf"{N} and a half hours?\b|{N}(?:ën|en)?half uur\b", lambda m: f"{number(m[1] or m[2])}h30m", text)
    text = _sub(r"\bhalf an hour\b|\bhalf hour\b|\b(?:een )?half ?uur(?:tje)?\b", "30m", text)
    text = _sub(r"\bquarter of an hour\b|\b(?:een )?kwartier(?:tje)?\b", "15m", _sub(rf"{N} kwartier\b", lambda m: f"{number(m[1]) * 15}m", text))
    text = _sub(r"\b(?:a|an) (?=(?:minute|hour|second|day)\b)", "1 ", text)
    for words, unit in UNITS.items():
        text = _sub(rf"{N}[ -]?(?:{words})\b", lambda m, u=unit: f"{number(m[1])}{u}", text)
    return _sub(rf"\b{SPAN}(?: and| en|,)? (?=[0-9]+[smh]\b)", r"\1", text)


def _clock(hour: int, minute: int = 0) -> str:
    return f"{hour % 24}:{minute:02}"


def times(text: str, now: float) -> str:
    """Moments the way people type them for a reminder: "half past eight" and "half negen" both become 8:30."""
    dutch = bool(DUTCH.search(text))
    late = bool(LATE.search(text))
    early = bool(re.search(r"\b(?:morning|'?s (?:ochtends|morgens)|\w*ochtend)\b", text, re.I))
    noon = bool(re.search(r"\b(?:afternoon|'?s middags|\w+middag)\b", text, re.I))
    text = _sub(r" ?\b(?:in the (?:morning|evening|afternoon))\b| ?(?<!\w)'?s (?:ochtends|morgens|middags|avonds)\b", "", text)
    text = _sub(r"\bthis (?:evening|afternoon|morning)\b|\bvan(?:avond|middag|ochtend|morgen)\b", "today", _sub(r"\btonight\b", "today", text))
    text = _sub(r"\b(tomorrow|(?:mon|tues|wednes|thurs|fri|satur|sun)day) (?:morning|evening|afternoon|night)\b", r"\1", text)
    text = _sub(rf"\b(morgen|{'|'.join(DAGEN)}) ?(?:ochtend|middag|avond)\b", r"\1", text)
    # How long from now, before "acht uur" can be a clock
    text = _sub(r"\b(?:in|over)\b .*", lambda m: spans(m[0]), text)
    text = _sub(rf"\b(?:in|over) {SPAN}\b", r"in \1", text)
    text = _sub(rf"\bhalf past {N}", lambda m: _clock(number(m[1]), 30), text)
    text = _sub(rf"\bhalf {N}", lambda m: _clock(number(m[1]) - dutch if number(m[1]) > 1 or not dutch else 12, 30), text)
    text = _sub(rf"\b(?:a )?(?:quarter|kwart) (?:past|over|after) {N}", lambda m: _clock(number(m[1]), 15), text)
    text = _sub(rf"\b(?:a )?(?:quarter|kwart) (?:to|voor|before) {N}", lambda m: _clock((number(m[1]) - 1) or 12, 45), text)
    text = _sub(rf"(\b(?:at|om) ){N}(?: minutes| minuten)? (past|over|to|voor) {N}(?: uur\b)?", lambda m: m[1] + (
        _clock(number(m[4]), number(m[2])) if m[3].lower() in ("past", "over") else _clock((number(m[4]) - 1) or 12, 60 - number(m[2])))
        if 0 < number(m[2]) < 60 else m[0], text)
    text = _sub(r"\b([0-9]{1,2}(?:[:.][0-9]{2})?) ?([ap])\.?m\b\.?", r"\1\2m", _sub(rf"{N}(?= ?[ap]\.?m\b)", lambda m: str(number(m[1])), text))
    text = _sub(rf"{N} (?:uur|o'?clock) {N}", lambda m: _clock(number(m[1]), number(m[2])) if number(m[2]) < 60 else m[0], text)
    text = _sub(rf"{N} (?:uur|o'?clock)\b", lambda m: _clock(number(m[1])), text)
    text = _sub(r"\b([0-9]{1,2}[:.][0-9]{2}) uur\b", r"\1", text)
    text = _sub(rf"(\bat ){N} (thirty|fifteen|forty[ -]five|[0-5][05])\b", lambda m: m[1] + _clock(number(m[2]), number(m[3])), text)
    text = _sub(rf"(\b(?:at|om) ){N}(?![:.0-9]| ?[ap]m\b)", lambda m: m[1] + _clock(number(m[2])) if number(m[2]) < 25 else m[0], text)
    text = _sub(r"\b(?:at |om )?(noon|midnight|middernacht)\b", lambda m: "at 12:00" if m[1].lower() == "noon" else "at 0:00", text)
    text = _sub(r"\bom (?=[0-9]{1,2}[:.][0-9]{2}\b)", "at ", text)
    for theirs, ours in (*zip(DAGEN, DAYS, strict=True), ("morgen", "tomorrow"), ("vandaag", "today"), ("elke|iedere", "every"),
                         (r"every (?:werkdag|working day)", "every weekday"),
                         ("every dag", "every day"), ("every maand", "every month"), ("dagelijks|every single day", "every day"),
                         (rf"(?:op|on|next|this|aanstaande|komende) (?={'|'.join(DAYS)})", "")):
        text = _sub(rf"\b(?:{theirs})(?:\b|(?<= ))", ours, text)
    text = _sub(rf"\b({'|'.join(DAYS)})\b", lambda m: m[1].lower(), text)
    return _hour_meant(text, now, late, early, noon)


def _hour_meant(text: str, now: float, late: bool, early: bool, noon: bool) -> str:
    """Nobody says whether "at eight" is in the morning: it is the first one to come, unless a day or a part of it says more.
    Before six nobody wants anything."""
    found = re.search(r"(?<![0-9:.])([0-9]{1,2})[:.]([0-9]{2})(?![0-9]|[ap]m)", text)
    other_day = re.search(rf"\b(?:tomorrow|every|weekdays|{'|'.join(DAYS)})\b", text, re.I)
    if not found:
        if (late or early) and not re.search(r"\bin [0-9]", text) and not re.search(r"[0-9][ap]m\b", text):
            return _sub(r"\b(today|tomorrow|" + "|".join(DAYS) + r")\b", rf"\1 at {'9:00' if early else '14:00' if noon else '20:00'}", text)
        return text
    hour, minute, here = int(found[1]), int(found[2]), datetime.fromtimestamp(now)
    if 1 <= hour < 12 and (late or not early and hour < 6 or not early and not other_day and (hour, minute) <= (here.hour, here.minute) < (hour + 12, minute)):
        text = text[:found.start()] + _clock(hour + 12, minute) + text[found.end():]
    return text


def _reminder(text: str, now: float) -> list[str] | None:
    """The time may stand first, last or in the middle; what is left is what to say."""
    asked = re.match(r"(?:remind me|herinner (?:me|mij)(?: er)?)\b[ ,]*(.*)", text, re.I)
    if not asked or A_DATE.search(asked[1]):
        return None
    words = times(asked[1], now).split()
    starts = {"in", "at", "every", "today", "tomorrow", "weekdays", "daily", *DAYS}
    for i, word in enumerate(words):
        if word.lower().strip(",") not in starts and not re.fullmatch(r"[0-9]{1,2}(?::[0-9]{2})?(?:am|pm)?", word) or i and word.isdigit():
            continue
        try:
            at, _every, rest = read_when(words[i:], now)
        except Refused:
            continue
        when = words[i:len(words) - len(rest)]
        what = " ".join([*words[:i], *rest])
        for _ in range(3):
            what = _sub(r"^(?:to|that|about|of|er|eraan|aan|om|dat|te|and|en)\b[ ,]*|[ ,]+(?:eraan|aan)$", "", what).strip(" ,.")
        if at <= now or not what:
            return None
        return ['remind', *when, *(what[0].upper() + what[1:]).split()]
    return None


def _timer(text: str) -> list[str] | None:
    said = spans(text).lower().replace("-", " ")
    if not re.search(r"\btimer\b", said):
        return None
    words = said.split()
    long = [w for w in words if re.fullmatch(SPAN, w)]
    left = {w for w in words if w not in long} - AROUND_TIMER
    if long:
        if len(long) == 1 and 'd' not in long[0]:
            return ['timer', long[0]] if not left else ['timer', 'add', long[0]] if left <= {"add", "extra", "more", "erbij", "bij", "tel", "extend", "by"} else None
        return None
    for what, mean in (('stop', {"stop", "cancel", "off", "turn", "uit", "annuleer"}), ('pause', {"pause", "pauzeer"}), ('resume', {"resume", "continue", "hervat"})):
        if left and left <= mean:
            return ['timer', what]
    return None


def _page(text: str, pages: dict) -> list[str] | None:
    asked = _is(r"(?:show|open|go to|bring up|switch to|display|toon|ga naar|laat)(?: me| mij)?(?: the| de| het| my| mijn)? (.+?)(?: ?page| ?pagina| screen)?"
                r"(?: zien)?(?: on (?:the )?(?:screen|dashboard)| op het (?:scherm|dashboard))?", text)
    if not asked:
        return None
    name = folded(asked[1])
    for page, names in PAGES.items():
        if (page in pages.values() or page in SHEETS) and name in names.split("|") and name not in pages:
            return ['page', 'open', page]
    return ['page', 'open', pages[name]] if name in pages else None


def _device(text: str, around: Around) -> list[str] | None:
    """What is about something that plays: the one on this machine first."""
    text = folded(text)
    volume, louder, softer = _is(VOLUME, text), _is(LOUDER, text), _is(SOFTER, text)
    action = next((name for name, pattern in (('next', NEXT), ('previous', BEFORE), ('pause', PAUSE), ('resume', GO_ON), ('stop', STOP)) if _is(pattern, text)), "")
    if not (volume or louder or softer or action):
        return None
    busy = sorted((d for d in around.devices if d.busy), key=lambda d: (not d.playing, d.id != around.here))
    if not busy:
        raise Refused("Nothing plays now.")
    one = busy[0]
    if volume:
        return ['remote', one.id, 'volume', str(min(100, number(volume[1])))]
    if louder or softer:
        return ['remote', one.id, 'volume', str(max(0, min(100, one.volume + (STEP if louder else -STEP))))]
    if action in ('pause', 'resume'):
        if one.playing == (action == 'resume'):
            raise Refused("It plays already." if one.playing else "It is paused already.")
        action = 'play-pause'
    return ['remote', one.id, action]


def _play(text: str, around: Around) -> list[list[str]] | None:
    """A radio station, or people's own music."""
    asked = _is(PLAY, text)
    if not asked:
        return None
    what = asked[1]
    if _is(ANYTHING, what):
        return [['music', 'shuffle']]

    def short(name):
        return re.sub(r"\b(?:the|de|radio|station|zender)\b| ", "", folded(name))
    if around.stations and _is(r"(?:the |de |some |wat )?radio", what):
        return [['remote', around.here, 'station', around.stations[0]]]
    station = next((s for s in around.stations if short(s) and short(s) == short(what)), None)
    if station:
        return [['remote', around.here, 'station', station]]
    if re.search(r"\b(?:timer|volume)\b", what, re.I) or asked[0].lower().startswith("zet "):
        return None
    # A title may have "by" in it, so first as it was said
    return [['music', 'play', *folded(way).split()] for way in dict.fromkeys((what, _sub(r" (?:by|from|van) ", " ", what)))]


def understand(text: str, around: Around, now: float | None = None) -> list[list[str]] | None:
    """The commands to try, in turn, until one works. None when this is more than a simple command; Refused when it can't be done."""
    now, text = time.time() if now is None else now, bare(text, around.name)
    whole = folded(text)
    for pattern, command in PHRASES:
        if _is(pattern, whole):
            return [list(command)]
    for found in (_reminder(text, now), _timer(text), _page(text, around.pages), _device(text, around)):
        if found:
            return [found]
    return _play(text, around)
