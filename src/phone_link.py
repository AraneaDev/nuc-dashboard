"""
What phones ask, done in the window: the other end of RemoteBridge's signals. Everything here runs on the thread of the
screen.
"""

import logging
from concurrent.futures import Future

from PyQt6.QtCore import QObject, QTimer

import lines
from bridge import RemoteBridge
from listener import Listener
from logic.radio import stations
from pagebook import Refused
from screen_remote import ScreenRemote
from tvremote import APPS
from ui.dialogs import PairingDialog

logger = logging.getLogger(__name__)

SHARE_MS = 150      # How soon a phone notices what changed on the screen


class PhoneLink(QObject):
    """Connects the bridge to the main window."""

    def __init__(self, app, bridge: RemoteBridge):
        """app: the main window, with its devices, chat and desk in place."""
        super().__init__(app)
        self._app, self._bridge = app, bridge
        self.screen = ScreenRemote(app)
        self._listener = Listener(app)
        self._pairing = None        # The sheet with the code, while a phone is pairing

        bridge.calendars, bridge.photos = app.calendars, app.photos
        bridge.thresholds = app.thresholds
        bridge.container_logs = lambda container: app.docker_mgr.get_container_logs(container, tail=200)
        bridge.devices = app.cast.devices
        bridge.library = app.library
        bridge.hearing = app.hearing
        bridge.stations = lambda: stations(app.config.get_nested('radio', 'stations'))

        bridge.sig_turn.connect(self.screen.turn)
        bridge.sig_show_page.connect(self.screen.show_page)
        bridge.sig_screen.connect(self.steer)
        bridge.sig_quit_app.connect(app.close)
        bridge.sig_container_action.connect(self._container)
        bridge.sig_system_action.connect(self._system)
        bridge.sig_speedtest.connect(self._speedtest)
        bridge.sig_remote.connect(self.control_device)
        bridge.sig_music.connect(lambda place, song, shuffle: app.play_music(place, song, shuffle))
        bridge.sig_chat.connect(self.chat)
        bridge.sig_heard.connect(self.heard)
        bridge.sig_desk.connect(self.desk)
        bridge.sig_reminder.connect(self.reminder)
        bridge.sig_share.connect(self.share)
        bridge.sig_pair_code.connect(self.show_pairing)
        bridge.sig_pair_done.connect(self.finish_pairing)
        bridge.sig_away.connect(lambda name: app.tell(f"“{name}” is connected through WireGuard"))
        app.chat.changed.connect(self._share_chat)
        self._share_chat()
        self._watch = QTimer(self)
        self._watch.timeout.connect(self.share_screen)
        self._watch.start(SHARE_MS)

    # -- the screen ----------------------------------------------------------------------------
    def share_screen(self):
        """Tell the phones what shows. Looking costs next to nothing, and catches whatever changed it."""
        now = self.screen.state()
        if now != self._bridge.screen:
            self._bridge.screen = now

    def steer(self, action: str, value):
        """action: one of SCREEN_ACTIONS. Opening a sheet only returns when it closes, so the phones hear about it first."""
        try:
            self.screen.do(action, value)
        except Refused as e:
            self._bridge.set_action(str(e), 'failed')
        except Exception:       # One that leaves a slot ends the whole dashboard
            logger.exception("A phone's request failed")
            self._bridge.set_action("That didn't work. The log says why.", 'failed')
        self.share_screen()

    # -- the server ----------------------------------------------------------------------------
    def _container(self, action: str, container: str):
        {'start': self._app.actions.start_container, 'stop': self._app.actions.stop_container,
         'restart': self._app.actions.restart_container}[action](container)
        self._app.voice.answer(lines.YES)

    def _system(self, action: str):
        """The phone asked for confirmation already."""
        logger.info(f"A phone asks for: {action}")
        {'reboot': self._app.actions.reboot, 'shutdown': self._app.actions.shut_down, 'update': self._app.actions.install_updates,
         'restart-docker': self._app.actions.restart_docker, 'restart-app': self._app.restart_app}[action]()
        if action in ('update', 'restart-docker'):      # Nothing is said about coming and going
            self._app.voice.answer(lines.YES)

    def _speedtest(self):
        self._app.voice.answer(lines.MEASURING)
        self._app.measures.run_speedtest()

    def control_device(self, key: str, action: str, value: str):
        """A TV or speaker. action: one of REMOTE_ACTIONS; also for the command line."""
        cast, tv = self._app.cast, self._app.tv
        device = next((d for d in cast.devices() if d.id == key), None)
        if not device:
            return
        simple = {'play-pause': cast.play_pause, 'next': cast.next, 'previous': cast.previous, 'stop': cast.stop}
        if action in simple:
            simple[action](key)
        elif action == 'volume':
            cast.set_volume(key, int(value))
        elif action == 'station':
            url = dict(self._bridge.stations()).get(value)
            if url:
                cast.play_station(key, value, url)
        elif device.tv_remote and action == 'key':
            tv.press(device.host, value)
        elif device.tv_remote and action == 'app':
            link = next((link for name, link, *_ in APPS if name == value), None)
            if link:
                tv.launch(device.host, link)

    # -- the assistant, the timer and the note ---------------------------------------------
    def _share_chat(self):
        self._bridge.chat = self._app.chat.snapshot()

    def chat(self, action: str, body: dict):
        """The conversation, held from a phone. It is the same one as on the screen."""
        chat = self._app.chat
        if action == 'send':
            about = body.get('about')
            chat.send(body['text'], self._app.looking_at(None if about == 'screen' else about) if about else None)
        elif action == 'answer':
            chat.answer(body['id'], body['yes'])
        elif action == 'undo':
            chat.undo(body['id'])
        elif action == 'agent':
            chat.choose(body['agent'])
        else:
            {'stop': chat.stop, 'new': chat.start_over}[action]()
        self._share_chat()

    def heard(self, text: str, about: bool, answer: Future):
        """Do what someone said, and tell the server's thread what came of it."""
        if not answer.set_running_or_notify_cancel():
            return      # The phone was told already that this took too long
        try:
            done = self._listener.obey(text, about)
            self._share_chat()
        except Exception:       # One that leaves a slot ends the whole dashboard
            logger.exception("What a phone said failed")
            done = {'kind': 'failed', 'text': "That didn't work. The log says why."}
        answer.set_result(done)

    def desk(self, action: str, value):
        """value: seconds for timer and add, the text for note."""
        desk = self._app.desk
        try:
            if action in ('timer', 'add', 'note'):
                {'timer': desk.run_timer, 'add': desk.add_time, 'note': desk.write}[action](value)
            else:
                {'pause': desk.pause, 'resume': desk.resume, 'stop': desk.stop_timer}[action]()
            if action in ('timer', 'note') and value:
                self._app.voice.answer(lines.TIMER_SET if action == 'timer' else lines.NOTED)
        except Refused as e:        # Someone else was faster
            self._bridge.set_action(str(e), 'failed')

    def reminder(self, action: str, body: dict):
        """One of REMINDER_ACTIONS."""
        try:
            self._app.assistant.from_phone(action, body)
            if action == 'add':
                self._app.voice.answer(lines.WILL_REMIND)
        except Refused as e:
            self._bridge.set_action(str(e), 'failed')
        except Exception:       # One that leaves a slot ends the whole dashboard
            logger.exception("A phone's request failed")
            self._bridge.set_action("That didn't work. The log says why.", 'failed')

    def share(self, sent: dict):
        """Something to show: see ScreenRemote.share."""
        try:
            self.screen.share(**sent)
        except Refused as e:
            self._bridge.set_action(str(e), 'failed')
        except Exception:       # One that leaves a slot ends the whole dashboard
            logger.exception("A phone's request failed")
            self._bridge.set_action("That didn't work. The log says why.", 'failed')

    # -- pairing -------------------------------------------------------------------------------
    def show_pairing(self, name: str, code: str):
        """Show the code this phone has to enter."""
        self.finish_pairing(False)
        self._pairing = PairingDialog(name, code, self._app)
        self._pairing.dismissed.connect(self._refuse_pairing)
        self._pairing.show()

    def _refuse_pairing(self):
        self._pairing = None  # It closes itself, and is gone after that
        self._bridge.pairing.cancel()

    def finish_pairing(self, paired: bool):
        """The phone sent the right code, or gave up."""
        sheet, self._pairing = self._pairing, None
        if sheet:
            sheet.finish()
        if paired:
            self._app.alert_overlay.say("Phone paired")
            self._app.voice.answer(lines.WELCOME)
