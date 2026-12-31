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


def _boxed(command: str, folders: Sequence[str], rules: int) -> list[str]:
    """rules: the open file with the filter."""
    args = ['systemd-run', '--user', '--scope', '--quiet', '--collect', '-p', f'MemoryMax={MEMORY}', '-p', 'MemorySwapMax=0', '-p', f'TasksMax={TASKS}', '--',
            # What starts bwrap shows as /proc/1/environ in the box, also with --clearenv
            '/usr/bin/env', '-i', '/usr/bin/bwrap', '--unshare-all', '--die-with-parent', '--new-session', '--clearenv', '--cap-drop', 'ALL',
            '--setenv', 'PATH', '/usr/bin:/usr/sbin', '--setenv', 'LANG', 'C.UTF-8',
            '--ro-bind', '/usr', '/usr', '--symlink', 'usr/bin', '/bin', '--symlink', 'usr/sbin', '/sbin', '--symlink', 'usr/lib', '/lib',
            '--symlink', 'usr/lib64', '/lib64', '--ro-bind', '/sys', '/sys', '--proc', '/proc', '--dev', '/dev',
            '--size', str(ROOM), '--tmpfs', '/tmp', '--chdir', '/tmp']
    for name in ('alternatives', 'ld.so.cache', 'localtime'):       # Without these awk and local times fail
        args += ['--ro-bind-try', f'/etc/{name}', f'/etc/{name}']
    for folder in folders:
        args += ['--ro-bind', folder, folder]
    return [*args, '--seccomp', str(rules), '--', '/bin/sh', '-c', command]


def run(command: str, folders: Sequence[str] = ()) -> Said:
    """Run one line in the box and wait for it. What is more than MOST_OUTPUT is thrown away, and the line is stopped there."""
    rules = socket_filter(platform.machine())
    if rules is None:
        raise NoBox("This kind of processor isn't supported.")
    with tempfile.TemporaryFile() as file:
        file.write(rules)
        file.seek(0)
        try:
            process = subprocess.Popen(_boxed(command, folders, file.fileno()), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                       pass_fds=[file.fileno()], env=_bus(), start_new_session=True)
        except OSError as e:
            raise NoBox(f"It couldn't be started: {type(e).__name__}.") from None
    return _listen(process, time.monotonic() + LONGEST_S)


def _listen(process, until: float) -> Said:
    """Read what it says until it is done, says too much or takes too long."""
    said = {process.stdout: b"", process.stderr: b""}
    with selectors.DefaultSelector() as both:
        for pipe in said:
            both.register(pipe, selectors.EVENT_READ)
        try:
            while both.get_map():
                ready = both.select(max(0, until - time.monotonic()))
                if not ready:
                    raise subprocess.TimeoutExpired("", LONGEST_S)
                for key, _ in ready:
                    piece = os.read(key.fd, 8192)
                    if piece:
                        said[key.fileobj] = (said[key.fileobj] + piece)[:MOST_OUTPUT]
                    else:
                        both.unregister(key.fileobj)
                if len(said[process.stdout]) >= MOST_OUTPUT:
                    break
            else:
                process.wait(max(0.1, until - time.monotonic()))
        except subprocess.TimeoutExpired:
            raise TooLong(None if _stop(process) else process) from None
        finally:
            _stop(process)
    text, error = (said[pipe].decode(errors='replace') for pipe in (process.stdout, process.stderr))
    return Said(text, error[:MOST_ERROR], process.returncode or 0)


def _stop(process) -> bool:
    """Killing bwrap ends all that is in the box. False when it goes on: what waits for a dead drive can't be killed."""
    process.stdout.close()
    process.stderr.close()
    if process.poll() is None:
        process.kill()
        try:
            process.wait(1)
        except subprocess.TimeoutExpired:
            return False
    return True


def missing() -> str:
    """What this machine lacks for the box, for people; "" when a trial in it had the filter on."""
    if socket_filter(platform.machine()) is None:
        return "This kind of processor isn't supported."
    if not shutil.which('bwrap'):
        return "It needs a sandbox: “sudo apt install bubblewrap”."
    try:
        if not shutil.which('systemd-run') or subprocess.run(['systemd-run', '--user', '--scope', '--quiet', '--collect', '-p', f'MemoryMax={MEMORY}', 'true'],
                                                             env=_bus(), capture_output=True, timeout=LONGEST_S).returncode:
            return "The memory a command uses can't be limited here. That takes systemd with a session for this user."
        said = run("grep Seccomp: /proc/self/status")
    except (OSError, subprocess.SubprocessError, TooLong, NoBox):
        return "The sandbox didn't start."
    return "" if said.text.split() == ['Seccomp:', '2'] else "This system refuses its sandbox (bwrap). docs/help/permissions.md says how to allow it."
