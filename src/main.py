"""
Where the program starts: the log, the fonts, the size of the screen, and mistakes that may not end it. The window is in window.py.
"""

import argparse
import contextlib
import logging
import os
import signal
import sys
import threading
from logging.handlers import RotatingFileHandler

from PyQt6.QtGui import QFont, QFontDatabase
from PyQt6.QtWidgets import QApplication

import look
from backup import bring_back
from files import FOLDER, kept
from fitting import fit_screen, start_over
from theme import FONT, LOOK
from ui.board.draw import tabular
from upgrade import bring_along
from version import VERSION
from window import DashboardApp

logger = logging.getLogger(__name__)

FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "fonts")
LOG_BYTES, LOG_FILES = 2_000_000, 3     # A full log makes room for a new one; so many old ones stay

def load_fonts():
    """Register the bundled Inter (interface) and JetBrains Mono (technical values) families with Qt."""
    if not os.path.isdir(FONT_DIR):
        logger.warning(f"Font directory missing: {FONT_DIR}")
        return
    for name in sorted(os.listdir(FONT_DIR)):
        if name.endswith(".ttf") and QFontDatabase.addApplicationFont(os.path.join(FONT_DIR, name)) < 0:
            logger.warning(f"Could not load font {name}")


def start_logging():
    """To the journal, and to a file that never grows without end."""
    os.makedirs(FOLDER, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s', handlers=[
        RotatingFileHandler(kept("dashboard.log"), maxBytes=LOG_BYTES, backupCount=LOG_FILES), logging.StreamHandler()])


def options(words=None) -> argparse.Namespace:
    """What someone typed after the program's name."""
    parser = argparse.ArgumentParser(prog="run.sh", description="A touch dashboard for a small home server.")
    parser.add_argument('--window', action='store_true', help="an ordinary window of 1280x720, to try it out on a desktop")
    parser.add_argument('--version', action='version', version=f"NUC Dashboard {VERSION}")
    return parser.parse_args(words)


WHO_TELLS: list = []         # Called after a mistake, from whatever thread it was on


def stay_up(kind, error, trace):
    """A mistake behind one button goes to the log. Without this, Qt ends the whole program for it."""
    if issubclass(kind, KeyboardInterrupt):
        sys.__excepthook__(kind, error, trace)
        return
    logger.critical("Something went wrong; the dashboard goes on", exc_info=(kind, error, trace))
    with contextlib.suppress(Exception):        # Never a mistake about a mistake
        for tell in WHO_TELLS:
            tell()


def stay_up_aside(wrong):
    """The same for a thread of Python's own, which goes past the other one."""
    if wrong.exc_type is not SystemExit:
        stay_up(wrong.exc_type, wrong.exc_value, wrong.exc_traceback)


def main():
    """Run the dashboard until someone closes it."""
    chosen = options()
    start_logging()
    sys.excepthook, threading.excepthook = stay_up, stay_up_aside
    if bring_back() and look.read() != LOOK:       # The colours were read before the backup put them back
        start_over()
    bring_along()
    app = QApplication(sys.argv[:1])
    if not chosen.window:
        fit_screen()
    load_fonts()
    app.setFont(tabular(QFont(FONT, 13)))
    window = DashboardApp(chosen.window)
    window.show()
    WHO_TELLS.append(window.went_wrong.emit)
    signal.signal(signal.SIGTERM, lambda *_: window.close())       # systemd stops the dashboard, or the machine goes down
    code = app.exec() or window.exit_code
    logging.shutdown()
    os._exit(code)  # Leaves without waiting for the web server or a download in progress


if __name__ == "__main__":
    main()
