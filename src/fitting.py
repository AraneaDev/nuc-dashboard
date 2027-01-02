"""
Everything is laid out for one size of screen; on another one it is drawn larger or smaller.
"""

import logging
import os
import sys

from PyQt6.QtWidgets import QApplication

logger = logging.getLogger(__name__)

SCREEN = (1280, 720)


def scale_for(width: int, height: int) -> float:
    """How much larger than designed everything has to be to fill a screen of so many pixels."""
    return round(min(width / SCREEN[0], height / SCREEN[1]), 3)


def measured(screen) -> tuple[int, int, float]:
    """Its real pixels, and the scale that goes with them."""
    size = screen.size() * screen.devicePixelRatio()
    return size.width(), size.height(), scale_for(size.width(), size.height())


def start_over():
    """The same program from the beginning, for what is only read when it starts."""
    logging.shutdown()
    os.execv(sys.executable, [sys.executable, *sys.argv])


def fit_screen():
    """
    On a screen of another size Qt draws everything larger or smaller. It only takes that from its surroundings when it
    starts, so the program starts itself again, once. Someone who set QT_SCALE_FACTOR keeps their own.
    """
    width, height, scale = measured(QApplication.primaryScreen())
    if abs(scale - 1) > 0.01 and 'QT_SCALE_FACTOR' not in os.environ:
        logger.info(f"The screen is {width} by {height}: drawing at {scale}")
        os.environ['QT_SCALE_FACTOR'] = str(scale)
        start_over()
