"""
What the voice is going to say in the same words each time. The voice makes these ahead and keeps them.

Whoever says one of them takes the words from here, or it would be made on the spot after all.
"""

from ui.alerts import ALERT_WORDING, is_urgent, low_disk
from ui.board.status import SERVICE_NAMES

# Each has some ways to say it, and the voice takes another one than last time. One with {name} only counts when the voice has a name.
SAMPLE = ("Good morning. I'm {name}, and this is how I sound when I read you the briefing.",
          "Good morning. This is how I sound when I read you the briefing.")
SERVER_IS_ON = ("The server is on again, and the dashboard is ready.", "{name} here. The server is on again, and everything is ready.")
BACK = ("The dashboard is back.", "I'm back.", "{name} here. The dashboard is ready again.")
RESTARTING = ("The dashboard restarts. One moment.", "One moment, I'll be right back.")
REBOOTING = ("The server restarts now. It will be back in a few minutes.", "Restarting the server. See you in a few minutes.")
SHUTTING_DOWN = ("The server shuts down now. Goodbye.", "Shutting down. Until next time.")
GOODBYE = ("Goodbye.", "Until next time.")
UPDATED = ("The updates are installed.", "All updates are in.")
NOT_UPDATED = ("The updates didn't install. The screen says more.",)
TIMER_OVER = ("Your timer is done.", "Time's up. Your timer is done.", "That was your timer.")
A_REMINDER = ("There is a reminder for you.",)
AN_ORDER = ("Something you asked me to watch needs a look.",)       # Over the lock screen
# Answers to what someone asks from a phone, where nothing else says that it arrived
YES = ("Right away.", "Certainly.", "Of course.", "Very good.")
TIMER_SET = ("The timer is running.", "Your timer has started.", "Timer set.")
WILL_REMIND = ("I'll remind you.", "Noted. I'll remind you.", "I won't forget.")
NOTED = ("Noted.", "I've written it down.", "It's on the board.")
SHOWN = ("It's on the screen.", "There you go.", "Here it is, on the screen.")
MEASURING = ("Let me measure that.", "I'm measuring the connection. Half a minute.")
WELCOME = ("Welcome. Your phone is connected.", "Welcome. I'm {name}, and your phone is connected.")
THANKED = ("You're welcome.", "My pleasure.", "At your service.")
ALL_WELL = ("All is well.", "Everything is running normally.", "All is well with the server.")
TROUBLE = ("Something needs your attention. It's on your phone.",)
# How something ended that took a while
DONE = ("That's done.", "All done.", "Finished.")
FAILED = ("That didn't work. The screen says why.", "I'm afraid that didn't work. The screen says why.")
GOOD_NIGHT = ("Good night.", "Good night. Sleep well.", "Sleep well.")
FIXED = (SAMPLE, YES, TIMER_OVER, A_REMINDER, AN_ORDER, TIMER_SET, WILL_REMIND, DONE, FAILED, RESTARTING, BACK, SERVER_IS_ON, REBOOTING, SHUTTING_DOWN, GOODBYE,
         UPDATED, NOT_UPDATED, NOTED, SHOWN, MEASURING, WELCOME, GOOD_NIGHT,
         THANKED, ALL_WELL, TROUBLE)
MOST_CONTAINERS = 40


def ways(line: str | tuple, name: str = "") -> list[str]:
    """The ways to say this, with the name of the voice filled in."""
    return [way.replace("{name}", name) for way in ((line,) if isinstance(line, str) else line) if name or "{name}" not in way]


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
    if head == "ORDER":
        return about if about.endswith((".", "!", "?")) else f"{about}."
    if head == "DISK LOW":
        return f"{low_disk(about)} is nearly full."
    return f"{ALERT_WORDING.get(head, head.capitalize())}."


def expected(data: dict, reminders: list[dict]) -> list[str | tuple]:
    """Everything that can be said again and again on this machine. data: a snapshot; reminders: all of them."""
    return [*FIXED, *(alert(head) for head in ALERT_WORDING if is_urgent(head)),
            *(alert(f"SERVICE DOWN: {service}") for service in data.get('services') or {}),
            *(reminder(r['text']) for r in reminders if r['every']),
            *(container_stopped(c['name']) for c in (data.get('containers') or [])[:MOST_CONTAINERS] if c.get('name'))]
