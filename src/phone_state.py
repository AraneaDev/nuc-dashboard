"""
What the phone shows, as one compact snapshot behind GET /api/state. The texts are made with the board's own
formatters, so both screens say the same thing.
"""

import time
from datetime import date, datetime

from calendars import coming, day_name, time_words
from desk import left_of
from logic.coins import RATE, histories, name, quotes, ticker
from logic.radio import LOGOS, SHORT, letters
from reminders import when_words
from tvremote import APPS
from ui.board.status import assess, worst_tone
from ui.board.usage import about_agent, left_tone, percent_text, resets_text
from ui.board.wording import (
    compact_eur,
    context_line,
    day_temps,
    degrees,
    disk_tone,
    fmt_ago,
    fmt_bytes,
    fmt_duration,
    fmt_price,
    fmt_rate,
    max_temp,
    real_disks,
    updates_text,
    weather_icon,
    weather_text,
    wind_text,
)
from ui.reminder import due_words

VIRTUAL_PREFIXES = ('lo', 'veth', 'br-', 'docker', 'virbr', 'tun', 'tap', 'wg')     # Network cards that aren't one


def _round(values, n=None, digits=1):
    """The last n numbers, without the gaps."""
    values = [v for v in (values or []) if isinstance(v, (int, float))]
    if n:
        values = values[-n:]
    return [round(v, digits) for v in values]


def _thin(values, points=90):
    """Evenly sample a long series down to about `points` values, keeping the newest."""
    values = [v for v in (values or []) if isinstance(v, (int, float))]
    if len(values) <= points:
        return values
    step = len(values) / points
    picked = [values[int(i * step)] for i in range(points - 1)]
    return [*picked, values[-1]]


def _time_of(ts) -> str:
    """The clock time of a datetime, or of one written as text."""
    if isinstance(ts, datetime):
        return ts.strftime("%H:%M:%S")
    if isinstance(ts, str):
        try:
            return datetime.fromisoformat(ts).strftime("%H:%M:%S")
        except ValueError:
            return ""
    return ""


def _state_of_system(data, thresholds):
    """The verdict on Home and everything on the System page."""
    findings = assess(data, thresholds)
    ram = data.get('ram') or {}
    used = (ram.get('total') or 0) - (ram.get('available') or 0)
    ext = data.get('extended_system_info') or {}
    per_core = ext.get('cpu_per_core') or []
    freq = (ext.get('cpu_freq') or {}).get('current')
    swap = ext.get('swap') or {}
    load = data.get('load_avg') or (0, 0, 0)
    temp = max_temp(data.get('temp'))

    procs = sorted((p for p in data.get('detailed_processes') or [] if p.get('cpu_percent') or p.get('memory_percent')),
                   key=lambda p: (p.get('cpu_percent') or 0, p.get('memory_percent') or 0), reverse=True)

    disks = []
    for d in real_disks(data.get('disk_detailed')):
        pct = d.get('percent', 0)
        disks.append({
            'name': d['name'], 'percent': round(pct, 1), 'free': fmt_bytes(d.get('free')),
            'remote': d['remote'], 'tone': None if d['remote'] else disk_tone(pct),
            'meter_tone': disk_tone(pct),
        })

    return {
        'tone': worst_tone(findings),
        'findings': [{'tone': f.tone, 'text': f.text, 'page': f.page} for f in findings],
        'uptime': fmt_duration(data.get('uptime')),
        'context': context_line(data),
        'updates': updates_text(data.get('updates')),
        'cpu': round(data.get('cpu') or 0, 1),
        'cpu_warn': (data.get('cpu') or 0) >= thresholds.get('cpu_threshold', 90),
        'cpu_history': _round(data.get('cpu_history'), 300),
        'ram': round(ram.get('percent') or 0, 1),
        'ram_warn': (ram.get('percent') or 0) >= thresholds.get('ram_threshold', 95),
        'ram_used': fmt_bytes(used),
        'ram_total': fmt_bytes(ram.get('total'), 0),
        'ram_history': _round(data.get('ram_history'), 300),
        'temp': round(temp),
        'temp_history': _round([max_temp(t) for t in (data.get('temp_history') or [])], 150, 0),
        'load': [round(x, 2) for x in load],
        'cores': _round(per_core),
        'freq_ghz': round(freq / 1000, 1) if freq else None,
        'swap_used': fmt_bytes(swap.get('used')) if swap else None,
        'processes': [{
            'name': p.get('name', '?'),
            'cpu': f"{p.get('cpu_percent', 0):.1f}%",
            'mem': fmt_bytes((p.get('memory_percent') or 0) / 100 * (ram.get('total') or 0), 0),
        } for p in procs[:9]],
        'disks': disks,
    }


def _state_of_network(data, bridge):
    """Traffic, addresses and the last speed test."""
    session = data.get('session_net_totals') or {}
    stats = data.get('connection_stats') or {}
    interfaces = data.get('interfaces') or []
    physical = [i for i in interfaces if not i.get('name', '').startswith(VIRTUAL_PREFIXES)]
    up_links = [i for i in physical if i.get('isup')]
    link = None
    if up_links:
        speed = up_links[0].get('speed') or 0
        rate = f"{speed / 1000:g} Gb/s" if speed >= 1000 else f"{speed} Mb/s"
        link = f"{up_links[0]['name']} up at {rate}"
    elif physical:
        link = "No network link"

    test = dict(bridge.speedtest)
    if test.get('when'):
        test['when_text'] = f"Tested {fmt_ago(test['when'])}"

    return {
        'down': fmt_rate(data.get('download_speed', 0)),
        'up': fmt_rate(data.get('upload_speed', 0)),
        'down_history': _round(data.get('net_download_history'), 300, 0),
        'up_history': _round(data.get('net_upload_history'), 300, 0),
        'local_ip': data.get('local_ip'),
        'public_ip': data.get('public_ip'),
        'gateway': data.get('gateway'),
        'session': f"{fmt_bytes(session.get('download'))} in, {fmt_bytes(session.get('upload'))} out",
        'online': data.get('ping') is not False,
        'open': stats.get('ESTABLISHED', 0) if stats else None,
        'closing': stats.get('TIME_WAIT', 0) + stats.get('CLOSE_WAIT', 0) if stats else None,
        'ports': len({p.get('port') for p in data.get('listening_ports') or []}),
        'link': link,
        'speedtest': test,
    }


def _at(values, place):
    """One value of a list from the forecast; None when it isn't there."""
    return values[place] if values and place < len(values) else None


def _state_of_weather(weather):
    """Now, and the four days from tomorrow; None before the first forecast."""
    if not weather or 'current_weather' not in weather:
        return None
    cur = weather['current_weather']
    hourly = weather.get('hourly') or {}
    daily = weather.get('daily') or {}
    feels = _at(hourly.get('apparent_temperature'), datetime.now().hour)
    wind = wind_text(weather, alone=feels is None)
    rain = _at(daily.get('precipitation_probability_max'), 0)
    sunset = (_at(daily.get('sunset'), 0) or "")[-5:]
    parts = []
    if rain is not None:
        parts.append(f"{rain}% chance of rain today")
    if sunset:
        parts.append(f"sunset {sunset}")

    days = []
    dates = daily.get('time') or []
    for d in range(1, min(5, len(dates))):  # Tomorrow onwards
        p = _at(daily.get('precipitation_probability_max'), d) or 0
        hi, lo = day_temps(daily, d).split()
        days.append({
            'name': datetime.strptime(dates[d], "%Y-%m-%d").strftime("%a"),
            'hi': hi,
            'lo': lo,
            'rain': f"{p}% rain" if p >= 30 else "",
            'icon': weather_icon(_at(daily.get('weathercode'), d)),
        })

    return {
        'temp': degrees(cur.get('temperature', 0)),
        'condition': weather_text(cur.get('weathercode')),
        'icon': weather_icon(cur.get('weathercode'), night=cur.get('is_day') == 0),
        'feels': f"Feels like {degrees(feels)}, {wind}" if feels is not None else wind,
        'outlook': ", ".join(parts).capitalize(),
        'days': days,
    }


def _state_of_markets(data):
    """The coins people follow and the euro, each with its chart."""
    crypto, hist = data.get('crypto') or {}, histories(data)
    rows = []
    for key in quotes(data):
        row = {'key': key, 'name': name(key), 'ticker': ticker(key), 'window': "6m" if key == RATE else "24h",
               'price': "–", 'change': None, 'volume': "", 'history': _thin(hist[key])}
        if key == RATE:
            rate = (data.get('fx') or {}).get('usd')
            series = hist[key] or []
            if rate:
                row['price'] = f"${rate:.4f}"
                row['change'] = ((rate - series[0]) / series[0] * 100) if series and series[0] else None
                row['volume'] = "Change over 6 months"
        else:
            coin = crypto.get(key) or {}
            if coin:
                row['price'] = fmt_price(coin.get('eur'))
                row['change'] = coin.get('eur_24h_change')
                row['volume'] = f"Volume {compact_eur(coin.get('eur_24h_vol'))}"
        rows.append(row)
    return rows


def _article(a, summary=False):
    """A headline; summary: with its picture and the start of its text."""
    out = {'title': a.get('title', ''), 'link': a.get('link'), 'source': a.get('source') or "", 'topic': a.get('topic'),
           'age': fmt_ago(a.get('published'))}
    if summary:
        text = " ".join((a.get('summary') or '').split())
        out['summary'] = text if len(text) < 260 else text[:257].rsplit(' ', 1)[0] + "…"
        out['image_url'] = a.get('image_url')
    return out


def _devices(bridge) -> list[dict]:
    """The TVs and speakers that are on."""
    return [{
        'id': d.id, 'name': d.name, 'kind': d.kind or "tv", 'app': d.app, 'state': d.state, 'title': d.title,
        'artist': d.artist, 'song': d.song,
        'image': (f"/api/music/cover/{d.song}" if d.image else "") if d.song else d.image,      # Its file is of no use to a phone
        'volume': 0 if d.muted else d.volume, 'fixed_volume': d.fixed_volume,
        'can_pause': d.can_pause, 'can_skip': d.can_skip, 'starting': d.starting, 'tv_remote': d.tv_remote,
        'busy': d.busy,
    } for d in bridge.devices()]


def _state_of_remote(bridge):
    """What is on now, and what it can be told to do."""
    stations = []
    for station, _url in bridge.stations():
        text, paper, ink = letters(station)
        stations.append({'name': station, 'short': SHORT.get(station, station), 'logo': LOGOS.get(station) or "",
                         'letters': text, 'paper': paper, 'ink': ink})
    return {
        'devices': _devices(bridge),
        'stations': stations,
        'music': [{'name': name, 'place': list(place)} for name, place in bridge.library.tabs()] if bridge.library and bridge.library.enabled else [],
        'apps': [{'name': app, 'paper': paper, 'ink': ink} for app, _link, paper, ink in APPS],
    }


def _state_of_calendar(calendar, bridge):
    """The days with something on them, ready to read. The links are never in here."""
    now, today, days = time.time(), date.today(), []
    read = {c['id']: c for c in calendar.get('calendars') or []}
    calendars = [{'why': "", 'at': 0, **read.get(c['id'], {}), **c} for c in bridge.calendars.all()]      # Changes show at once
    known = {c['id'] for c in calendars}
    for day, event in coming([e for e in calendar.get('events') or [] if e['calendar'] in known], now)[:60]:
        if not days or days[-1]['date'] != day.isoformat():
            days.append({'date': day.isoformat(), 'name': day_name(day, today, True), 'events': []})
        end = datetime.fromtimestamp(event['end'])
        days[-1]['events'].append({'calendar': event['calendar'], 'time': time_words(event, day), 'title': event['title'],
                                   'place': event['place'], 'end': "" if event['whole'] or end.date() != day else f"{end:%H:%M}"})
    return {'calendars': calendars, 'days': days,
            'agents': [{**a, 'on': bridge.calendars.may_read(a['id'])} for a in bridge.chat.get('agents') or []]}


def build_state(data: dict | None, bridge) -> dict:
    """data: the worker's snapshot; bridge: the RemoteBridge, for what the worker doesn't know."""
    data = data or {}
    thresholds = bridge.thresholds() or {}
    containers = [{
        'id': c.get('id'), 'name': c.get('name', '?'), 'image': c.get('image', ''),
        'status': c.get('status', ''), 'running': c.get('status') == 'running',
        'cpu': f"{c.get('cpu_perc', 0):.1f}%",
        'mem': fmt_bytes(c.get('mem_usage', 0), 0) if c.get('mem_usage') else "–",
    } for c in data.get('containers') or []]

    news = data.get('news') or []  # Already in the order the kiosk shows them
    logs = sorted(data.get('system_logs') or [], key=lambda e: str(e.get('timestamp') or ''), reverse=True)

    return {
        'ready': bool(data),
        'pages': [page for _, page in bridge.pages],
        'page_ids': [key for key, _ in bridge.pages],
        'page_order': list(bridge.order),
        'usage': data.get('usage'),
        'own_pages': list(bridge.own),
        'note': bridge.desk['note'],
        'timer': {k: bridge.desk['timer'][k] for k in ('state', 'length')} | {'left': round(left_of(bridge.desk['timer'], time.time()), 1)},
        'sites': data.get('sites') or [],
        'calendar': _state_of_calendar(data.get('calendar') or {}, bridge),
        'photos': {'version': bridge.photos.version, 'count': len(bridge.photos.all()),
                   'seconds': (data.get('photos') or {}).get('seconds', 60)},
        'kiosk_page': bridge.kiosk_page,
        'action': dict(bridge.action),
        'system': _state_of_system(data, thresholds),
        'remote': _state_of_remote(bridge),
        'containers': containers,
        'network': _state_of_network(data, bridge),
        'weather': _state_of_weather(data.get('weather') or {}),
        'markets': _state_of_markets(data),
        'crypto_news': [_article(a) for a in (data.get('crypto_news') or [])[:3]],
        'news': [_article(a, summary=True) for a in news[:30]],
        'logs': [{
            'time': _time_of(e.get('timestamp')),
            'level': (e.get('level') or 'INFO').upper(),
            'source': e.get('source') or '',
            'message': " ".join((e.get('message') or '').split()),
        } for e in logs[:120]],
    }


def build_live(bridge) -> dict:
    """What changes from moment to moment. The phone lays it over the last build_phone()."""
    timer = bridge.desk['timer']
    # The end instead of what is left, which would be something new every time
    return {'screen': bridge.screen, 'action': dict(bridge.action), 'devices': _devices(bridge), 'note': bridge.desk['note'],
            'timer': dict(timer), 'reminders': _state_of_reminders(bridge.reminders, time.time())}


def _state_of_reminders(reminders: dict, now: float) -> dict:
    """Those on the screen now, and the ones to come."""
    return {'due': [{'id': str(r['id']), 'text': r['text'], 'when': due_words(r, now), 'event': r['event']} for r in reminders['due']],
            'coming': [{'id': str(r['id']), 'text': r['text'], 'when': when_words(r['at'], now, r['every'])}
                       for r in reminders['all'] if not r['due']]}


def _state_of_usage(usage: list | None, now: float) -> list:
    """What is left of the AI agents' limits, in the words of the AI page."""
    return [{'name': u['name'], 'about': about_agent(u, now),
             'limits': [{'name': x['name'], 'left': x['left'], 'text': f"{percent_text(x['left'])} left",
                         'tone': left_tone(x['left']) or '', 'resets': resets_text(x['resets'], now)}
                        for x in u['limits']]}
            for u in usage or []]


def build_phone(data: dict | None, bridge) -> dict:
    """What the phone app needs: enough to steer, not to show the pages once more."""
    state = build_state(data, bridge)
    system, ids = state['system'], state['page_ids']
    return {
        'hearing': bool(bridge.hearing and bridge.hearing.on),
        **{k: state[k] for k in ('ready', 'pages', 'page_ids', 'page_order', 'own_pages', 'note', 'timer', 'calendar', 'photos',
                                 'action', 'remote', 'containers')},
        'report': bool(bridge.report),
        'screen': bridge.screen,
        'shown': [p for p in bridge.order if p not in bridge.hidden],
        'reminders': _state_of_reminders(bridge.reminders, time.time()),
        'system': {**{k: system[k] for k in ('tone', 'context', 'updates')},
                   'findings': [{**f, 'page': ids[f['page']]} for f in system['findings']]},
        'speedtest': state['network']['speedtest'],
        'usage': _state_of_usage(state['usage'], time.time()),
        'quotes': [{k: q[k] for k in ('key', 'name', 'price', 'change')} for q in state['markets']],
    }
