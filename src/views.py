"""
Views: pages that someone describes, an agent for example, and that the dashboard draws itself.

A description is JSON with a name and blocks. Here it is checked, and every block gets its place on a grid. Whoever wrote it
hears about everything that is wrong at once. The dashboard decides about colours, sizes and letters.
"""

import json
import math
import re
import textwrap
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from functools import lru_cache

import readings
from approved import Ask, folder_problem
from pagelist import WIDGETS
from refusal import Refused, whole

COLUMNS, ROWS = 6, 4
MOST_BLOCKS, MOST_READS, MOST_LINES = 12, 8, 2
LONGEST_TITLE, LONGEST_TEXT = 30, 300
# How much text fits, counted for Large text: characters on a line of 1 and each next column, and lines in 1 and each next row
LINE, WIDER, LINES, HIGHER, TITLE_LINES = 10, 14, 4, 5, 1.5
RANGES = {'10m': 0, '24h': 24, '7d': 168}         # As people write it: hours; 0 is the live view
SMALLEST = {'figure': (2, 1), 'chart': (3, 2), 'list': (2, 2), 'text': (2, 1), 'button': (2, 1), 'widget': (2, 2)}
RUNS = {'command', 'every', 'folders'}
LONGEST_COMMAND, MOST_FOLDERS, LONGEST_UNIT = 200, 3, 8
SOONEST_S, LATEST_S, USUAL_S = 60, 86400, 600          # Between two runs of a command
FIELDS = {'figure': {'read', 'warn', 'unit'} | RUNS, 'chart': {'read', 'range'}, 'list': {'read'} | RUNS, 'text': {'read', 'text'} | RUNS, 'button': {'do'},
          'widget': {'widget'}}
LONGEST_WORTH = 400                # Characters of one reading that an agent hears
PRIVATE = "kept private"
BROKEN = "This block doesn't work any more."

Button = Callable[[list[str]], str | None]         # What is wrong with a button's command


@dataclass(frozen=True)
class Block:
    """One thing on a view."""

    type: str
    title: str = ""
    at: tuple[int, int, int, int] = (0, 0, 0, 0)     # Column and row from 1, then how many of each
    reads: tuple[str, ...] = ()
    text: str = ""
    warn: tuple[str, float] | None = None            # ('>', 85.0): amber above that
    hours: int = 0
    do: tuple[str, ...] = ()
    widget: str = ""
    ask: Ask | None = None                           # The command whose output it shows
    unit: str = ""
    wrong: str = ""                                  # Said in its place when it can't be shown

    @property
    def smallest(self) -> tuple[int, int]:
        """The columns and rows it needs."""
        columns, rows = SMALLEST.get(self.type, (1, 1))
        if self.text:
            wide = LINE + WIDER * (max(columns, self.at[2]) - 1)
            lines = sum(len(textwrap.wrap(part, wide)) or 1 for part in self.text.splitlines()) + TITLE_LINES * bool(self.title)
            rows = min(ROWS, 1 + max(0, math.ceil((lines - LINES) / HIGHER)))
        return columns, rows + (len(self.reads) > 4)


@dataclass(frozen=True)
class View:
    """A whole description, checked."""

    name: str
    group: str
    blocks: tuple[Block, ...]


# -- reading a description ----------------------------------------------------------------
def _words(value, longest: int) -> bool:
    return isinstance(value, str) and 0 < len(value.strip()) <= longest and whole(value)


def _warn(value) -> tuple[str, float] | None:
    """From 85, ">85" or "<20"."""
    sign = '>'
    if isinstance(value, str):
        sign, value = (value[0], value[1:]) if value[:1] in ('<', '>') else ('>', value)
        try:
            value = float(value)
        except ValueError:
            return None
    if isinstance(value, bool) or not isinstance(value, int | float) or abs(value) > 1e15 or not math.isfinite(value):
        return None
    return sign, float(value)


def _place(value) -> tuple[int, int, int, int] | None:
    if not isinstance(value, list) or len(value) != 4 or any(type(n) is not int for n in value):
        return None
    column, row, wide, high = value
    fits = min(value) >= 1 and column + wide - 1 <= COLUMNS and row + high - 1 <= ROWS
    return (column, row, wide, high) if fits else None


def read_ask(entry: dict) -> tuple[Ask | None, list[str]]:
    """The command in a block, and what is wrong with it. It stays exactly as it was written, as that is what a person says yes to."""
    command, every, folders, problems = entry['command'], entry.get('every', f"{USUAL_S // 60}m"), entry.get('folders', []), []
    if not _words(command, LONGEST_COMMAND) or len(command) > LONGEST_COMMAND or not command.isascii() or not command.isprintable():
        problems.append(f"“command” is one line of at most {LONGEST_COMMAND} plain characters (ASCII).")
    time = re.fullmatch(r"([0-9]{1,4})([mh])", every) if isinstance(every, str) else None
    seconds = int(time[1]) * (60 if time[2] == 'm' else 3600) if time else 0
    if not SOONEST_S <= seconds <= LATEST_S:
        problems.append("“every” is a time from \"1m\" to \"24h\".")
    if not isinstance(folders, list) or len(folders) > MOST_FOLDERS:
        problems.append(f"“folders” is a list of at most {MOST_FOLDERS} folders.")
    else:
        problems += filter(None, map(folder_problem, folders))
    return (None, problems) if problems else (Ask(command, tuple(dict.fromkeys(folders)), seconds), [])


class _Reader:
    """Reads one block. What is right goes in `found`, what is wrong in `problems`, each part on its own."""

    def __init__(self, entry: dict, kind: str, reads: Callable[[str], str | None], button: Button, no_commands: str | None):
        self.entry, self.kind, self.problems = entry, kind, []
        self._reads, self._button, self._no_commands = reads, button, no_commands
        self.title, self.found = "", {}

    def read(self) -> tuple[Block, list[str]]:
        """The block, with everything that is wrong with it."""
        self.problems += [f"“{str(k)[:30]}” means nothing on a {self.kind}." for k in self.entry if k not in {'type', 'title', 'at'} | FIELDS[self.kind]]
        self._title_and_place()
        self._source()
        {'figure': self._figure, 'chart': self._chart, 'text': self._text, 'button': self._does, 'widget': self._widget}.get(self.kind, lambda: None)()
        block = Block(self.kind, " ".join(self.title.split()) or _title(self.kind, self.found), **self.found)
        if 'at' in self.found and any(have < need for have, need in zip(block.at[2:], block.smallest, strict=True)):
            self.problems.append(f"It is too small: it needs {block.smallest[0]} columns and {block.smallest[1]} rows.")
        return replace(block, wrong=BROKEN) if self.problems else block, self.problems

    def _keep(self, name: str, value, otherwise: str):
        """otherwise: what is wrong when there is no value."""
        if value:
            self.found[name] = value
        else:
            self.problems.append(otherwise)

    def _one_of(self, key: str, known: Iterable[str]) -> str:
        """What stands there when it is one of these, "" for anything else."""
        value = self.entry.get(key)
        return value if isinstance(value, str) and value in known else ""

    def _title_and_place(self):
        title = self.entry.get('title', "")
        if title == "" or _words(title, LONGEST_TITLE):
            self.title = title
        else:
            self.problems.append(f"“title” is a text of at most {LONGEST_TITLE} characters.")
        if 'at' in self.entry:
            self._keep('at', _place(self.entry['at']), f"“at” is [column, row, columns, rows], on {COLUMNS} columns and {ROWS} rows, counted from 1.")

    def _source(self):
        """Where it gets what it shows: readings, a command or a text."""
        entry, fields = self.entry, FIELDS[self.kind]
        if 'read' in entry:
            self.found['reads'], wrong = _reads(self.kind, entry['read'], self._reads)
            self.problems += wrong
        sources = [k for k in ('read', 'text', 'command') if k in fields]
        if sources and sum(k in entry for k in sources) != 1:
            self.problems.append("“read” is missing: what it shows." if self.kind == 'chart' else
                                 f"Give one of {' and '.join(f'“{k}”' for k in sources)}.")
        if 'command' not in sources:
            return
        if 'command' in entry:
            self.found['ask'], wrong = read_ask(entry)
            waits = "Whether commands can run here isn't known yet. Try again in a moment." if self._no_commands is None else self._no_commands
            self.problems += wrong or filter(None, [waits])
        else:
            self.problems += [f"“{k}” only goes with a “command”." for k in ('every', 'folders', 'unit') if k in entry and k in fields]

    def _figure(self):
        if 'unit' in self.entry and 'command' in self.entry:
            unit = self.entry['unit']
            self._keep('unit', _words(unit, LONGEST_UNIT) and unit.strip(), f"“unit” is a text of at most {LONGEST_UNIT} characters.")
        if 'warn' in self.entry:
            self._keep('warn', _warn(self.entry['warn']), "“warn” is a number, or such as \"<20\" for below it.")

    def _chart(self):
        if 'range' in self.entry:
            chosen = self._one_of('range', RANGES)
            self.found['hours'] = RANGES.get(chosen, 0)
            if not chosen:
                self.problems.append(f"“range” is one of {', '.join(RANGES)}.")

    def _text(self):
        if 'text' in self.entry:
            text = self.entry['text']
            self._keep('text', _words(text, LONGEST_TEXT) and text.strip(), f"“text” has at most {LONGEST_TEXT} characters.")

    def _widget(self):
        self._keep('widget', self._one_of('widget', WIDGETS), f"“widget” is one of {', '.join(WIDGETS)}.")

    def _does(self):
        """What a button does."""
        words = self.entry.get('do')
        if not self.title:
            self.problems.append("A button needs a “title”.")
        if isinstance(words, list) and words and all(_words(w, readings.LONGEST) for w in words):
            self.found['do'] = tuple(words)
            self.problems += filter(None, [self._button(words)])
        else:
            self.problems.append("“do” is a command as a list of words, such as [\"page\", \"open\", \"news\"].")


def _block(entry, reads: Callable[[str], str | None], button: Button, no_commands: str | None = "") -> tuple[Block, list[str]]:
    """A block and everything that is wrong with it. no_commands: why commands can't run here."""
    if not isinstance(entry, dict):
        return Block('text', wrong=BROKEN), ["A block looks like {\"type\": \"figure\", \"read\": \"cpu\"}."]
    kind = entry.get('type')
    if not isinstance(kind, str) or kind not in SMALLEST:
        return Block('text', wrong=BROKEN), [f"“type” is one of {', '.join(SMALLEST)}."]
    return _Reader(entry, kind, reads, button, no_commands).read()


def _reads(kind: str, given, reads: Callable[[str], str | None]) -> tuple[tuple[str, ...], list[str]]:
    given = given if isinstance(given, list) else [given]
    most = {'chart': MOST_LINES, 'list': MOST_READS}.get(kind, 1)
    if not 1 <= len(given) <= most:
        return (), [f"“read” has at most {most} on a {kind}." if given else "“read” is empty."]
    problems = list(dict.fromkeys(filter(None, (reads(r) for r in given))))
    if not problems and kind in ('figure', 'chart'):
        problems = [f"“{r}” gives no number, so it can't be on a {kind}." for r in given if readings.split(r)[0] not in readings.NUMBERS]
    if not problems and kind == 'chart' and len({_unit(r) for r in given}) > 1:
        problems = [f"“{given[0]}” and “{given[1]}” don't go on one scale. Give each a chart of its own."]
    return (() if problems else tuple(given)), problems


def _unit(reading: str) -> str:
    """What stands behind its number."""
    return readings.KINDS[readings.split(reading)[0]].show(1).strip("0123456789. ")


def _title(kind: str, found: dict) -> str:
    """For a block without one: what it shows."""
    names = [readings.label(r) for r in found.get('reads', ())]
    return " and ".join(names)[:LONGEST_TITLE] if len(names) == 1 or kind == 'chart' else ""


# -- places -------------------------------------------------------------------------------
def _cells(at) -> set[tuple[int, int]]:
    column, row, wide, high = at
    return {(c, r) for c in range(column, column + wide) for r in range(row, row + high)}


def _arrange(blocks: list[Block]) -> tuple[list[Block], list[str]]:
    """Chosen places first; the others follow in order. What is left goes to charts, lists and text, then to figures; a button stays small."""
    problems, taken = [], {}
    for i, block in enumerate(blocks):
        for cell in _cells(block.at) if block.at[2] else ():
            if cell in taken and f"Block {i + 1} lies over block {taken[cell] + 1}." not in problems:
                problems.append(f"Block {i + 1} lies over block {taken[cell] + 1}.")
            taken.setdefault(cell, i)
    grows, blocks = [i for i, b in enumerate(blocks) if not b.at[2]], list(blocks)
    for i in grows:
        wide, high = blocks[i].smallest
        spot = next(((c, r, wide, high) for r in range(1, ROWS - high + 2) for c in range(1, COLUMNS - wide + 2)
                     if not _cells((c, r, wide, high)) & taken.keys()), None)
        if spot is None:
            problems.append(f"Block {i + 1} has no room left. Take fewer blocks, or make others smaller.")
            continue
        blocks[i] = replace(blocks[i], at=spot)
        taken.update(dict.fromkeys(_cells(spot), i))
    for some in () if problems else ([i for i in grows if blocks[i].type not in ('figure', 'button')], [i for i in grows if blocks[i].type == 'figure']):
        _grow(blocks, some, taken)
    return blocks, problems


def _grow(blocks: list[Block], some: list[int], taken: dict):
    """In turns, a column or a row at a time, until nothing is free next to them."""
    grown = True
    while grown:
        grown = False
        for i in some:
            c, r, wide, high = blocks[i].at
            for bigger in ((c, r, wide + 1, high), (c, r, wide, high + 1)):
                more = _cells(bigger) - _cells(blocks[i].at)
                if c + bigger[2] - 1 <= COLUMNS and r + bigger[3] - 1 <= ROWS and not more & taken.keys():
                    blocks[i], grown = replace(blocks[i], at=bigger), True
                    taken.update(dict.fromkeys(more, i))
                    break


# -- the whole ----------------------------------------------------------------------------
def _load(text: str):
    try:
        return json.loads(text)
    except (ValueError, TypeError, RecursionError):
        return None


def check(text: str, data: dict, button: Button) -> View:
    """The page that this describes, or Refused with every problem on a line of its own."""
    given = _load(text)
    if not isinstance(given, dict):
        raise Refused("A view is one JSON object with a “name” and “blocks”. “view blocks” has an example.")
    problems = [f"“{str(k)[:30]}” means nothing here. A view has name, group and blocks." for k in given if k not in ('name', 'group', 'blocks')]
    name, group, entries = given.get('name'), given.get('group', ""), given.get('blocks')
    if not _words(name, LONGEST_TEXT):
        problems.append("“name” is missing.")
    if not isinstance(group, str):
        problems.append("“group” is the name of a group.")
    if not isinstance(entries, list) or not 1 <= len(entries) <= MOST_BLOCKS:
        raise Refused("\n".join([*problems, f"“blocks” is a list of 1 to {MOST_BLOCKS} blocks."]))
    blocks = []
    for i, entry in enumerate(entries, 1):
        block, wrong = _block(entry, lambda r: readings.problem(r, data), button, data.get('no_commands'))
        blocks.append(block)
        problems += [f"Block {i}: {said}" for said in wrong]
    if not problems:
        blocks, problems = _arrange(blocks)
    if problems:
        raise Refused("\n".join(problems))
    return View(name, group, tuple(blocks))


def kept(text: str, data: dict, button: Button) -> list[dict]:
    """The blocks of a description as the config keeps them: each with its place, so it stays there."""
    return [{**entry, 'at': list(block.at)} for entry, block in zip(_load(text)['blocks'], check(text, data, button).blocks, strict=True)]


@lru_cache(maxsize=32)
def read(text: str) -> tuple[Block, ...]:
    """The blocks that the config kept. One that makes no sense any more says so in its place."""
    entries = _load(text)
    blocks = []
    for entry in entries[:MOST_BLOCKS] if isinstance(entries, list) else ():
        block = _block(entry, lambda r: None if _known(r) else BROKEN, lambda words: None)[0]
        place = _place(entry.get('at')) if isinstance(entry, dict) else None
        if place and not any(_cells(place) & _cells(b.at) for b in blocks):
            blocks.append(replace(block, at=place))
    return tuple(blocks)


def _known(reading) -> bool:
    """What it is about may be gone for a while; that shows in the block."""
    return isinstance(reading, str) and len(reading) <= readings.LONGEST and readings.split(reading)[0] in readings.KINDS


def sketch(view: View) -> str:
    """The grid in letters, and what each stands for."""
    letters = {cell: chr(ord('A') + i) for i, b in enumerate(view.blocks) for cell in _cells(b.at)}
    grid = [" ".join(letters.get((c, r), "·") for c in range(1, COLUMNS + 1)) for r in range(1, ROWS + 1)]
    return "\n".join([*grid, *(f"{chr(ord('A') + i)}  {b.type}{f': {b.title}' if b.title else ''}" for i, b in enumerate(view.blocks))])


def asks(blocks: Iterable[Block]) -> list[Ask]:
    """The commands on these blocks, each once."""
    return list(dict.fromkeys(b.ask for b in blocks if b.ask and not b.wrong))


def first_number(lines: Iterable[str]) -> str:
    """As it was written; "" when there is none."""
    number = re.search(r"-?\d+(?:\.\d+)?", " ".join(lines), re.ASCII)
    return number[0] if number else ""


def output(block: Block, data: dict) -> readings.Value:
    """What the command of this block said. Next to the usual states it can be asks (it waits for a yes) or broke (it failed by itself)."""
    if data.get('no_commands'):
        return readings.Value(state='failed', text=data['no_commands'])
    found = (data.get('outputs') or {}).get(block.ask, readings.WAITING)
    if found.state != 'ok' or block.type == 'list':
        return found
    if block.type == 'figure':
        number = first_number(found.lines)
        if not number:
            return readings.Value(state='broke', text="No number in what it said")
        return readings.Value(float(number), f"{number} {block.unit}".strip())
    return readings.Value(text=found.lines[0]) if len(found.lines) == 1 else found


def values(blocks, data: dict, logins: bool = False, readable: Callable[[Ask], bool] = lambda ask: False) -> list[dict]:
    """The title and value of each block. Never events from a calendar, and who logged in only when that is allowed. readable: whether
    a person allowed what this command says."""
    def said(block):
        found = output(block, data)
        if found.state == 'asks':
            return "waits for the person's yes"
        if found.state in ('ok', 'broke') and not readable(block.ask):       # Whether and why it failed can be an answer too
            return PRIVATE
        return ("\n".join(filter(None, [found.text, *found.lines])))[:LONGEST_WORTH] or ("no figures yet" if found.state == 'waiting' else "none")

    def worth(reading):
        found = readings.value(reading, data)
        if reading == 'logins' and not logins:
            return PRIVATE
        return (found.text or ", ".join(found.lines))[:LONGEST_WORTH] or {'waiting': "no figures yet", 'failed': "no answer"}.get(found.state, "none")
    told = []
    for block in blocks:
        entry = {'title': block.title or WIDGETS.get(block.widget, block.type)}
        if block.wrong:
            entry['value'] = block.wrong
        elif block.ask:
            entry['value'] = said(block)
        elif block.type == 'button':
            entry['button'] = list(block.do)
        elif block.type == 'widget':
            entry['value'] = PRIVATE if block.widget == 'calendar' else f"the widget {block.widget}"
        elif len(block.reads) > 1:
            entry['value'] = {readings.label(r): worth(r) for r in block.reads}
        else:
            entry['value'] = worth(block.reads[0]) if block.reads else block.text
        told.append(entry)
    return told


def _command_rules(missing: str | None) -> list[str]:
    """How to show what isn't among the readings."""
    if missing != "":
        return [f"A block can't run a command here: {missing}" if missing else "Whether a block can run a command here isn't known yet. Look again in a moment."]
    up = json.dumps({'type': 'figure', 'title': "Backups", 'command': "ls /mnt/nas/Backups | wc -l", 'folders': ["/mnt/nas/Backups"], 'every': "1h", 'unit': "files"})
    return [
        "Use a reading when there is one. For anything else a figure, list or text takes a command in place of read:", f"  {up}",
        f"  command  one line for /bin/sh, at most {LONGEST_COMMAND} plain characters. It runs in a closed box with only /usr, /sys and /proc: no network,",
        "           no Docker or systemd, no home folder, and nothing to write to but /tmp. It has 10 seconds",
        f"  folders  at most {MOST_FOLDERS} it may read, as whole paths without links; leave it out when it needs none",
        "  every    from 1m to 24h; 10m when you leave it out",
        "  unit     behind the number of a figure. A figure takes the first number of the output, with a dot for decimals",
        "Nothing runs until a person said yes to exactly that command. Keep it short and easy to read, as they will judge it.",
        "“view make” tells you what to ask with: view allow <page> <mark>. What it says stays private for you unless they allow that too."]


def rules(data: dict) -> str:
    """How to describe a view on this machine, for an agent and for people."""
    there = readings.offered(data)
    numbers = [k for k in there if k in readings.NUMBERS]
    disk = f"disk {there['disk'][1][0]}" if 'disk' in there else "cpu"
    example = {'name': "My server", 'group': "Home lab", 'blocks': [
        {'type': 'figure', 'title': "Disk", 'read': disk, 'warn': 85},
        {'type': 'chart', 'title': "Network", 'read': ["down", "up"], 'range': "24h"},
        {'type': 'list', 'title': "Now", 'read': ["uptime", "updates"]},
        {'type': 'button', 'title': "News", 'do': ["page", "open", "news"]}]}
    lines = [
        f"A view is a page as JSON: a name, blocks (1 to {MOST_BLOCKS}), and if you like the name of a group in the bar. For example:",
        json.dumps(example, ensure_ascii=False), "", "Blocks, with the least columns and rows each needs:",
        "  figure  2x1  one number. read; warn: 85, or \"<20\" for below, turns it amber",
        f"  chart   3x2  one or two numbers over time. read; range: {', '.join(RANGES)}",
        f"  list    2x2  up to {MOST_READS} readings with their names (more than 4 need 3 rows), or the lines of one",
        f"  text    2x1  read, or text of your own of up to {LONGEST_TEXT} characters (longer ones need more rows; “view check” says how many)",
        "  button  2x1  do: a command as a list of words. What acts on the server asks the person first",
        f"  widget  2x2  widget: {', '.join(WIDGETS)}", "",
        f"The page has {COLUMNS} columns and {ROWS} rows. Leave “at” out and the blocks fill the page in order, or choose a place with",
        f"\"at\": [column, row, columns, rows], counted from 1. A title has at most {LONGEST_TITLE} characters. Everything is plain text.", "",
        "Readings on this machine:"]
    for kind, (about, names) in there.items():
        lines.append(f"  {kind} <{readings.KINDS[kind].thing or kind}>  {about}: {', '.join(names)}" if names else f"  {kind}  {about}")
    lines += ["", *_command_rules(data.get('no_commands')), "",
              f"A figure or chart takes only numbers: {', '.join(numbers)}.", "Try it with “view check”, then “view make”."]
    return "\n".join(lines)
