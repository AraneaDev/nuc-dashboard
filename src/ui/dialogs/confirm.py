"""
A question before anything that interrupts the server.
"""

from ui.base import TouchDialog
from ui.board.kit import lbl


class ConfirmDialog(TouchDialog):
    """Two buttons; pushing it away counts as `refuse`. destructive: red, not mint."""

    def __init__(self, title: str, body: str, action: str, parent=None, destructive: bool = True,
                 refuse: str = "Cancel"):
        super().__init__(parent, width=760, title=title, closable=False)
        self.set_alert(destructive)
        text = lbl(body, "text")
        text.setWordWrap(True)
        self.body_layout.addWidget(text)
        self.body_layout.addSpacing(10)
        self.add_footer_button(refuse, self.reject)
        self.add_footer_button(action, self.accept, "fault" if destructive else "signal")


def ask(title: str, body: str, action: str, parent=None, destructive: bool = True,
        refuse: str = "Cancel") -> bool:
    """True when the person agreed."""
    return bool(ConfirmDialog(title, body, action, parent, destructive, refuse).exec())
