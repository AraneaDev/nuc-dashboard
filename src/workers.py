"""
Threads for one job each, so the screen never waits.

They are QThreads because their signals arrive on the thread of the screen. Never stop one with terminate(): killed while
it holds Python's lock, it freezes the process.
"""

import logging
from collections.abc import Callable

from PyQt6.QtCore import QObject, QProcess, QProcessEnvironment, QThread, pyqtSignal

import agents

logger = logging.getLogger(__name__)


class AsyncActionWorker(QThread):
    """Does something to the server: restart a container, install updates, reboot."""

    ended = pyqtSignal(bool, str)        # Whether it worked, and what to tell the person

    def __init__(self, action: Callable, *args, done: str = "Done", parent=None):
        """action: gives (worked, message), or only whether it worked. done: the message for that second kind."""
        super().__init__(parent)
        self._action, self._args, self._done = action, args, done

    def run(self):
        """On the thread itself; whatever goes wrong comes out as `ended`."""
        try:
            result = self._action(*self._args)
        except Exception as e:
            logger.error(f"Action failed: {e}", exc_info=True)
            result = False, str(e)
        worked, message = result if isinstance(result, tuple) else \
            (bool(result), self._done if result else "the dashboard's log says why.")
        self.ended.emit(worked, message)


class DataLoaderWorker(QThread):
    """Fetches something."""

    data_loaded = pyqtSignal(object)
    error_occurred = pyqtSignal(str)

    def __init__(self, fetch: Callable, *args, parent=None):
        super().__init__(parent)
        self._fetch, self._args = fetch, args

    def run(self):
        """On the thread itself; ends in data_loaded or error_occurred."""
        try:
            found = self._fetch(*self._args)
        except Exception as e:
            logger.error(f"Background fetch failed: {e}", exc_info=True)
            self.error_occurred.emit(str(e))
        else:
            self.data_loaded.emit(found)


def agent_process(owner: QObject, ended: Callable) -> QProcess:
    """A program of an AI agent, in the agents' own folder and with nothing of our environment. ended: gets its exit code, -1 when it
    never started."""
    process, environment = QProcess(owner), QProcessEnvironment()
    for name, value in agents.environment().items():
        environment.insert(name, value)
    process.setProcessEnvironment(environment)
    process.setWorkingDirectory(agents.WORK)
    process.finished.connect(ended)
    process.errorOccurred.connect(lambda error: error == QProcess.ProcessError.FailedToStart and ended(-1))
    return process


def tell_agent(process: QProcess, command: list[str], given: str):
    """Start it, with this on its input. It may end at once."""
    process.start(command[0], command[1:])
    if process.state() != QProcess.ProcessState.NotRunning:
        process.write(given.encode(errors='replace'))
        process.closeWriteChannel()
