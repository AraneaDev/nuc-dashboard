"""
What the dashboard may do as root: looking that up, asking for it, and changing it with a password.
"""

import logging

from PyQt6 import sip

import permissions
from logic import probes
from ui.dialogs import PermissionsDialog

logger = logging.getLogger(__name__)


class Rights:
    """What the dashboard may do as root, for the main window."""

    def __init__(self, app):
        """app: the main window."""
        self._app = app
        self.state: permissions.State | None = None       # None until that was looked up

    def needs(self) -> permissions.Needs:
        """The names that go in the file for sudo. Asks programs, so not on the screen's thread."""
        watched = self._app.config.get_nested('services', 'check_list') or \
            [name for name in self._app.latest.get('services') or {} if name != 'database']
        names = [name for name in dict.fromkeys([*watched, 'docker', self._app.sys_control.network_service()]) if self._app.net_mon.is_installed(name)]
        try:
            return permissions.Needs(names, probes.disks())
        except probes.Failed:
            return permissions.Needs(names)

    def look(self, then=None):
        """See what is allowed now. then: gets the State."""
        def got(state):
            self.got(state)
            if then:
                then(state)
        self._app.load(lambda: permissions.look(self.needs()), got)

    def got(self, state: permissions.State):
        """What was looked up."""
        self.state = state

    def allowed(self, kind: str, command: str = "") -> bool:
        """Whether this may be done; see State.may. Opens the sheet to allow it when it may not. Until it was looked up, trying is fine."""
        if self.state and not self.state.may(kind, command):
            self.show(kind)
        return self.state is None or self.state.may(kind, command)

    def show(self, wanted: str | None = None):
        """The sheet with what the dashboard may do as root. wanted: one of permissions.KINDS."""
        sheet = PermissionsDialog(self.state, self.change, self._app, wanted)
        # Someone may have changed the file by hand
        self.look(lambda state: sip.isdeleted(sheet) or sheet.show_state(state))
        sheet.exec()

    def change(self, kinds: set[str], password: str, replace: bool, then):
        """Allow exactly these kinds. then: gets the new State, or the NotAllowed that says why not; gives whether somebody saw it."""
        before = self.state or permissions.State()

        def change():
            problem, needs = None, self.needs()
            try:
                permissions.allow(kinds, needs, password, before, replace)
            except permissions.NotAllowed as e:
                problem = e
            except Exception as e:      # Its text may hold what was typed
                logger.error(f"Changing what the dashboard may do failed: {type(e).__name__}")
                problem = permissions.NotAllowed("That went wrong.")
            state = permissions.look(needs)     # Also after a problem: this is what is true now
            now = state.kinds | ({'docker'} if state.waiting else set())
            if not problem and now != kinds:
                problem = permissions.NotAllowed("It went in, but another rule of sudo on this machine decides otherwise.")
            return problem, state

        def done(answer):
            problem, state = answer
            self.got(state)
            self._app.worker.probes.look_again()
            if not problem:
                self._app.tell("Reboot this machine, then the change for Docker counts" if state.waiting or state.leaving else "Changed what the dashboard may do")
            if not then(problem or state) and problem:
                self._app.tell(str(problem), alarm=True)
        self._app.load(change, done)
