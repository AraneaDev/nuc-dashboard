"""
Runs the commands that a person approved, one at a time and each at its own pace, and keeps what they said.

Nothing starts without a yes for exactly that, which is asked again right before. What comes out is somebody else's text: it is cleaned,
shown as it is and never written to the log.
"""

import logging
import re
import threading
import time
import unicodedata
from collections.abc import Callable, Iterable

import sandbox
from approved import Approvals, Ask, leads_elsewhere
from readings import WAITING, Value

logger = logging.getLogger(__name__)

MOST_COMMANDS = 8               # On all views together
MOST_LINES, LONGEST_LINE = 20, 500
AGAIN_S = 600                   # At most, after something that failed; also between two looks at whether there is a box
GRACE_S = 5                     # On top of what the box itself takes at most
ESCAPES = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)?|.)")


def clean(text: str) -> tuple[str, ...]:
    """The first lines, without anything that isn't text: colours, control characters, marks that turn its direction."""
    lines = []
    for line in ESCAPES.sub("", text).expandtabs(4).splitlines():
        line = "".join(c for c in line[:LONGEST_LINE] if unicodedata.category(c) not in ('Cc', 'Cf', 'Cs', 'Co', 'Zl', 'Zp')).rstrip()
        if line:
            lines.append(line)
        if len(lines) == MOST_LINES:
            break
    return tuple(lines)


class Outputs:
    """Keeps what the approved commands said last. One that hangs holds up nobody."""

    def __init__(self, approvals: Approvals, now: Callable[[], float] = time.monotonic, missing: str | None = None):
        """missing: why there is no box here, "" for nothing; None: look by itself."""
        self._approvals, self._now, self._lock = approvals, now, threading.Lock()
        self.missing = missing
        self._look_at = 0.0
        self._asks: list[Ask] = []
        self._found: dict[Ask, tuple[float, Value]] = {}      # When it began, and what it said
        self._busy: tuple[Ask | None, float] | None = None    # None in place of an Ask: looking whether there is a box
        self._hangs: dict[Ask, Callable[[], bool]] = {}       # Whether it still does
        self._turn = 0

    def refresh(self, asks: Iterable[Ask]):
        """Start the next one that is due. Returns at once."""
        now, asks = self._now(), list(dict.fromkeys(asks))
        with self._lock:
            self._asks = asks
            self._found = {a: f for a, f in self._found.items() if self._approvals.allowed(a)}      # Also of a page that isn't open now: `every` holds
            self._hangs = {a: still for a, still in self._hangs.items() if still()}
            if self._busy and now - self._busy[1] < sandbox.LONGEST_S + GRACE_S:
                return
            if self._busy and self._busy[0]:       # Its thread hangs as well: go on without it
                self._found[self._busy[0]] = (now, Value(state='failed', text="It took too long"))
            if self.missing != "":
                if now < self._look_at:
                    self._busy = None
                    return
                ask, self._look_at = None, now + AGAIN_S
            else:
                due = [a for a in asks[:MOST_COMMANDS] if a not in self._hangs and self._due(a) <= now and self._approvals.allowed(a)]
                if not due:
                    self._busy = None
                    return
                ask = min(due, key=self._due)
            self._turn += 1
            self._busy = ask, now
            thread = threading.Thread(target=self._work, args=(ask, now, self._turn), name="command", daemon=True)
            if ask:
                self._hangs[ask] = thread.is_alive
            thread.start()

    def _due(self, ask: Ask) -> float:
        found = self._found.get(ask)
        return found[0] + (ask.every if found[1].state == 'ok' else min(ask.every, AGAIN_S)) if found else 0.0

    def _work(self, ask: Ask | None, at: float, turn: int):
        """On a thread of its own."""
        value, left = None, None
        try:
            if ask is None:
                self.missing = sandbox.missing()
            else:
                value = self._run(ask)
        except sandbox.TooLong as e:
            value, left = Value(state='failed', text="It took too long"), e.left
        except sandbox.NoBox as e:
            value = Value(state='failed', text=str(e))
        except Exception as e:       # Whatever happens, the others go on. The text may hold what the command said
            logger.error("A command failed: %s", type(e).__name__)
            value = Value(state='failed', text="It failed")
        with self._lock:
            if turn == self._turn:
                self._busy = None
            if ask:
                self._hangs.pop(ask, None)
                if left:
                    self._hangs[ask] = lambda: left.poll() is None
                if value and self._approvals.allowed(ask):
                    self._found[ask] = at, value

    def _run(self, ask: Ask) -> Value | None:
        for folder in ask.folders:
            wrong = leads_elsewhere(folder)
            if wrong:
                return Value(state='failed', text=wrong)
        if not self._approvals.allowed(ask):         # Taken back meanwhile
            return None
        said = sandbox.run(ask.command, ask.folders)
        lines = clean(said.text)
        if said.code and not lines:
            return Value(state='broke', text=f"It failed ({said.code})", lines=clean(said.error)[:1])
        return Value(lines=lines)

    def snapshot(self) -> dict[Ask, Value]:
        """What is known of everything that was asked for last."""
        with self._lock:
            found = {a: self._found[a][1] if a in self._found else WAITING if self._approvals.allowed(a) else Value(state='asks', text="Waiting for your yes")
                     for a in self._asks}
            return {**found, **{a: Value(state='failed', text=f"There are more than {MOST_COMMANDS} commands") for a in self._asks[MOST_COMMANDS:]}}
