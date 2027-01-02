"""
A closed box for one line of shell that an agent wrote and a person approved.

In there is what programs need and the folders that were chosen, only to read. There is no network, no home folder, no socket and
nothing of the dashboard's own environment. Everything the line starts shares one limit on memory and on the number of processes.
Where any of this doesn't work there is no box at all: never offer a weaker one.
"""

import errno
import os
import platform
import selectors
import shutil
import struct
import subprocess
import tempfile
import time
from collections.abc import Sequence
from dataclasses import dataclass

REFUSED = "This system refuses its sandbox (bwrap). docs/help/permissions.md says how to allow it."
NOT_KNOWN = "Whether commands can run here isn't known yet. Try again in a moment."
LONGEST_S = 10
MOST_OUTPUT = 64 * 1024
MOST_ERROR = 2000
MEMORY = "512M"
TASKS = 64
ROOM = 64 << 20         # Bytes in /tmp

# How a processor names itself to a filter, and its numbers for socket, socketpair and the three of io_uring, which can open sockets too
CALLS = {'x86_64': (0xC000003E, (41, 53, 425, 426, 427)), 'aarch64': (0xC00000B7, (198, 199, 425, 426, 427))}
LOAD, EQUAL, AT_LEAST, ANSWER = 0x20, 0x15, 0x35, 0x06
KILL, REFUSE, ALLOW = 0x80000000, 0x00050000 | errno.EPERM, 0x7FFF0000
X32 = 0x40000000        # From here on x86_64 has the same calls under other numbers


class TooLong(Exception):
    """It was still busy after LONGEST_S. left: the process, when it couldn't be stopped either."""

    def __init__(self, left=None):
        super().__init__()
        self.left = left


class NoBox(Exception):
    """It couldn't be started. The text says why, for people."""


@dataclass(frozen=True)
class Said:
    """What came out of it."""

    text: str
    error: str
    code: int


def socket_filter(machine: str) -> bytes | None:
    """A program for the kernel that refuses every socket; None for a processor whose calls aren't known here."""
    if machine not in CALLS:
        return None
    ours, refused = CALLS[machine]

    def step(code, yes, no, value):
        return struct.pack('HBBI', code, yes, no, value)
    steps = [step(LOAD, 0, 0, 4), step(EQUAL, 1, 0, ours), step(ANSWER, 0, 0, KILL), step(LOAD, 0, 0, 0)]
    if machine == 'x86_64':
        steps += [step(AT_LEAST, 0, 1, X32), step(ANSWER, 0, 0, KILL)]
    steps += [step(EQUAL, len(refused) - i, 0, call) for i, call in enumerate(refused)]
    return b"".join([*steps, step(ANSWER, 0, 0, ALLOW), step(ANSWER, 0, 0, REFUSE)])


def _bus() -> dict[str, str]:
    """How systemd-run finds the service manager of this user."""
    runtime = os.environ.get('XDG_RUNTIME_DIR') or f"/run/user/{os.getuid()}"
    return {'XDG_RUNTIME_DIR': runtime, 'DBUS_SESSION_BUS_ADDRESS': os.environ.get('DBUS_SESSION_BUS_ADDRESS') or f"unix:path={runtime}/bus"}


def _limited(command: list[str]) -> list[str]:
    """In a scope of systemd, where everything that it starts has one limit. It fills in variables in what it starts, so nothing of
    what a person read may stand in there."""
    return ['systemd-run', '--user', '--scope', '--quiet', '--collect', '--description=A command on a view', '-p', f'MemoryMax={MEMORY}',
            '-p', 'MemorySwapMax=0', '-p', f'TasksMax={TASKS}', '-p', 'CPUQuota=100%', '-p', 'CPUWeight=20', '--', *command]


def _rules(folders: Sequence[str], line: int, sockets: int) -> bytes:
    """What bwrap may show in the box. line and sockets: the open files with the command and the filter."""
    args = ['--unshare-all', '--die-with-parent', '--new-session', '--clearenv', '--cap-drop', 'ALL',
            '--setenv', 'PATH', '/usr/bin:/usr/sbin', '--setenv', 'LANG', 'C.UTF-8',
            '--ro-bind', '/usr', '/usr', '--symlink', 'usr/bin', '/bin', '--symlink', 'usr/sbin', '/sbin', '--symlink', 'usr/lib', '/lib',
            '--symlink', 'usr/lib64', '/lib64', '--ro-bind', '/sys', '/sys', '--proc', '/proc', '--dev', '/dev',
            '--size', str(ROOM), '--tmpfs', '/tmp', '--chdir', '/tmp']
    for name in ('alternatives', 'ld.so.cache', 'localtime'):       # Without these awk and local times fail
        args += ['--ro-bind-try', f'/etc/{name}', f'/etc/{name}']
    for folder in folders:
        args += ['--ro-bind', folder, folder]
    return b"".join(os.fsencode(a) + b"\0" for a in [*args, '--ro-bind-data', str(line), '/command', '--seccomp', str(sockets)])


def _file(content: bytes):
    """Something for bwrap to read, which is nowhere on the disk by name."""
    file = tempfile.TemporaryFile()  # noqa: SIM115
    file.write(content)
    file.seek(0)
    return file


def run(command: str, folders: Sequence[str] = ()) -> Said:
    """Run one line in the box and wait for it. It is stopped after LONGEST_S, or when it says more than MOST_OUTPUT."""
    sockets = socket_filter(platform.machine())
    if sockets is None:
        raise NoBox("This kind of processor isn't supported.")
    with _file(command.encode() + b"\n") as line, _file(sockets) as calls, _file(_rules(folders, line.fileno(), calls.fileno())) as rules:
        # What starts bwrap shows as /proc/1/environ in the box, also with --clearenv
        inside = ['/usr/bin/env', '-i', '/usr/bin/bwrap', '--args', str(rules.fileno()), '--', '/bin/sh', '/command']
        try:
            process = subprocess.Popen(_limited(inside), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                       pass_fds=[f.fileno() for f in (line, calls, rules)], env=_bus(), start_new_session=True)
        except OSError as e:
            raise NoBox(f"It couldn't be started: {type(e).__name__}.") from None
    return _listen(process, time.monotonic() + LONGEST_S)


def _listen(process, until: float) -> Said:
    """Read what it says until it is done, says too much or takes too long."""
    said, left = {process.stdout: b"", process.stderr: b""}, None
    with selectors.DefaultSelector() as both:
        for pipe in said:
            both.register(pipe, selectors.EVENT_READ)
        try:
            while both.get_map() and max(map(len, said.values())) < MOST_OUTPUT:
                ready = both.select(max(0, until - time.monotonic()))
                if not ready or time.monotonic() >= until:          # What keeps talking is late as well
                    raise subprocess.TimeoutExpired("", LONGEST_S)
                for key, _ in ready:
                    piece = os.read(key.fd, 8192)
                    said[key.fileobj] = (said[key.fileobj] + piece)[:MOST_OUTPUT]
                    if not piece:
                        both.unregister(key.fileobj)
            if not both.get_map():
                process.wait(max(0.1, until - time.monotonic()))
            late = False
        except subprocess.TimeoutExpired:
            late = True
    left = _stop(process)
    if late or left:
        raise TooLong(left)
    text, error = (said[pipe].decode(errors='replace') for pipe in (process.stdout, process.stderr))
    return Said(text, error[:MOST_ERROR], process.returncode or 0)


def _group(pid: int | str) -> str:
    try:
        with open(f'/proc/{pid}/cgroup') as f:
            return f.read().strip().rpartition("::")[2]
    except OSError:
        return ""


def _scope(process) -> str:
    """The folder in which the kernel keeps count of everything this started; "" when it isn't in a scope of its own yet. At first it
    is where we are, and that can be a scope too."""
    place = _group(process.pid)
    return f'/sys/fs/cgroup{place}' if place.endswith('.scope') and place != _group('self') else ""


def _populated(scope: str) -> bool:
    """Whether anything in there still lives."""
    try:
        with open(f'{scope}/cgroup.events') as f:
            return "populated 1" in f.read()
    except OSError:
        return False            # Gone, with all that was in it


def _limit(scope: str) -> str:
    try:
        with open(f'{scope}/memory.max') as f:
            return f.read().strip()
    except OSError:
        return ""


class Left:
    """What goes on after it was killed: something that waits for a dead drive does."""

    def __init__(self, process, scope: str):
        self._process, self._scope = process, scope

    def poll(self) -> int | None:
        """None as long as it is there, as with a process."""
        return None if self._process.poll() is None or self._scope and _populated(self._scope) else 0


def _stop(process) -> Left | None:
    """End all that is in the box. What is left when that fails; bwrap itself always ends, so it doesn't count alone."""
    process.stdout.close()
    process.stderr.close()
    if process.poll() is not None:
        return None
    left = Left(process, _scope(process))
    process.kill()
    until = time.monotonic() + 1
    while left.poll() is None:
        if time.monotonic() > until:
            return left
        time.sleep(0.02)
    return None


def _memory_counts() -> bool:
    """Whether the limit is really there: systemd also takes it where the kernel can't."""
    try:
        process = subprocess.Popen(_limited(['/usr/bin/sleep', str(LONGEST_S)]), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   env=_bus(), start_new_session=True)
    except OSError:
        return False
    until, scope = time.monotonic() + LONGEST_S / 2, ""
    while not scope and process.poll() is None and time.monotonic() < until:
        time.sleep(0.02)
        scope = _scope(process)
    limit = _limit(scope)
    _stop(process)
    return limit.isdigit()


def missing() -> str:
    """What this machine lacks for the box, for people; "" when a trial in it had the filter on."""
    if socket_filter(platform.machine()) is None:
        return "This kind of processor isn't supported."
    if not shutil.which('bwrap'):
        return "It needs a sandbox: “sudo apt install bubblewrap”."
    if not _memory_counts():
        return "The memory a command uses can't be limited here. That takes systemd with a session for this user."
    try:
        said = run("grep Seccomp: /proc/self/status")
    except (TooLong, NoBox):
        return "The sandbox didn't start."
    return "" if said.text.split() == ['Seccomp:', '2'] else REFUSED
