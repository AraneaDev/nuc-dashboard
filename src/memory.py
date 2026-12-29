"""
What people asked the assistant to remember. It goes along with everything an agent is asked.

An agent can only add to it with a person's yes: it reads news and logs that others wrote, and whatever stays here would
speak to every agent from then on.
"""

import json
import logging

from files import kept, write_private
from pagebook import Refused

logger = logging.getLogger(__name__)

MEMORY_FILE = kept("memory.json")
MOST, LONGEST = 40, 200


class Memory:
    """A short list of sentences, kept outside the repository."""

    def __init__(self, path: str = MEMORY_FILE):
        self._path = path
        self._lines: list[str] = []
        try:
            with open(path) as f:
                self._lines = [str(line)[:LONGEST] for line in json.load(f)['lines']][:MOST]
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError) as e:
            logger.error(f"Could not read what to remember: {type(e).__name__}")

    def all(self) -> list[str]:
        """The oldest first."""
        return list(self._lines)

    def keep(self, lines: list[str]):
        """The whole list anew. Refused when it can't be saved; then nothing changed."""
        try:
            write_private(self._path, {'lines': lines})
        except OSError as e:
            logger.error(f"Could not keep what to remember: {e}")
            raise Refused("That couldn't be saved. The log says why.") from None
        self._lines = list(lines)

    def add(self, text: str):
        """One more sentence."""
        text = " ".join(text.split())
        if not text or len(text) > LONGEST:
            raise Refused(f"Give one sentence of at most {LONGEST} characters.")
        if text in self._lines:
            raise Refused("That is remembered already.")
        if len(self._lines) >= MOST:
            raise Refused(f"{MOST} things is the most. Forget one first.")
        self.keep([*self._lines, text])

    def forget(self, number: int) -> str:
        """number: counted from 1. Gives back what it was."""
        if not 1 <= number <= len(self._lines):
            raise Refused(f"There is no number {number}." + (" “nucdash memory” lists them." if self._lines else ""))
        gone = self._lines[number - 1]
        self.keep([line for line in self._lines if line != gone])
        return gone

    def for_agent(self) -> str:
        """The lines as an agent gets them; empty when there is nothing."""
        return "[The person asked you to remember:\n" + "\n".join(f"- {line}" for line in self._lines) + "]" if self._lines else ""
