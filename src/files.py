"""
The folder for what the dashboard keeps outside the repository, and how private files are written there.
"""

import json
import os

FOLDER = os.environ.get("NUCDASH_HOME") or os.path.expanduser("~/.nuc-dashboard")      # Another one to try things out


def kept(*names: str) -> str:
    """The path of a file in the dashboard's own folder."""
    return os.path.join(FOLDER, *names)


def write_private(path: str, content):
    """Write JSON that only this user can read. It is swapped in whole, so losing power halfway never costs the old file."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fresh = f"{path}.tmp"
    with os.fdopen(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w') as f:
        json.dump(content, f, indent=2)
    os.replace(fresh, path)
