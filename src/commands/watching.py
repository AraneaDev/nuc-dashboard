"""
Standing orders: what people asked to keep an eye on.
"""

import time

import orders
from approved import Ask, mark
from approved import about as explain
from options import switch
from pagebook import Refused
from views import PRIVATE

from .descriptions import asked_by_views, check_room
from .topic import Topic


class Watching(Topic):
    """Standing orders."""

    def rows(self) -> list[tuple]:
        """See Topic."""
        return [
            ('read', "order rules", "How to ask for something to be watched from now on", self._order_rules),
            ('read', "order list", "What people asked to keep an eye on, with numbers, and how it stands", self._order_list),
            ('change', "order add <json>", "Keep an eye on something from now on", self._order_add),
            ('change', "order change <number> <json>", "Change an order", self._order_change, True),
            ('change', "order pause <number> [on|off]", "Pause an order; off: go on", self._order_pause, True),
            ('change', "order loud <number> [on|off]", "Say an order aloud too when it goes off; off: quietly", self._order_loud, True),
            ('change', "order remove <number>", "Remove an order", self._order_remove, True),
            ('act', "order allow <number> <mark>", "Let the command of an order run from now on", self._order_allow),
        ]

    def _orders(self) -> list[dict]:
        kept = self._config.get_nested('assistant', 'orders')
        return list(kept) if isinstance(kept, list) else []

    def order(self, number: str) -> orders.Order:
        """By its number; Refused when there is none."""
        found = next((o for o in self._app.standing_orders() if str(o.id) == number.strip()), None)
        if not found:
            raise Refused(f"There is no order {number[:10]}. “order list” has them.")
        return found

    def _keep_orders(self, what: str, entries: list):
        return self._change(what, lambda: self._config.set_nested('assistant', 'orders', value=entries))

    def _checked_order(self, text: str, instead_of: int = 0) -> dict:
        entry, others = orders.check(text, self._data()), [o for o in self._app.standing_orders() if o.id != instead_of]
        if any(o.name.casefold() == entry['name'].casefold() for o in others):
            raise Refused(f"There is an order “{entry['name']}” already.")
        check_room(orders.asks(orders.read([{'id': 1, **entry}])), asked_by_views(self._book) | {o.ask for o in others if o.ask})
        return entry

    def _order_rules(self):
        return orders.rules(self._data()), None

    def _order_list(self):
        data, rows, lines = self._data(), [], []
        kept = {n: e for n, e in zip(orders.numbers(self._orders()), self._orders(), strict=True) if isinstance(e, dict)}
        for o in self._app.standing_orders():
            secret, off = self._app.is_secret(o), self._app.orders.off(o.id)
            if o.wrong or o.paused or orders.waits(o, data):
                now, state = "", "broken" if o.wrong else "paused" if o.paused else "waits for a person's yes"
            elif secret:
                now, state = PRIVATE, "watching"
            else:
                now = orders.shown(o, data)
                state = f"went off {time.strftime('%d %b %H:%M', time.localtime(off))}" if off else "can't be checked" if self._app.orders.blind(o.id) else "watching"
            describe = {k: v for k, v in kept.get(o.id, {}).items() if k not in ('id', 'paused')}
            rows.append({'number': o.id, 'name': o.name, 'rule': orders.words(o), 'now': now, 'state': state, 'describe': describe})
            lines.append(f"{o.id:>2}  {o.name}\n    {orders.words(o)}. {state[0].upper()}{state[1:]}" + (f", now {now}" if now else ""))
        return "\n".join(lines) or "There are no orders. “order rules” tells how to give one.", rows

    def _order_add(self, text):
        entry, there = self._checked_order(text), self._app.standing_orders()
        if len(there) >= orders.MOST_ORDERS:
            raise Refused(f"There is room for {orders.MOST_ORDERS} orders. Remove one first.")
        number = self._new_number()
        self._app.attention.welcome(f"order:{number}")
        what, data = self._keep_orders(f"I keep an eye on it: {entry['name']}", [*self._orders(), {'id': number, **entry}])
        return f"{what}\n{orders.words(self.order(str(number)))}{self._order_waits(number)}", data

    def _order_change(self, number, text):
        old = self.order(number)
        new = old.id if old.id > 0 else self._new_number()
        entry = {'id': new, **self._checked_order(text, old.id), **({'paused': True} if old.paused else {})}
        if orders.read([entry])[0].print != old.print:
            self._app.attention.welcome(f"order:{new}")
        what, data = self._keep_orders(f"The order is changed: {entry['name']}", self._instead(old.id, entry))
        return f"{what}\n{orders.words(self.order(str(new)))}{self._order_waits(new)}", data

    def _new_number(self) -> int:
        return max([0, *orders.numbers(self._orders())]) + 1

    def _instead(self, number: int, entry: dict | None) -> list:
        """The list with another one in its place, or without it."""
        return [entry if n == number else e for n, e in zip(orders.numbers(self._orders()), self._orders(), strict=True) if entry or n != number]

    def _order_pause(self, number, quiet='on'):
        return self._switch_order(number, 'paused', switch(quiet), "Paused", "Watching again")

    def _order_loud(self, number, loud='on'):
        return self._switch_order(number, 'loud', switch(loud), "Said aloud when it goes off", "Quiet when it goes off")

    def _switch_order(self, number: str, key: str, on: bool, yes: str, no: str):
        """Without checking the rule again: what it is about may be gone for a while."""
        old = self.order(number)
        if old.wrong:
            raise Refused(f"{old.wrong} Change it or remove it.")
        entry = self._orders()[orders.numbers(self._orders()).index(old.id)]
        return self._keep_orders(f"{yes if on else no}: {old.name}", self._instead(old.id, {**entry, key: on}))

    def _order_remove(self, number):
        old = self.order(number)
        return self._keep_orders(f"I no longer keep an eye on it: {old.name}", self._instead(old.id, None))

    def _order_waits(self, number: int) -> str:
        """On a line of its own, for whoever gave the order."""
        ask = self.order(str(number)).ask
        return "" if not ask or self._app.approvals.allowed(ask) else f"\nIts command waits for a person's yes: order allow {number} {mark([ask])}"

    def waiting(self, number: str, of: str) -> list[Ask]:
        """Its command, when that has no yes and this is its mark."""
        order = self.order(number)
        if not order.ask or self._app.approvals.allowed(order.ask):
            raise Refused(f"Nothing in “{order.name}” waits for a yes.")
        if mark([order.ask]) != of:
            raise Refused(f"That isn't what waits, or it has changed since. Now it is:\n  {order.ask.command}\n    {explain(order.ask)}\n"
                          f"If that is fine: order allow {order.id} {mark([order.ask])}")
        return [order.ask]

    def _order_allow(self, number, of):
        self._app.approvals.allow(*self.waiting(number, of))
        return "It runs from now on", None
