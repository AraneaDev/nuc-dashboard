"""
What the assistant keeps and says: the timer, the note, reminders, what to remember, remarks and their causes.
"""

import re
import time
from datetime import date, datetime, timedelta

from PyQt6.QtCore import QTimer

from context import fenced
from finder import SAME_S
from moments import USE, read_when, when_words
from options import switch
from pagebook import time_text
from refusal import Refused
from ui.dialogs import KINDS, kind_name

from .topic import Topic, timer_seconds


class Assisting(Topic):
    """What the assistant keeps and says."""

    def rows(self) -> list[tuple]:
        """See Topic."""
        return [
            ('change', "timer <5m|1h30m|add|pause|resume|stop> [time]", "Run the timer; a bare number is minutes, “add 2m” gives it more",
             self._timer),
            ('change', "note <text...>", "Write the note, in place of what is there; “note empty” clears it", self._note),
            ('change', "remind <when...> <text...>",
             "Remind the person: “remind tomorrow 8:00 Bins out”, “remind in 20m Tea”, “remind every thursday 19:00 Bins”", self._remind),
            ('read', "reminders", "The reminders, with their numbers", self._reminders),
            ('change', "reminder <done|later|remove> <number> [time]", "Answer a reminder or remove it; later takes a time such as 1h",
             self._reminder),
            ('read', "memory", "What the person asked to remember, with numbers", self._memory),
            ('change', "remember <text...>", "Remember something about the person or the server from now on", self._remember, True),
            ('change', "forget <number>", "Forget one of those", self._forget),
            ('read', "remarks", "What the dashboard points out, and what it keeps quiet about", self._remarks),
            ('read', "why", "Causes that were found, and what one can ask about", self._why),
            ('read', "why facts <about...> [[day] time]", "What may explain it: programs, containers, logs and folders around that time", self._why_facts),
            ('change', "why look <about...>", "Let the AI agent look for the cause of something, and show it on the screen", self._why_look),
            ('change', "mute <kind> [on|off]", "No longer point something out; “mute disk off” for after all", self._mute, True),
            ('change', "briefing", "Show the morning briefing now", self._briefing),
        ]

    def _timer(self, what, time=None):
        desk, what = self._app.desk, what.lower()
        if time is not None and what != 'add' or what == 'add' and time is None:
            raise Refused("Use it like this: nucdash timer 5m, or nucdash timer add 2m")
        if what in ('pause', 'resume', 'stop'):
            {'pause': desk.pause, 'resume': desk.resume, 'stop': desk.stop_timer}[what]()
            return {'pause': "The timer waits", 'resume': "The timer runs again", 'stop': "The timer is off"}[what], None
        seconds = timer_seconds(time or what)
        (desk.add_time if time else desk.run_timer)(seconds)
        return f"The timer has {time_text(round(desk.left))} to go", desk.snapshot()['timer']

    def _note(self, *words):
        desk, text = self._app.desk, " ".join(words)
        text, before = "" if text.lower() == 'empty' else text, desk.note
        desk.write(text)
        if desk.note == before:
            return "Nothing to change on the note", None

        def back():
            if desk.note != text.strip():
                raise Refused("Not undone, because the note was changed again since.")
            desk.write(before)
        what = "The note is written" if text else "The note is empty"
        return self._did(what, back)

    # -- reminders and what the assistant knows ------------------------------------------------
    def _remind(self, *words):
        now, reminders = time.time(), self._app.reminders
        at, every, text = read_when(list(words), now)
        new = reminders.add(" ".join(text), at, every)
        return self._did(f"I will remind you {when_words(at, now, every)}: {new['text']}", lambda: reminders.remove(new['id']))

    def _reminders(self):
        now, found = time.time(), self._app.reminders.all()
        rows = [{'id': r['id'], 'text': r['text'], 'when': when_words(r['at'], now, r['every']), 'due': r['due']} for r in found]
        lines = [f"{r['id']:>3}  {'now, ' if r['due'] else ''}{r['when']}  {r['text']}" for r in rows]
        return "\n".join(lines) or "There are no reminders. " + USE, rows

    def _reminder(self, action, number, time=None):
        reminders = self._app.reminders
        before = next((r for r in reminders.all() if str(r['id']) == number), None)
        if action not in ('done', 'later', 'remove') or (action == 'later') != (time is not None):
            raise Refused("Use it like this: nucdash reminder done 3, or nucdash reminder later 3 1h")
        if not before:
            raise Refused(f"There is no reminder {number}. “nucdash reminders” lists them.")
        if action == 'later':
            reminders.later(number, timer_seconds(time))
        else:
            (reminders.done if action == 'done' else reminders.remove)(number)
        said = {'done': "Done", 'later': f"Later, in {time_text(timer_seconds(time)) if time else ''}", 'remove': "Removed"}[action]
        return self._did(f"{said}: {before['text']}", lambda: reminders.put_back(before))

    def _memory(self):
        lines = self._app.memory.all()
        return "\n".join(f"{i:>3}  {line}" for i, line in enumerate(lines, 1)) or "Nothing was asked to be remembered.", lines

    def _remember(self, *words):
        memory = self._app.memory
        before, text = memory.all(), " ".join(words)
        memory.add(text)
        return self._did(f"I will remember: {text}", lambda: memory.keep(before))

    def _forget(self, number):
        memory = self._app.memory
        before = memory.all()
        gone = memory.forget(int(number) if number.isdecimal() else 0)
        return self._did(f"Forgotten: {gone}", lambda: memory.keep(before))

    def _remarks(self):
        attention = self._app.attention
        # An agent may be asking, and those from the calendar aren't always for it
        rows = [{'kind': r.key, 'text': r.text, 'why': f"{r.why} {r.cause}".strip()} for r in attention.all() if not r.private and not r.secret]
        lines = [f"{r['kind']}: {r['text']}. {r['why']}" for r in rows] or ["There is nothing to point out."]
        if attention.muted:
            lines.append(f"Quiet about: {', '.join(attention.muted)}")
        return "\n".join(lines), {'remarks': rows, 'muted': attention.muted}

    def _private(self, key: str) -> bool:
        """About an order that an agent may not know of."""
        return any(f"order:{o.id}" == key and self._app.is_secret(o) for o in self._app.standing_orders())

    @staticmethod
    def _moment(words: tuple[str, ...]) -> tuple[tuple[str, ...], float | None]:
        """A time at the end, with maybe a day before it, taken off."""
        if len(words) < 2 or not re.fullmatch(r"\d{1,2}:\d{2}", words[-1]):
            return words, None
        rest, now, day = words[:-1], datetime.now(), None
        if len(rest) > 1 and rest[-1].lower() in ('today', 'yesterday'):
            day, rest = now.date() - timedelta(days=rest[-1].lower() == 'yesterday'), rest[:-1]
        try:
            if len(rest) > 1 and re.fullmatch(r"\d{4}-\d\d-\d\d", rest[-1]):
                day, rest = date.fromisoformat(rest[-1]), rest[:-1]
            at = datetime.combine(day or now.date(), datetime.strptime(words[-1], "%H:%M").time())
        except ValueError:
            raise Refused("That is no time. Give it like this: 15:00, yesterday 15:00 or 2027-01-31 15:00.") from None
        if not day and at > now:
            at -= timedelta(days=1)
        if at > now or now - at > timedelta(days=3):
            raise Refused("Choose a moment in the last three days: programs are kept no longer.")
        return rest, at.timestamp()

    def _why(self):
        found = [f for f in self._app.assistant.finder.found() if not self._private(f.key)]
        rows = [{'about': f.key, 'at': f.at, 'busy': f.busy, 'cause': f.cause, 'sure': f.sure} for f in found]
        lines = [f"{f.key}{self._when(f)}: " + ("looking into it" if f.busy else f"{'likely' if f.sure else 'not clear'}: {f.cause}" if f.cause else "no cause found")
                 for f in found]
        return "\n".join([*(lines or ["Nobody looked for a cause lately."]), self._askable()]), {'found': rows}

    @staticmethod
    def _when(found) -> str:
        """Only for a look at the past."""
        return f" on {time.strftime('%d %b at %H:%M', time.localtime(found.at))}" if (found.done_at or time.time()) - found.at > SAME_S else ""

    def _askable(self) -> str:
        data = self._data()
        names = ['cpu', 'ram', 'temp', *(f"disk:{d['mountpoint']}" for d in data.get('disk_detailed') or []),
                 *(f"order:{o.id}" for o in self._app.standing_orders() if not self._app.is_secret(o)), *(f"site:{s['name']}" for s in data.get('sites') or []),
                 *(f"service:{s}" for s in data.get('services') or {} if s != 'database')]
        return f"One can ask about: {', '.join(names)}, and container:<name>, memory:<name> or restarts:<name> for a container."

    def _why_about(self, words: tuple[str, ...]) -> str:
        key = " ".join(words)
        if self._private(key):
            raise Refused("That order is private, so there is nothing to tell about it.")
        return key

    def _why_facts(self, *words):
        words, at = self._moment(words)
        key = self._why_about(words)
        text = self._app.assistant.finder.facts(key, at)
        if text == "":
            raise Refused(f"There is nothing to look into under “{key[:40]}”. {self._askable()}")
        return (fenced(text), {'facts': text}) if text else ("This is being gathered. Give the same command again in a few seconds.", None)

    def _why_look(self, *words):
        key, finder = self._why_about(words), self._app.assistant.finder
        if not finder.can(key):
            raise Refused("There is no AI agent to ask, or it may not help." if not self._app.assistant.errands.possible
                          else f"There is nothing to look into under “{key[:40]}”. {self._askable()}")
        finder.look(key)
        found = finder.state(key)
        return ("Somebody is looking into it. “why” tells what came out." if found.busy else f"{'Likely' if found.sure else 'Not clear'}: {found.cause}"), None

    def _mute(self, kind, quiet='on'):
        attention, quiet, kind = self._app.attention, switch(quiet), kind.partition(":")[0].lower() + "".join(kind.partition(":")[1:])
        if kind.partition(":")[0] not in KINDS:
            raise Refused(f"There is no kind “{kind}”. Choose from {', '.join(KINDS)}.")
        if (kind in attention.muted) == quiet:
            return "That is so already", None
        attention.mute(kind, quiet)
        return self._did(f"{kind_name(kind)}: {'no longer pointed out' if quiet else 'pointed out again'}",
                         lambda: attention.mute(kind, not quiet), asks=True)

    def _briefing(self):
        self._app.light()
        QTimer.singleShot(0, self._app.assistant.open_briefing)       # The sheet returns only when it closes
        return "The briefing is on the screen", None
