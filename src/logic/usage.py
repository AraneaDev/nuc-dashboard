"""
How much of their limits the AI agents have used, as their own programs report it. Asking costs no tokens.

Each program says it differently: Claude in a sentence, Codex over its app server, Antigravity as JSON. All three give
percentages, not tokens. Tokens spent come from Codex's own total and from the conversations Claude keeps on this machine.
"""

import glob
import json
import logging
import os
import re
import subprocess
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import agents

logger = logging.getLogger(__name__)

EVERY = 600            # Seconds between two rounds
PATIENCE = 45          # Seconds a program gets
WEEK = 7 * 86400
LOW, NEARLY_OUT = 20, 5     # Percent left
CLAUDE_FILES = os.path.expanduser("~/.claude/projects/**/*.jsonl")


@dataclass(frozen=True)
class Limit:
    """How much is left until a moment."""

    name: str                       # "Week"
    left: float                     # Percent
    resets: float | None = None     # Unix time


@dataclass(frozen=True)
class Usage:
    """One agent: what is left of its limits, and what it used."""

    id: str
    name: str
    limits: list[Limit] = field(default_factory=list)
    tokens: int | None = None
    tokens_about: str = ""          # Which tokens those are
    at: float = 0                   # When the program last answered
    failed: bool = False            # It didn't answer the last time


# ============================================================================
# Reading what the programs say
# ============================================================================

def claude_time(text: str, now: float) -> float | None:
    """ "Dec 29, 7pm (Europe/Amsterdam)" or "3:30am (…)": the first such moment that is still to come."""
    found = re.match(r"(?:([A-Z][a-z]{2}) (\d{1,2})(?:,| at)? )?(\d{1,2})(?::(\d{2}))?\s?([ap]m)(?: \(([^)]+)\))?", text.strip())
    if not found:
        return None
    month, day, hour, minute, half, zone = found.groups()
    try:
        zone = ZoneInfo(zone) if zone else None
    except (ZoneInfoNotFoundError, ValueError):
        zone = None
    here = datetime.fromtimestamp(now, zone)
    clock = {'hour': int(hour) % 12 + (12 if half == 'pm' else 0), 'minute': int(minute or 0), 'second': 0, 'microsecond': 0}
    try:
        if not month:
            at = here.replace(**clock)
            return (at if at.timestamp() > now else at + timedelta(days=1)).timestamp()
        at = here.replace(month=datetime.strptime(month, "%b").month, day=int(day), **clock)
        # A moment that just passed isn't next year's
        return (at if at.timestamp() > now - 86400 else at.replace(year=at.year + 1)).timestamp()
    except ValueError:
        return None


def read_claude(text: str, now: float) -> list[Limit]:
    """The limits in what Claude's /usage prints."""
    limits = []
    for line in text.splitlines():
        found = re.match(r"\s*Current (session|week)(?: \(([^)]*)\))?: (\d+(?:\.\d+)?)% used(.*)", line)
        if not found:
            continue
        span, model, used, rest = found.groups()
        name = "5 hours" if span == 'session' else "Week"
        if model and model != "all models":
            name += f", {model}"
        when = re.search(r"resets (.+)", rest)
        limits.append(Limit(name, 100 - float(used), claude_time(when[1], now) if when else None))
    return limits


def window_name(minutes: float | None) -> str:
    """How long a limit counts, in words."""
    if not minutes:
        return "Limit"
    if minutes == 10080:
        return "Week"
    if minutes >= 1440:
        return f"{minutes / 1440:.0f} days"
    return f"{minutes / 60:.0f} hours"


def read_codex(limits: dict, spent: dict) -> tuple[list[Limit], int | None]:
    """The limits, and the tokens of all time."""
    limits = limits.get('rateLimits') or {}
    found = [Limit(window_name(w.get('windowDurationMins')), 100 - w['usedPercent'], w.get('resetsAt'))
             for w in (limits.get('primary'), limits.get('secondary')) if w and w.get('usedPercent') is not None]
    return found, (spent.get('summary') or {}).get('lifetimeTokens')


def read_antigravity(answer: dict) -> list[Limit]:
    """The limits of each group of models."""
    limits = []
    for group in ((answer.get('command') or {}).get('data') or {}).get('groups') or []:
        short = str(group.get('name') or "").removesuffix(" Models").removesuffix(" models").replace(" and ", ", ")
        for bucket in group.get('buckets') or []:
            if bucket.get('remaining_fraction') is None:
                continue
            span = {'weekly': "Week", '5h': "5 hours"}.get(bucket.get('window'), str(bucket.get('window')))
            at = bucket.get('reset_time')
            limits.append(Limit(f"{span}, {short}" if short else span, 100 * bucket['remaining_fraction'],
                                datetime.fromisoformat(at).timestamp() if at else None))
    return limits


class ClaudeTokens:
    """Counts the tokens in the conversations Claude keeps on this machine."""

    def __init__(self, pattern: str = CLAUDE_FILES):
        self._pattern = pattern
        self._files: dict = {}      # Path -> (size and time, {answer: (when, new, read again)})

    @staticmethod
    def _read(path: str) -> dict:
        answers = {}
        with open(path, 'rb') as f:
            for line in f:
                if b'"usage"' not in line or b'"assistant"' not in line:
                    continue
                try:
                    entry = json.loads(line)
                    if entry.get('type') != 'assistant':
                        continue
                    message, at = entry['message'], datetime.fromisoformat(entry['timestamp']).timestamp()
                    used = message['usage']
                    # One answer takes several lines, each with the count so far
                    answers[message.get('id'), entry.get('requestId')] = (
                        at, sum(used.get(k) or 0 for k in ('input_tokens', 'cache_creation_input_tokens', 'output_tokens')),
                        used.get('cache_read_input_tokens') or 0)
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
        return answers

    def since(self, start: float) -> tuple[int, int]:
        """New tokens, and tokens read again from the cache."""
        kept, answers = {}, {}
        for path in glob.glob(self._pattern, recursive=True):
            try:
                stat = os.stat(path)
                if stat.st_mtime < start:
                    continue
                mark, before = (stat.st_size, stat.st_mtime), self._files.get(path)
                kept[path] = before if before and before[0] == mark else (mark, self._read(path))
            except OSError:
                continue
            answers.update(kept[path][1])      # A resumed conversation repeats answers from the one before
        self._files = kept
        counted = [(new, again) for at, new, again in answers.values() if at >= start]
        return sum(n for n, _ in counted), sum(a for _, a in counted)


# ============================================================================
# Asking the programs
# ============================================================================

def _run(command: list[str], env: dict) -> str:
    os.makedirs(agents.WORK, exist_ok=True)
    done = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                          timeout=PATIENCE, cwd=agents.WORK, env=env)
    return done.stdout


def ask_claude(agent) -> dict:
    """Its limits."""
    # Saves no conversation, and starts nothing from the owner's own settings
    out = _run([agent.path, '-p', '/usage', '--output-format', 'json', '--no-session-persistence', '--restricted', '--tools', '',
                '--strict-mcp-config', '--setting-sources', ''], agents.environment())
    return {'limits': read_claude(str(json.loads(out).get('result') or ""), time.time())}


def ask_codex(agent) -> dict:
    """Its limits and tokens, over the protocol its own editors use."""
    env = agents.environment()
    env['PATH'] = f"{os.path.dirname(agent.path)}:{env['PATH']}"
    os.makedirs(agents.WORK, exist_ok=True)
    server = subprocess.Popen([agent.path, 'app-server'], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, text=True, cwd=agents.WORK, env=env)
    watchdog = threading.Timer(PATIENCE, server.kill)
    watchdog.start()
    answers = {}
    try:
        for message in ({'id': 1, 'method': 'initialize', 'params': {'clientInfo': {'name': 'dashboard', 'version': '1'}}},
                        {'method': 'initialized'}, {'id': 2, 'method': 'account/rateLimits/read'},
                        {'id': 3, 'method': 'account/usage/read'}):
            server.stdin.write(json.dumps(message) + "\n")
        server.stdin.flush()
        for line in server.stdout:
            answer = json.loads(line)
            if 'method' not in answer:
                answers[answer.get('id')] = answer.get('result') or {}
            if {2, 3} <= answers.keys():
                break
    finally:
        watchdog.cancel()
        server.kill()
        server.communicate()
    limits, tokens = read_codex(answers.get(2) or {}, answers.get(3) or {})
    return {'limits': limits, 'tokens': tokens, 'tokens_about': "in total"}


def ask_antigravity(agent) -> dict:
    """Its limits."""
    # In the chat's sandbox: outside it the program looks for its login in the desktop's keyring
    command = agents.box(["/opt/agy", 'usage', '--output-format', 'json'], f"{agents.HOME}/.gemini",
                         over=[(agent.path, "/opt/agy")], door=False)
    return {'limits': read_antigravity(json.loads(_run(command, agents.environment())))}


ASK = {'claude': ask_claude, 'codex': ask_codex, 'agy': ask_antigravity}


class UsageMonitor:
    """Asks all agents in turn, and says when a limit runs low."""

    def __init__(self, found=None, ask=None, tokens=None):
        self._found = found or agents.installed
        self._ask = ask or ASK
        self._tokens = tokens or ClaudeTokens()
        self._known: dict[str, Usage] = {}
        self._level: dict = {}          # (agent, limit) -> 0, 1 low, 2 nearly out
        self.asked = False
        self._due = 0.0

    @property
    def due(self) -> bool:
        """Time for another round."""
        return time.monotonic() >= self._due

    def snapshot(self) -> list[dict] | None:
        """None until the first round is over."""
        return [asdict(u) for u in list(self._known.values())] if self.asked else None

    def refresh(self) -> list[str]:
        """One round. Returns what is worth a message."""
        self._due = time.monotonic() + EVERY
        messages, known = [], {}
        for agent in self._found():
            try:
                found = self._ask[agent.id](agent)
                if not found['limits']:
                    raise ValueError("no limits in the answer")
                if agent.id == 'claude':
                    found |= self._count_claude(found['limits'])
                usage = Usage(agent.id, agent.name, at=time.time(), **found)
                messages += self._news(usage)
            except Exception as e:      # A program that changed its answer must not stop the others
                logger.warning("No usage from %s: %s", agent.name, type(e).__name__)
                before = self._known.get(agent.id) or Usage(agent.id, agent.name)
                usage = Usage(**{**before.__dict__, 'failed': True})
            known[agent.id] = usage
        self._known, self.asked = known, True
        return messages

    def _count_claude(self, limits: list[Limit]) -> dict:
        week = next((limit.resets for limit in limits if limit.name == "Week" and limit.resets), None)
        new, _again = self._tokens.since((week or time.time()) - WEEK)
        return {'tokens': new, 'tokens_about': "this week, here" if week else "in 7 days, here"}

    def _news(self, usage: Usage) -> list[str]:
        """Only a limit that drops while we watch: not one that was already low when the dashboard started."""
        messages = []
        for limit in usage.limits:
            level = (limit.left < LOW) + (limit.left < NEARLY_OUT)
            if level > self._level.get((usage.id, limit.name), 2):
                messages.append(f"{usage.name} has {percent_text(limit.left)} left ({limit.name[0].lower()}{limit.name[1:]})")
            self._level[usage.id, limit.name] = level
        return messages


def percent_text(left: float) -> str:
    """Never "0%" while something is left, nor "100%" once something is used."""
    if 0 < left < 1:
        return "less than 1%"
    return f"{99 if 99 <= left < 100 else round(max(0.0, left))}%"
