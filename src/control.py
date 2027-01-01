"""
The doors for commands: sockets only this user can open. One line of JSON in, one line back.

The command line has one, AI agents have another. So the dashboard knows who asks without taking their word for it.
"""

import json
import logging
import os

from PyQt6.QtCore import QObject
from PyQt6.QtNetwork import QLocalServer, QLocalSocket

from files import kept

logger = logging.getLogger(__name__)

LONGEST = 64 * 1024     # Bytes in a request


def socket_path() -> str:
    """scripts/nucdash looks in the same place."""
    return os.environ.get('NUCDASH_SOCKET') or kept("control.sock")


def agent_socket_path() -> str:
    """Next to the other one, also in the tests."""
    return os.path.join(os.path.dirname(socket_path()), "agent.sock")


class ControlServer(QObject):
    """One door. Commands run on the thread of the screen, one by one."""

    def __init__(self, run, parent=None, path: str | None = None):
        """run: takes a list of words, gives a dict to answer with."""
        super().__init__(parent)
        self._path = path or socket_path()
        self._run = run
        self._visitors = set()      # Held until they leave: else Python may tidy a visitor's handlers up before it says anything, and it waits in vain
        self._server = QLocalServer(self)
        self._server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self._server.newConnection.connect(self._welcome)

    def start(self) -> bool:
        """False when another dashboard is listening there."""
        path = self._path
        there = QLocalSocket()
        there.connectToServer(path)
        if there.waitForConnected(200):
            there.abort()
            logger.warning("Another dashboard already takes commands at %s", path)
            return False
        QLocalServer.removeServer(path)     # Left behind when the power went
        if not self._server.listen(path):
            logger.error("No commands: %s", self._server.errorString())
            return False
        return True

    def stop(self):
        """No more visitors."""
        self._server.close()

    def _welcome(self):
        while (visitor := self._server.nextPendingConnection()) is not None:
            self._visitors.add(visitor)
            visitor.disconnected.connect(lambda v=visitor: self._goodbye(v))
            visitor.readyRead.connect(lambda v=visitor: self._read(v))
            self._read(visitor)

    def _goodbye(self, visitor):
        self._visitors.discard(visitor)
        visitor.deleteLater()

    def _read(self, visitor):
        if not visitor.canReadLine():
            if visitor.bytesAvailable() > LONGEST:
                visitor.abort()
            return
        answer = self._answer(bytes(visitor.readLine(LONGEST)))
        visitor.write(json.dumps(answer, default=str).encode() + b"\n")
        visitor.flush()
        visitor.disconnectFromServer()

    def _answer(self, line: bytes) -> dict:
        try:
            words = json.loads(line)['command']
            if not isinstance(words, list) or not all(isinstance(w, str) for w in words):
                raise ValueError("not a list of words")
        except (ValueError, KeyError, TypeError):
            return {'ok': False, 'text': "That was not a command.", 'data': None}
        try:
            return self._run(words)
        except Exception:
            logger.exception("Command failed: %s", words)
            return {'ok': False, 'text': "That went wrong. The dashboard's log says why.", 'data': None}
