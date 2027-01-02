"""
The part of the dashboard that speaks by itself: reminders, what it points out, the morning briefing, and what stands on
the dark screen.

Rules decide when there is something to say. An agent only writes a few sentences or looks for a cause, without any tool;
what helps is a button for a person. What comes from a calendar goes to an agent only when that one may read it.
"""

import logging
import time
from datetime import datetime

from PyQt6.QtCore import QObject, Qt, QTimer

import briefing
import causes
import lines
from attention import Attention
from errands import Errands
from finder import Finder
from moments import when_words
from options import value_of
from orders import HIDDEN, reason
from refusal import Refused
from remarks import Facts, Remark, certificate_end, certificate_file, other_disks, room_tone
from reminders import Reminders
from ui.alerts import friendly_alert, is_urgent, low_disk
from ui.board.home import figure_values
from ui.board.night import NightNews
from ui.board.status import SERVICE_NAMES, assess, verdict
from ui.dialogs import BriefingDialog, LaterDialog, MemoryDialog, OrderDialog, OrdersDialog, RemarkDialog, RemindersDialog
from ui.layers import open_slabs
from ui.reminder import ReminderCard
from wording import ALL_FINE

logger = logging.getLogger(__name__)

FLARE_AGAIN_S = 3600            # The same alert lights up a dark screen once an hour at most
BRIEFING_AFTER_MS = 900         # The first touch may be meant for something
BRIEFING_STAYS_MS = 10 * 60_000
STALE_S = 2 * 3600              # Sentences this old are written anew
MOST_MISSED = 3
SITE_DOWN_S = 5 * 60
PREPARE_S = 15 * 60             # The voice gets a reminder ready this long ahead
WERE = {"HIGH CPU LOAD": "Processor load was high", "HIGH MEMORY": "Memory use was high",
        "DISK FULL": "The system disk was nearly full", "HIGH CPU TEMP": "The processor ran hot"}


def service_of(about: str, data: dict) -> str:
    """The name of a service as systemd writes it; alerts have it in capitals."""
    about = about.strip().lower()
    return next((name for name in data.get('services') or {} if name.lower() == about), about)


def still_wrong(message: str, data: dict, thresholds: dict) -> bool:
    """Whether what an alert was about goes on. message: as the alert service words it."""
    head, _, about = message.partition(":")
    if head == "SERVICE DOWN":
        return (data.get('services') or {}).get(service_of(about, data)) is False
    if head == "DISK LOW":
        return any(d['name'] == low_disk(about) and room_tone(d, thresholds) == 'fault' for d in other_disks(data.get('disk_detailed')))
    figures = {"HIGH CPU LOAD": 'cpu', "HIGH MEMORY": 'ram', "DISK FULL": 'disk', "HIGH CPU TEMP": 'heat'}
    shown = figure_values(data, thresholds).get(figures.get(head, ""))
    return bool(shown and shown[1])


class Assistant(QObject):
    """Connects those parts to the main window. Runs on the thread of the screen."""

    def __init__(self, app):
        """app: the main window, with its pages, layers and chat in place."""
        super().__init__(app)
        self._app = app
        self.reminders: Reminders = app.reminders
        self.attention: Attention = app.attention
        self.memory = app.memory
        self.errands = Errands(self._agent, self)
        self.finder = Finder(app, self.errands, self.world)
        self._briefing = None               # The sheet, while it is open
        self._said, self._said_at, self._asking = "", 0.0, False
        self._said_events = False           # Those sentences may hold appointments
        self._spoken: dict[str, float] = {}     # Alerts the voice said, and when
        self._looking = False               # The window is about to draw a new snapshot anyway
        self._missed: list[tuple[str, float]] = []      # Alerts since the screen went dark, as the service words them
        self._flared: dict[str, float] = {}
        self.card = ReminderCard(app)
        self.card.done.connect(self.done)
        self.card.later.connect(self._ask_later)
        self.reminders.changed.connect(self._reminders_changed)
        self.reminders.came.connect(self._reminder_came)
        self.attention.changed.connect(self._refresh)
        # Once the snapshot that says so is the one that shows
        self.attention.crashed.connect(self._container_stopped, Qt.ConnectionType.QueuedConnection)
        self.attention.low.connect(self._disk_low, Qt.ConnectionType.QueuedConnection)
        app.home_page.remark_wanted.connect(self.open_remark)
        app.home_page.agenda_wanted.connect(self.open_next)
        app.touch.touched.connect(self._touched)
        self._minute = QTimer(self)
        self._minute.timeout.connect(self._look_at_clock)

    def start(self):
        """Once the window is ready."""
        self.reminders.start()
        self._minute.start(30_000)
        self._reminders_changed()

    def close(self):
        """The dashboard ends."""
        self.errands.close()

    def _on(self, key: str) -> bool:
        return bool(value_of(self._app.config, f"assistant.{key}"))

    def _agent(self):
        """Who writes and looks into things: the one people chose for the chat."""
        chat = self._app.chat
        return chat.agents.get(chat.agent) if self._on('ai') else None

    @property
    def _data(self) -> dict:
        return self._app.latest

    def _refresh(self):
        """Something changed that the pages show."""
        if self._app.last_data and not self._looking:
            self._app.update_ui(self._app.last_data)

    # ------------------------------------------------------------------ with every snapshot
    def extras(self, data: dict) -> dict:
        """What the pages get on top of the worker's snapshot."""
        self._looking = True
        try:
            self._look(data)
        finally:
            self._looking = False
        following = self._next(data)
        return {'remark': self.attention.snapshot(), 'next': following and following[0]}

    def _look(self, data: dict):
        self._watch_orders(data)
        self._watch_sites(data)
        self.attention.look(data)
        self.reminders.read_events((data.get('calendar') or {}).get('events') or [])
        for key, up in (data.get('services') or {}).items():
            if up:
                self.attention.solved(f"service:{key}")
        if self.attention.wants_facts:
            self.attention.expect_facts()
            self._app.load(self._gather, self.attention.learn)

    def _watch_orders(self, data: dict):
        app = self._app
        orders, loud = app.standing_orders(), []
        for order in app.orders.look(orders, data):
            if order.loud and not self.attention.silent(f"order:{order.id}"):          # Once the snapshot that says so is the one that shows
                QTimer.singleShot(0, lambda name=order.name: app.handle_alert(f"ORDER: {name}", datetime.now()))
                loud.append(f"order:{order.id}")
        found = []
        for order in orders:
            off, blind = app.orders.off(order.id), app.orders.blind(order.id)
            if off or blind:
                text = f"I can't check “{order.name}” any more" if blind else order.name
                found.append(Remark(f"order:{order.id}", text, reason(order, data), tone='warn', secret=app.is_secret(order)))
        self.attention.ordered(found)
        for key in loud:
            QTimer.singleShot(0, lambda k=key: self.finder.look(k, by_itself=True))

    def _gather(self) -> Facts:
        """On a side thread."""
        db = self._app.db
        return Facts(db.get_disk_days(), db.get_container_memory(), certificate_end(certificate_file()), db.get_disk_room())

    def _next(self, data: dict) -> tuple[str, bool] | None:
        """The first appointment or reminder of the coming day, and whether it is an appointment."""
        now = time.time()
        found = [(e['start'], e['title'], True) for e in (data.get('calendar') or {}).get('events') or [] if not e['whole']]
        found += [(r['at'], r['text'], False) for r in self.reminders.all() if not r['due']]
        coming = sorted(f for f in found if now < f[0] < now + 24 * 3600)
        return (f"{when_words(coming[0][0], now)}  {coming[0][1]}", coming[0][2]) if coming else None

    # -------------------------------------------------------------------------- reminders
    def _reminders_changed(self):
        self.card.show_due(self.reminders.due())
        self._app.bridge.reminders = {'due': self.reminders.due(), 'all': self.reminders.all()}
        self._refresh()

    def _reminder_came(self, reminder: dict):
        if self._app._night_screen:
            self._app._night_screen.flare()
        voice = self._app.voice
        if not reminder['event']:       # Someone chose this moment, so it is said at night too
            voice.say(lines.A_REMINDER if self._app.lock_screen.is_open else lines.reminder(reminder['text']), 'reminder', True)
        elif voice.appointments and not self._app.lock_screen.is_open:
            voice.say(f"At {datetime.fromtimestamp(reminder['at']):%H:%M}: {reminder['text']}.", 'reminder')

    def done(self, number):
        """From the card or a phone."""
        self._app.voice.stop('reminder')
        self._try(lambda: self.reminders.done(number))

    def _ask_later(self, number):
        shown = self.card.shown
        self._app.voice.stop('reminder')
        seconds = LaterDialog(shown['text'], self._app).choose() if shown else None
        if seconds:
            self._try(lambda: self.reminders.later(number, float(seconds)))

    def _try(self, change):
        """Someone else, on a phone, may have been faster."""
        try:
            change()
        except Refused as e:
            self._app.alert_overlay.say(str(e))

    def open_reminders(self):
        """The list."""
        RemindersDialog(self.reminders, self._app).exec()

    def open_next(self):
        """What stands under the date on Home."""
        following = self._next(self._data)
        if following and following[1]:
            self._app.sheets.behind('calendar', None)
        else:
            self.open_reminders()

    def from_phone(self, action: str, body: dict):
        """add, done, later or remove. Refused when it can't be."""
        if action == 'add':
            try:
                at = datetime.strptime(body['at'], "%Y-%m-%dT%H:%M").timestamp()
            except ValueError:
                raise Refused("That is not a time.") from None
            self.reminders.add(body['text'], at, body['every'])
        elif action == 'later':
            self.reminders.later(body['id'], body['seconds'])
        else:
            {'done': self.reminders.done, 'remove': self.reminders.remove}[action](body['id'])

    # -------------------------------------------------------------------- the dark screen
    def went_dark(self):
        """A new night, or someone asked for the dark."""
        self._missed, self._flared = [], {}
        self.show_night()

    def show_night(self):
        """What stands under the clock now."""
        screen = self._app._night_screen
        if not screen or not self._data:
            return
        data, limits = self._data, self._app.thresholds()
        findings = assess(data, limits)
        text, tone, under = verdict(findings, data)
        if self._app.lock_screen.is_open:       # The dark screen lies over the lock
            reminders = ("A reminder",) if self.reminders.due() else ()
            remark = {} if findings else data.get('remark') or {}
            if str(remark.get('key')).startswith('order:'):
                text, under = HIDDEN, ""
            elif remark.get('private'):
                text, under = ALL_FINE, ""
            elif (data.get('remark') or {}).get('cause'):       # It can name folders and programs
                text, tone, under = verdict(findings, {**data, 'remark': {**data['remark'], 'why': data['remark']['plain']}})
        else:
            reminders = tuple(r['text'] for r in self.reminders.due()[:2])
        figures = figure_values(data, limits)
        shown = value_of(self._app.config, 'ui.figures')
        screen.show_news(NightNews(text, tone, under if tone else "", tuple(figures[k] for k in shown if k in figures), reminders,
                                   self._missed_lines(data, limits)))

    def _missed_lines(self, data: dict, limits: dict) -> tuple[str, ...]:
        """What went wrong in the dark and is over by now, each once."""
        found = {}
        for message, at in self._missed:
            head, _, about = message.partition(":")
            if head == "ORDER":
                if about.strip() not in [r.text for r in self.attention.all()]:
                    name = HIDDEN if self._app.lock_screen.is_open else about.strip()
                    found.setdefault(about, f"{datetime.fromtimestamp(at):%H:%M}  {name}")
            elif not still_wrong(message, data, limits):
                said = f"{SERVICE_NAMES.get(about.strip().lower(), about.strip().capitalize())} had stopped" if head == "SERVICE DOWN" \
                    else f"{low_disk(about)} was nearly full" if head == "DISK LOW" else WERE.get(head, friendly_alert(message))
                found.setdefault(said, f"{datetime.fromtimestamp(at):%H:%M}  {said}")
        lines = list(found.values())
        return tuple(lines[:MOST_MISSED] + ([f"and {len(lines) - MOST_MISSED} more"] if len(lines) > MOST_MISSED else []))

    def _disk_low(self, message: str):
        """An alert like those of the worker, which doesn't know what people put away."""
        self._app.db.save_alert('disk', message)
        self._app.handle_alert(message, datetime.now())
        for r in self.attention.all():
            if r.key.startswith('disk:') and r.tone == 'fault':
                self.finder.look(r.key, by_itself=True)

    def hear(self, message: str):
        """An alert from the worker."""
        now, screen = time.time(), self._app._night_screen
        head, _, about = message.partition(":")
        if head == "SERVICE DOWN":
            self._service_stopped(service_of(about, self._data))
        if is_urgent(message):
            self._say_alert(lines.AN_ORDER[0] if head == "ORDER" and self._app.lock_screen.is_open else lines.alert(message))
        if not screen:
            return
        self._missed.append((message, now))
        del self._missed[:-50]
        self.show_night()
        which = message if head == "ORDER" else message.split(" ")[0] + head
        if is_urgent(message) and now - self._flared.get(which, 0) > FLARE_AGAIN_S:
            self._flared[which] = now
            screen.flare()

    def _say_alert(self, words: str):
        """Not again and again: the screen keeps showing it."""
        now = time.time()
        if now - self._spoken.get(words, 0) > FLARE_AGAIN_S:
            self._spoken[words] = now
            self._app.voice.say(words, 'alert')

    def after_waking(self):
        """Someone touched the dark screen: bring them to what is wrong."""
        worst = next((f for f in assess(self._data, self._app.thresholds()) if f.tone == 'fault'), None)
        if worst:
            self._app.open_page(worst.page)

    # ----------------------------------------------------------------- what it points out
    def open_remark(self):
        """What stands on Home, with what can be done about it."""
        remark, app = self.attention.current, self._app
        if not remark:
            return

        def can_ask():
            return bool(app.chat.agents) and not remark.secret and (not remark.private or app.chat.may_read_calendar())
        sheet = RemarkDialog(remark, can_ask(), app, self.finder)
        choice = sheet.choose()
        kind, _, what = remark.key.partition(":")
        if choice == 'do':
            self._do_about(remark, list(sheet.does))
        elif choice == 'show' and kind == 'order':
            self.open_orders(int(what))
        elif choice == 'show':
            app.show_page(remark.page)
        elif choice == 'ask' and can_ask():       # The agent may be another by now
            app.chat.send("What does this mean, and what can I do about it?", ("this remark", f"{remark.text}\n{remark.why}\n{remark.cause}".strip()))
            app.chat_panel.ask(False)
        elif choice == 'later':
            self.attention.put_away(remark.key)
        elif choice == 'never' and kind == 'order':
            result = app.commands.run(["order", "pause", what])
            app.alert_overlay.say(result['text'], alarm=not result['ok'])
        elif choice == 'never':
            self.attention.mute(kind if remark.private or kind.startswith('frost') else remark.key)

    def _do_about(self, remark, words: list[str]):
        """Run the command that helps. A problem goes by itself once it is over; anything else is dealt with."""
        result = self._app.commands.run(words)
        if not result['ok']:
            self._app.alert_overlay.say(result['text'], alarm=True)
        elif remark.tone != 'fault':
            self.attention.put_away(remark.key)

    def open_notice(self, notice):
        """A message from the past about a figure: why was that?"""
        at = datetime.fromtimestamp(notice.at)
        remark = Remark(notice.key, notice.text, f"{'Today' if at.date() == datetime.now().date() else f'{at:%A}'} at {at:%H:%M}.", 'system')
        sheet = RemarkDialog(remark, False, self._app, self.finder, notice.at)
        choice = sheet.choose()
        if choice == 'do':
            result = self._app.commands.run(list(sheet.does))
            self._app.alert_overlay.say(result['text'], alarm=not result['ok'])
        elif choice == 'show':
            self._app.show_page(remark.page)

    def open_orders(self, number: int = 0):
        """What it watches; number: this one only."""
        there = any(o.id == number for o in self._app.standing_orders())        # It may have been removed meanwhile
        (OrderDialog(self._app, number, self._app) if there else OrdersDialog(self._app, self._app)).exec()

    def open_memory(self):
        """What it remembers and keeps quiet about."""
        sheet = MemoryDialog(self.memory, self.attention, self._app)
        sheet.orders_wanted.connect(self.open_orders)
        sheet.exec()

    # ----------------------------------------------------------------- looking into problems
    def _container_stopped(self, container: str, name: str):
        c = next((c for c in self._data.get('containers') or [] if c['id'] == container), {})
        self._say_alert(lines.container_stopped(name))
        problem = Remark(f"container:{name}", f"{name} stopped by itself", f"It ended with code {c['exit_code']}." if c.get('exit_code') else "",
                         'containers', ('container', 'start', name), f"Start {name}", 'fault')
        self._report(problem)

    def _service_stopped(self, service: str):
        if service not in (self._data.get('services') or {}):
            return
        if service == 'database':       # Either of two: which one is for a person to say
            self.attention.report(Remark("service:database", f"{SERVICE_NAMES['database']} is not running", "", 'logs', tone='fault'))
            return
        problem = Remark(f"service:{service}", f"{SERVICE_NAMES.get(service, service)} is not running", "", 'logs',
                         ('service', 'restart', service), f"Restart {SERVICE_NAMES.get(service, service)}", 'fault')
        self._report(problem)

    def _report(self, problem: Remark):
        """Show it at once, and once more when an agent found out more."""
        if any(r.key == problem.key for r in self.attention.all()):
            return
        self.attention.report(problem)
        self.finder.look(problem.key, by_itself=True)

    def _watch_sites(self, data: dict):
        """A website that stays away is a problem, like a service."""
        sites = {f"site:{s['name']}": s for s in data.get('sites') or []}
        for key, site in sites.items():
            if site['up'] is False and time.time() - (site.get('since') or 0) >= SITE_DOWN_S and not self.attention.silent(key):
                why = site.get('why') or ""
                self._report(Remark(key, f"{site['name']} can't be reached", f"{why[:1].upper()}{why[1:]}." if why else "", 'network', tone='fault'))
        for r in self.attention.all():
            if r.key.startswith('site:') and (r.key not in sites or sites[r.key]['up']):
                self.attention.solved(r.key)

    def world(self) -> causes.World:
        """Where the finder looks."""
        app = self._app
        return causes.World(self._data, app.db, app.docker_mgr, app.net_mon, app.thresholds(), app.standing_orders(), app.is_secret)

    # -------------------------------------------------------------------- the morning briefing
    def _is_morning(self) -> bool:
        return self._on('briefing') and bool(self._data) and briefing.is_time(
            datetime.now(), value_of(self._app.config, 'night.end'), self.attention.briefed)

    def _look_at_clock(self):
        """Have the sentences ready before someone gets up."""
        voice = self._app.voice
        if self._data:
            voice.keep(lines.expected(self._data, self.reminders.all()))
        for r in self.reminders.all():
            if not r['due'] and r['at'] - time.time() < PREPARE_S:
                voice.prepare(lines.reminder(r['text']))
        if self._is_morning():
            brief = self._brief()
            if not self._said_at:
                self._ask_for_words(brief)
            if not self._asking:
                voice.prepare(self._briefing_words(brief))

    def _brief(self) -> dict:
        app = self._app
        alerts = [(n.text, n.at) for n in app.notices.all() if n.alarm]
        private = frozenset(n.text for n in app.notices.all() if n.order)
        return briefing.make(self._data, self.reminders.all(), alerts, time.time(), app.thresholds(), self.attention.all(), private)

    def _briefing_words(self, brief: dict) -> str:
        may = self._app.voice.appointments
        return briefing.spoken(brief, self._said if may or not self._said_events else "", may)

    def _ask_for_words(self, brief: dict):
        def came(answer):
            self._asking = False
            self._said = briefing.tidy(answer)
            if self._briefing and self._said:
                self._briefing.say(self._said)
        if self._asking:
            return
        self._said_at = time.time()
        self._said_events = self._app.chat.may_read_calendar() and any(a['event'] for a in brief['agenda'])
        self._asking = self.errands.ask(
            briefing.question(brief, self._app.chat.may_read_calendar(), self.memory.for_agent()), came)

    def _touched(self):
        if not self._app.is_dark and self._is_morning() and not self._app.phone.screen.pointer.pressing:
            QTimer.singleShot(BRIEFING_AFTER_MS, self._offer_briefing)

    def _offer_briefing(self):
        app = self._app
        if self._is_morning() and not app.is_dark and not self._briefing and not open_slabs(app) and not app.stack.moving:
            self.open_briefing()

    def open_briefing(self):
        """Also when someone asks for it later."""
        if self._is_morning():
            self.attention.note_briefing(briefing.day_of(time.time()))
        brief = self._brief()
        if not self._said or time.time() - self._said_at > STALE_S:
            self._said = ""
            self._ask_for_words(brief)
        sheet = self._briefing = BriefingDialog(brief, self._said, self._app)
        over = QTimer(sheet, singleShot=True)       # Pages turn again when nobody closes it
        over.timeout.connect(sheet.reject)
        over.start(BRIEFING_STAYS_MS)
        self._app.voice.say(self._briefing_words(brief), 'briefing')
        sheet.exec()
        self._app.voice.stop('briefing')
        self._briefing, self._said, self._said_at = None, "", 0.0
