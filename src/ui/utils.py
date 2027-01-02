"""
Shared helpers for the interface.
"""

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPixmap
from PyQt6.QtNetwork import QNetworkAccessManager
from PyQt6.QtWidgets import QBoxLayout, QButtonGroup, QHBoxLayout, QLayout, QVBoxLayout, QWidget

_shared_network_manager = None


def get_network_manager() -> QNetworkAccessManager:
    """The one network manager that fetches pictures."""
    global _shared_network_manager
    if _shared_network_manager is None:
        _shared_network_manager = QNetworkAccessManager()
    return _shared_network_manager


def _spaced(box: QBoxLayout, gap: int | None, edges: tuple) -> QBoxLayout:
    box.setContentsMargins(*edges)
    if gap is not None:
        box.setSpacing(gap)
    return box


def hbox(gap: int | None = None, on: QWidget | None = None, edges: tuple = (0, 0, 0, 0)) -> QHBoxLayout:
    """Things side by side. on: the widget it fills; edges: what stays free at the left, top, right and bottom."""
    return _spaced(QHBoxLayout(on), gap, edges)


def vbox(gap: int | None = None, on: QWidget | None = None, edges: tuple = (0, 0, 0, 0)) -> QVBoxLayout:
    """The same, under each other."""
    return _spaced(QVBoxLayout(on), gap, edges)


def clear_layout(layout: QLayout, group: QButtonGroup | None = None):
    """Take the widgets out of a layout for good, and out of their group. They are hidden first, as deleting waits for the event loop."""
    while layout.count():
        widget = layout.takeAt(0).widget()
        if widget:
            if group:
                group.removeButton(widget)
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
