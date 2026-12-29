"""
What a newer version does once with what an older one left behind.
"""

import json
import logging
import os

from files import kept, write_private
from logic.news import DUTCH_FEED, FEEDS, feed_line
from logic.radio import DUTCH, station_line

logger = logging.getLogger(__name__)

BEFORE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.json")   # Where settings were until 1.0
INSTEAD = 'ABC News'       # Came in place of the Dutch feed


def bring_along(path: str = kept("config.json"), before: str = BEFORE) -> bool:
    """
    Copy the settings of a version that kept them in the program's folder, unless there are some already. The standard
    stations and feeds were partly Dutch then; who never chose others keeps those.
    """
    if os.path.exists(path) or not os.path.exists(before):
        return False
    try:
        with open(before) as f:
            settings = json.load(f)
        if not settings.setdefault('radio', {}).get('stations'):
            settings['radio']['stations'] = [station_line(s) for s in DUTCH]
        if not settings.setdefault('news', {}).get('feeds'):
            settings['news']['feeds'] = [feed_line(DUTCH_FEED if f[1] == INSTEAD else f) for f in FEEDS]
        write_private(path, settings)
    except (OSError, ValueError, AttributeError) as e:
        logger.error("Could not bring the settings along: %s", e)
        return False
    logger.info("Brought the settings along from %s", before)
    return True
