"""
Pages from a description: making and changing views, and the commands on them that wait for a yes.
"""

import json

from approved import Ask, mark
from approved import about as explain
from outputs import MOST_COMMANDS
from pagebook import PageBook
from pagelist import WIDGETS
from readings import offered
from refusal import Refused
from views import asks, check, kept, rules, sketch
from views import read as read_view

from .topic import BUTTONS, Topic


def asked_by_views(book: PageBook, but: str = "") -> set[Ask]:
    """The commands on all views, or all but one."""
    return {ask for page in book.own if page.blocks and page.id != but for ask in asks(read_view(page.blocks))}


def check_room(new: list[Ask], there: set[Ask]):
    """Refused when there would be more commands than can run one after the other."""
    if new and len({*there, *new}) > MOST_COMMANDS:
        raise Refused(f"All views and orders together have room for {MOST_COMMANDS} commands, and {len(there)} are there already.")


class Descriptions(Topic):
    """Pages from a description."""

    def rows(self) -> list[tuple]:
        """See Topic."""
        return [
            ('read', "view blocks", "How to describe a page of your own design, with everything it can show here", self._view_blocks),
            ('read', "view check <json>", "Whether a description fits, and what the page would look like", self._view_check),
            ('change', "view make <json>", "Make a page from a description", self._view_make),
            ('change', "view change <page> <json>", "Another description for such a page", self._view_change),
            ('read', "view show <page>", "The description of a page", self._view_show),
            ('act', "view allow <page> <mark>", "Let the commands on a page run from now on", self._view_allow),
            ('change', "view forbid <page>", "No longer run the commands on a page", self._view_forbid),
            ('read', "view values <page>", "What such a page shows now", self._view_values),
        ]

    def view(self, page: str):
        """A page with a description; Refused for any other."""
        page = self._book.pages[self._book.ask(page)]
        if not page.blocks:
            raise Refused(f"{page.name} isn't a view. “widgets” has the other pages of your own.")
        return page

    def _view_blocks(self):
        there = offered(self._data())
        return rules(self._data()), {'readings': {kind: {'about': about, 'names': names} for kind, (about, names) in there.items()},
                                     'widgets': WIDGETS, 'buttons': list(BUTTONS)}

    def _view_check(self, text):
        view, note = check(text, self._data(), self._all.button_problem), ""
        try:
            self._book.check_view(view.name, view.group)
            self._check_commands(view.blocks)
        except Refused as e:
            note = f"\nAs a new page it can't be made yet: {e}"
        return f"This fits:\n{sketch(view)}{note}", None

    def _view_make(self, text):
        view, book = check(text, self._data(), self._all.button_problem), self._book
        blocks, name = kept(text, self._data(), self._all.button_problem), book.check_view(view.name, view.group)
        group = book.find_group(view.group) if view.group else None
        under = f" under {group.name if group else ' '.join(view.group.split())}" if view.group else ""
        self._check_commands(view.blocks)
        text, data = self._change(f"{name} is a new page{under}", lambda: book.add_view(name, blocks, view.group))
        self._app.show_page(book.own[-1].id)
        return text + self._waits(book.own[-1].id), data

    def _view_change(self, page, text):
        own, book = self._book.ask_own(page), self._book
        view, blocks = check(text, self._data(), self._all.button_problem), kept(text, self._data(), self._all.button_problem)
        self._check_commands(view.blocks, own.id)
        text, data = self._change(f"{own.name} is changed", lambda: book.set_view(own.id, view.name, blocks, view.group))
        self._app.show_page(own.id)
        return text + self._waits(own.id), data

    def _check_commands(self, blocks, instead_of: str = ""):
        """All views together have a limit, as the commands run one after the other."""
        check_room(asks(blocks), asked_by_views(self._book, instead_of) | {o.ask for o in self._app.standing_orders() if o.ask})

    def _pending(self, page: str) -> list[Ask]:
        return [ask for ask in asks(read_view(self.view(page).blocks)) if not self._app.approvals.allowed(ask)]

    def _waits(self, page: str) -> str:
        """On a line of its own, for whoever made the page."""
        waiting = self._pending(page)
        many = f"{len(waiting)} commands wait" if len(waiting) > 1 else "1 command waits"
        return f"\n{many} for a person's yes: view allow {page} {mark(waiting)}" if waiting else ""

    def waiting(self, page: str, of: str) -> list[Ask]:
        """The commands without a yes, when this is their mark."""
        page, waiting = self.view(page), self._pending(page)
        if not waiting:
            raise Refused(f"Nothing on {page.name} waits for a yes.")
        if mark(waiting) != of:
            listed = "\n".join(f"  {ask.command}\n    {explain(ask)}" for ask in waiting)
            raise Refused(f"That isn't what waits on {page.name}, or it has changed since. Now it is:\n{listed}\n"
                          f"If that is fine: view allow {page.id} {mark(waiting)}")
        return waiting

    def _view_allow(self, page, of):
        waiting = self.waiting(page, of)
        self._app.approvals.allow(*waiting)
        return f"{'It runs' if len(waiting) == 1 else 'They run'} from now on. {self.view(page).name} shows the result in a moment", None

    def _view_forbid(self, page):
        page = self.view(page)
        self._app.approvals.forbid(*asks(read_view(page.blocks)))
        return f"No command on {page.name} runs any more", None

    def _view_show(self, page):
        page = self.view(page)
        group = self._book.group_of(page.id)
        view = {'name': page.name, **({'group': group.name} if group else {}), 'blocks': json.loads(page.blocks)}
        return json.dumps(view, indent=2, ensure_ascii=False), view

    def _view_values(self, page):
        found = self._app.view_values(self.view(page).id) if self._data() else []

        def words(value):
            return ", ".join(f"{k} {v}" for k, v in value.items()) if isinstance(value, dict) else value
        return "\n".join(f"{f['title']}: {words(f['value']) if 'value' in f else 'a button'}" for f in found), found
