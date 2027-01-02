#!/usr/bin/env python3
"""
Make the pictures in docs/images/ again, from made-up figures: venv/bin/python scripts/screenshots.py [name ...]

It draws off-screen on settings of its own, so nothing of this machine is in them. The phone app is photographed in Chrome while this
script serves it, which needs `pip install playwright`; without it only the pictures of the screen are made.
"""
import itertools
import json
import math
import os
import random
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from threading import Thread
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
FOLDER = Path(tempfile.mkdtemp(prefix="nucdash-"))
os.environ['NUCDASH_HOME'], os.environ['NUCDASH_SOCKET'] = str(FOLDER), str(FOLDER / 'control.sock')
sys.path[:0] = [str(ROOT / 'src'), str(ROOT)]
OUT = Path(os.environ.get('NUCDASH_PICTURES') or ROOT / 'docs' / 'images')
LOOK = json.loads(os.environ.get('NUCDASH_LOOK') or '{}')        # A look.json to draw everything in
if LOOK:
    (FOLDER / 'look.json').write_text(json.dumps(LOOK))
    shutil.copy(OUT / 'hills.jpg', FOLDER) if LOOK.get('background') else None
LOOKS = ({'colors': {'accent': "#ffb454"}}, {'colors': {'accent': "#5cc8ff", 'second': "#ff8ad1"}},
         {'background': "hills.jpg", 'colors': {'accent': "#ff9ecb", 'second': "#8fb8ff", 'glass': "#2a2038"}},
         {'colors': {'accent': "#e6e6e6", 'second': "#8a8a8a", 'glass': "#202224", 'ground': "#0b0c0d"}})
# Out of the docs, so the picture shows what their lines give
STYLES = dict(re.findall(r"^### (.+?)\n.*?```json\n(.+?)```", (ROOT / 'docs/customize/look.md').read_text(encoding='utf-8'), re.M | re.S))
SHAPES = tuple({'corners': dict(zip(('top_left', 'top_right', 'bottom_right', 'bottom_left'), shapes.split(), strict=True))}
               for shapes in ("round round round round", "square cut square cut", "square square square square", "round cut round cut"))

from PyQt6.QtCore import QObject, QPointF, QRectF, QSize, Qt, pyqtSignal  # noqa: E402
from PyQt6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPixmap  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from device import Device  # noqa: E402
from pairing import PairingManager  # noqa: E402
from permissions import State  # noqa: E402
from speaker import HERE  # noqa: E402
from ui.board.draw import text_font, typeset  # noqa: E402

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
                (3, 0, 48, "Trip to the coast", "", True), (6, 20, 3, "Concert", "City Hall", False), (12, 9, 8, "Conference", "", False))]


def usage(now: float) -> list[dict]:
    """What is left of the limits of three agents."""
    return [{'id': key, 'name': name, 'tokens': tokens, 'tokens_about': "this week", 'at': now, 'failed': False,
             'limits': [{'name': what, 'left': left, 'resets': now + hours * 3600} for what, left, hours in limits]}
            for key, name, tokens, limits in (
                ('claude', "Claude", 41.2e6, (("5 hours", 72, 2), ("Week", 38, 70))),
                ('codex', "Codex", 3.1e6, (("5 hours", 96, 3), ("Week", 64, 50))))]


STORIES = (
    ("A small computer in the hallway now runs the whole house", "tech", "Example Tech"),
    ("Night trains return to six more cities next spring", "world", "Example World"),
    ("Open models get better at saying what they don't know", "ai", "Example AI"),
    ("The first full map of a river under the ice", "world", "Example World"),
    ("Why old phones make good weather stations", "tech", "Example Tech"))
TALK = (
    ('you', "Is anything wrong with the server?", {'about': "Home"}),
    ('agent', "No. The processor is at 23% and memory at 44%. The container **paperless** has stopped, and 3 updates are waiting.", {}),
    ('you', "Let News stay for 5 minutes, and restart paperless", {}),
    ('did', "News now stays for 5 minutes", {'words': ['page', 'time', 'news', '5m']}),
    ('ask', "Start the container paperless?", {'words': ['container', 'start', 'paperless'], 'state': 'open'}))
JOURNAL = (
    ('INFO', "systemd", "Started Daily apt upgrade and clean activities"), ('INFO', "dockerd", "Container grafana is healthy"),
    ('WARNING', "kernel", "usb 1-4: device descriptor read took longer than expected"), ('INFO', "sshd", "Server listening on port 22"),
    ('ERROR', "paperless", "Could not open the consume folder: no such file"), ('INFO', "systemd", "Finished Rotate log files"),
    ('INFO', "NetworkManager", "eno1: connected"), ('INFO', "cron", "Backup finished in 42 seconds"),
    ('WARNING', "smartd", "sda: temperature changed from 39 to 41"), ('INFO', "systemd", "Reached target Timer Units"))
OTHERS = (
    "Amber Falls", "Birch and Bone", "Blue Hour Club", "Cedar Lane", "Dune Radio", "Eleven Lamps", "Fjord", "Glass Orchard",
    "Harbour Lights", "Ink and Ivory", "Juniper Sky", "Kites", "Low Tide", "Moss", "Night Ferry", "Old Maps", "Pale Moon Trio",
    "Quiet Engines", "Rain Dept", "Salt Road", "Tin Roof", "Umber", "Velvet Static", "Winter Cabin", "Yonder", "Zephyr Four",
    "Marble Arcade", "North Pier", "Open Window", "Red Kettle", "Stone Garden", "Thistle", "Violet Lane", "West Pier",
    "Wild Oats", "Paper Lanterns", "Lantern Street", "Harvest Moon Duo", "Copper Coast")
BANDS = {"The Example Band": ("Slow Rivers", "Paper Boats")} | dict.fromkeys(OTHERS, ("First Light",))
SONGS = ("Morning Ferry", "The Long Way Home", "Lanterns", "Undertow", "Half Past Blue", "Letters", "Driftwood", "Last Bus")
STAGE = 2       # Seconds the slowest thing needs to come to rest

STORY = ("It is the size of a paperback and hangs next to the coats. From there it turns on the heating before anyone wakes up, keeps the photos of "
         "four people, and tells the youngest when it is time for school. It cost less than a phone. When the internet went down for two days last "
         "winter, nobody in the house noticed.")
REPORT = """## NUC Dashboard 1.3.0

- System: ubuntu 24.04, kernel 6.8.0, x86_64
- Programs: Python 3.12.3, PyQt 6.11.0, Qt 6.11.2
- Desktop: GNOME, x11
- Machine: 8 cores, 16 GB memory, disk 41% full
- Screen: 1280 by 720, scale 1.00
- Service: active, last result success, 0 restarts by systemd, code 0

### What it can use

- Containers: yes
- Phone app: yes
- Reboot and updates: no

### Settings that differ

night.enabled: off
sites.list: changed

### Last warnings and errors

01-02 08:14 WARNING No ‹1›: the site gave code 429 (3 times)
"""
PROGRAMS = [{'pid': 1200 + 37 * i, 'name': name, 'cpu_percent': cpu, 'memory_percent': mb / 343.6, 'rss': mb * 1e6, 'status': "sleeping",
             'create_time': time.time() - 3 * DAY,
             'username': "you", 'num_threads': 12 + i, 'cpu_time': 5400 - 600 * i, 'cmdline_str': command}
            for i, (name, cpu, mb, command) in enumerate((
                ("postgres", 9.1, 412, "postgres -D /var/lib/postgresql/data"), ("jellyfin", 6.4, 688, "/usr/bin/jellyfin --service"),
                ("dockerd", 3.2, 96, "/usr/bin/dockerd"), ("python3", 2.8, 241, "python3 src/main.py"), ("redis-server", 1.1, 18, "redis-server *:6379"),
                ("grafana", 0.9, 164, "grafana server"), ("nginx", 0.4, 22, "nginx: worker process"), ("sshd", 0.1, 9, "sshd: /usr/sbin/sshd -D")))]


class Studio:
    """The dashboard with made-up figures, and a camera in front of it."""

    def __init__(self, only: list[str]):
        """only: the names of the pictures to make; empty for all."""
        self.only, self.out = only, OUT
        self.out.mkdir(parents=True, exist_ok=True)
        import agents
        import away
        import permissions
        from config import ConfigManager
        from main import load_fonts
        agents.installed = list
        agents.look = lambda: self.found
        permissions.look = lambda *_: State(everything=True)          # Not what this machine allows
        away.Away.__init__.__defaults__ = (str(FOLDER / 'away.json'), lambda command, text=None: "", time.time, lambda: "192.168.1.10")
        self.found = [agents.Found("Claude", "Ready", SimpleNamespace(id='claude', name="Claude", path="")),
                      agents.Found("Codex", "Not logged in. Run “codex” once in a terminal.", None), agents.Found("Antigravity", "Not installed", None)]
        self.config = ConfigManager()
        self.config.set_nested('crypto', 'coins', value=list(QUOTES))
        self.config.set_nested('reminders', 'before', value=0)
        self._music()
        load_fonts()
        from tests.app import SPEAKER, make_app, put_devices, snapshot
        self.window = make_app(FOLDER)
        self.window.look_for_agents = lambda then=None: then and then(self.found)
        self.window.load = lambda work, then=None, failed=None: then and then(work())
        library = self.window.library
        while not library.count or library.busy:       # It looks by itself
            QTest.qWait(50)
        library.close()
        self.song = library.browse(('album', "The Example Band", "Slow Rivers")).rows[2]
        self.kitchen = replace(SPEAKER, title="Slow Rivers", artist="The Example Band")
        self.nuc = Device(HERE, "NUC", kind="speaker", online=True, volume=40)
        self.put = lambda *devices: put_devices(self.window, *devices)
        self.put(self.kitchen)
        self.data = self._data(snapshot)
        self._words()
        self.window.update_ui(self.data)
        self.window.bridge.update_data(self.data)
        self.window.show()

    def _music(self):
        """A folder with songs that hold nothing but their names."""
        for band, albums in BANDS.items():
            for album in albums:
                folder = FOLDER / 'music' / band / album
                folder.mkdir(parents=True, exist_ok=True)
                for i, title in enumerate(SONGS, 1):
                    (folder / f"{i:02}. {band} - {title}.mp3").write_bytes(b"\0" * 9)
        dusk(3).scaled(900, 600).save(str(FOLDER / 'music' / "The Example Band" / "Slow Rivers" / "cover.jpg"))
        self.config.set_nested('music', 'enabled', value=True)
        self.config.set_nested('music', 'folders', value=[f"Albums {FOLDER / 'music'}"])

    def own_music(self):
        """The Media page with people's own music."""
        if not self._wants('remote-music'):
            return
        window, page = self.window, self.window.remote_page
        cover = window.library.cover(self.song.song)
        page._covers.get = lambda url: QPixmap(cover) if url else None
        self.put(self.kitchen, replace(self.nuc, app="Music", state="PLAYING", title=self.song.name, artist="The Example Band, Slow Rivers",
                                       song=self.song.song, image=cover, can_pause=True, can_skip=True))
        page.choose(HERE)
        self.page('remote-music', 'remote')
        page._covers.get = lambda url: None
        page._chosen_by_hand = False
        self.put(self.kitchen)

    def _data(self, snapshot) -> dict:
        now = time.time()
        calendar = self.window.calendars.add("Home", "https://example.org/calendar.ics")
        prices = {coin: walk(price, price * 0.0025, trend=0.03, seed=i) for i, (coin, price) in enumerate(QUOTES.items())}
        data = snapshot(
            coins=tuple(QUOTES), coin_histories=prices, eurusd_history=walk(1.07, 0.002, trend=0.03), fx={'usd': 1.1012},
            crypto={coin: {'eur': line[-1], 'eur_24h_change': (line[-1] / line[0] - 1) * 100, 'eur_24h_vol': 1e9, 'eur_market_cap': 1e12}
                    for coin, line in prices.items()},
            cpu_history=walk(22, 3, seed=5), ram_history=walk(44, 0.3, seed=6), net_download_history=walk(2.2e6, 3e5, seed=7),
            net_upload_history=walk(4e5, 6e4, seed=8), usage=usage(now), docker=True, placed=True,
            news=[{'title': title, 'topic': topic, 'source': source, 'link': f"https://example.org/{i}", 'published': now - 1500 * (i + 1),
                   'image_url': str(i), 'summary': "A few sentences about what happened, and why it matters to the people who live there."}
                  for i, (title, topic, source) in enumerate(STORIES)],
            calendar={'calendars': [{**c, 'why': "", 'at': now} for c in self.window.calendars.all()], 'events': appointments(calendar)},
            sites=[{'name': name, 'url': f"https://{name.lower()}.example.org", 'up': True, 'ms': ms, 'why': "", 'since': now - 9e5}
                   for name, ms in (("Blog", 84), ("Shop", 132), ("Photos", 41))])
        data['system_logs'] = [{'timestamp': datetime.now() - timedelta(minutes=7 * i), 'level': level, 'source': source, 'message': message}
                               for i, (level, source, message) in enumerate(JOURNAL)]
        chance = random.Random(4)
        for c in data['containers']:
            running = c['status'] == 'running'
            c.update(image=f"example/{c['name']}:latest", cpu_perc=round(chance.choice((0.1, 0.3, 0.8, 1.4, 2.6)) * running, 1),
                     mem_usage=chance.randrange(18, 720) * 1e6 * running)
        data['detailed_processes'] = PROGRAMS
        data['weather']['hourly']['temperature_2m'] = [6 - 4 * math.cos((i % 24 - 3) / 24 * 2 * math.pi) for i in range(80)]
        data['weather']['daily']['time'] = [(date.today() + timedelta(days=i)).isoformat() for i in range(5)]
        data['weather']['hourly']['precipitation_probability'] = [10] * 80
        return data

    def _words(self):
        """What people said to it and asked of it."""
        window = self.window
        window.chat.agents = {f.agent.id: f.agent for f in self.found if f.agent}
        window.chat._talks = {key: type(window.chat.talk)() for key in window.chat.agents}
        for role, text, more in TALK:
            window.chat._add(role, text, **more)
        tomorrow = datetime.combine(date.today() + timedelta(days=1), datetime.min.time()).timestamp()
        window.reminders.add("Bins out", tomorrow + 8 * 3600, "week")
        window.reminders.add("Call the plumber", tomorrow + 10.5 * 3600)
        window.reminders.add("Water the plants", tomorrow + 2 * DAY + 18 * 3600)
        window.desk.write("Milk\nBatteries for the doorbell\nBirthday card")
        photos = [dusk(seed) for seed in range(len(STORIES))]
        window.photos.refresh()          # None yet, so the pictures of ours show
        window.news_page._pictures.get = lambda url: photos[int(url)] if url else None
        window.notices.add("Restarted grafana")
        self.config.set_nested('ui', 'welcomed', value=True)         # Only its picture opens the first start
        window.notices.add("The internet connection is back")

    def _wants(self, name: str) -> bool:
        return not self.only or name in self.only

    def page(self, name: str, page: str = ""):
        """A picture of a page."""
        if self._wants(name):
            self.window.rotation.held = True        # As if someone opened it: the bar shows the pages of its group
            self.window.stack.setCurrentIndex(self.window.book.number(page or name))
            self.window.update_ui(dict(self.data))
            self._snap(name)

    def sheet(self, name: str, make, page: str = 'home', ready=lambda _sheet: None):
        """A picture of something that lies over a page. make: gives it; ready: does the rest once it is there."""
        if self._wants(name):
            self.window.rotation.held = True
            self.window.stack.setCurrentIndex(self.window.book.number(page))
            sheet = make()
            sheet.open()
            ready(sheet)
            self._snap(name)
            sheet.reject()
            QTest.qWait(500)

    def _snap(self, name: str):
        QTest.qWait(900)
        self.window.grab().toImage().save(str(self.out / f"{name}.webp"), quality=90)

    def looks(self):
        """Home in other colours, a sheet with other corners, whole styles, and the backgrounds to choose from."""
        for name, page, looks in (('looks', 'home', LOOKS), ('corners', 'settings-display', SHAPES)):
            if self._wants(name) and not LOOK:
                self._together(name, self._in_looks([(page, look) for look in looks]))
        for name, told in STYLES.items():
            if self._wants('styles') and not LOOK:
                self._together(f"style-{name.lower().replace(' ', '-')}", self._in_looks([(page, json.loads(told)) for page in ('home', 'settings-display')]))
        if self._wants('backgrounds') and not LOOK:
            import look
            from ui.board.backdrop import artwork
            self._together('backgrounds', [artwork(look.Look(background=look.read_picture(name)), QSize(1280, 720)) for name in look.BACKGROUNDS],
                           look.BACKGROUNDS, columns=3)

    def _in_looks(self, wanted: list[tuple[str, dict]]) -> list[QImage]:
        """Pages, each in a look. Looks are read at the start, so each is drawn by another run of this script, side by side."""
        with tempfile.TemporaryDirectory() as folder:
            runs = []
            for i, (page, look) in enumerate(wanted):
                place = Path(folder) / str(i)
                place.mkdir()
                dusk(4).save(str(place / 'hills.jpg'), quality=92)
                runs.append(subprocess.Popen([sys.executable, __file__, page], stdout=subprocess.DEVNULL,
                                             env={**os.environ, 'NUCDASH_LOOK': json.dumps(look), 'NUCDASH_PICTURES': str(place)}))
            ended = [run.wait() for run in runs]
            if any(ended):
                raise SystemExit("One of the looks couldn't be drawn.")
            return [QImage(f"{folder}/{i}/{page}.webp") for i, (page, _) in enumerate(wanted)]

    def _together(self, name: str, images: list[QImage], names=(), columns: int = 2):
        """One picture of several, with a name under each. Its ground is dark when there are names, or they can't be read on every page."""
        gap, foot = 20, 44 if names else 0
        made = [image.scaledToWidth((1600 - gap * (columns - 1)) // columns, Qt.TransformationMode.SmoothTransformation) for image in images]
        w, h, rows = made[0].width(), made[0].height() + foot, -(-len(made) // columns)
        whole = QImage(columns * w + (columns - 1) * gap, rows * h + (rows - 1) * gap, QImage.Format.Format_ARGB32)
        whole.fill(QColor("#050d0a") if names else 0)
        p = QPainter(whole)
        p.setFont(text_font(24))
        for i, (image, words) in enumerate(itertools.zip_longest(made, names)):
            at = QRectF(i % columns * (w + gap), i // columns * (h + gap), w, h)
            p.drawImage(at.topLeft(), image)
            if words:
                p.setPen(QColor("#edf3f6"))
                p.drawText(at.adjusted(8, h - foot, 0, 0), Qt.AlignmentFlag.AlignVCenter, typeset(words))
        p.end()
        whole.save(str(self.out / f"{name}.webp"), quality=90)

    def screen(self):
        """Every picture of the screen itself."""
        from approved import Ask
        from ui.dialogs import (
            AgentsDialog,
            BackupDialog,
            BriefingDialog,
            CommandDialog,
            ContainerDialog,
            ControlsDialog,
            NewsDetailDialog,
            PermissionsDialog,
            ProcessDetailDialog,
            RemindersDialog,
            ReportDialog,
            SettingsDialog,
            StationDialog,
            WeatherDetailDialog,
        )
        window = self.window
        for name in ('home', 'system', 'containers', 'network', 'markets', 'news', 'logs', 'calendar', 'remote', 'ai'):
            self.page(name)
        self.own_music()
        window.commands.run(['page', 'add', "Kitchen", 'quarters', 'clock', 'weather', 'note', 'sites'])
        self.page('own-page', window.book.ids[-1])
        window.commands.run(['page', 'remove', "Kitchen"])

        self.view()
        self.orders()
        self.cause()
        self.month()
        self.arranging()
        self.voice()
        self.phones()

        def settings(tab):
            self.config.set_nested('reminders', 'before', value=30)
            sheet = SettingsDialog(self.config, window, pairing=window.bridge.pairing)
            sheet.tabs.setCurrentIndex(next(i for i in range(sheet.tabs.count()) if sheet.tabs.tabText(i) == tab))
            self.config.set_nested('reminders', 'before', value=0)
            return sheet

        def tried(sheet):
            for what in ('swipe', 'tap'):
                sheet.step.try_out(what)
            return sheet

        def search(sheet):
            sheet.words.setText("jazz")
            sheet.search()
        found = [{'name': name, 'where': where, 'url': "https://example.org"} for name, where in (
            ("Example Jazz", "France, 192 kbps"), ("Late Night Jazz", "Canada, 128 kbps"), ("Jazz by the Sea", "Portugal, 128 kbps"),
            ("Swing Street", "United States, 192 kbps"), ("Piano Bar", "Italy, 128 kbps"), ("Blue Hour", "Germany, 256 kbps"))]
        brief, story = window.assistant._brief(), self.data['news'][0]
        for name, make, *more in (
                ('welcome', lambda: tried(window.first_start.sheet())),
                ('briefing', lambda: BriefingDialog(brief, "A quiet day. Dinner is the only thing left tonight, and it stays dry.", window)),
                ('controls', lambda: ControlsDialog(self.data['updates'], window)),
                ('container', lambda: ContainerDialog(self.data['containers'][0], window), 'containers'),
                ('weather', lambda: WeatherDetailDialog(self.data['weather'], window)),
                ('reminders', lambda: RemindersDialog(window.reminders, window)),
                ('story', lambda: NewsDetailDialog({**story, 'link': "", 'summary': STORY}, window, window.news_page.photo_of(story)), 'news'),
                ('processes', lambda: ProcessDetailDialog(PROGRAMS, window), 'system'),
                ('settings-alerts', lambda: settings("Alerts")), ('settings-assistant', lambda: settings("Assistant")),
                ('settings-display', lambda: settings("Display")), ('settings-radio', lambda: settings("Music")),
                ('add-station', lambda: StationDialog(lambda _: found, window.load, window), 'remote', search),
                ('command', lambda: CommandDialog(Ask("ls /mnt/nas/Backups | wc -l", ("/mnt/nas/Backups",), 3600), window.approvals, "", window)),
                ('agents', lambda: AgentsDialog(window.look_for_agents, window)),
                ('permissions', lambda: PermissionsDialog(State(kinds=frozenset({'power'}), names={'services': ("docker", "ssh", "nginx"), 'drives': ("sda", "nvme0n1")}),
                                                          None, window)),
                ('backup', lambda: BackupDialog(self._backups(), None, None, window)),
                ('report', lambda: ReportDialog(lambda then: then(REPORT), None, True, window))):
            self.sheet(name, make, *more)
        if self._wants('chat'):
            window.stack.setCurrentIndex(0)
            window.chat_panel.ask(True)
            self._snap('chat')
            window.chat_panel.reject()
        if self._wants('shade'):
            QTest.qWait(500)
            window.shade.open()
            self._snap('shade')
            window.shade.reject()
        if self._wants('night'):
            QTest.qWait(500)
            window.darken()
            self._snap('night')
            window.light()
            QTest.qWait(500)

    @staticmethod
    def _backups():
        names = [f"nucdash-nuc-3fa1-2026122{day}-041000.zip" for day in (7, 0)] + ["nucdash-nuc-3fa1-20261213-041000.zip"]
        return SimpleNamespace(folder="/mnt/nas/Backups/dashboard", made=time.time() - 3 * 86400, weekly=True, has_password=True, busy=False,
                               there=lambda then: then(names))

    def view(self):
        """A page from a description."""
        if not self._wants('view'):
            return
        window = self.window
        window.db.get_metrics_buckets.return_value = {
            'download': walk(2.4e6, 3e5, 240, seed=9), 'upload': walk(7e5, 8e4, 240, seed=10)}
        view = {'name': "My server", 'blocks': [
            {'type': 'figure', 'title': "Disk", 'read': "disk /", 'warn': 60}, {'type': 'chart', 'title': "Network", 'read': ["down", "up"], 'range': "24h"},
            {'type': 'list', 'title': "Containers", 'read': ["container redis", "container paperless", "container-memory grafana"]},
            {'type': 'figure', 'title': "Bitcoin", 'read': "price bitcoin"}, {'type': 'button', 'title': "Restart redis", 'do': ["container", "restart", "redis"]}]}
        window.commands.run(['view', 'make', json.dumps(view)])
        QTest.qWait(500)
        self.page('view', window.book.ids[-1])
        window.commands.run(['page', 'remove', "My server"])

    def orders(self):
        """What it watches."""
        if not self._wants('orders'):
            return
        from approved import Ask
        from readings import Value
        from ui.dialogs import OrdersDialog
        window, number = self.window, 0
        backup = Ask("find /mnt/nas/Backups -type f -mtime -2 | wc -l", ("/mnt/nas/Backups",), 3600)
        window.approvals.allow(backup)
        shown = {**self.data, 'no_commands': "", 'outputs': {backup: Value(lines=("3",))}}
        window.update_ui(shown)
        for order in (
            {'name': "No new backup in two days", 'command': backup.command, 'folders': list(backup.folders), 'every': "1h", 'when': "under 1", 'loud': True},
            {'name': "Jellyfin has stopped", 'read': "container jellyfin", 'when': "is not running"},
            {'name': "The processor is too hot", 'read': "temp", 'when': "over 80", 'for': "10m"},
        ):
            number += 1
            window.commands.run(['order', 'add', json.dumps(order)])
        window.update_ui(shown)
        self.sheet('orders', lambda: OrdersDialog(window, window))
        for _ in range(number):
            window.commands.run(['undo'])

    def cause(self):
        """Why a container stopped."""
        if not self._wants('cause'):
            return
        from attention import Remark
        from finder import Found
        from ui.dialogs import RemarkDialog
        window, key = self.window, 'container:jellyfin'
        finder = window.assistant.finder
        finder.can = lambda _key: True
        finder._found[key] = Found(key, time.time(), False, time.time(), "The system disk ran out of room at 4:12, so Jellyfin could no longer write its database.", True)
        problem = Remark(key, "jellyfin stopped by itself", "It ended with code 1.", 'containers', ('container', 'start', 'jellyfin'), "Start jellyfin", 'fault')
        self.sheet('cause', lambda: RemarkDialog(problem, True, window, finder))
        del finder._found[key], finder.can

    def month(self):
        """The calendar with a whole month."""
        if self._wants('calendar-month'):
            self.page('calendar-month', 'calendar')
            page = self.window.stack.currentWidget()
            page.show_whole(True)
            self._snap('calendar-month')
            page.show_whole(False)

    def arranging(self):
        """Arrange, and a group of pages in it."""
        from ui.dialogs import ArrangeDialog, NewPageDialog
        window = self.window
        self.sheet('add-page', lambda: NewPageDialog(window.book, window.last_data, window, window.thresholds))
        window.commands.run(['group', 'add', "Reading", 'news', 'calendar'])
        self.sheet('arrange', lambda: ArrangeDialog(window.book, [], window))
        self.sheet('groups', lambda: ArrangeDialog(window.book, [], window), ready=lambda sheet: sheet.tabs.setCurrentIndex(1))
        window.commands.run(['undo'])

    def voice(self):
        """The sheet of the voice, as if one is there."""
        from ui.dialogs import VoiceDialog

        class Ready(QObject):
            changed = pyqtSignal()
            chosen = SimpleNamespace(engine='kokoro', name="George, British")
            state, ready, busy, problem, enabled = "Ready", True, "", "", True
            install = stop = step = lambda self, *_: None
        for key, value in (('enabled', True), ('name', "Ada")):
            self.config.set_nested('voice', key, value=value)
        self.sheet('voice', lambda: VoiceDialog(Ready(self.window), self.config, lambda *_: None, self.window, Ready(self.window)))
        for key, value in (('enabled', False), ('name', "")):
            self.config.set_nested('voice', key, value=value)

    def phones(self):
        """The code for a new phone, and phones away from home. Nothing of this machine's own network is in them."""
        import ui.dialogs.away as sheets
        from ui.dialogs import PairingDialog
        sheets.home_address = lambda: "192.168.1.10"
        now = time.time()
        seen = {'a': now - 240, 'b': 0}
        away = SimpleNamespace(on=True, address="home.example.com", port=51820, has=lambda device: device in seen, seen=lambda device: seen.get(device, 0),
                               outdated=lambda _ip: [], handshakes=lambda: seen)
        paired = [{'id': 'a', 'name': "Phone"}, {'id': 'b', 'name': "Tablet"}, {'id': 'c', 'name': "Kitchen tablet"}]
        self.sheet('pairing', lambda: PairingDialog("Phone", "481920", self.window))
        self.sheet('away', lambda: sheets.AwayDialog(away, lambda: paired, lambda: "203.0.113.7", self.window.load, self.window))

    def phone(self):
        """The phone app, served by this script and opened in Chrome."""
        try:
            import playwright.sync_api  # noqa: F401
        except ImportError:
            print("No pictures of the phone: pip install playwright")
            return
        import uvicorn

        from api_server import PhoneApp
        window = self.window
        window.stack.setCurrentIndex(0)
        window.bridge.pairing = PairingManager(str(FOLDER / 'devices.json'))
        self.cookie = window.bridge.pairing.confirm(*window.bridge.pairing.start("Phone"))
        with socket.socket() as free:
            free.bind(('127.0.0.1', 0))
            self.port = free.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(PhoneApp(window.bridge).app, host="127.0.0.1", port=self.port, log_level="error"))
        Thread(target=server.run, daemon=True).start()
        self.shots, self.trouble = {}, None
        visit = Thread(target=self._visit, daemon=True)
        visit.start()
        while visit.is_alive():
            QTest.qWait(50)     # The app asks this thread for things
        if self.trouble:
            raise self.trouble
        for name, *parts in (('phone', 'screen', 'media', 'chat'), ('phone-pages', 'containers', 'calendar', 'more'), ('tablet', 'tablet')):
            if self._wants(name):
                self._side_by_side([QImage.fromData(self.shots[part]) for part in parts]).save(str(self.out / f"{name}.webp"), quality=90)

    @staticmethod
    def _side_by_side(images: list[QImage]) -> QImage:
        gap = 48 if len(images) > 1 else 0
        whole = QImage(sum(i.width() for i in images) + gap * (len(images) - 1), images[0].height(), QImage.Format.Format_ARGB32)
        whole.fill(0)
        p, x = QPainter(whole), 0
        for image in images:
            p.drawImage(x, 0, image)
            x += image.width() + gap
        p.end()
        return whole

    def _visit(self):
        """On a thread of its own: open the app the way a phone does."""
        from playwright.sync_api import sync_playwright
        try:
            with sync_playwright() as play:
                browser = play.chromium.launch(channel='chrome')
                for tablet in (False, True):
                    context = browser.new_context(viewport={'width': 1180, 'height': 760} if tablet else {'width': 390, 'height': 844},
                                                  device_scale_factor=1.5 if tablet else 2, has_touch=True, is_mobile=not tablet, service_workers='block')
                    context.add_cookies([{'name': "nuc_device", 'value': self.cookie, 'domain': "127.0.0.1", 'path': "/"}])
                    view = context.new_page()

                    def plain(route):
                        # Without a certificate here, the page may not insist on one
                        answer = route.fetch()
                        route.fulfill(response=answer, body=answer.text().replace("upgrade-insecure-requests", ""))
                    # No logos of real stations: only this script answers
                    view.route(lambda url: "127.0.0.1" not in url, lambda route: route.abort())
                    view.route(f"http://127.0.0.1:{self.port}/", plain)
                    view.goto(f"http://127.0.0.1:{self.port}/")
                    view.wait_for_timeout(STAGE * 1000)
                    if tablet:
                        self.shots['tablet'] = view.screenshot()
                        continue
                    self.shots['screen'] = view.screenshot()
                    for place in ('media', 'chat'):
                        view.click(f'#dock [data-view="{place}"]')
                        view.wait_for_timeout(STAGE * 500)
                        self.shots[place] = view.screenshot()
                    view.click('#dock [data-view="screen"]')
                    for page in ('containers', 'calendar'):
                        view.request.post(f"http://127.0.0.1:{self.port}/api/control/page/{page}", headers={'Cookie': f"nuc_device={self.cookie}"})
                        view.wait_for_timeout(STAGE * 1000)
                        self.shots[page] = view.screenshot()
                    view.click('#more')
                    view.wait_for_timeout(STAGE * 500)
                    self.shots['more'] = view.screenshot()
                browser.close()
        except Exception as e:
            self.trouble = e


def dusk(seed: int) -> QPixmap:
    """A made-up photo: hills under an evening sky."""
    chance, photo = random.Random(seed), QPixmap(1280, 720)
    p = QPainter(photo)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    sky, warm = QLinearGradient(0, 0, 0, 560), (18 + 74 * seed) % 360
    for at, color in ((0, QColor.fromHsv((warm + 215) % 360, 150, 70)), (0.6, QColor.fromHsv((warm + 330) % 360, 120, 170)),
                      (1, QColor.fromHsv(warm, 140, 245))):
        sky.setColorAt(at, color)
    p.fillRect(photo.rect(), sky)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(255, 240, 215, 230))
    p.drawEllipse(QPointF(880 - 60 * seed, 330), 46, 46)
    for depth in range(4):
        hills, base, phase = QPainterPath(), 400 + 75 * depth, chance.uniform(0, 6)
        hills.moveTo(0, 720)
        for x in range(0, 1281, 16):
            hills.lineTo(x, base + 38 * math.sin(x / (170 - 22 * depth) + phase) + 16 * math.sin(x / 61 + 2 * phase))
        hills.lineTo(1280, 720)
        p.fillPath(hills, QColor.fromHsv((warm + 230) % 360, 130, 105 - 24 * depth))
    p.end()
    return photo


def main():
    """All pictures, or the ones that were named."""
    shutil.copy(ROOT / 'tests' / 'config.json', FOLDER / 'config.json')
    qt = QApplication([])
    studio = Studio(sys.argv[1:])
    studio.looks()
    studio.screen()
    if any(studio._wants(name) for name in ('phone', 'phone-pages', 'tablet')):
        studio.phone()
    shutil.rmtree(FOLDER, ignore_errors=True)
    print(f"The pictures are in {studio.out}")
    qt.processEvents()
    sys.stdout.flush()
    os._exit(0)      # Without waiting for anything that still runs


if __name__ == '__main__':
    main()
