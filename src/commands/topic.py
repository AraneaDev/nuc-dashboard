"""
What the commands about one subject share: a line in the table for each, and the way to change something.
"""

import re
from collections import namedtuple

from pagebook import parse_time
from refusal import Refused

# asks: an agent needs a person's yes for it, also when the level alone doesn't ask for that
Command = namedtuple('Command', "level usage about run asks", defaults=(False,))

# What a button on a view may do. The ones that act on the server ask first, whoever made the button
BUTTONS = ('page open', 'remote', 'music play', 'music shuffle', 'timer', 'dark', 'speedtest', 'briefing', 'container', 'service', 'cleanup')


class Topic:
    """Commands about one subject. Each gives its words for people and the same as data."""

    def __init__(self, commands, app):
        """commands: all of them, for what one subject asks of another. app: the main window."""
        self._all, self._app = commands, app
        self._config, self._book = app.config, app.book
        self._change, self._did = commands.changes.change, commands.changes.did

    def rows(self) -> list[tuple]:
        """Its commands, each as the fields of Command."""
        raise NotImplementedError

    def _state(self) -> dict:
        """What a phone would get now. Refused while the dashboard is still starting."""
        state = self._app.remote_state()
        if not state['ready']:
            raise Refused("The dashboard is still starting. Try again in a moment.")
        return state

    def _data(self) -> dict:
        """The newest snapshot, refused just like that."""
        self._state()
        return self._app.last_data or {}


def timer_seconds(text: str) -> int:
    """Minutes when it is just a number; "1h30m" also counts."""
    text = text.lower()
    parts = re.findall(r"[0-9]{1,6}[a-z]*", text)
    if not parts or "".join(parts) != text:
        raise Refused(f"“{text}” is not a time. Use something like 30s, 5m or 1h.")
    return int(text) * 60 if text.isdecimal() else sum(parse_time(p) for p in parts)
