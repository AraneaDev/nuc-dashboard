"""
What someone does to the server: on a thread of its own, with a word on the screen and the phones about how it goes.
Whoever calls this asked for confirmation already, and for the PIN where that counts.
"""

import logging
import time

import lines
from workers import AsyncActionWorker

logger = logging.getLogger(__name__)

A_WHILE_S = 20             # Someone may have walked away: the voice says when it is done


class Actions:
    """What someone does to the server, for the main window."""

    def __init__(self, app):
        """app: the main window."""
        self._app = app
        self._updating = False

    def do(self, action, message: str, *args, done: str = "Done", ended=None):
        """Do something to the server on a thread of its own, and say on the screen and the phones how it goes.

        message: what shows meanwhile; done: when it worked and the action has nothing to say itself; ended: called after it.
        """
        whom = args[0] if args and args[0] != 'docker' else ""       # Docker takes all its containers along
        self._app.attention.handled(whom)
        self._app.alert_overlay.busy(message, message)
        self._app.bridge.set_action(message, 'busy')

        began = time.monotonic()

        def finish(worked: bool, said: str):
            self._app.attention.handled(whom)        # It may have taken a while
            said = said if worked else f"That didn't work: {said}"
            self._app.alert_overlay.settle(said, message, alarm=not worked)
            self._app.bridge.set_action(said, 'done' if worked else 'failed')
            if ended:
                ended(worked)
            elif not worked or time.monotonic() - began > A_WHILE_S:
                self._app.voice.say(lines.DONE if worked else lines.FAILED, 'result')

        worker = AsyncActionWorker(action, *args, done=done, parent=self._app)     # The window keeps it until it is done
        worker.ended.connect(finish)
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def container_name(self, container_id: str) -> str:
        """What people call it; the start of its number when it is gone."""
        containers = self._app.latest.get('containers', [])
        return next((c['name'] for c in containers if c.get('id') == container_id and c.get('name')), container_id[:12])

    def restart_container(self, container_id: str):
        """See DockerManager."""
        name = self.container_name(container_id)
        self.do(self._app.docker_mgr.restart_container, f"Restarting {name}…", container_id, done=f"{name} restarted")

    def start_container(self, container_id: str):
        """See DockerManager."""
        name = self.container_name(container_id)
        self.do(self._app.docker_mgr.start_container, f"Starting {name}…", container_id, done=f"{name} started")

    def stop_container(self, container_id: str):
        """See DockerManager."""
        name = self.container_name(container_id)
        self.do(self._app.docker_mgr.stop_container, f"Stopping {name}…", container_id, done=f"{name} stopped")

    def restart_service(self, name: str):
        """One of the services the dashboard watches."""
        self.do(self._app.net_mon.restart_service, f"Restarting {name}…", name, done=f"{name} restarted")

    def clean_up_docker(self):
        """See DockerManager."""
        self.do(self._app.docker_mgr.clean_up, "Cleaning up Docker…")

    def restart_docker(self):
        """All containers stop for a moment."""
        self.do(self._app.net_mon.restart_service, "Restarting Docker…", 'docker', done="Docker restarted")

    def restart_networking(self):
        """Connections drop for a few seconds."""
        self.do(self._app.sys_control.restart_networking, "Restarting networking…")

    def reboot(self):
        """At once: whoever calls this asked for confirmation and the PIN."""
        self.do(self._app.sys_control.reboot, "Rebooting…")

    def shut_down(self):
        """At once, like reboot()."""
        self.do(self._app.sys_control.shutdown, "Shutting down…")

    def install_updates(self):
        """Install the updates that are waiting."""
        if self._updating:
            return
        self._updating = True

        def ended(worked):
            self._updating = False
            self._app.worker.check_updates()
            self._app.voice.say(lines.UPDATED if worked else lines.NOT_UPDATED, 'updates')
        self.do(self._app.sys_control.update_system, "Installing system updates…", ended=ended)
