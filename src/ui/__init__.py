"""
The dashboard's interface: the board's pages (ui.board), the detail dialogs
(ui.dialogs), alerts and touch gestures.
"""

from .alerts import AlertOverlay, Notices
from .base import TouchDialog
from .dialogs import (
    ArrangeDialog,
    ConfirmDialog,
    ContainerDialog,
    ControlsDialog,
    CryptoDetailDialog,
    LogDialog,
    NetworkInfoDetailDialog,
    NewsDetailDialog,
    PairingDialog,
    ProcessDetailDialog,
    SettingsDialog,
    StorageDetailDialog,
    SystemControlDialog,
    SystemDetailDialog,
    WeatherDetailDialog,
)
from .gestures import TouchRouter

__all__ = [
    'AlertOverlay', 'ArrangeDialog', 'ConfirmDialog', 'ContainerDialog', 'ControlsDialog', 'CryptoDetailDialog', 'LogDialog',
    'NetworkInfoDetailDialog', 'NewsDetailDialog', 'Notices', 'PairingDialog', 'ProcessDetailDialog', 'SettingsDialog',
    'StorageDetailDialog', 'SystemControlDialog', 'SystemDetailDialog', 'TouchDialog', 'TouchRouter', 'WeatherDetailDialog',
]
