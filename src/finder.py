"""
Looks for the cause of a problem: gathers what may explain it, asks the chosen agent at most twice, and remembers the answer.

Somebody taps “Find out why”, or the assistant does it by itself. One look at a time. What was found stays in memory only.
"""

import logging
import time
from collections import deque
from dataclasses import dataclass, field

from PyQt6.QtCore import QObject, pyqtSignal

import causes

logger = logging.getLogger(__name__)

AGAIN_S = 600           # An answer this young is shown again
SAME_S = 1200           # Two moments closer than this are one
STAYS_S = 86400
PAST_S = 2 * 86400      # What went wrong longer ago is looked at as it is now


@dataclass
class Found:
    """One look, while it goes on and after."""

    key: str
    at: float                               # The moment it is about
    busy: bool = True
    done_at: float = 0
    cause: str = ""                         # "" when nothing came out
    sure: bool = False
    does: tuple = ()                        # A command that helps
    label: str = ""
    looked_at: list[str] = field(default_factory=list)
    sent: str = ""                          # Exactly what the agent got, the last time
    shown: bool = False                     # It is about a remark, and ends with it


class Finder(QObject):
    """Runs on the thread of the screen; only the gathering doesn't."""

    changed = pyqtSignal(str)               # The key of the problem

    def __init__(self, app, errands, world, clock=time.time):
        """errands: who asks the agent; world: gives the causes.World of now."""
        super().__init__(app)
        self._app, self._errands, self._world, self._clock = app, errands, world, clock
        self._found: dict[str, Found] = {}
        self._before: list[Found] = []          # Looks at another moment of the same kind, which still are an answer about that one
        self._waiting: deque[tuple[Found, causes.Case]] = deque()
        self._now: Found | None = None
        self._files: dict[tuple[str, float | None], tuple[float, str | None]] = {}        # By problem and moment: when, and the file once it is there
        app.attention.changed.connect(self._follow)

    def can(self, key: str) -> bool:
        """Whether someone can be asked, and there is something to look at."""
        return self._errands.possible and causes.case(key, self._clock(), self._world()) is not None

    def state(self, key: str, at: float | None = None) -> Found | None:
        """What is known about it, or that someone looks. at: only when it is about that moment."""
        last = self._found.get(key)
        if at is None:
            return last if last and self._stays(last) else None
        near = [f for f in (last, *self._before) if f and f.key == key and abs(f.at - at) < SAME_S and self._stays(f)]
        return min(near, key=lambda f: abs(f.at - at), default=None)

    def _stays(self, found: Found) -> bool:
        return found.busy or self._clock() - found.done_at < STAYS_S

    def found(self) -> list[Found]:
        """Everything that is known now."""
        return [f for f in (*self._found.values(), *self._before) if self._stays(f)]

    def look(self, key: str, at: float | None = None, by_itself: bool = False) -> bool:
        """Start, unless the answer is there or on its way. at: when it went wrong. False when there is nothing to look for."""
        at = self._moment(key) if at is None else at
        if by_itself:
            self._starts(key, at)
        known = self.state(key, at)
        if known and (known.busy or known.cause and self._clock() - known.done_at < AGAIN_S):
            self._bring_back(known)
            return True
        case = causes.case(key, at, self._world()) if self._errands.possible else None
        if not case or by_itself and not self._app.attention.may_look_into(key):
            return False
        self._put_aside(key, at)
        found = self._found[key] = Found(key, at, shown=self._remarked(key))
        self._waiting.append((found, case))
        self.changed.emit(key)
        self._next()
        return True

    def _put_aside(self, key: str, at: float):
        """Make room for a look at this moment. What is known about another one stays, unless it came with a problem."""
        last = self._found.pop(key, None)
        if last and not last.shown:
            self._before.append(last)
        self._before = [f for f in self._before if self._stays(f) and (f.key != key or abs(f.at - at) >= SAME_S)]

    def _bring_back(self, known: Found):
        """Someone asks about an earlier one again, so that is the last one now."""
        last = self._found.get(known.key)
        if last is not known and not (last and last.shown):
            self._before = [f for f in self._before if f is not known] + ([last] if last else [])
            self._found[known.key] = known

    def _is_wanted(self, found: Found) -> bool:
        return self._found.get(found.key) is found or any(f is found for f in self._before)

    def _starts(self, key: str, at: float):
        """It is a problem from now on. Someone may have asked before that: about the same moment, or when nothing was wrong yet."""
        known = self._found.get(key)
        if known and not known.shown:
            if known.at == at:
                known.shown = True
                self._explain(known)
            else:
                del self._found[key]

    def facts(self, key: str, at: float | None = None) -> str | None:
        """The file about it, as it is now or at that moment: None while it is gathered, "" when there is nothing to gather. Asks no agent."""
        which = key, at
        began, text = self._files.get(which, (0, ""))
        if self._clock() - began < AGAIN_S and (text or text is None):
            return text
        case = causes.case(key, self._moment(key) if at is None else at, self._world())
        if not case:
            return ""
        now = self._clock()
        self._files = {k: f for k, f in self._files.items() if now - f[0] < AGAIN_S} | {which: (now, None)}

        def came(parts):
            self._files[which] = now, f"{case.problem}\n{causes.file_of(case, parts)}"
        self._app._load(lambda: causes.gather(case.first), came, lambda _error: self._files.pop(which, None))
        return self._files.get(which, (0, None))[1]

    # -- one look ------------------------------------------------------------------------------
    def _next(self):
        while not self._now and self._waiting:
            found, case = self._waiting.popleft()
            if self._is_wanted(found):         # Else it was over before its turn
                self._now = found
                self._gather(found, case, case.first, [], self._errands.agent)

    def _gather(self, found: Found, case: causes.Case, items: list, before: list, agent):
        """before: what was gathered for the first question."""
        def came(parts):
            self._ask(found, case, [*parts, *before], bool(before), agent)
        self._app._load(lambda: causes.gather(items), came, lambda _error: self._end(found))

    def _ask(self, found: Found, case: causes.Case, parts: list, last: bool, agent):
        def answered(text):
            answer = causes.read_answer(text, case, last)
            if answer and answer.more and self._errands.agent is agent:
                self._gather(found, case, [case.more[n - 1] for n in answer.more], parts, agent)
            else:
                self._end(found, case, answer if answer and not answer.more else None)

        found.looked_at = [title for title, _ in parts]
        question = causes.question(case, causes.file_of(case, parts), last, self._app.memory.for_agent())
        if self._errands.agent is agent and not self._private(found.key) and self._errands.ask(question, answered):
            found.sent = question
        else:
            self._end(found)

    def _end(self, found: Found, case: causes.Case | None = None, answer: causes.Answer | None = None):
        self._now = None if self._now is found else self._now
        found.busy, found.done_at = False, self._clock()
        if answer and case:
            found.cause, found.sure = answer.cause, answer.sure
            if answer.choice:
                found.does, _, found.label = case.choices[answer.choice]
        if self._is_wanted(found):
            self._explain(found)
            self.changed.emit(found.key)
        self._next()

    def _private(self, key: str) -> bool:
        """An order that no agent may know of any more: that can change while a look waits for its turn."""
        return any(f"order:{o.id}" == key and self._app.is_secret(o) for o in self._app.standing_orders())

    # -- along with what it is about ----------------------------------------------------------------
    def _explain(self, found: Found):
        if found.cause and found.sure and found.shown:
            self._app.attention.explain(found.key, found.cause, found.does, found.label)

    def _remarked(self, key: str) -> bool:
        return any(r.key == key for r in self._app.attention.all())

    def _follow(self):
        """A problem that is over takes its cause along: the next time it can have another one."""
        over = [key for key, found in self._found.items() if found.shown and not self._remarked(key)]
        for key in over:            # All of them first: explain() leads back here
            del self._found[key]
        self._files = {which: f for which, f in self._files.items() if which[0] not in over}
        for key in over:
            self._app.attention.explain(key)
            self.changed.emit(key)

    def _moment(self, key: str) -> float:
        """When it went wrong, as far as that is known and not too long ago."""
        kind, _, name = key.partition(":")
        at = 0
        if kind == 'order' and name.isdigit():
            at = self._app.orders.off(int(name)) or 0
        elif kind == 'site':
            at = next((s.get('since') or 0 for s in (self._app.last_data or {}).get('sites') or [] if s['name'] == name), 0)
        return at if self._clock() - at < PAST_S else self._clock()
