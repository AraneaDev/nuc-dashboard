"""
The first start, going through it again, and the certificate that phones need.
"""

import logging
import os
import subprocess

from away import home_address
from files import kept
from logic.external import place_of
from ui.dialogs import Offers, SetupDialog

logger = logging.getLogger(__name__)

CERTIFICATE_SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts', 'make-certs.sh')


class FirstStart:
    """The first start, going through it again, and the certificate that phones need, for the main window."""

    def __init__(self, app):
        """app: the main window."""
        self._app = app
        self._certificate_waits: list = []

    def welcome(self):
        """The first start, and going on with it. Someone who already chose a place without it knows their way around."""
        at = self._app.config.get_nested('ui', 'setup')
        if self._app.config.get_nested('ui', 'welcomed') or place_of(self._app.config) and at is None:
            return
        went_on = isinstance(at, int)
        sheet = self.sheet(at if went_on else 0)
        sheet.exec()
        # Who closes it twice at the same step doesn't want it. Still open means that the dashboard stops
        if sheet.all_done or went_on and sheet.at == at and not sheet.is_open:
            self._app.config.set_nested('ui', 'welcomed', value=True)
        self._app.config.save()

    def again(self):
        """From Settings: the same steps, with what is chosen now."""
        self._app.config.set_nested('ui', 'welcomed', value=True)        # Closing it halfway is fine; it doesn't come back by itself
        self.sheet().exec()
        self._app.config.save()

    def sheet(self, at: int = 0) -> SetupDialog:
        """The sheet with the steps, tied to this window. at: the step to begin with."""
        sheet = SetupDialog(Offers(
            config=self._app.config, book=self._app.book, pairing=self._app.bridge.pairing, pin=self._app.pin, checks=self._app.checkup,
            containers=lambda: self._app.latest.get('containers') or [], choose_place=self._app.sheets.choose_place, address=home_address,
            phones_ready=lambda: os.path.exists(kept("certs", "cert.pem")), make_certificate=self.make_certificate,
            allow=self._app.rights.show, bring_back=self._app.sheets.backup, making=lambda: self.making_certificate), self._app, at)
        sheet.moved.connect(self._app.config.save)
        sheet.changed.connect(self._keep)
        self._app.data_shown.connect(sheet.refresh)
        return sheet

    def _keep(self):
        self._app.config.save()
        self._app.apply_settings()

    def make_certificate(self, then):
        """For the phone app, which starts right after it. then: hears whether it worked. One at a time: two would mix their files."""
        self._certificate_waits.append(then)
        if len(self._certificate_waits) > 1:
            return

        def over(worked: bool):
            waiting, self._certificate_waits = self._certificate_waits, []
            if worked and not self._app.api_thread.isRunning():
                self._app.api_thread.start()
            for tell in waiting:
                tell(worked)

        def run():
            try:
                subprocess.run([CERTIFICATE_SCRIPT], check=True, capture_output=True, timeout=60)
            except subprocess.CalledProcessError as e:
                logger.error(f"No certificate: {(e.stderr or b'').decode(errors='replace').strip()[-500:]}")
                raise
        self._app.load(run, lambda _: over(True), lambda _error: over(False))

    @property
    def making_certificate(self) -> bool:
        """Whether that is going on now."""
        return bool(self._certificate_waits)
