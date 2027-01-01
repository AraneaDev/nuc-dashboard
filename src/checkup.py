"""
What this machine offers the dashboard, and how to add what is missing. Nothing here is needed to start: without Docker
there are no containers, without a certificate no phone app, and so on. The first start and `nucdash checkup` show it.
"""

import os
import shutil
from dataclasses import dataclass

from files import kept


@dataclass(frozen=True)
class Check:
    """One thing the dashboard can use."""

    key: str
    name: str
    there: bool
    words: str      # What it gives, or how to add it


def checkup(docker: bool, sudo: bool, agents: list[str], which=shutil.which, exists=os.path.exists) -> list[Check]:
    """docker and sudo: whether it answered, and whether it may reboot. agents: the names of the AI agents that were found."""
    phone = exists(kept("certs", "cert.pem"))
    if docker:
        containers = "Status, logs, start and stop"
    elif which('docker'):
        containers = "Allow it in Settings, Lock, What it may do. Then reboot."
    else:
        containers = "Docker isn't installed, so that page stays empty."
    return [
        Check('docker', "Containers", docker, containers),
        Check('phone', "Phone app", phone, "Ready to pair a phone" if phone else
              "Run scripts/make-certs.sh and restart the dashboard."),
        Check('sudo', "Reboot and updates", sudo, "Shut down, reboot, restart services" if sudo else
              "Allow it in Settings, Lock, What it may do."),
        Check('apt', "Waiting updates", bool(which('apt-get')), "Counted every hour" if which('apt-get') else
              "Only counted on Ubuntu, Debian and others with apt."),
        Check('agents', "Assistant", bool(agents), ", ".join(agents) if agents else
              "Settings, Assistant, AI agents says what each one misses."),
    ]
