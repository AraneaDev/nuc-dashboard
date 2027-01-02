"""
The morning briefing: today's appointments and reminders, the weather, and what happened during the night.

The facts are plain rules and are there at once. An agent may put a few sentences above them, prepared when the night ends.
"""

import json
from datetime import date, datetime, timedelta

from calendars import day_start, on_day, time_words
from context import fenced
from lines import alert
from ui.board.home import rain_outlook
from ui.board.status import assess
from wording import day_temps, degrees, updates_text, weather_icon, weather_text

LATEST_HOUR = 12        # A first touch after this isn't the morning any more
MOST_LINES = 6
MOST_SPOKEN = 4


def greeting(hour: int) -> str:
    """By the clock."""
    return "Good morning" if hour < 12 else "Good afternoon" if hour < 18 else "Good evening"


def is_time(now: datetime, night_end: int, last: str) -> bool:
    """Whether the first touch now should bring it. last: the last day that had one."""
    return min(night_end, LATEST_HOUR - 1) <= now.hour < LATEST_HOUR and last != str(now.date())


def make(data: dict, reminders: list[dict], alerts: list[tuple[str, float]], now: float, thresholds: dict, remarks: list,
         private: frozenset = frozenset()) -> dict:
    """
    What the sheet shows. alerts: friendly text and unix time, newest first; remarks: what Attention has to say;
    private: the texts among those alerts that aren't for an agent.
    """
    here, calendar = datetime.fromtimestamp(now), data.get('calendar') or {}
    agenda = _agenda(calendar.get('events') or [], reminders, now)
    orders = [r for r in remarks if r.key.startswith('order:')]
    night, secret = _night([a for a in alerts if a[0] not in [r.text for r in orders]], now, private)
    findings = assess(data, thresholds)
    return {
        'hello': greeting(here.hour), 'day': f"{here:%A} {here.day} {here:%B}",
        'agenda': agenda[:MOST_LINES], 'more': max(0, len(agenda) - MOST_LINES),
        'calendars': bool(calendar.get('calendars')),
        'weather': _weather(data.get('weather') or {}, here), 'night': night[-MOST_LINES + 2:],
        'server': list(dict.fromkeys([*(f.text for f in findings), *(r.text for r in remarks if r.tone == 'fault')])),
        # A remark about the updates says it already
        'updates': "" if any(r.key in ('updates', 'reboot') for r in remarks) else updates_text(data.get('updates')),
        'remarks': [r.text for r in remarks if not r.private and r.tone != 'fault' and r not in orders],
        'causes': {r.text: r.cause for r in remarks if r.cause},       # Only for the screen
        'orders': [r.text for r in orders], 'secret': [*secret, *(r.text for r in orders if r.secret)],
    }


def _agenda(events: list[dict], reminders: list[dict], now: float) -> list[dict]:
    """What is still to come today, in order."""
    today = date.fromtimestamp(now)
    found = [{'time': time_words(e, today), 'text': e['title'], 'place': e['place'], 'at': 0 if e['whole'] else e['start'], 'event': True}
             for e in on_day(events, today) if e['end'] > now or e['whole']]
    found += [{'time': f"{datetime.fromtimestamp(r['at']):%H:%M}", 'text': r['text'], 'place': "", 'at': r['at'], 'event': False}
              for r in reminders if r['at'] < day_start(today + timedelta(days=1))]
    return sorted(found, key=lambda a: a['at'])


def _night(alerts: list[tuple[str, float]], now: float, private: frozenset) -> tuple[list[str], list[str]]:
    """What happened since nine last evening, oldest first, and which of those lines aren't for an agent."""
    evening = day_start(date.fromtimestamp(now) - timedelta(days=1)) + 21 * 3600
    last = {}
    for text, at in alerts:
        if evening <= at <= now:
            last.setdefault(text.partition(":")[0], (text, at))       # The same limit passed five times is one thing
    lines = [(f"{datetime.fromtimestamp(at):%H:%M}  {text}", text in private) for text, at in reversed(last.values())]
    return [line for line, _ in lines], [line for line, hide in lines if hide]


def weather_now(data: dict, here: datetime | None = None) -> str:
    """The weather in a sentence or two, "" without a forecast. data: the worker's snapshot."""
    now = _weather(data.get('weather') or {}, here or datetime.now())
    return ". ".join(p for p in (f"{now['temp']}, {now['text'].lower()}", now['rain'], f"Today {now['range']}" if now['range'] else "") if p) if now else ""


def _weather(weather: dict, here: datetime) -> dict | None:
    now, hourly, daily = weather.get('current_weather'), weather.get('hourly') or {}, weather.get('daily') or {}
    if not now:
        return None
    rain = (hourly.get('precipitation_probability') or [])[here.hour:24]
    temps = day_temps(daily, 0).split() if daily.get('temperature_2m_max') else []
    return {'icon': weather_icon(now.get('weathercode')), 'temp': degrees(now.get('temperature', 0)),
            'text': weather_text(now.get('weathercode')), 'rain': rain_outlook(rain, here.hour, now.get('weathercode')) if rain else "",
            'range': f"{temps[1]} to {temps[0]}" if len(temps) == 2 else ""}


def question(brief: dict, may_read_calendar: bool, memory: str = "") -> str:
    """What an agent gets to write its few sentences from."""
    agenda = [{k: a[k] for k in ('time', 'text', 'place')} for a in brief['agenda'] if may_read_calendar or not a['event']]

    def open_(texts):
        return [t for t in texts if t not in brief['secret']]

    facts = {'day': brief['day'], 'agenda': agenda, 'weather': {k: v for k, v in (brief['weather'] or {}).items() if k != 'icon'},
             'during the night': open_(brief['night']), 'needs attention on the server': brief['server'], 'also': [*open_(brief['orders']), *brief['remarks']],
             'updates': brief['updates']}
    if not may_read_calendar:
        facts['note'] = "The agenda holds reminders only. Don't say that the day is empty."
    return (f"{memory}\nThe person just got up. Write two or three short sentences, together at most 260 characters, to stand on top of "
            "their morning briefing. The facts are listed below it, so don't sum them up: say what matters most today and how things "
            "hang together, such as rain around an appointment. Calm and friendly, without a greeting and without exclamation marks. "
            f"When nothing stands out, one sentence is enough.\n{fenced(json.dumps(facts, ensure_ascii=False))}")


def spoken(brief: dict, said: str, appointments: bool) -> str:
    """The briefing as the voice says it. said: the agent's sentences, if any; appointments: whether the room may hear those."""
    parts = [f"{brief['hello']}. It's {brief['day']}."]
    weather = brief['weather']
    if said:
        parts.append(said)
    elif weather:
        parts.append(f"{weather['text']}, {weather['temp']}." + (f" {weather['rain']}." if weather['rain'] else ""))
    agenda = [a for a in brief['agenda'] if appointments or not a['event']]
    parts += [f"{a['time']}: {a['text']}." for a in agenda[:MOST_SPOKEN]]
    if len(agenda) > MOST_SPOKEN:
        parts.append("The rest is on the screen.")
    parts += [alert(f"ORDER: {text}") for text in brief.get('orders', [])[:2]]
    parts += [f"{text}." for text in brief['server'][:2]] or (["The server had a quiet night."] if not brief['night'] else [])
    return " ".join(parts)


def tidy(answer: str) -> str:
    """The sentences as they fit on the sheet; empty when they don't."""
    answer = " ".join(answer.replace("**", "").split())
    return answer if len(answer) <= 420 else ""


def day_of(now: float) -> str:
    """The day a briefing belongs to."""
    return str(date.fromtimestamp(now))
