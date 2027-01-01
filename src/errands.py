"""
Small questions the dashboard asks an agent by itself, such as what lies behind a problem.

The agent gets everything in the question and has no tools at all, so it can only answer. One question at a time; the
answer is a text that the dashboard puts on the screen, or nothing.
"""

import json
import logging
import os
from collections import deque
from collections.abc import Callable

from PyQt6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer

import agents

logger = logging.getLogger(__name__)

PATIENCE_MS = 120_000
MOST_WAITING = 3
LONGEST_ANSWER = 1500


class Errands(QObject):
    """Runs the agent people chose for the chat. The questions wait for each other."""

    def __init__(self, agent: Callable[[], object | None], parent=None):
        """agent: gives the Agent to ask now, or None when there is none."""
        super().__init__(parent)
        self._agent = agent
        self._waiting: deque[tuple] = deque()       # The agent, the question, and who wants the answer
        self._process = None
        self._then = None
        self._asked = None          # The agent that runs now
        self._answer, self._failed = "", ""
        self._patience = QTimer(self)
        self._patience.setSingleShot(True)
        self._patience.setInterval(PATIENCE_MS)
        self._patience.timeout.connect(self.stop)

    @property
    def possible(self) -> bool:
        """Whether there is an agent to ask."""
        return self._agent() is not None

    @property
    def agent(self):
        """The one that would be asked now."""
        return self._agent()

    def ask(self, prompt: str, then: Callable[[str], None]) -> bool:
        """then: gets the answer, empty when none came. False when there is nobody to ask, or too much waits already.

        The question is for the agent of this moment: what may be in it, such as a calendar, differs between them."""
        if not self.possible or len(self._waiting) >= MOST_WAITING:
            return False
        self._waiting.append((self._agent(), prompt, then))
        self._next()
        return True

    def stop(self):
        """Give up on the one that runs."""
        if self._process:
            self._failed = "It took too long"
            self._process.kill()

    def close(self):
        """The dashboard ends."""
        self._waiting.clear()
        if self._process:
            self._process.blockSignals(True)
            self._process.kill()
            self._process.waitForFinished(500)
            self._process = None

    def _next(self):
        if self._process or not self._waiting:
            return
        agent, prompt, then = self._waiting.popleft()
        if agent is not self._agent():      # Someone chose another one meanwhile
            QTimer.singleShot(0, lambda: then(""))
            self._next()
            return
        self._asked, self._then, self._answer, self._failed = agent, then, "", ""
        try:
            os.makedirs(agents.WORK, mode=0o700, exist_ok=True)
            command, given = self._asked.once(prompt)
        except (OSError, AttributeError) as e:
            logger.error(f"Could not ask an agent: {e}")
            QTimer.singleShot(0, lambda: then(""))
            return
        process = self._process = QProcess(self)
        environment = QProcessEnvironment()
        for name, value in agents.environment().items():
            environment.insert(name, value)
        process.setProcessEnvironment(environment)
        process.setWorkingDirectory(agents.WORK)
        process.finished.connect(self._ended)
        process.errorOccurred.connect(lambda error: error == QProcess.ProcessError.FailedToStart and self._ended(-1))
        self._patience.start()
        process.start(command[0], command[1:])
        if self._process is process:
            process.write(given.encode())
            process.closeWriteChannel()

    def _ended(self, code: int, *_):
        process, self._process = self._process, None
        if process is None:
            return
        self._patience.stop()
        for line in bytes(process.readAllStandardOutput()).split(b"\n"):
            try:
                message = json.loads(line)
                step = self._asked.read(message) if isinstance(message, dict) else agents.Step()
            except (ValueError, AttributeError, TypeError):
                continue
            self._answer += step.text
            self._failed = step.failed or self._failed
        process.deleteLater()
        if code or self._failed:
            logger.warning(f"{self._asked.name} gave no answer to the dashboard: {self._failed[:200] or f'it ended with {code}'}")
            self._answer = ""
        then, self._then = self._then, None
        then(self._answer.strip()[:LONGEST_ANSWER])
        self._next()
