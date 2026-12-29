"""
Listening ports, network interfaces and open connections.
"""

from PyQt6.QtWidgets import QVBoxLayout, QWidget

from ui.base import TouchDialog
from ui.board.kit import EmptyState, fmt_bytes, lbl

from .parts import Readable, figures, in_columns, line, with_tabs

STATE_WORDS = (
    ('ESTABLISHED', "Open"), ('LISTEN', "Listening"), ('TIME_WAIT', "Winding down"), ('CLOSE_WAIT', "Waiting to close"),
    ('SYN_SENT', "Calling out"), ('SYN_RECV', "Being answered"),
)
ROW, TIGHT = 50, 44     # A row, and one on a long list
FITS = 11               # Rows in a column
MANY = 0.001            # Packets lost from which it is worth a colour: every card drops one now and then


def merged(ports: list) -> list[dict]:
    """One entry per port: most listen twice, on IPv4 and on IPv6."""
    found = {}
    for port in ports:
        entry = found.setdefault(port.get('port', '?'), {'name': "", 'addresses': []})
        service = port.get('service') or ""
        entry['name'] = entry['name'] or port.get('process') or ("" if service.startswith("port-") else service)
        entry['addresses'].append(port.get('address') or "*")
    return [{'port': number, **entry} for number, entry in found.items()]


def reach(addresses: list[str]) -> str:
    """Who can get at it, in a few words."""
    if any(a in ("0.0.0.0", "::", "*") for a in addresses):
        return "Everyone"
    if all(a.startswith("127.") or a in ("::1", "::ffff:127.0.0.1") for a in addresses):
        return "This machine"
    own = [a for a in addresses if ":" not in a and not a.startswith("127.")]
    return own[0] if len(own) == 1 else "Some addresses"


def address(interface: dict) -> str:
    """The IPv4 address; the ones IPv6 makes up for itself (fe80::) say nothing."""
    ips = [a.get('ip') or "" for a in interface.get('addresses') or []]
    return next((ip for ip in ips if ip and ":" not in ip), next((ip for ip in ips if ip and not ip.startswith("fe80")), "–"))


class NetworkInfoDetailDialog(Readable, TouchDialog):
    """Three tabs. data: a snapshot of the DataWorker."""
    def __init__(self, data, parent=None):
        super().__init__(parent, *self.FULL, title="Ports and connections", area="Network")
        self.data = data
        ports, interfaces = merged(data.get('listening_ports') or []), data.get('interfaces') or []
        self.tabs = with_tabs(self)
        self.tabs.addTab(self._ports(ports), f"Ports {len(ports)}", scroll=True)
        self.tabs.addTab(self._interfaces(interfaces), f"Interfaces {len(interfaces)}", scroll=True)
        self.tabs.addTab(self._connections(data.get('connection_stats') or {}), "Connections", scroll=True)
        self.turner.watch(self.tabs.area())

    @staticmethod
    def _page():
        page = QWidget()
        page.setProperty("row", ROW)
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        return page, v

    def _ports(self, ports):
        page, v = self._page()
        if not ports:
            v.addWidget(EmptyState("Nothing is listening"))
        high = ROW if len(ports) <= 2 * FITS else TIGHT
        page.setProperty("row", high)
        if len(ports) > 2 * (FITS + 1):
            v.setContentsMargins(0, 0, 14, 0)       # Room for the bar that shows where you are
        rows = [line(((p['port'], "body", "live", 88), (p['name'] or "Unknown", "body", None if p['name'] else "dim", 0),
                      (reach(p['addresses']), "meta", None, -184)), high) for p in ports]
        if rows:
            v.addLayout(in_columns(rows, gap=40))
        v.addStretch()
        return page

    def _interfaces(self, interfaces):
        page, v = self._page()
        if not interfaces:
            v.addWidget(EmptyState("No network interfaces found"))
        else:
            v.addWidget(line((("Name", "label", None, 0), ("State", "label", None, 130), ("Address", "label", None, 190),
                              ("Received", "label", None, -120), ("Sent", "label", None, -120),
                              ("Problems", "label", None, -110)), 40))
        # The ones that carry something first; Docker makes many that don't
        for i in sorted(interfaces, key=lambda i: (not i.get('isup'), address(i) == "–", -(i.get('bytes_recv') or 0))):
            up, speed = i.get('isup'), i.get('speed') or 0
            problems = sum(i.get(k) or 0 for k in ('errin', 'errout', 'dropin', 'dropout'))
            many = problems > MANY * sum(i.get(k) or 0 for k in ('packets_recv', 'packets_sent'))
            v.addWidget(line((
                (i.get('name', '?'), "body", None, 0),
                ((f"{speed / 1000:g} Gb/s" if speed >= 1000 else f"{speed} Mb/s" if speed > 0 else "Up") if up else "Down",
                 "body", "live" if up else "dim", 130),
                (address(i), "mono", None, 190),
                (fmt_bytes(i.get('bytes_recv') or 0), "body", None, -120), (fmt_bytes(i.get('bytes_sent') or 0), "body", None, -120),
                (f"{problems:,}", "body", "warn" if many else "mist", -110)), ROW))
        v.addStretch()
        return page

    def _connections(self, stats):
        page, v = self._page()
        v.addLayout(figures([(word, stats.get(state, 0)) for state, word in STATE_WORDS], columns=3))
        remotes = stats.get('top_remotes') or []
        if remotes:
            v.addSpacing(26)
            v.addWidget(lbl("Most connected addresses", "section"))
            v.addSpacing(6)
        for remote, count in remotes:
            v.addWidget(line(((remote, "mono" if remote.endswith("x") else "body", None, 0), (count, "body", None, -110)), ROW))
        v.addStretch()
        return page
