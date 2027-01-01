"""
A report for when something goes wrong, without anything private in it.

It doesn't take out what looks private: it only lets in what it knows. A line of the log counts when it fits a message in our own source, and
what was filled in there becomes a stand-in such as ‹1›. Everything else here comes from a fixed set of words and numbers. Nothing of the
running program is needed, so this also works when that doesn't start: python src/report.py
"""

import ast
import builtins
import contextlib
import errno
import glob
import importlib.metadata
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import sysconfig
from collections.abc import Callable
from functools import lru_cache

from files import FOLDER
from version import VERSION

SRC = os.path.dirname(os.path.abspath(__file__))
REPORT = "report.md"
NEW_ISSUE = "https://github.com/AraneaDev/nuc-dashboard/issues/new?template=bug.md"
MOST_LINES, MOST_READ = 40, 1_500_000           # Of the log: lines in the report, and bytes that are looked at
LONGEST_LINE, MOST_FRAMES = 2000, 12
LEVELS = {'debug', 'info', 'warning', 'error', 'critical', 'exception'}
LINE = re.compile(r"\d{4}-(\d\d-\d\d \d\d:\d\d):\d\d,\d{3} - (DEBUG|INFO|WARNING|ERROR|CRITICAL) - (.*)")
FRAME = re.compile(r'  File "([^"]+)", line (\d{1,6}), in (<?[A-Za-z_]\w{0,60}>?)$')
KIND = re.compile(r"(?:[A-Za-z_]\w*\.)*([A-Z][A-Za-z]{2,40})(?=$|:)")
KINDS = {name for name, what in vars(builtins).items() if isinstance(what, type) and issubclass(what, BaseException)}
SYSTEM_WORDS = sorted({os.strerror(number) for number in errno.errorcode}, key=len, reverse=True)
UNNAMED = ('<module>', '<lambda>', '<listcomp>', '<dictcomp>', '<setcomp>', '<genexpr>')
STARTED = re.compile(r"Dashboard \S{1,20} started")
DESKTOPS = ("GNOME", "KDE", "XFCE", "LXQt", "LXDE", "MATE", "Cinnamon", "sway", "Hyprland", "labwc", "Unity", "Budgie", "i3")
GONE = "couldn't be read"


# -- the log ---------------------------------------------------------------------------------------
LOGGED = re.compile(r"\blogg(?:er|ing)\.(\w+)\(")
CAUGHT = re.compile(r"^[ \t]*except\*?[ \t]+([^:\n]+?)(?:[ \t]+as[ \t]+\w+)?:", re.MULTILINE)
CLASS = re.compile(r"^[ \t]*class[ \t]+(\w+)\(([^)]*)\):", re.MULTILINE)


@lru_cache(maxsize=1)
def _sources() -> list[str]:
    found = []
    for folder, _, names in os.walk(SRC):
        for name in names:
            if name.endswith(".py"):
                with contextlib.suppress(OSError, ValueError), open(os.path.join(folder, name), encoding='utf-8') as f:
                    found.append(f.read())
    return found


@lru_cache(maxsize=1)
def kinds() -> set[str]:
    """The exceptions Python has, and those our source makes or catches. "SomebodyError" can be a name, so only what is known counts."""
    found = set(KINDS)
    for source in _sources():
        for names in CAUGHT.findall(source):
            found.update(name.rsplit(".", 1)[-1] for name in re.findall(r"[\w.]+", names))
    for source in _sources():
        found.update(name for name, bases in CLASS.findall(source) if any(base.strip() in found for base in bases.split(",")))
    return {name for name in found if name[:1].isupper()}


def _call(source: str, start: int) -> ast.Call | None:
    """The call that begins here. Up to the first bracket that makes it whole: taking all of the source apart holds up the screen for seconds."""
    end = start
    for _ in range(40):
        end = source.find(")", end) + 1
        if not end:
            return None
        with contextlib.suppress(SyntaxError, ValueError):
            return ast.parse(source[start:end], mode='eval').body
    return None


@lru_cache(maxsize=1)
def messages() -> list[tuple[str, ...]]:
    """Every message the source can log, as its own words around what gets filled in. The longest first."""
    found = set()
    for source in _sources():
        for at in LOGGED.finditer(source):
            node = _call(source, at.start()) if at[1] in LEVELS else None
            if isinstance(node, ast.Call) and node.args:
                words = _words(node.args[0], bool(node.args[1:]))
                if sum(c.isalpha() for c in "".join(words)) >= 4:
                    found.add(tuple(words))
    return sorted(found, key=lambda words: (-len("".join(words)), words))


def _filled(message: str, words: tuple[str, ...]) -> list[str] | None:
    """What stands between these words, or None when it is another message. Looks for them one by one: a regular expression with as many gaps
    can take minutes on a line made for that, and holds up the whole program meanwhile."""
    if len(words) == 1:
        return [] if message == words[0] else None
    at, end = len(words[0]), len(message) - len(words[-1])
    if not message.startswith(words[0]) or not message.endswith(words[-1]) or at > end:
        return None
    values = []
    for word in words[1:-1]:
        found = message.find(word, at, end)
        if found < 0:
            return None
        values.append(message[at:found])
        at = found + len(word)
    return [*values, message[at:end]]


def _words(node: ast.AST, filled: bool) -> list[str]:
    """The fixed parts of a message, with something filled in between each two."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return re.split(r"%[-.\d]*[sdrfx]", node.value) if filled else [node.value]
    if not isinstance(node, ast.JoinedStr):
        return [""]
    words = [""]
    for part in node.values:
        if isinstance(part, ast.Constant):
            words[-1] += part.value
        elif words[-1] or len(words) == 1:
            words.append("")
    return words


class _StandIns:
    """The same value gets the same number, so a report still makes sense."""

    def __init__(self):
        self._given = {}

    def __call__(self, value: str) -> str:
        value = value.strip()
        if not value or re.fullmatch(r"-?\d{1,3}(\.\d)?", value) or value in kinds():
            return value
        system = next((words for words in SYSTEM_WORDS if words in value), "")
        number = self._given.setdefault(value, len(self._given) + 1)
        return f"‹{number}›" + (f" ({system})" if system else "")


@lru_cache(maxsize=1)
def _packages() -> list[str]:
    """Where our own packages are. Those of another program may have names that say something."""
    return [*{os.path.realpath(sysconfig.get_path(kind)) for kind in ('purelib', 'platlib')},
            *glob.glob(os.path.join(os.path.dirname(SRC), "venv", "lib*", "python3*", "site-packages"))]


def _place(path: str) -> str:
    """Which file, when it's one of ours or of a package. Never where it stands on this machine."""
    path = os.path.normpath(path)
    if path.startswith(SRC + os.sep):
        ours = os.path.relpath(path, SRC)
        return ours if os.path.exists(os.path.join(SRC, ours)) else "another file"
    for folder in _packages():
        if path.startswith(folder + os.sep) and os.path.exists(path):
            return os.path.relpath(path, folder)
    name = os.path.basename(path)
    return f"python/{name}" if path.startswith(os.path.dirname(os.__file__) + os.sep) and re.fullmatch(r"\w+\.py", name) else "another file"


def _last(path: str, most: int) -> str:
    try:
        with open(path, 'rb') as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(f.tell() - most, 0))
            return f.read(most).decode('utf-8', 'replace')
    except FileNotFoundError:
        return ""


def log_lines(home: str) -> list[str]:
    """The last warnings and errors, in our own words. The same one again only counts."""
    text = _last(os.path.join(home, "dashboard.log.1"), MOST_READ) + "\n" + _last(os.path.join(home, "dashboard.log"), MOST_READ)
    entries, stand_in = [], _StandIns()
    for line in text.split("\n"):
        line = line[:LONGEST_LINE]
        start = LINE.fullmatch(line)
        if start:
            entries.append((start[1], start[2], start[3], []))
        elif entries:
            entries[-1][3].append(line)
    started = max((i for i, entry in enumerate(entries) if STARTED.fullmatch(entry[2])), default=-1)
    known, rows = {}, {}           # By message, what shows; by what shows, when it was last and how often
    for when, level, message, more in entries:
        if level not in ('DEBUG', 'INFO'):
            if message not in known:
                known[message] = _known(message, stand_in)
            words = (f"{level} {known[message]}", *_trace(more))
            rows[words] = (when, rows.pop(words, ("", 0))[1] + 1)
    lines = []
    for words, (when, often) in list(rows.items())[-MOST_LINES:]:
        lines += [f"{when} {words[0]}" + (f" ({often} times)" if often > 1 else ""), *words[1:]]
    return ([f"Last start: {entries[started][0]}"] if started >= 0 else []) + (lines or ["No warnings or errors"])


def _known(message: str, stand_in: Callable[[str], str]) -> str:
    for words in messages():
        values = _filled(message, words)
        if values is not None:
            return words[0] + "".join(stand_in(value) + word for value, word in zip(values, words[1:], strict=True))
    return "(something the dashboard didn't write itself)"


def _trace(lines: list[str]) -> list[str]:
    """Where it went wrong, and the kind of mistake. Its text may hold anything, so that stays out."""
    frames = [f"  {_place(m[1])}:{m[2]} {m[3] if m[3] in UNNAMED or m[3][0] != '<' and _place(m[1]) != 'another file' else ''}".rstrip()
              for m in map(FRAME.match, lines) if m]
    wrong = []
    for line in lines:
        kind = KIND.match(line)
        if kind:
            system = next((words for words in SYSTEM_WORDS if words in line), "")
            wrong.append(f"  {kind[1] if kind[1] in kinds() else 'An exception of a package'}" + (f" ({system})" if system else ""))
    return [*frames[-MOST_FRAMES:], *wrong[-2:]]


# -- this machine ---------------------------------------------------------------------------------------
def _number(text, most: int = 4) -> str:
    """The numbers at the start of a version, and nothing that follows them."""
    found = re.match(rf"\d{{1,5}}(\.\d{{1,5}}){{0,{most - 1}}}", str(text))
    return found[0] if found else "?"


def _system() -> str:
    try:
        known = platform.freedesktop_os_release()
    except OSError:
        known = {}
    name = known.get('ID', "")
    names = ("ubuntu", "debian", "linuxmint", "pop", "fedora", "arch", "manjaro", "raspbian", "opensuse-leap", "opensuse-tumbleweed", "zorin", "elementary", "nixos")
    processor = platform.machine()
    return ", ".join([f"{name if name in names else 'another Linux'} {_number(known.get('VERSION_ID', ''))}", f"kernel {_number(platform.release(), 3)}",
                      processor if processor in ('x86_64', 'aarch64', 'armv7l', 'i686', 'riscv64') else "another processor"])


def _programs() -> str:
    def version(package):
        try:
            return _number(importlib.metadata.version(package))
        except importlib.metadata.PackageNotFoundError:
            return "missing"
    return f"Python {_number(platform.python_version())}, PyQt {version('PyQt6')}, Qt {version('PyQt6-Qt6')}"


def _desktop() -> str:
    kind = os.environ.get('XDG_SESSION_TYPE', "")
    there = os.environ.get('XDG_CURRENT_DESKTOP', "").lower()
    name = next((d for d in DESKTOPS if d.lower() in there.split(":")), "another one" if there else "none")
    return f"{name}, {kind if kind in ('x11', 'wayland', 'tty') else 'no kind'}"


def _room() -> str:
    memory = os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES') / 2 ** 30
    disk = shutil.disk_usage(os.path.expanduser("~"))
    return f"{os.cpu_count()} cores, {memory:.0f} GB memory, disk {100 * disk.used / max(disk.total, 1):.0f}% full"


def _service() -> str:
    """How systemd says it went. Runs one program with fixed words, for five seconds at most."""
    done = subprocess.run(['systemctl', '--user', 'show', 'dashboard.service', '-p', 'LoadState,ActiveState,Result,NRestarts,ExecMainStatus'],
                          capture_output=True, text=True, timeout=5)
    found = dict(re.findall(r"(?m)^(\w+)=([a-z-]{1,20}|\d{1,6})$", done.stdout))
    if found.get('LoadState') != 'loaded':
        return "not installed"
    state, result, restarts, code = (found.get(key, "?") for key in ('ActiveState', 'Result', 'NRestarts', 'ExecMainStatus'))
    return f"{state}, last result {result}, {restarts} restarts by systemd, code {code}"


def _checks(home: str) -> list[tuple[str, bool]]:
    """What the dashboard itself would find, as far as that can be told without it."""
    import permissions
    return [("Containers", os.access("/var/run/docker.sock", os.R_OK | os.W_OK)), ("Phone app", os.path.exists(os.path.join(home, "certs", "cert.pem"))),
            ("Reboot and updates", permissions.allowed(['reboot'])), ("Waiting updates", bool(shutil.which('apt-get')))]


def settings(home: str) -> list[str]:
    """Which settings aren't the usual ones. What they are only shows when they are on or off."""
    from options import OPTIONS
    try:
        with open(os.path.join(home, "config.json"), encoding='utf-8') as f:
            config = json.load(f)
    except FileNotFoundError:
        return ["No settings file"]
    if not isinstance(config, dict):
        raise ValueError
    lines = []
    for key, option in OPTIONS.items():
        section, name = key.split(".", 1)
        values = config.get(section)
        if isinstance(values, dict) and name in values and values[name] not in (option.usual, None, []):
            value = values[name]
            lines.append(f"{key}: {'on' if value else 'off'}" if isinstance(value, bool) else f"{key}: changed")
    ui, assistant = (config.get(s) if isinstance(config.get(s), dict) else {} for s in ('ui', 'assistant'))
    for values, key, words in ((ui, 'own', "own pages"), (ui, 'groups', "groups"), (ui, 'hidden', "hidden pages"), (assistant, 'orders', "orders")):
        if isinstance(values.get(key), list) and values[key]:
            lines.append(f"{words}: {len(values[key])}")
    return lines or ["All as usual"]


# -- all of it ------------------------------------------------------------------------------------------------
def _try(get: Callable[[], object]):
    try:
        return get()
    except Exception as e:
        return f"{GONE} ({type(e).__name__ if type(e).__name__ in KINDS else 'another mistake'})"


def starting() -> str:
    """Whether the program loads at all, in a process of its own. What goes wrong there is never in the log: that begins later."""
    done = subprocess.run([sys.executable, '-c', "import main"], cwd=SRC, env={**os.environ, 'QT_QPA_PLATFORM': 'offscreen'},
                          capture_output=True, text=True, errors='replace', timeout=60)
    return "nothing in the way" if done.returncode == 0 else "\n".join(["goes wrong", *_trace(done.stderr.splitlines())])


def make(screen: tuple[int, int, float] | None = None, checks: list[tuple[str, bool]] | None = None, home: str | None = None,
         try_start: bool = False) -> str:
    """The report. try_start: also see whether the program loads. screen: width, height and scale, and checks: what was found, when
    the dashboard runs. Takes a moment: not for the screen's thread."""
    home = home or FOLDER
    found = _try(lambda: _checks(home)) if checks is None else checks
    facts = [("System", _try(_system)), ("Programs", _try(_programs)), ("Desktop", _try(_desktop)), ("Machine", _try(_room)),
             ("Screen", "the dashboard wasn't running" if screen is None else f"{screen[0]:d} by {screen[1]:d}, scale {screen[2]:.2f}"),
             ("Service", _try(_service)),
             *([("Starting it", _try(starting))] if try_start else [])]
    parts = [f"## NUC Dashboard {VERSION}", "\n".join(f"- {name}: {words}" for name, words in facts),
             "### What it can use", found if isinstance(found, str) else "\n".join(f"- {name}: {'yes' if there else 'no'}" for name, there in found),
             "### Settings that differ"]
    for title, get in ((None, settings), ("### Last warnings and errors", log_lines)):
        lines = _try(lambda get=get: get(home))
        parts += [*([title] if title else []), "```text\n" + (lines if isinstance(lines, str) else "\n".join(lines)) + "\n```"]
    return "\n\n".join(parts) + "\n"


def save(text: str, home: str | None = None) -> str:
    """Write exactly this, for only this user to read. Gives the path."""
    path = os.path.join(home or FOLDER, REPORT)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with os.fdopen(os.open(f"{path}.tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w', encoding='utf-8') as f:
        f.write(text)
    os.replace(f"{path}.tmp", path)
    return path


def main() -> int:
    """Print it, and keep the same text in a file."""
    text = make(try_start=True)
    print(text, end="")
    try:
        where = f"This is also in {save(text)}."
    except OSError as e:
        where = f"It couldn't be saved: {e.strerror}."
    print(f"\n{where} Nothing was sent. Read it, and paste it in a new issue: {NEW_ISSUE}", file=sys.stderr)
    return 0


if __name__ == '__main__':
    sys.exit(main())
