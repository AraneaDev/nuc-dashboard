"""
What the voice is going to say in the same words each time. The voice makes these ahead and keeps them.

Whoever says one of them takes the words from here, or it would be made on the spot after all.
"""

from ui.alerts import ALERT_WORDING, is_urgent
from ui.board.status import SERVICE_NAMES

SAMPLE = "Good morning. This is how I sound when I read you the briefing."
SERVER_IS_ON = "The server is on again, and the dashboard is ready."
BACK = "The dashboard is back."
RESTARTING = "The dashboard restarts. One moment."
REBOOTING = "The server restarts now. It will be back in a few minutes."
SHUTTING_DOWN = "The server shuts down now. Goodbye."
UPDATED = "The updates are installed."
NOT_UPDATED = "The updates didn't install. The screen says more."
TIMER_OVER = "Your timer is done."
A_REMINDER = "There is a reminder for you."
FIXED = (SAMPLE, SERVER_IS_ON, BACK, RESTARTING, REBOOTING, SHUTTING_DOWN, UPDATED, NOT_UPDATED, TIMER_OVER, A_REMINDER)
MOST_CONTAINERS = 40


def reminder(text: str) -> str:
    """One that is due."""
    return f"A reminder: {text}."


def container_stopped(name: str) -> str:
    """Nobody asked it to."""
    return f"{name} stopped by itself."


def alert(message: str) -> str:
    """An alert as the alert service words it, without its figure."""
    head, _, about = message.partition(":")
    about = about.strip()
    if head == "SERVICE DOWN":
        return f"{SERVICE_NAMES.get(about.lower(), about.capitalize())} has stopped."
    return f"{ALERT_WORDING.get(head, head.capitalize())}."


def expected(data: dict, reminders: list[dict]) -> list[str]:
    """Everything that can be said again and again on this machine. data: a snapshot; reminders: all of them."""
    return [*FIXED, *(alert(head) for head in ALERT_WORDING if is_urgent(head)),
            *(alert(f"SERVICE DOWN: {service}") for service in data.get('services') or {}),
            *(reminder(r['text']) for r in reminders if r['every']),
            *(container_stopped(c['name']) for c in (data.get('containers') or [])[:MOST_CONTAINERS] if c.get('name'))]
