#!/usr/bin/env python3
"""
Make the pictures in docs/ again, from made-up figures: venv/bin/python scripts/screenshots.py

It draws off-screen on settings of its own, so nothing of this machine is in them.
"""
import os
import random
import shutil
import sys
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
FOLDER = Path(tempfile.mkdtemp(prefix="nucdash-"))
os.environ['NUCDASH_HOME'], os.environ['NUCDASH_SOCKET'] = str(FOLDER), str(FOLDER / 'control.sock')
sys.path[:0] = [str(ROOT / 'src'), str(ROOT)]

from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

DAY = 86400
QUOTES = {'bitcoin': 81234, 'ethereum': 2890.4, 'solana': 142.6}


def walk(around: float, step: float, points: int = 300, trend: float = 0, seed: int = 1) -> list[float]:
    """A line that wanders the way real figures do, and the same one each time."""
    chance, value, out = random.Random(seed), around, []
    for i in range(points):
        value += (around * (1 + trend * i / points) - value) * 0.08 + chance.gauss(0, step)
        out.append(max(0.0, value))
    return out


def appointments(calendar: str) -> list[dict]:
    """A few days of someone who doesn't exist."""
    midnight = datetime.combine(date.today(), datetime.min.time())
    return [{'calendar': calendar, 'title': title, 'place': place, 'whole': whole,
             'start': (midnight + timedelta(days=day, hours=hour)).timestamp(),
             'end': (midnight + timedelta(days=day, hours=hour + hours)).timestamp()}
            for day, hour, hours, title, place, whole in (
                (0, 9, 1, "Team meeting", "", False), (0, 15, 1, "Dentist", "Main Street 5", False),
                (0, 19.5, 2.5, "Dinner with the neighbours", "", False), (1, 10, 1, "Quarterly review", "Room 4", False),
                (3, 0, 48, "Weekend away", "", True), (6, 20, 3, "Concert", "City Hall", False), (12, 9, 8, "Conference", "", False))]


def usage(now: float) -> list[dict]:
    """What is left of the limits of three agents."""
    return [{'id': key, 'name': name, 'tokens': tokens, 'tokens_about': "this week", 'at': now, 'failed': False,
             'limits': [{'name': what, 'left': left, 'resets': now + hours * 3600} for what, left, hours in limits]}
            for key, name, tokens, limits in (
                ('claude', "Claude", 41.2e6, (("5 hours", 72, 2), ("Week", 38, 70))),
                ('codex', "Codex", 3.1e6, (("5 hours", 96, 3), ("Week", 64, 50))))]


def main():
    """One picture for each page worth showing, and a few sheets."""
    config = FOLDER / 'config.json'
    shutil.copy(ROOT / 'tests' / 'config.json', config)
    qt = QApplication([])
    import agents
    import away
    from config import ConfigManager
    from main import load_fonts
    agents.installed = list
    away.Away.__init__.__defaults__ = (str(FOLDER / 'away.json'), lambda command, text=None: "", time.time, lambda: "192.168.1.10")
    ConfigManager(str(config)).set_nested('crypto', 'coins', value=list(QUOTES))
    ConfigManager().set_nested('reminders', 'before', value=0)
    load_fonts()
    from tests.app import SPEAKER, make_app, put_devices, snapshot

    from checkup import checkup
    from ui.dialogs import WelcomeDialog

    window, now = make_app(FOLDER), time.time()
    calendar = window.calendars.add("Home", "https://example.org/calendar.ics")
    put_devices(window, SPEAKER)
    prices = {coin: walk(price, price * 0.0025, trend=0.03, seed=i) for i, (coin, price) in enumerate(QUOTES.items())}
    data = snapshot(
        coins=tuple(QUOTES), coin_histories=prices, eurusd_history=walk(1.07, 0.002, trend=0.03), fx={'usd': 1.1012},
        crypto={coin: {'eur': line[-1], 'eur_24h_change': (line[-1] / line[0] - 1) * 100, 'eur_24h_vol': 1e9, 'eur_market_cap': 1e12}
                for coin, line in prices.items()},
        cpu_history=walk(22, 3, seed=5), ram_history=walk(44, 0.3, seed=6), net_download_history=walk(2.2e6, 3e5, seed=7),
        net_upload_history=walk(4e5, 6e4, seed=8),
        usage=usage(now), docker=True, placed=True,
        calendar={'calendars': [{**c, 'why': "", 'at': now} for c in window.calendars.all()], 'events': appointments(calendar)})
    data['weather']['daily']['time'] = [(date.today() + timedelta(days=i)).isoformat() for i in range(5)]
    data['weather']['hourly']['precipitation_probability'] = [10] * 80
    window.update_ui(data)
    window.show()
    out = ROOT / 'docs'
    out.mkdir(exist_ok=True)
    for name in ('home', 'system', 'containers', 'network', 'markets', 'calendar', 'remote', 'ai'):
        window.stack.setCurrentIndex(window.book.ids.index(name))
        window.update_ui(dict(data))
        QTest.qWait(900)
        window.grab().save(str(out / f"{name}.png"))
    window.stack.setCurrentIndex(0)
    for name, sheet in (('welcome', WelcomeDialog(checkup(True, True, ["Claude"], exists=lambda _: True), window)),):
        sheet.show()
        QTest.qWait(900)
        window.grab().save(str(out / f"{name}.png"))
    shutil.rmtree(FOLDER, ignore_errors=True)
    print(f"The pictures are in {out}")
    qt.processEvents()
    sys.stdout.flush()
    os._exit(0)      # Without waiting for anything that still runs


if __name__ == '__main__':
    main()
