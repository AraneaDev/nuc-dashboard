"""
The pages that come with the dashboard, and what people can make their own of: layouts, widgets and ready-made ones.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Page:
    """A page, built in or made by someone."""

    id: str
    name: str
    seconds: int | None = None     # None: as long as pages usually stay; 0: only when someone opens it
    layout: str = ""               # For pages made of widgets: AI, and the ones people made
    widgets: tuple = ()            # A widget's id for each place, "" where there is none
    blocks: str = ""               # For a view: its blocks as JSON (views.py reads them)


@dataclass(frozen=True)
class Layout:
    """How the widgets of a page are divided over it."""

    name: str
    places: tuple                  # Column, row, columns and rows of each, on a grid of 6 by 2


@dataclass(frozen=True)
class Ready:
    """A page to begin with, for who doesn't want to choose everything."""

    name: str
    layout: str
    widgets: tuple
    about: str = ""                # In place of the names of its widgets


@dataclass(frozen=True)
class Group:
    """Pages that share one name in the bar."""

    id: str
    name: str
    pages: tuple = ()


BUILT_IN = (Page('home', "Home"), Page('remote', "Media", 0), Page('system', "System"), Page('containers', "Containers"),
            Page('network', "Network"), Page('markets', "Markets"), Page('news', "News"), Page('logs', "Logs", 0),
            Page('ai', "AI", None, 'large-two', ('usage', 'status', 'clock')),
            Page('calendar', "Calendar"))
SHEETS = {'controls': "Controls"}   # Opens like a page, but lies over the one that shows: it has no place in the order
LAYOUTS = {
    'one': Layout("One large", ((0, 0, 6, 2),)),
    'large-two': Layout("Large and two small", ((0, 0, 4, 2), (4, 0, 2, 1), (4, 1, 2, 1))),
    'halves': Layout("Two halves", ((0, 0, 3, 2), (3, 0, 3, 2))),
    'quarters': Layout("Four quarters", ((0, 0, 3, 1), (3, 0, 3, 1), (0, 1, 3, 1), (3, 1, 3, 1))),
}
WIDGETS = {
    'usage': "AI usage", 'status': "Server", 'clock': "Clock", 'weather': "Weather", 'containers': "Containers", 'news': "News",
    'quotes': "Markets", 'load': "Processor", 'traffic': "Network", 'timer': "Timer", 'note': "Note", 'sites': "Websites",
    'calendar': "Calendar", 'photo': "Photos",
}
READY = (
    Ready("Photos", 'one', ('photo',), "Your pictures, one after the other"),
    Ready("Family", 'quarters', ('clock', 'weather', 'calendar', 'photo')),
    Ready("Desk", 'large-two', ('note', 'timer', 'clock')),
    Ready("Morning", 'large-two', ('news', 'weather', 'calendar')),
    Ready("Health", 'quarters', ('load', 'traffic', 'containers', 'sites'), "The server and your websites"),
)
MOST_OWN, LONGEST_NAME = 8, 14
MOST_IN_BAR, MOST_IN_GROUP = 15, 14      # As many as the Arrange sheet shows without scrolling; hidden pages count too
SERVER = 'server'                  # The group there is until someone changes that; also the setting from when there was only one
MOST_GROUPS = 4
NO_GROUP_NAMES = ('on', 'off', 'none')      # These mean something else in the commands
USUAL_GROUP = ('system', 'containers', 'network', 'logs', 'ai')
HOME = 'home'                      # Always there, and always first
USUAL_SECONDS, NEWS_MINUTES = 60, 10
SHORTEST, LONGEST = 10, 4 * 3600
