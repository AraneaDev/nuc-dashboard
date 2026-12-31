"""
Everything that opens over the dashboard.
"""

from .agents import AgentsDialog
from .arrange import ArrangeDialog
from .assistant import KINDS, BriefingDialog, MemoryDialog, RemarkDialog, SharedDialog, kind_name
from .away import AwayCodeDialog, AwayDialog
from .calendar import CalendarDialog, CalendarsDialog, DayDialog
from .confirm import ConfirmDialog
from .container import ContainerDialog, LogDialog
from .controls import ControlsDialog
from .crypto import CryptoDetailDialog
from .desk import NoteDialog, SitesDialog, TimerDialog
from .find import PlaceDialog, StationDialog
from .music import FolderDialog, MusicDialog
from .network import NetworkInfoDetailDialog
from .news import NewsDetailDialog
from .own import OwnPageDialog, UsageDialog, WidgetDialog
from .pairing import PairingDialog
from .photo import PhotoDialog
from .process import ProcessDetailDialog
from .reminders import LaterDialog, ReminderDialog, RemindersDialog
from .settings import SettingsDialog
from .storage import StorageDetailDialog
from .system import SystemControlDialog, SystemDetailDialog
from .voice import VoiceDialog
from .weather import WeatherDetailDialog
from .welcome import WelcomeDialog

__all__ = [
    'KINDS',
    'AgentsDialog',
    'ArrangeDialog',
    'AwayCodeDialog',
    'AwayDialog',
    'BriefingDialog',
    'CalendarDialog',
    'CalendarsDialog',
    'ConfirmDialog',
    'ContainerDialog',
    'ControlsDialog',
    'CryptoDetailDialog',
    'DayDialog',
    'FolderDialog',
    'LaterDialog',
    'LogDialog',
    'MemoryDialog',
    'MusicDialog',
    'NetworkInfoDetailDialog',
    'NewsDetailDialog',
    'NoteDialog',
    'OwnPageDialog',
    'PairingDialog',
    'PhotoDialog',
    'PlaceDialog',
    'ProcessDetailDialog',
    'RemarkDialog',
    'ReminderDialog',
    'RemindersDialog',
    'SettingsDialog',
    'SharedDialog',
    'SitesDialog',
    'StationDialog',
    'StorageDetailDialog',
    'SystemControlDialog',
    'SystemDetailDialog',
    'TimerDialog',
    'UsageDialog',
    'VoiceDialog',
    'WeatherDetailDialog',
    'WelcomeDialog',
    'WidgetDialog',
    'kind_name',
]
