"""
Which pages there are, in what order, how long each stays and which one is the main page.

Next to the built-in pages there are the ones people make: a layout with a widget in each place.
Pages can stand in groups, each with one name in the bar. Server is the one the dashboard starts with.

Pages go by their id here and in the config. The number a page has in the pager only counts while the
dashboard runs. Setters check first and raise Refused in plain words; saving is up to the caller.
"""

import json
import re
from dataclasses import dataclass, replace


class Refused(ValueError):
    """Something that can't be done. The message is meant for people."""


def whole(text: str) -> bool:
    """Whether it can be sent and saved. Half an emoji can't."""
    try:
        text.encode()
    except UnicodeEncodeError:
        return False
    return True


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


def sheet_of(text) -> str | None:
    """The one of SHEETS with this id or name."""
    text = str(text).strip().lower()
    return next((key for key, name in SHEETS.items() if text in (key, name.lower())), None)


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
                    and isinstance(name, str) and name.strip():
                name, blocks = name.strip()[:LONGEST_NAME], entry.get('blocks')
                if isinstance(blocks, list):
                    shown = tuple(b['widget'] for b in blocks if isinstance(b, dict) and isinstance(b.get('widget'), str) and b['widget'] in WIDGETS)
                    found[page] = Page(page, name, None, "", shown, json.dumps(blocks, ensure_ascii=False))
                elif isinstance(layout, str) and layout in LAYOUTS:
                    found[page] = Page(page, name, None, layout, self._fill(widgets if isinstance(widgets, list) else [], layout))
        return list(found.values())[:MOST_OWN]

    @staticmethod
    def _fill(widgets, layout: str) -> tuple:
        """One for each place of the layout."""
        places = len(LAYOUTS[layout].places)
        return tuple([w if isinstance(w, str) and w in WIDGETS else "" for w in widgets[:places]] + [""] * (places - len(widgets)))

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
        """All pages. Home comes first; ones the config doesn't know yet join at the end. Those in a group stand together."""
        listed = self._listed('pages')
        order = [HOME] + [p for p in listed + [p for p in self.ids if p not in listed] if p != HOME]
        unit = {p: g.id for g in self._kept_groups() for p in g.pages}
        last = {(p in unit, unit.get(p, p)): i for i, p in enumerate(order)}       # Each group stands where the last of its pages does
        return sorted(order, key=lambda p: last[p in unit, unit.get(p, p)])

    # -- groups --------------------------------------------------------------------
    def _kept_groups(self) -> list[Group]:
        """As the config has them. What makes no sense there is passed over."""
        kept = self._config.get_nested('ui', 'groups')
        if not isinstance(kept, list):
            pages = self._listed(SERVER) if isinstance(self._config.get_nested('ui', SERVER), list) else USUAL_GROUP
            return [Group(SERVER, "Server", tuple(p for p in pages if p != HOME))]
        found, taken = {}, {HOME}
        ids = {e.get('id') for e in kept if isinstance(e, dict) and isinstance(e.get('id'), str)}
        for entry in kept:
            entry = entry if isinstance(entry, dict) else {}
            group, name, pages = (entry.get(k) for k in ('id', 'name', 'pages'))
            if not (isinstance(group, str) and re.fullmatch(r"[a-z][a-z0-9-]*", group) and group not in found
                    and isinstance(name, str) and name.strip()) or len(found) == MOST_GROUPS:
                continue
            if group in self.pages:      # That page came back with an undo
                group = self._free_id(name, {*self.pages, *ids, *found})
            pages = dict.fromkeys(self.find(p) for p in pages) if isinstance(pages, list) else ()
            found[group] = Group(group, name.strip()[:LONGEST_NAME], tuple(p for p in pages if p and p not in taken))
            taken.update(found[group].pages)
        return list(found.values())

    def _keep_groups(self, groups: list[Group]):
        # A page made long ago may have the id that Server has
        groups = [replace(g, id=self._new_id(g.name)) if g.id in self.pages else g for g in groups]
        self._set('groups', [{'id': g.id, 'name': g.name, 'pages': list(g.pages)} for g in groups])

    @property
    def groups(self) -> list[Group]:
        """All of them, each with its pages in their order. One without pages counts as well."""
        order = self.order
        return [replace(g, pages=tuple(p for p in order if p in g.pages)) for g in self._kept_groups()]

    def group_of(self, page: str) -> Group | None:
        """The group this page is in."""
        return next((g for g in self.groups if page in g.pages), None)

    def find_group(self, text) -> Group | None:
        """By id or by name."""
        text = str(text).strip().lower()
        return next((g for g in self.groups if text in (g.id, g.name.lower())), None)

    def ask_group(self, text) -> Group:
        """Like find_group(), but Refused when there is no such group."""
        group = self.find_group(text)
        if group is None:
            there = ", ".join(g.id for g in self.groups)
            raise Refused(f"There is no group “{text}”. " + (f"The groups are {there}." if there else "There are none yet."))
        return group

    def set_group(self, page: str, group: str | None):
        """Put a page in a group, as the last one there; None: back in the bar, right after the group it was in."""
        page = self.ask(page)
        if page == HOME:
            raise Refused("Home is always in the bar itself.")
        old, new = self.group_of(page), self.ask_group(group) if group is not None else None
        if old == new:
            return
        order = [p for p in self.order if p != page]
        others = [p for g in (new, old) if g for p in reversed(g.pages) if p != page]      # Behind the first of these
        place = order.index(others[0]) + 1 if others else self.order.index(page)
        groups = [replace(g, pages=(*g.pages, page)) if new and g.id == new.id else g for g in self._without([page])]
        if new and len(new.pages) >= MOST_IN_GROUP:
            raise Refused(f"{new.name} has {MOST_IN_GROUP} pages, as many as fit.")
        self._check_room(groups, "The bar is full. Take another page out of it first.")
        self._set('pages', [*order[:place], page, *order[place:]])
        self._keep_groups(groups)

    def _in_bar(self, groups: list[Group]) -> int:
        return len(self.ids) - sum(len(g.pages) for g in groups) + sum(bool(g.pages) for g in groups)

    def _check_room(self, groups: list[Group], problem: str, more: int = 0):
        """Refused when the bar would hold too many names. more: pages that are to come."""
        if self._in_bar(groups) + more > max(MOST_IN_BAR, self._in_bar(self.groups)):
            raise Refused(problem)

    def _without(self, pages) -> list[Group]:
        """The groups, after these pages left them."""
        return [replace(g, pages=tuple(p for p in g.pages if p not in pages)) for g in self.groups]

    def add_group(self, name: str, pages=()) -> str:
        """Make a group with these pages, in this order, and return its id."""
        if len(self.groups) >= MOST_GROUPS:
            raise Refused(f"There are {MOST_GROUPS} groups already. Remove one first.")
        name = self._good_name(name, group=True)
        pages = list(dict.fromkeys(self.ask(p) for p in pages))
        if HOME in pages:
            raise Refused("Home is always in the bar itself.")
        if len(pages) > MOST_IN_GROUP:
            raise Refused(f"A group can have {MOST_IN_GROUP} pages.")
        order, groups, group = self.order, self._without(pages), self._new_id(name)
        self._check_room([*groups, Group(group, name, tuple(pages))], "The bar is full. Put two pages in the new group, or more.")
        if pages:        # They stand where the last of them did
            end = max(order.index(p) for p in pages) + 1
            order = [p for p in order[:end] if p not in pages] + pages + order[end:]
            self._set('pages', self._unbroken(order, pages, groups))
        self._keep_groups([*groups, Group(group, name, tuple(pages))])
        return group

    def rename_group(self, group: str, name: str):
        """Its id stays."""
        group = self.ask_group(group)
        name = self._good_name(name, group.id, group=True)
        self._keep_groups([replace(g, name=name) if g.id == group.id else g for g in self.groups])

    def remove_group(self, group: str):
        """Its pages stay, in the bar where the group stood."""
        group, order = self.ask_group(group), self.order
        groups = [g for g in self.groups if g.id != group.id]
        self._check_room(groups, f"There is no room in the bar for the pages of {group.name}. Move some to another group first.")
        self._set('pages', order)
        self._keep_groups(groups)

    @staticmethod
    def _unbroken(order: list[str], moved, groups: list[Group]) -> list[str]:
        """No group with something else in the middle: what landed there goes behind it."""
        for group in groups:
            block = [p for p in order if p in group.pages]
            if block and not set(moved) & set(block) and order.index(block[-1]) - order.index(block[0]) >= len(block):
                order = [p for p in order if p not in block]
                at = min(order.index(p) for p in moved)
                order[at:at] = block
        return order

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
        """The order with a page, or a whole group, at this place, counted from 1. A page in a group stays in it."""
        order, groups = self.order, self.groups
        group = None if self.find(page) else self.find_group(page)
        if group:
            if not 2 <= place <= len(order):
                raise Refused(f"Choose a place from 2 to {len(order)}. Home always comes first.")
            rest = [p for p in order if p not in group.pages]
            return self._unbroken([*rest[:place - 1], *group.pages, *rest[place - 1:]], group.pages, groups) if group.pages else order
        page = self.ask(page)
        if page == HOME:
            raise Refused("Home always comes first.")
        if not 2 <= place <= len(self.ids):
            raise Refused(f"Choose a place from 2 to {len(self.ids)}. Home always comes first.")
        new = [p for p in order if p != page]
        new.insert(place - 1, page)
        own = self.group_of(page)
        if own:
            inside = iter([p for p in new if p in own.pages])
            return [next(inside) if p in own.pages else p for p in order]
        return self._unbroken(new, [page], groups)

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
        self._set('own', [{'id': p.id, 'name': p.name, 'blocks': json.loads(p.blocks)} if p.blocks else
                          {'id': p.id, 'name': p.name, 'layout': p.layout, 'widgets': list(p.widgets)} for p in pages])

    def ask_own(self, text) -> Page:
        """Like ask(), but Refused for a page that came with the dashboard."""
        page = self.ask(text)
        if page in self._built_in:
            raise Refused(f"{self.name(page)} came with the dashboard. Only pages you made can change like that.")
        return self.pages[page]

    def _good_name(self, name: str, own: str = "", group: bool = False) -> str:
        """For a page or a group. own: its id, when it is there already."""
        name = " ".join(str(name).split())
        if not name or not whole(name):
            raise Refused(f"Give the {'group' if group else 'page'} a name.")
        if len(name) > LONGEST_NAME:
            raise Refused(f"A name can have {LONGEST_NAME} characters, to fit the bar at the top.")
        there = self.find_group(own) if group else self.pages.get(own)
        if own and there and name == there.name:
            return name            # From before groups, a page and a group may both be called Server
        if group and name.lower() in NO_GROUP_NAMES:
            raise Refused(f"A group can't be called “{name}”. Choose another name.")
        if sheet_of(name):
            raise Refused(f"{SHEETS[sheet_of(name)]} is a sheet in the shade. Choose another name.")
        there = self.find_group(name)
        if there and (there.id != own or not group):
            raise self._taken(name, "group", there.name)
        page = self.find(name)
        if page not in (None, None if group else own):
            raise self._taken(name, "page", self.name(page))
        return name

    @staticmethod
    def _taken(name: str, what: str, by: str) -> Refused:
        """One that got another name still goes by its old one in commands."""
        return Refused(f"There already is a {what} “{by}”." if name.lower() == by.lower() else
                       f"“{name}” still stands for the {what} “{by}” in commands. Choose another name.")

    def _new_id(self, name: str) -> str:
        """An id that looks like the name and that nothing else has."""
        return self._free_id(name, {*self.pages, *SHEETS, *(g.id for g in self._kept_groups())})

    @staticmethod
    def _free_id(name: str, taken: set) -> str:
        base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        base = base if base[:1].isalpha() else f"page-{base}".rstrip("-")
        return next(i for i in (base, *(f"{base}-{n}" for n in range(2, 40))) if i not in taken)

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

    def _check_more(self, group: Group | None = None):
        """Refused when there is no room for one more page, in this group or in the bar."""
        if len(self.own) >= MOST_OWN:
            raise Refused(f"There are {MOST_OWN} pages of your own already. Remove one first.")
        if group is None or not group.pages:       # An empty group comes into the bar with its first page
            self._check_room(self.groups, "The bar is full. Put a page in a group first.", more=1)
        if group and len(group.pages) >= MOST_IN_GROUP:
            raise Refused(f"{group.name} has {MOST_IN_GROUP} pages, as many as fit.")

    def check_new(self, name: str, layout: str = 'large-two', widgets=()) -> str:
        """The name, tidied up. Refused when the page can't be made."""
        self._check_more()
        if len(widgets) > len(LAYOUTS[self._good_layout(layout)].places):
            raise Refused(f"“{layout}” has room for {len(LAYOUTS[layout].places)}.")
        for widget in widgets:
            self._good_widget(widget)
        return self._good_name(name)

    def add_ready(self, ready: Ready) -> str:
        """Make one of READY and return its id. When its name is taken it gets a number."""
        names = [ready.name, *(f"{ready.name} {n}" for n in range(2, 40))]
        name = next(n for n in names if not self.find(n) and not self.find_group(n))
        return self.add(name, ready.layout, ready.widgets)

    def add(self, name: str, layout: str = 'large-two', widgets=()) -> str:
        """Make a page and return its id."""
        name = self.check_new(name, layout, widgets)
        page = self._new_id(name)
        self._keep_own([*self.own, Page(page, name, None, layout, self._fill(list(widgets), layout))])
        return page

    def check_view(self, name: str, group: str = "") -> str:
        """The name for a new view, tidied up. Refused when there is no room for it, there or in that group."""
        there = self.find_group(group) if group else None
        self._check_more(there)
        if group and not there:
            if len(self.groups) >= MOST_GROUPS:
                raise Refused(f"There are {MOST_GROUPS} groups already. Use one of those.")
            group = self._good_name(group, group=True)
        name = self._good_name(name)
        if group and name.lower() == group.lower():
            raise Refused("A page and its group can't have the same name.")
        return name

    def add_view(self, name: str, blocks: list[dict], group: str = "") -> str:
        """Make a page of blocks that views.kept() has checked, and return its id. A group that isn't there is made."""
        name = self.check_view(name, group)
        page = self._new_id(name)
        self._keep_own([*self.own, Page(page, name, blocks=json.dumps(blocks, ensure_ascii=False))])
        if group:
            self._put_under(page, group)
        return page

    def _put_under(self, page: str, group: str):
        there = self.find_group(group)
        if there:
            self.set_group(page, there.id)
        else:
            self.add_group(group, [page])

    def set_view(self, page: str, name: str, blocks: list[dict], group: str = ""):
        """Other blocks, and maybe another name or group. A page with widgets becomes a view."""
        page = self.ask_own(page)
        there = self.group_of(page.id)
        if group and (not there or self.find_group(group) != there):
            self._put_under(page.id, group)
        self._replace(page, name=self._good_name(name, page.id), layout="", widgets=(), blocks=json.dumps(blocks, ensure_ascii=False))

    def _with_widgets(self, page: str) -> Page:
        page = self.ask_own(page)
        if page.blocks:
            raise Refused(f"{page.name} is a view. Change it with view change.")
        return page

    def _replace(self, page: Page, **new):
        self._keep_own([replace(p, **new) if p.id == page.id else p for p in self.own])

    def rename(self, page: str, name: str):
        """Its id stays, so everything people chose about it stays too."""
        page = self.ask_own(page)
        self._replace(page, name=self._good_name(name, page.id))

    def set_layout(self, page: str, layout: str):
        """Widgets keep their place; those without one in the new layout go."""
        page = self._with_widgets(page)
        self._replace(page, layout=self._good_layout(layout), widgets=self._fill(list(page.widgets), layout))

    def put(self, page: str, place: int, widget: str):
        """A widget in this place, counted from 1; "" makes it empty."""
        page = self._with_widgets(page)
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
        if self.group_of(page):
            self._keep_groups(self._without([page]))
        for key in ('pages', 'hidden'):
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
        """How long it stays when nobody chose a time. A group gets one turn, for its first page that has a time."""
        group = self.group_of(page)
        if group:
            def seconds(p):
                return self._seconds_alone(p) if (own := self.own_seconds(p)) is None else own

            hidden = self.hidden
            first = self.main if self.main in group.pages else next((p for p in group.pages if p not in hidden and seconds(p)), page)
            if page != first:
                return 0
        return self._seconds_alone(page)

    def _seconds_alone(self, page: str) -> int:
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
