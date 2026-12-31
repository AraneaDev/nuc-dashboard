"""
Which pages there are, in what order, how long each stays and which one is the main page.

Next to the built-in pages there are the ones people make: a layout with a widget in each place.

Pages go by their id here and in the config. The number a page has in the pager only counts while the
dashboard runs. Setters check first and raise Refused in plain words; saving is up to the caller.
"""

import re
from dataclasses import dataclass, replace


class Refused(ValueError):
    """Something that can't be done. The message is meant for people."""


@dataclass(frozen=True)
class Page:
    """A page, built in or made by someone."""

    id: str
    name: str
    seconds: int | None = None     # None: as long as pages usually stay; 0: only when someone opens it
    layout: str = ""               # For pages made of widgets: AI, and the ones people made
    widgets: tuple = ()            # A widget's id for each place, "" where there is none


@dataclass(frozen=True)
class Layout:
    """How the widgets of a page are divided over it."""

    name: str
    places: tuple                  # Column, row, columns and rows of each, on a grid of 6 by 2


BUILT_IN = (Page('home', "Home"), Page('remote', "Media", 0), Page('system', "System"), Page('containers', "Containers"),
            Page('network', "Network"), Page('markets', "Markets"), Page('news', "News"), Page('logs', "Logs", 0),
            Page('ai', "AI", None, 'large-two', ('usage', 'status', 'clock')),
            Page('calendar', "Calendar"), Page('controls', "Controls", 0))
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
MOST_OWN, LONGEST_NAME = 4, 14     # As many as fit the bar at the top
GROUP, GROUP_NAME = 'server', "Server"      # The pages that share one name in the bar
USUAL_GROUP = ('system', 'controls', 'containers', 'network', 'logs', 'ai')
AFTER = {'controls': 'system'}      # Where a page goes until someone moves it; others join at the end
HOME = 'home'                      # Always there, and always first
USUAL_SECONDS, NEWS_MINUTES = 60, 10
SHORTEST, LONGEST = 10, 4 * 3600
BY_HAND_WORDS = ('0', 'never', 'manual', 'hand')
UNITS = {'': 1, 's': 1, 'm': 60, 'min': 60, 'h': 3600}


def parse_time(text: str) -> int | None:
    """Seconds from "90", "30s", "5m" or "1h"; 0 for "never", None for "usual"."""
    text = text.strip().lower()
    if text in ('usual', 'default'):
        return None
    if text in BY_HAND_WORDS:
        return 0
    found = re.fullmatch(r"([0-9]{1,6}) ?([a-z]*)", text)
    if not found or found[2] not in UNITS:
        raise Refused(f"“{text}” is not a time. Use something like 30s, 5m or 1h, or usual, or never.")
    return int(found[1]) * UNITS[found[2]]


def time_text(seconds: int) -> str:
    """Seconds in words."""
    if not seconds:
        return "When opened"
    hours, rest = divmod(seconds, 3600)
    minutes, rest = divmod(rest, 60)
    return " ".join(f"{n} {unit}" for n, unit in ((hours, "h"), (minutes, "min"), (rest, "s")) if n)


class PageBook:
    """The pages as the config has them. Changes go into the config; saving it is up to the caller."""

    def __init__(self, config, pages=BUILT_IN):
        self._config = config
        self._built_in = {p.id: p for p in pages}

    # -- finding -----------------------------------------------------------------
    @property
    def pages(self) -> dict[str, Page]:
        """Every page by its id: the built-in ones, then people's own."""
        return {**self._built_in, **{p.id: p for p in self.own}}

    @property
    def own(self) -> list[Page]:
        """The pages people made, in the order they made them."""
        kept, found = self._config.get_nested('ui', 'own'), {}
        for entry in kept if isinstance(kept, list) else []:
            entry = entry if isinstance(entry, dict) else {}
            page, name, layout, widgets = (entry.get(k) for k in ('id', 'name', 'layout', 'widgets'))
            if isinstance(page, str) and re.fullmatch(r"[a-z][a-z0-9-]*", page) and page not in self._built_in \
                    and isinstance(name, str) and name.strip() and layout in LAYOUTS:
                found[page] = Page(page, name.strip()[:LONGEST_NAME], None, layout,
                                   self._fill(widgets if isinstance(widgets, list) else [], layout))
        return list(found.values())[:MOST_OWN]

    @staticmethod
    def _fill(widgets, layout: str) -> tuple:
        """One for each place of the layout."""
        places = len(LAYOUTS[layout].places)
        return tuple([w if w in WIDGETS else "" for w in widgets[:places]] + [""] * (places - len(widgets)))

    @property
    def ids(self) -> list[str]:
        """Every page; the place in this list is its number in the pager."""
        return list(self.pages)

    def number(self, page: str) -> int:
        """Its place in the pager."""
        return self.ids.index(page)

    def name(self, page: str) -> str:
        """What people call it."""
        return self.pages[page].name

    def find(self, text) -> str | None:
        """By id or by name; names is also how older configs wrote them down."""
        text = str(text).strip().lower()
        if text in self.pages:      # Somebody's own page may have the name of a built-in one as its id
            return text
        return next((p.id for p in self.pages.values() if text in (p.id, p.name.lower())), None)

    def ask(self, text) -> str:
        """Like find(), but Refused when there is no such page."""
        page = self.find(text)
        if page is None:
            raise Refused(f"There is no page “{text}”. The pages are {', '.join(self.ids)}.")
        return page

    def _listed(self, key: str) -> list[str]:
        kept = self._config.get_nested('ui', key)
        found = [self.find(n) for n in kept] if isinstance(kept, list) else []
        return list(dict.fromkeys(p for p in found if p))

    def _set(self, key: str, value):
        self._config.set_nested('ui', key, value=value)

    # -- order ---------------------------------------------------------------------
    @property
    def order(self) -> list[str]:
        """All pages. Home comes first; ones the config doesn't know yet join at the end, or stand where AFTER says. Those under Server stand together."""
        listed = self._listed('pages')
        order = [HOME] + [p for p in listed + [p for p in self.ids if p not in listed and p not in AFTER] if p != HOME]
        for page, before in AFTER.items():
            if page not in listed:
                order.insert(order.index(before) + 1, page)
        group = [p for p in order if p in self.group]
        if not group:
            return order
        last = order.index(group[-1])       # They stand where the last of them does
        return [p for p in order[:last] if p not in group] + group + order[last + 1:]

    @property
    def group(self) -> list[str]:
        """The pages under Server in the bar, as people chose them."""
        kept = self._listed(GROUP) if isinstance(self._config.get_nested('ui', GROUP), list) else list(USUAL_GROUP)
        return [p for p in kept if p != HOME]

    def set_grouped(self, page: str, on: bool):
        """Put a page under Server, as the last one there, or back in the bar right after it."""
        page, group = self.ask(page), self.group
        if page == HOME:
            raise Refused("Home is always in the bar itself.")
        if on == (page in group):
            return
        order = [p for p in self.order if p != page]
        others = [p for p in order if p in group]
        place = order.index(others[-1]) + 1 if others else self.order.index(page)
        self._set('pages', [*order[:place], page, *order[place:]])
        self._set(GROUP, [p for p in group if p != page] + [page] * on)

    @property
    def hidden(self) -> list[str]:
        """The ones people left out. Never Home or the main page."""
        return [p for p in self._listed('hidden') if p not in (HOME, self.main)]

    @property
    def shown(self) -> list[str]:
        """The ones a swipe comes past, in order."""
        hidden = self.hidden
        return [p for p in self.order if p not in hidden]

    def set_order(self, pages: list[str]):
        """Pages that aren't named follow after the others."""
        pages = list(dict.fromkeys(self.ask(p) for p in pages))
        self._set('pages', [HOME] + [p for p in pages + [p for p in self.order if p not in pages] if p != HOME])

    def moved(self, page: str, place: int) -> list[str]:
        """The order with a page, or the whole of Server, at this place, counted from 1. A page under Server stays under it."""
        order, group = self.order, self.group
        if page == GROUP and page not in self.pages:
            if not 2 <= place <= len(order):
                raise Refused(f"Choose a place from 2 to {len(order)}. Home always comes first.")
            rest = [p for p in order if p not in group]
            return rest[:place - 1] + [p for p in order if p in group] + rest[place - 1:]
        page = self.ask(page)
        if page == HOME:
            raise Refused("Home always comes first.")
        if not 2 <= place <= len(self.ids):
            raise Refused(f"Choose a place from 2 to {len(self.ids)}. Home always comes first.")
        new = [p for p in order if p != page]
        new.insert(place - 1, page)
        if page in group:
            inside = iter([p for p in new if p in group])
            return [next(inside) if p in group else p for p in order]
        block = [p for p in new if p in group]      # Another page can't stand between them
        if block and new.index(block[0]) < place - 1 < new.index(block[-1]):
            new = [p for p in new if p not in group]
            new[new.index(page):new.index(page)] = block
        return new

    def move(self, page: str, place: int):
        """See moved()."""
        self._set('pages', self.moved(page, place))

    def set_hidden(self, page: str, hide: bool):
        """Leave a page out, or bring it back."""
        page = self.ask(page)
        if hide and page == HOME:
            raise Refused("Home is always there.")
        if hide and page == self.main:
            raise Refused(f"{self.name(page)} is the main page. Choose another main page first.")
        self._set('hidden', [p for p in self.hidden if p != page] + [page] * hide)

    # -- pages people make -------------------------------------------------------------
    def _keep_own(self, pages: list[Page]):
        self._set('own', [{'id': p.id, 'name': p.name, 'layout': p.layout, 'widgets': list(p.widgets)} for p in pages])

    def ask_own(self, text) -> Page:
        """Like ask(), but Refused for a page that came with the dashboard."""
        page = self.ask(text)
        if page in self._built_in:
            raise Refused(f"{self.name(page)} came with the dashboard. Only pages you made can change like that.")
        return self.pages[page]

    def _good_name(self, name: str, page: str = "") -> str:
        name = " ".join(str(name).split())
        if not name:
            raise Refused("Give the page a name.")
        if len(name) > LONGEST_NAME:
            raise Refused(f"A name can have {LONGEST_NAME} characters, to fit the bar at the top.")
        if name.lower() == GROUP and page != GROUP:
            raise Refused(f"{GROUP_NAME} is already in the bar, with pages under it.")
        if self.find(name) not in (None, page):
            raise Refused(f"There already is a page “{name}”.")
        return name

    @staticmethod
    def _good_layout(layout: str) -> str:
        if layout not in LAYOUTS:
            raise Refused(f"There is no layout “{layout}”. Choose from {', '.join(LAYOUTS)}.")
        return layout

    @staticmethod
    def _good_widget(widget: str) -> str:
        if widget and widget not in WIDGETS:
            raise Refused(f"There is no widget “{widget}”. Choose from {', '.join(WIDGETS)}.")
        return widget

    def check_new(self, name: str, layout: str = 'large-two', widgets=()) -> str:
        """The name, tidied up. Refused when the page can't be made."""
        if len(self.own) >= MOST_OWN:
            raise Refused(f"There are {MOST_OWN} pages of your own already, and no room for more in the bar. Remove one first.")
        if len(widgets) > len(LAYOUTS[self._good_layout(layout)].places):
            raise Refused(f"“{layout}” has room for {len(LAYOUTS[layout].places)}.")
        for widget in widgets:
            self._good_widget(widget)
        return self._good_name(name)

    def add(self, name: str, layout: str = 'large-two', widgets=()) -> str:
        """Make a page and return its id."""
        name = self.check_new(name, layout, widgets)
        base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        base = base if base[:1].isalpha() else f"page-{base}".rstrip("-")
        page = next(p for p in (base, *(f"{base}-{n}" for n in range(2, 20))) if p not in self.pages)
        self._keep_own([*self.own, Page(page, name, None, layout, self._fill(list(widgets), layout))])
        return page

    def _replace(self, page: Page, **new):
        self._keep_own([replace(p, **new) if p.id == page.id else p for p in self.own])

    def rename(self, page: str, name: str):
        """Its id stays, so everything people chose about it stays too."""
        page = self.ask_own(page)
        self._replace(page, name=self._good_name(name, page.id))

    def set_layout(self, page: str, layout: str):
        """Widgets keep their place; those without one in the new layout go."""
        page = self.ask_own(page)
        self._replace(page, layout=self._good_layout(layout), widgets=self._fill(list(page.widgets), layout))

    def put(self, page: str, place: int, widget: str):
        """A widget in this place, counted from 1; "" makes it empty."""
        page = self.ask_own(page)
        if not 1 <= place <= len(page.widgets):
            raise Refused(f"{page.name} has the places 1 to {len(page.widgets)}." if len(page.widgets) > 1
                          else f"{page.name} has one place, number 1.")
        widgets = list(page.widgets)
        widgets[place - 1] = self._good_widget(widget)
        self._replace(page, widgets=tuple(widgets))

    def remove(self, page: str):
        """Nothing about it stays behind, for a later page with the same name."""
        page = self.ask_own(page).id
        if page == self.main:
            self._set('main', HOME)
        self._set('times', {k: v for k, v in self._times().items() if k != page})
        for key in ('pages', 'hidden', GROUP):
            if isinstance(self._config.get_nested('ui', key), list):
                self._set(key, [p for p in self._listed(key) if p != page])
        self._keep_own([p for p in self.own if p.id != page])

    # -- the main page ---------------------------------------------------------------
    @property
    def main(self) -> str:
        """Shows first after a start, and comes back once a touch is long enough ago."""
        return self.find(self._config.get_nested('ui', 'main') or HOME) or HOME

    @property
    def between(self) -> bool:
        """The main page comes back between all the others."""
        return self._config.get_nested('ui', 'between') is True

    def set_main(self, page: str):
        """The main page can't be hidden, so it comes back if it was."""
        page, hidden = self.ask(page), self.hidden
        self._set('main', page)
        self._set('hidden', [p for p in hidden if p != page])

    def set_between(self, on: bool):
        """See between."""
        self._set('between', on)

    # -- time ------------------------------------------------------------------------
    def _times(self) -> dict:
        times = self._config.get_nested('ui', 'times')
        return times if isinstance(times, dict) else {}

    def own_seconds(self, page: str) -> int | None:
        """What someone chose for this page; None when it follows the usual."""
        seconds = self._times().get(page)
        if type(seconds) is not int or seconds < 0:
            return None
        return min(LONGEST, max(SHORTEST, seconds)) if seconds else 0

    def usual_seconds(self, page: str) -> int:
        """How long it stays when nobody chose a time."""
        if page == 'news':         # It has a whole list to go through
            return (self._config.get_nested('display', 'news_minutes') or NEWS_MINUTES) * 60
        if self.pages[page].seconds is not None and page != self.main:
            return self.pages[page].seconds
        return self._config.get_nested('display', 'rotation_interval') or USUAL_SECONDS

    def seconds(self, page: str) -> int:
        """How long it stays; 0 when the rotation passes over it. The main page always gets a turn."""
        own = self.own_seconds(page)
        return self.usual_seconds(page) if own is None or not own and page == self.main else own

    def set_time(self, page: str, seconds: int | None):
        """0: only when someone opens it; None: the usual time."""
        page = self.ask(page)
        if seconds == 0 and page == self.main:
            raise Refused(f"{self.name(page)} is the main page, so it needs a time.")
        if seconds and not SHORTEST <= seconds <= LONGEST:
            raise Refused(f"Choose a time from {time_text(SHORTEST)} to {time_text(LONGEST)}.")
        times = {k: v for k, v in self._times().items() if k != page}
        self._set('times', times if seconds is None else {**times, page: seconds})

    # -- turning -----------------------------------------------------------------------
    def following(self, current: str, came_from: str | None = None, touched: bool = False) -> str:
        """The page the rotation goes to. came_from: the last one before the main page; touched: a touch held this one."""
        main, between, order = self.main, self.between, self.shown
        if current != main and (touched or between):
            return main
        start = came_from if between and came_from else current
        at = order.index(start) if start in order else -1
        return next((p for p in order[at + 1:] + order[:at + 1]
                     if p != current and self.seconds(p) and not (between and p == main)), main)
