"""
What the dashboard may do as root, each thing by itself. A person allows it on the screen, with their password, and that
goes to sudo and nowhere else. What is allowed stands in one file of sudo's, as whole commands: nothing of ours runs as root.
"""

import os
import pwd
import re
import shutil
import subprocess
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from fnmatch import fnmatchcase

MARK = "# Written by NUC Dashboard. Change it in Settings, Lock, What it may do."
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9@_.-]{0,99}")       # Of a service or a drive: nothing that means something to sudo
DIRS = ('/usr/sbin', '/usr/bin', '/sbin', '/bin')
WAIT_S = 60
NOT_YET = "isn't allowed yet. Settings, Lock, What it may do."
KINDS = ('power', 'updates', 'services', 'drives', 'docker')

# Services that give a root shell or stop the machine. An agent can put a name on the list of what is watched, so these never go in
NEVER = re.compile(r"(?i).*(shell|emergency|rescue|reboot|poweroff|halt|kexec|shutdown|suspend|hibernate|sleep|soft-).*")

# Runs as root: $1 is what the file should say (empty: no file), $2 whether one of somebody's own may go, $3 and $4 the group change.
# Every way it can fail has a code of its own, as sudo itself ends with 1 after a wrong password
SCRIPT = r'''
exec </dev/null
PATH=/usr/sbin:/usr/bin:/sbin:/bin
file=/etc/sudoers.d/nuc-dashboard
new= old= had=no grouped=no done=no
back() {
    code=$?
    trap - EXIT HUP INT TERM
    if [ "$done" = no ]; then
        if [ "$grouped" = add ]; then gpasswd -d "$2" docker >/dev/null 2>&1; fi
        if [ "$grouped" = drop ]; then usermod -aG docker "$2" >/dev/null 2>&1; fi
        case "$code" in 4[3-9]) ;; *) code=48 ;; esac
    fi
    rm -f ${new:+"$new"} ${old:+"$old"}
    exit "$code"
}
trap 'back "$3" "$4"' EXIT
trap 'exit 48' HUP INT TERM
set -eu
if [ -e "$file" ] && [ "$2" != replace ] && ! head -n 1 "$file" | grep -q "^# Written by NUC Dashboard"; then exit 43; fi
umask 277
mkdir -p -m 750 /etc/sudoers.d
new=$(mktemp /etc/sudoers.d/.nuc-dashboard.XXXXXX)
old=$(mktemp /etc/sudoers.d/.nuc-dashboard.XXXXXX)
if [ -e "$file" ]; then cat "$file" > "$old"; had=yes; fi
if [ -n "$1" ]; then
    printf '%s\n' "$1" > "$new"
    chmod 440 "$new"
    visudo -c -f "$new" >/dev/null 2>&1 || exit 44
fi
# Another file may be out of order already, if only by its mode. That is no reason to refuse this one
fine=yes
visudo -c >/dev/null 2>&1 || fine=no
case "$3" in
    add) usermod -aG docker "$4" >/dev/null 2>&1 || exit 47; grouped=add ;;
    drop) gpasswd -d "$4" docker >/dev/null 2>&1 || exit 47; grouped=drop ;;
esac
if [ -n "$1" ]; then mv -f "$new" "$file"; else rm -f "$file"; fi
if [ "$fine" = yes ] && ! visudo -c >/dev/null 2>&1; then
    if [ "$had" = yes ]; then chmod 440 "$old"; mv -f "$old" "$file"; else rm -f "$file"; fi
    exit 45
fi
done=yes
'''
OWN_FILE, REFUSED, BROKEN, NO_GROUP, WENT_WRONG = 43, 44, 45, 47, 48


class NotAllowed(Exception):
    """It didn't happen. The message is meant for people; it never holds the password or what sudo said."""


class SomebodysOwn(NotAllowed):
    """There is a file already that somebody made by hand."""


@dataclass(frozen=True)
class State:
    """What is allowed now."""

    everything: bool = False                # Full sudo without a password: nothing to give or take
    kinds: frozenset = frozenset()          # Allowed as a whole
    partly: frozenset = frozenset()         # Something was added since: a service to watch, a drive
    commands: frozenset = frozenset()       # Each that is allowed, as typed: "systemctl restart docker"
    names: dict = field(default_factory=dict, compare=False)        # The services and drives, by kind, and the ones not allowed yet
    new: dict = field(default_factory=dict, compare=False)
    missing: frozenset = frozenset()        # This system has no such thing
    waiting: bool = False                   # In the group for Docker, but only after a restart of the machine
    leaving: bool = False                   # Taken out of that group, which counts after a restart too

    def may(self, kind: str, command: str = "") -> bool:
        """Whether a button of this kind works. command: the only one it needs, when a part of the kind will do."""
        return self.everything and kind != 'docker' or kind in self.kinds or command in self.commands


@dataclass
class Needs:
    """The names that go in whole. The window fills them in."""

    services: Iterable[str] = field(default_factory=list)
    drives: Iterable[str] = field(default_factory=list)


def where(program: str, exists: Callable[[str], bool] = os.path.exists) -> str | None:
    """The full path of a program of the system. Never one of the user's own: that would run as root."""
    return next((f"{folder}/{program}" for folder in DIRS if exists(f"{folder}/{program}")), None)


def names_of(kind: str, needs: Needs) -> list[str]:
    """The services or drives that can be allowed: no other kind of unit, and nothing that says something to sudo."""
    if kind == 'services':
        return [n for n in dict.fromkeys(s.removesuffix(".service") for s in needs.services)
                if NAME.fullmatch(n) and not NEVER.fullmatch(n) and not re.search(r"\.(target|socket|timer|mount|automount|swap|path|slice|scope|device)$", n)]
    return [n for n in dict.fromkeys(needs.drives) if NAME.fullmatch(n)] if kind == 'drives' else []


def commands(kind: str, needs: Needs, find: Callable[[str], str | None] = where) -> list[str]:
    """What has to be allowed for this kind, as sudo writes it. Empty when this system doesn't have it."""
    def whole(program: str, *endings: str) -> list[str]:
        path = find(program)
        return [f"{path} {ending}" for ending in endings] if path else []

    services, drives = names_of('services', needs), names_of('drives', needs)
    if kind == 'power':
        return whole('reboot', '""') + whole('shutdown', 'now')
    if kind == 'updates':
        return whole('apt-get', 'update', 'upgrade -y')
    if kind == 'services':
        return whole('systemctl', *(f"restart {n}" for n in services))
    if kind == 'drives':
        return whole('smartctl', *(f"-H -A -j /dev/{n}" for n in drives)) if drives else []
    return []


def text_of(kinds: Iterable[str], needs: Needs, user: int, find: Callable[[str], str | None] = where) -> str:
    """The file for sudo. Empty when nothing is allowed."""
    lines = [f"#{user} ALL=(root) NOPASSWD: {command}" for kind in KINDS if kind in kinds for command in commands(kind, needs, find)]
    return "\n".join([MARK, *lines]) if lines else ""


def listed(said: str) -> list[tuple[bool, str]]:
    """Out of `sudo -n -l`: each rule for root in order, as whether it goes without a password, and its command."""
    rules, never_asks = [], bool(re.search(r"(?m)^\s+.*!authenticate", said))
    for line in said.splitlines():
        rule = re.match(r"\s+\((?P<as>[^)]*)\)\s*(?P<rest>.*)", line)
        if not rule or not {'root', 'ALL', '#0'} & {who.strip() for who in rule['as'].split(":")[0].split(",")}:
            continue
        free = never_asks
        for part in re.split(r"(?<!\\),\s*", rule['rest']):
            while tag := re.match(r"([A-Z_]+):\s*", part):
                free = {'NOPASSWD': True, 'PASSWD': False}.get(tag[1], free)
                part = part[tag.end():]
            rules.append((free and not part.startswith("!"), part.strip().lstrip("! ")))
    return rules


def covers(rules: list[tuple[bool, str]], command: str) -> bool:
    """Whether the command goes without a password. As with sudo, the last rule that fits decides. Somebody's own file may have
    wildcards, or a program without its arguments: that stands for all of them."""
    def fits(rule: str) -> bool:
        rule = re.sub(r"^/(s?bin/)", r"/usr/\1", rule)
        return rule in ('ALL', command, command.partition(" ")[0]) or fnmatchcase(command, rule.replace("[", "[[]"))

    return next((free for free, rule in reversed(rules) if fits(rule)), False)


def _everything(rules: list[tuple[bool, str]]) -> bool:
    """Whether the last word is that all of it is allowed, without an exception after it."""
    after = [free for free, rule in rules[max((i for i, r in enumerate(rules) if r[1] == 'ALL'), default=0):]]
    return any(rule == 'ALL' for _, rule in rules) and all(after)


def _ask_sudo() -> str:
    try:
        return subprocess.run(['sudo', '-n', '-l'], capture_output=True, text=True, timeout=5, stdin=subprocess.DEVNULL,
                              env={**os.environ, 'LC_ALL': 'C'}).stdout
    except (subprocess.SubprocessError, OSError):
        return ""


def _groups() -> tuple[bool, bool] | None:
    """Whether this user is in the group for Docker, and whether this program is already. None without such a group."""
    import grp
    try:
        group = grp.getgrnam('docker')
    except KeyError:
        return None
    return pwd.getpwuid(os.getuid()).pw_name in group.gr_mem, group.gr_gid in os.getgroups()


def look(needs: Needs, ask: Callable[[], str] = _ask_sudo, groups: Callable[[], tuple[bool, bool] | None] = _groups,
         find: Callable[[str], str | None] = where) -> State:
    """What is allowed now. Asks sudo, so not on the screen's thread."""
    rules, group = listed(ask()), groups()
    member, active = group or (False, False)
    kinds, partly, missing = {'docker'} if member and active else set(), set(), set() if group else {'docker'}
    can, new = set(), {}
    for kind in KINDS[:-1]:
        wanted = commands(kind, needs, find)
        there = {c for c in wanted if covers(rules, c)}
        can |= {re.sub(r'^\S*/|\s""$', "", c) for c in there}
        new[kind] = tuple(c.split()[-1].removeprefix("/dev/") for c in wanted if c not in there)
        (missing if not wanted else kinds if len(there) == len(wanted) else partly if there else set()).add(kind)
    names = {kind: tuple(names_of(kind, needs)) for kind in ('services', 'drives')}
    return State(_everything(rules), frozenset(kinds), frozenset(partly), frozenset(can), names, new, frozenset(missing), member and not active,
                 active and not member)


def allowed(command: list[str]) -> bool:
    """Whether this may run as root now, without a password. Asks sudo each time, as somebody may have changed it by hand."""
    path = where(command[0]) or shutil.which(command[0])
    return bool(path) and covers(listed(_ask_sudo()), " ".join([path, *(command[1:] or ['""'])]))


def _sudo(arguments: list[str], password: str) -> int:
    """Run the script as root. Gives its exit code; what sudo says stays here, as it may repeat what was typed."""
    asked = subprocess.Popen(['sudo', '-k', '-S', '-p', '', '/bin/sh', '-c', SCRIPT, 'nucdash', *arguments], stdin=subprocess.PIPE,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env={**os.environ, 'LC_ALL': 'C'})
    # Not run(): it would kill sudo after that time, which an ordinary user can't, and then wait for it after all
    asked.communicate(f"{password}\n".encode(), timeout=WAIT_S)
    return asked.returncode


def allow(kinds: Iterable[str], needs: Needs, password: str, before: State, replace: bool = False,
          run: Callable[[list[str], str], int] | None = None, find: Callable[[str], str | None] = where):
    """Make exactly these kinds allowed. Raises NotAllowed, and then everything is as it was."""
    if before.everything:
        raise NotAllowed("This user may do everything already. There is nothing to change here.")
    if not shutil.which('sudo'):
        raise NotAllowed("This system has no sudo.")
    if not password or "\n" in password or "\0" in password:
        raise NotAllowed("That's not the password.")
    kinds, user = set(kinds), pwd.getpwuid(os.getuid())
    member = 'docker' in before.kinds or before.waiting
    group = 'add' if 'docker' in kinds and not member else 'drop' if member and 'docker' not in kinds else ""
    try:
        code = (run or _sudo)([text_of(kinds, needs, user.pw_uid, find), 'replace' if replace else "", group, user.pw_name], password)
    except subprocess.TimeoutExpired:
        raise NotAllowed("sudo takes very long. Look here again in a while to see whether it worked.") from None        # The exception itself holds what was sent
    except OSError as e:
        raise NotAllowed(f"sudo didn't start: {type(e).__name__}.") from None
    if code == OWN_FILE:
        raise SomebodysOwn("There is a file of your own already: /etc/sudoers.d/nuc-dashboard.")
    if code in (REFUSED, BROKEN):
        raise NotAllowed("sudo didn't accept the change, so everything is as it was.")
    if code == NO_GROUP:
        raise NotAllowed("This user couldn't be put in the group for Docker, or taken out, so everything is as it was.")
    if code == WENT_WRONG:
        raise NotAllowed("The change couldn't be written, so everything is as it was. Is the disk full?")
    if code:
        raise NotAllowed("That's not the password, or this user may not use sudo.")
