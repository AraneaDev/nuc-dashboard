"""
What is done to this machine and the dashboard itself.
"""



from pagebook import Refused

from .topic import Topic

CONTAINER_ACTIONS = ('start', 'stop', 'restart')


class Server(Topic):
    """What is done to this machine and the dashboard itself."""

    def rows(self) -> list[tuple]:
        """See Topic."""
        return [
            ('change', "dark", "Darken the screen until someone touches it", self._dark),
            ('change', "speedtest", "Measure the internet connection", self._speedtest),
            ('act', "backup", "Make a backup of the settings in the folder for it", self._backup),
            ('act', "container <start|stop|restart> <name>", "Start, stop or restart a container", self._container),
            ('act', "service restart <name>", "Restart one of the services the dashboard watches", self._service),
            ('act', "cleanup", "Remove image layers and build files that Docker no longer uses", self._cleanup),
            ('act', "update", "Install system updates", self._update),
            ('act', "restart <dashboard|docker>", "Restart the dashboard or Docker", self._restart),
        ]

    def _dark(self):
        self._app.darken()
        return "The screen is dark until someone touches it", None

    def _speedtest(self):
        self._app.measures.run_speedtest()
        return "The speed test is running. The result comes on the Network page.", None

    def _backup(self):
        def done(found):
            self._app.tell(str(found) if isinstance(found, Refused) else "Made a backup", alarm=isinstance(found, Refused))
        self._app.backups.make(done)
        return f"Making a backup in {self._app.backups.folder}. The screen says when it's done.", None

    def container_id(self, action: str, name: str) -> str:
        """What Docker calls it; Refused when this can't be done to it."""
        if action not in CONTAINER_ACTIONS:
            raise Refused("Choose start, stop or restart.")
        containers = {c['name']: c['id'] for c in self._state()['containers']}
        if name not in containers:
            raise Refused(f"There is no container “{name}”. “nucdash show containers” lists them.")
        return containers[name]

    def _container(self, action, *name):
        name = " ".join(name)
        container = self.container_id(action, name)
        actions = {'start': (self._app.actions.start_container, "Starting"), 'stop': (self._app.actions.stop_container, "Stopping"),
                   'restart': (self._app.actions.restart_container, "Restarting")}
        run, word = actions[action]
        run(container)
        return f"{word} {name}. The screen says when it's done.", None

    def watched(self, action: str, name: str):
        """Refused unless this is a service that may be restarted."""
        services = self._app.config.get_nested('services', 'check_list') or [s for s in self._state_services() if s != 'database']
        if action != 'restart' or name not in services:
            raise Refused(f"Use service restart with one of {', '.join(services)}.")

    def _service(self, action, name):
        self.watched(action, name)
        self._app.actions.restart_service(name)
        return f"Restarting {name}. The screen says when it's done.", None

    def _state_services(self) -> dict:
        return (self._app.bridge.get_data() or {}).get('services') or {}

    def _cleanup(self):
        self._app.actions.clean_up_docker()
        return "Cleaning up Docker. The screen says how much it gave.", None

    def _update(self):
        self._app.actions.install_updates()
        return "Installing updates. The screen says when it's done.", None

    def _restart(self, what):
        if what == 'docker':
            self._app.actions.restart_docker()
            return "Restarting Docker. The screen says when it's done.", None
        if what != 'dashboard':
            raise Refused("Choose dashboard or docker.")
        self._app.restart_soon()
        return "The dashboard restarts", None
