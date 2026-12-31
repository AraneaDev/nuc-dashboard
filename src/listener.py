"""
Listener: does what someone said. Simple things at once; the rest goes to the agent in the chat, which asks before it does anything
that matters. Runs on the thread of the screen.
"""

import logging

import lines
from briefing import weather_now
from pagebook import Refused
from speaker import HERE
from spoken import Around, understand

logger = logging.getLogger(__name__)

# What the voice answers, by the first words of a command. Music speaks for itself
ANSWERS = {'timer': lines.YES, 'remind': lines.WILL_REMIND, 'page': lines.SHOWN, 'undo': lines.DONE, 'speedtest': lines.MEASURING}
ON_SCREEN = ('page', 'briefing')
NEEDS_AGENT = "I only understand simple things without an AI agent, such as “set a timer for five minutes”."


class Listener:
    """obey() gives {'kind', 'text'}: done, chat when the agent has it, or failed."""

    def __init__(self, app):
        """app: the main window."""
        self._app = app

    def _around(self) -> Around:
        app, book = self._app, self._app.book
        return Around(app.config.get_nested('voice', 'name') or "", {page.name.lower(): key for key, page in book.pages.items()},
                      [name for name, _ in app.bridge.stations()], app.cast.devices(), HERE)

    def obey(self, text: str, about: bool = False) -> dict:
        """about: what is on the screen goes along when this is for the agent."""
        try:
            orders = understand(text, self._around())
            for order in orders or ():
                done = self._do(order)
                if done:
                    return {'kind': 'done', 'text': done}
        except Refused as e:
            return {'kind': 'failed', 'text': str(e)}
        return self._pass_on(text, about)

    def _do(self, order: list[str]) -> str:
        """What there is to say about it, "" when it didn't work."""
        app, what = self._app, order[0]
        if what == 'thanks':
            app.voice.answer(lines.THANKED)
            return "You're welcome"
        if what == 'weather':
            return weather_now(app.last_data or {}) or "There is no forecast now"
        if what in ON_SCREEN and app.lock_screen.is_open:
            raise Refused("The dashboard is locked. Unlock it on its screen.")
        if app.commands.needs_yes(order):
            return ""
        result = app.commands.run(order)
        if not result['ok']:
            logger.info(f"Said, but not done: {result['text']}")
            return ""
        if what == 'status':
            app.voice.answer(lines.TROUBLE if app.findings() else lines.ALL_WELL)
            return ". ".join(app.findings()) or "Everything is running normally"
        if what in ANSWERS:
            starts = what == 'timer' and order[1][0].isdigit()
            app.voice.answer(lines.TIMER_SET if starts else ANSWERS[what])
        return result['text']

    def _pass_on(self, text: str, about: bool) -> dict:
        chat = self._app.chat
        if not chat.agent:
            return {'kind': 'failed', 'text': NEEDS_AGENT}
        if not chat.send(text, self._app.looking_at(None) if about else None, spoken=True):
            return {'kind': 'failed', 'text': "The assistant is still busy with the last question."}
        return {'kind': 'chat', 'text': ""}
