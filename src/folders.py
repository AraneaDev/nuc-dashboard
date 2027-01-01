"""
How large the folders on a full disk are, measured once a night, so that later can be seen which one grew.

Two levels deep, only sizes, and with nothing more than this user may read. Nothing is written on the disk itself.
"""

import logging
import os
import subprocess
from dataclasses import dataclass, field
from datetime import datetime

import psutil

from readings import split
from ui.board.wording import real_disks

logger = logging.getLogger(__name__)

HOURS = range(2, 6)
LONGEST_S, LEVELS, MOST = 3600, 2, 200
FULL = 80           # Percent. A disk with more room is left alone, so it can sleep
ALWAYS_FULL = ('iso9660', 'udf', 'erofs')
HARMLESS = ("Permission denied", "Operation not permitted", "No such file or directory")       # What else goes wrong spoils the sizes
SHARE = 0.8         # So much of what a folder grew has to be in one folder inside it, to name that one


@dataclass(frozen=True)
class Measured:
    """The folders of one disk on one day."""

    sizes: dict[str, int] = field(default_factory=dict)     # Bytes, by the whole path. The disk itself too
    partly: bool = False        # Some couldn't be read
    cut: bool = False           # There were more than MOST


def run(command: list[str]) -> subprocess.CompletedProcess:
    """A program with fixed arguments, in plain English."""
    return subprocess.run(command, capture_output=True, stdin=subprocess.DEVNULL, env={**os.environ, 'LC_ALL': "C"}, check=False)


def read_du(output: bytes, mount: str) -> dict[str, int]:
    """Its lines end with a zero, as a name can hold a new line."""
    found = {}
    for line in output.split(b"\0"):
        size, _, path = line.partition(b"\t")
        if size.isdigit() and (path := path.decode(errors='replace')).startswith(mount):
            found[path] = int(size)
    return found


def mounted(mount: str) -> str:
    """Which drive is there, "" when none is. Doesn't touch the drive."""
    return next((p.device or p.fstype for p in reversed(psutil.disk_partitions(all=True)) if p.mountpoint == mount), "")


def measure(mount: str) -> Measured | None:
    """Walk through one disk. Can take an hour. None when it failed, took too long or when the disk went away."""
    drive = mounted(mount)
    if not drive:
        return None         # Only its empty folder is left, which would look like everything was removed
    try:
        done = run(['nice', '-n19', 'ionice', '-c3', 'timeout', '-k', '10', str(LONGEST_S), 'du', '-x', f'-d{LEVELS}', '-B1', '-0', '--', mount])
    except OSError as e:
        logger.warning(f"Could not measure the folders of a disk: {type(e).__name__}")
        return None
    if mounted(mount) != drive:
        logger.warning("A disk went away while its folders were measured")
        return None
    errors = [line for line in done.stderr.decode(errors='replace').splitlines() if line.strip()]
    sizes = read_du(done.stdout, mount)
    if done.returncode not in (0, 1) or mount not in sizes or any(not line.endswith(HARMLESS) for line in errors):
        logger.warning(f"The folders of a disk weren't measured to the end: du gave {done.returncode}")
        return None
    largest = sorted(sizes, key=lambda path: (path != mount, -sizes[path]))[:MOST]
    return Measured({path: sizes[path] for path in largest}, any(not line.endswith(HARMLESS[2]) for line in errors), len(sizes) > MOST)


def due(disks: list[dict], orders: list, done: dict[str, str], now: datetime) -> list[str]:
    """Where the disks are that have their turn. orders: as orders.read gives them; done: the last day of each."""
    if now.hour not in HOURS:
        return []
    asked = {split(o.read)[1] for o in orders if not o.paused and not o.wrong and split(o.read)[0] in ('disk', 'disk-free')}
    return [d['mountpoint'] for d in real_disks(disks) if d.get('fstype') not in ALWAYS_FULL and done.get(d['mountpoint']) != str(now.date())
            and (d.get('percent', 0) >= FULL or d['mountpoint'] in asked)]


def grown(mount: str, before: Measured, now: Measured) -> list[tuple[str, int]]:
    """What changed, the largest first. A folder inside goes in place of the one around it where it explains that."""
    change = {}
    for path in before.sizes.keys() | now.sizes.keys():
        if (path in before.sizes or not before.cut) and (path in now.sizes or not now.cut):     # Else it may only have been too small for the list
            change[path] = now.sizes.get(path, 0) - before.sizes.get(path, 0)
    found = []
    for path in change:
        if path != mount and os.path.dirname(path) == mount:
            inside = [p for p in change if os.path.dirname(p) == path and abs(change[p]) >= SHARE * abs(change[path])]
            found += inside or [path]
    return sorted(((p, change[p]) for p in found if change[p]), key=lambda c: (-abs(c[1]), c[0]))
