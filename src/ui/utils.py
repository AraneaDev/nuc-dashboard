"""
Shared helpers for the interface.
"""

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPixmap
from PyQt6.QtNetwork import QNetworkAccessManager
from PyQt6.QtWidgets import QLayout, QWidget

_shared_network_manager = None


def get_network_manager() -> QNetworkAccessManager:
    """The one network manager that fetches pictures."""
    global _shared_network_manager
    if _shared_network_manager is None:
        _shared_network_manager = QNetworkAccessManager()
    return _shared_network_manager


def clear_layout(layout: QLayout):
    """Take the widgets out of a layout for good. They are hidden first, as deleting waits for the event loop."""
    while layout.count():
        widget = layout.takeAt(0).widget()
        if widget:
            widget.hide()
            widget.deleteLater()


def picture_of(widget) -> QPixmap:
    """The widget as a picture that is see-through where the widget is. QWidget.grab() fills those parts in."""
    ratio = widget.devicePixelRatioF()
    picture = QPixmap(widget.size() * ratio)
    picture.setDevicePixelRatio(ratio)
    picture.fill(Qt.GlobalColor.transparent)
    # Rendering doesn't lay out what was never shown
    widget.ensurePolished()
    if widget.layout():
        widget.layout().activate()
    widget.render(picture, flags=QWidget.RenderFlag.DrawChildren)
    return picture
