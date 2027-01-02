"""
What is left of the AI agents' limits: a bar for each, emptying as they are used.
"""

import time
from datetime import datetime

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QPainter
from PyQt6.QtWidgets import QSizePolicy

from logic.usage import LOW, NEARLY_OUT, percent_text
from theme import LIGHT, MUTED, TEXT, px
from wording import fmt_ago, fmt_duration

from .charts import Drawing
from .draw import TONES, alpha, draw_text, edge_gradient, text_font

OLD = 1800       # Seconds after which the figures are worth calling old


def left_tone(left: float) -> str | None:
    """Amber when little is left, red when it is nearly out. In percent."""
    return 'fault' if left < NEARLY_OUT else 'warn' if left < LOW else None


def tokens_text(count: int) -> str:
    """ "1.2 million tokens"."""
    if count >= 1e6:
        return f"{count / 1e6:.1f} million tokens"
    if count >= 1e4:
        return f"{count / 1e3:.0f} thousand tokens"
    return f"{count:,} tokens"


def resets_text(at: float | None, now: float, full: bool = False) -> str:
    """ "resets 19:00", "resets Tue 19:00" or "resets 23 Jan"; full adds how long that takes."""
    if not at:
        return ""
    if at <= now:
        return "resets now"
    when, today = datetime.fromtimestamp(at), datetime.fromtimestamp(now)
    clock = when.strftime("%H:%M")
    if full:
        return f"resets {when.strftime('%a')} {when.day} {when.strftime('%b')} {clock}, in {fmt_duration(at - now)}"
    if when.date() == today.date():
        return f"resets {clock}"
    return f"resets {when.strftime('%a')} {clock}" if at - now < 6 * 86400 else f"resets {when.day} {when.strftime('%b')}"


def about_agent(usage: dict, now: float) -> str:
    """What stands beside its name: tokens spent, unless something is wrong."""
    if usage['failed'] and not usage['limits']:
        return "No answer"
    if now - usage['at'] > OLD:
        return f"Last updated {fmt_ago(usage['at'])}"
    return f"{tokens_text(usage['tokens'])} {usage['tokens_about']}" if usage['tokens'] else ""


def tightest(limits: list[dict]) -> list[dict]:
    """Only the limit with the least left."""
    return [min(limits, key=lambda limit: limit['left'])] if limits else []


class UsageBars(Drawing):
    """Every limit when there is room, else the one of each agent that runs out first."""

    HEAD, ROW, GAP = 44, 54, 16

    def __init__(self, full: bool = False, parent=None):
        super().__init__(parent)
        self._full, self._usage = full, None
        self.ROW = 48 if full else self.ROW      # The sheet has less height than a page
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_usage(self, usage: list[dict] | None):
        """What UsageMonitor found; None before its first round."""
        self._usage = usage
        self.redraw()

    def needed(self, usage: list[dict]) -> int:
        """The height that shows every limit."""
        return sum(self.HEAD + self.GAP + self.ROW * max(1, len(u['limits'])) for u in usage) - self.GAP

    def rows(self) -> list[tuple[dict, list[dict]]]:
        """The agents with the limits that fit."""
        usage = self._usage or []
        return [(u, u['limits'] if self.needed(usage) <= self.height() else tightest(u['limits'])) for u in usage]

    def message(self) -> str:
        """What to say instead of the bars; "" when there are some."""
        if self._usage is None:
            return "Asking the agents…"
        return "" if self._usage else "Install Claude, Codex or Antigravity on this machine to see their limits."

    def draw(self, p: QPainter):
        if self.message():
            p.setFont(text_font(px(23)))
            p.setPen(QColor(LIGHT))
            p.drawText(QRectF(self.rect()), Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap, self.message())
            return
        now, rows, w = time.time(), self.rows(), float(self.width())
        # One limit per agent goes on the line of its name
        brief = self.height() < self.needed([{'limits': limits} for _, limits in rows])
        if brief:
            self._draw_brief(p, rows, now, w)
            return
        y = 0.0
        for usage, limits in rows:
            p.setFont(text_font(px(27), QFont.Weight.DemiBold))
            name = draw_text(p, QRectF(0, y, w, self.HEAD - 6), usage['name'], TEXT)
            p.setFont(text_font(px(20)))
            draw_text(p, QRectF(name + 16, y, w - name - 16, self.HEAD - 6), about_agent(usage, now), alpha(TEXT, 0.78), True)
            y += self.HEAD
            for limit in limits:
                self._draw_limit(p, limit, limit['name'], y, w, now)
                y += self.ROW
            if not limits:
                p.setFont(text_font(px(20)))
                draw_text(p, QRectF(0, y, w, 34), "Perhaps its login has expired", MUTED)
                y += self.ROW
            y += self.GAP

    def _draw_limit(self, p, limit: dict, name: str, y: float, w: float, now: float):
        """Name, when it resets if there is room, and what is left, over a bar."""
        tone = left_tone(limit['left'])
        p.setFont(text_font(px(22), QFont.Weight.DemiBold))
        share = f"{percent_text(limit['left'])} left"
        used = draw_text(p, QRectF(0, y, w, 34), share, TONES[tone] if tone else TEXT, True)
        p.setFont(text_font(px(20)))
        when = resets_text(limit['resets'], now, self._full)
        room = p.fontMetrics().horizontalAdvance(when)
        first = min(w - used - 18, p.fontMetrics().horizontalAdvance(name) + 2)
        draw_text(p, QRectF(0, y, first, 34), name, LIGHT)
        if first + 18 + room < w - used - 18:
            draw_text(p, QRectF(0, y, w - used - 18, 34), when, alpha(TEXT, 0.78), True)
        self._bar(p, limit['left'], tone, y + 37, w)

    def _draw_brief(self, p, rows, now: float, w: float):
        """One limit per agent, with the agent's name in front."""
        step = min(100.0, self.height() / len(rows))
        for i, (usage, limits) in enumerate(rows):
            y = i * step
            limit = limits[0] if limits else None
            tone = left_tone(limit['left']) if limit else None
            p.setFont(text_font(px(24), QFont.Weight.DemiBold))
            used = draw_text(p, QRectF(0, y, w, 32), f"{percent_text(limit['left'])} left" if limit else "–",
                              TONES[tone] if tone else TEXT, True)
            draw_text(p, QRectF(0, y, w - used - 14, 32), usage['name'], TEXT)
            if limit:
                self._bar(p, limit['left'], tone, y + 36, w)
            p.setFont(text_font(px(20)))
            said = [limit['name'], resets_text(limit['resets'], now)] if limit else ["No answer"]
            if limit and now - usage['at'] > OLD:
                said = [about_agent(usage, now)]
            draw_text(p, QRectF(0, y + 44, w, 28), ", ".join(s for s in said if s), alpha(TEXT, 0.78))

    @staticmethod
    def _bar(p, left: float, tone: str | None, y: float, w: float):
        p.fillRect(QRectF(0, y, w, 6), alpha(TEXT, 0.13))
        width = w * max(0.0, min(100.0, left)) / 100
        if width:
            p.fillRect(QRectF(0, y, max(6.0, width), 6), QColor(TONES[tone]) if tone else edge_gradient(0, w))
