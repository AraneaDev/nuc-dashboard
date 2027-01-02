"""
Everything that opens over the dashboard.
"""

from .agents import AgentsDialog
from .arrange import ArrangeDialog
from .assistant import KINDS, BriefingDialog, LookedAtDialog, MemoryDialog, RemarkDialog, SharedDialog, kind_name
from .away import AwayCodeDialog, AwayDialog
from .backup import BackupDialog, RestoreDialog
from .calendar import CalendarDialog, CalendarsDialog, DayDialog
from .command import CommandDialog
from .confirm import ConfirmDialog
from .container import ContainerDialog, LogDialog
from .controls import ControlsDialog
from .crypto import CryptoDetailDialog
from .desk import NoteDialog, SitesDialog, TimerDialog
from .find import PlaceDialog, StationDialog
from .music import FolderDialog, MusicDialog
from .network import NetworkInfoDetailDialog
from .news import NewsDetailDialog
from .orders import OrderDialog, OrdersDialog
from .own import NewPageDialog, OwnPageDialog, UsageDialog, WidgetDialog
from .pairing import PairingDialog
from .permissions import PermissionsDialog
from .photo import PhotoDialog
from .process import ProcessDetailDialog
from .reminders import LaterDialog, ReminderDialog, RemindersDialog
from .report import ReportDialog
from .settings import SettingsDialog
from .setup import SetupDialog
from .setup_steps import Offers
from .storage import StorageDetailDialog
from .system import SystemDetailDialog
from .voice import VoiceDialog
from .weather import WeatherDetailDialog

__all__ = [
    'KINDS',
    'AgentsDialog',
    'ArrangeDialog',
    'AwayCodeDialog',
    'AwayDialog',
    'BackupDialog',
    'BriefingDialog',
    'CalendarDialog',
    'CalendarsDialog',
    'CommandDialog',
    'ConfirmDialog',
    'ContainerDialog',
    'ControlsDialog',
    'CryptoDetailDialog',
    'DayDialog',
    'FolderDialog',
    'LaterDialog',
    'LogDialog',
    'LookedAtDialog',
    'MemoryDialog',
    'MusicDialog',
    'NetworkInfoDetailDialog',
    'NewPageDialog',
    'NewsDetailDialog',
    'NoteDialog',
    'Offers',
    'OrderDialog',
    'OrdersDialog',
    'OwnPageDialog',
    'PairingDialog',
    'PermissionsDialog',
    'PhotoDialog',
    'PlaceDialog',
    'ProcessDetailDialog',
    'RemarkDialog',
    'ReminderDialog',
    'RemindersDialog',
    'ReportDialog',
    'RestoreDialog',
    'SettingsDialog',
    'SetupDialog',
    'SharedDialog',
    'SitesDialog',
    'StationDialog',
    'StorageDetailDialog',
    'SystemDetailDialog',
    'TimerDialog',
    'UsageDialog',
    'VoiceDialog',
    'WeatherDetailDialog',
    'WidgetDialog',
    'kind_name',
]
