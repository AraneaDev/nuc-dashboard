"""
The pages and the groups in the bar: their order, time and names, and the pages people make out of widgets.
"""


from PyQt6.QtCore import QTimer

from options import switch
from pagebook import parse_time, sheet_of, time_text
from pagelist import LAYOUTS, SERVER, SHEETS, WIDGETS
from refusal import Refused

from .topic import Topic


class Pages(Topic):
    """The pages and the groups in the bar."""

    def rows(self) -> list[tuple]:
        """See Topic."""
        return [
            ('read', "page list", "The pages: order, time, main page, hidden ones", self._page_list),
            ('change', "page open <page>", "Put a page on the screen, or the controls", self._page_open),
            ('change', "page time <page> <30s|5m|1h|usual|never>", "How long a page stays; never: only when opened", self._page_time),
            ('change', "page move <page> <place|before page|after page>", "Another place in the order; a group can stand for its pages", self._page_move),
            ('change', "page group <page> <group|none>", "Keep a page in a group, or in the bar itself", self._page_group),
            ('change', "page show <page>", "Put a hidden page back", self._page_show),
            ('change', "page hide <page>", "Keep a page out of the bar and the rotation", self._page_hide),
            ('change', "page main <page>", "The page to start with and to come back to", self._page_main),
            ('change', "page between <on|off>", "Show the main page between all others", self._page_between),
            ('read', "group list", "The groups in the bar: pages that share one name there", self._group_list),
            ('change', "group add <name> [page...]", "Make a group with these pages; one word for the name, or quotes", self._group_add),
            ('change', "group name <group> <name>", "Another name for a group", self._group_name),
            ('change', "group remove <group>", "Take a group away; its pages go back in the bar", self._group_remove),
            ('read', "widgets", "The widgets and layouts for pages of your own, and what is on them", self._widgets),
            ('change', "page add <name> [layout] [widget] [widget] [widget] [widget]",
             "Make a page; one word for the name, or quotes", self._page_add),
            ('change', "page put <page> <place> <widget|empty>", "A widget in a place of a page of your own, from 1", self._page_put),
            ('change', "page layout <page> <layout>", "Another layout for a page of your own", self._page_layout),
            ('change', "page name <page> <name>", "Another name for a page of your own", self._page_name),
            ('change', "page remove <page>", "Delete a page of your own", self._page_remove),
        ]

    def _page_list(self):
        book, hidden = self._book, self._book.hidden
        groups = {p: g for g in book.groups for p in g.pages}
        rows = [{'id': p, 'name': book.name(p), 'seconds': book.seconds(p), 'main': p == book.main, 'hidden': p in hidden,
                 'group': groups[p].id if p in groups else None}
                for p in book.order]
        notes = ["main" if r['main'] else "hidden" if r['hidden'] else f"under {groups[r['id']].name}" if r['group'] else "" for r in rows]
        text = [f"{i:>2}  {r['id']:<12}{time_text(r['seconds']):<14}{note}" for i, (r, note) in enumerate(zip(rows, notes, strict=True), 1)]
        if book.between:
            text.append("The main page comes back between all others.")
        return "\n".join(line.rstrip() for line in text), {'pages': rows, 'between': book.between}

    def _page_open(self, page):
        if sheet := sheet_of(page):
            if self._app.lock_screen.is_open:
                raise Refused("The dashboard is locked. Unlock it on its screen.")
            self._app.light()
            QTimer.singleShot(0, lambda: self._app.show_page(sheet))       # It returns only when the sheet closes
            return f"{SHEETS[sheet]} is on the screen", None
        page = self._book.ask(page)
        self._app.show_page(page)
        return f"{self._book.name(page)} is on the screen", None

    def _page_time(self, page, time):
        page, seconds = self._book.ask(page), parse_time(time)
        name = self._book.name(page)
        shown = self._book.usual_seconds(page) if seconds is None else seconds
        return self._change(f"{name} stays for {time_text(shown)}" if shown else f"{name} only shows when someone opens it",
                            lambda: self._book.set_time(page, seconds))

    def _page_move(self, page, place, beside=None):
        book = self._book
        group = None if book.find(page) else book.find_group(page)       # A page comes first when both are called that
        page, moving = (group.id, group.pages) if group else (book.ask(page), ())
        if place.isdecimal() and beside is None:
            place = int(place)
        elif place in ('before', 'after') and beside:
            near = None if book.find(beside) else book.find_group(beside)
            if near and near.pages:
                beside = near.pages[0 if place == 'before' else -1]
            beside = book.ask(beside)
            if beside == page:
                raise Refused("Choose another page to put it next to.")
            if beside in moving:
                raise Refused(f"{book.name(beside)} is under {group.name} itself.")
            others = [p for p in book.order if p != page and p not in moving]
            place = others.index(beside) + (1 if place == 'before' else 2)
        else:
            raise Refused("Say where: a number, or before or after another page.")
        order = book.moved(page, place)
        if group:
            what = f"{group.name} now begins at number {1 + order.index(moving[0])}" if moving else f"Nothing is under {group.name}"
        else:
            what = f"{book.name(page)} is now number {order.index(page) + 1}"
        return self._change(what, lambda: book.move(page, place))

    def _page_group(self, page, group):
        page, word = self._book.ask(page), group.lower()
        # “on” and “off” are from when Server was the only one
        group = None if word in ('none', 'off') else self._book.ask_group(SERVER if word == 'on' else group)
        return self._change(f"{self._book.name(page)} is {f'under {group.name}' if group else 'in the bar itself'}",
                            lambda: self._book.set_group(page, group and group.id))

    def _page_show(self, page):
        page = self._book.ask(page)
        return self._change(f"{self._book.name(page)} is in the bar", lambda: self._book.set_hidden(page, False))

    def _page_hide(self, page):
        page = self._book.ask(page)
        return self._change(f"{self._book.name(page)} is hidden", lambda: self._book.set_hidden(page, True))

    def _page_main(self, page):
        page = self._book.ask(page)
        return self._change(f"{self._book.name(page)} is the main page", lambda: self._book.set_main(page))

    def _page_between(self, on):
        on = switch(on)
        return self._change("The main page comes back between all others" if on else "The pages follow each other",
                            lambda: self._book.set_between(on))

    def _group_list(self):
        book = self._book
        rows = [{'id': g.id, 'name': g.name, 'pages': list(g.pages)} for g in book.groups]
        text = [f"{r['id']:<16}{r['name']}: {', '.join(r['pages']) or 'nothing yet'}" for r in rows]
        return "\n".join(text) or "There are no groups. “group add” makes one.", {'groups': rows}

    def _group_add(self, name, *pages):
        pages = list(dict.fromkeys(self._book.ask(p) for p in pages))
        names = [self._book.name(p) for p in pages]
        inside = f" with {' and '.join(filter(None, [', '.join(names[:-1]), names[-1]]))}" if names else ""
        return self._change(f"{' '.join(name.split())} is a new group{inside}", lambda: self._book.add_group(name, pages))

    def _group_name(self, group, name):
        group = self._book.ask_group(group)
        return self._change(f"{group.name} is now called {' '.join(name.split())}", lambda: self._book.rename_group(group.id, name))

    def _group_remove(self, group):
        group = self._book.ask_group(group)
        return self._change(f"{group.name} is no longer a group{'; its pages are in the bar' if group.pages else ''}", lambda: self._book.remove_group(group.id))

    def _widgets(self):
        own = [{'id': p.id, 'name': p.name, 'layout': p.layout or 'view', 'widgets': list(p.widgets)} for p in self._book.own]
        lines = ["Widgets:", *(f"  {k:<12}{name}" for k, name in WIDGETS.items()), "Layouts:",
                 *(f"  {k:<12}{la.name}, {len(la.places)} place{'s' * (len(la.places) > 1)}" for k, la in LAYOUTS.items())]
        if own:
            lines += ["Your pages:", *(f"  {p['id']:<12}{p['layout']}: {', '.join(w or 'empty' for w in p['widgets'])}" if p['layout'] != 'view' else
                                         f"  {p['id']:<12}a view, see “view show {p['id']}”" for p in own)]
        return "\n".join(lines), {'widgets': WIDGETS, 'layouts': {k: la.name for k, la in LAYOUTS.items()}, 'pages': own}

    @staticmethod
    def _widget(word: str) -> str:
        return "" if word.lower() == 'empty' else word.lower()

    def _page_add(self, name, layout='large-two', *widgets):
        layout, widgets = layout.lower(), [self._widget(w) for w in widgets]
        name = self._book.check_new(name, layout, widgets)
        return self._change(f"{name} is a new page", lambda: self._book.add(name, layout, widgets))

    def _page_put(self, page, place, widget):
        own, widget = self._book.ask_own(page), self._widget(widget)
        if not place.isdecimal():
            raise Refused("Give the place as a number, counted from 1.")
        shown = WIDGETS.get(widget, widget or "Nothing")
        return self._change(f"{shown} is in place {place} of {own.name}", lambda: self._book.put(own.id, int(place), widget))

    def _page_layout(self, page, layout):
        own, layout = self._book.ask_own(page), layout.lower()
        shown = LAYOUTS[layout].name.lower() if layout in LAYOUTS else layout
        return self._change(f"{own.name} has the layout {shown}", lambda: self._book.set_layout(own.id, layout))

    def _page_name(self, page, name):
        own = self._book.ask_own(page)
        return self._change(f"{own.name} is now called {' '.join(name.split())}", lambda: self._book.rename(own.id, name))

    def _page_remove(self, page):
        own = self._book.ask_own(page)
        return self._change(f"{own.name} is deleted", lambda: self._book.remove(own.id))
