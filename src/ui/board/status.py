"""
Turns a DataWorker snapshot into plain-language findings for the board.
"""

from dataclasses import dataclass

from pagebook import BUILT_IN

from .wording import context_line, max_temp, real_disks

# The built-in pages by their number in the pager; PageBook knows the order people chose
PAGES = [p.name for p in BUILT_IN]
HOME, REMOTE, SYSTEM, CONTAINERS, NETWORK, MARKETS, NEWS, LOGS, AI, CALENDAR, CONTROLS = range(len(PAGES))

SERVICE_NAMES = {'apache2': "Apache", 'docker': "Docker", 'ssh': "SSH", 'database': "The database"}


@dataclass
class Finding:
    """One thing that needs attention."""

    tone: str      # 'warn' or 'fault'
    text: str      # Sentence shown as the Home headline
    page: int      # Where to go to deal with it


def assess(data: dict, thresholds: dict | None = None) -> list[Finding]:
    """Everything that needs attention, most severe first."""
    t = thresholds or {}
    cpu_limit = t.get('cpu_threshold', 90)
    ram_limit = t.get('ram_threshold', 95)
    temp_limit = t.get('temp_threshold', 85)
    findings: list[Finding] = []

    if data.get('ping') is False:
        findings.append(Finding('fault', "The internet is unreachable", NETWORK))

    for key, up in (data.get('services') or {}).items():
        if not up:
            findings.append(Finding('fault', f"{SERVICE_NAMES.get(key, key)} is not running", LOGS))

    for disk in real_disks(data.get('disk_detailed')):
        if disk['mountpoint'] != '/':
            continue  # Attention judges those by the room they have left, and people can mute them there
        pct = disk.get('percent', 0)
        if pct >= 90:
            findings.append(Finding('fault', f"{disk['name']} is {pct:.0f}% full", SYSTEM))
        elif pct >= 80:
            findings.append(Finding('warn', f"{disk['name']} is {pct:.0f}% full", SYSTEM))

    temp = max_temp(data.get('temp'))
    if temp >= temp_limit:
        findings.append(Finding('fault', f"The processor is running hot at {temp:.0f} °C", SYSTEM))

    cpu = data.get('cpu') or 0
    if cpu >= cpu_limit:
        findings.append(Finding('warn', f"The processor is {cpu:.0f}% busy", SYSTEM))

    ram = (data.get('ram') or {}).get('percent') or 0
    if ram >= ram_limit:
        findings.append(Finding('warn', f"Memory is {ram:.0f}% used", SYSTEM))

    # What the assistant noticed itself, such as a container that crashed
    remark = data.get('remark') or {}
    if remark.get('tone') == 'fault' and all(f.text != remark['text'] for f in findings):
        page = next((i for i, p in enumerate(BUILT_IN) if p.id == remark['page']), SYSTEM)
        findings.append(Finding('fault', remark['text'], page))

    findings.sort(key=lambda f: 0 if f.tone == 'fault' else 1)
    return findings


def verdict(findings: list[Finding], data: dict) -> tuple[str, str | None, str]:
    """The headline on the server, its tone (None when all is well) and the line under it. Without anything wrong it is
    what the dashboard points out by itself, if that is something."""
    more, remark = len(findings) - 1, data.get('remark')
    if remark and not findings:
        return remark['text'], remark['tone'] or None, remark['why']
    under = f"{more} more thing{'s' if more > 1 else ''} to look at" if more > 0 else context_line(data)
    if remark and remark['why'] and remark['text'] == findings[0].text:
        under = remark['why']       # What an agent found out about it
    return (findings[0].text, findings[0].tone, under) if findings else ("Everything is running normally", None, under)


def worst_tone(findings: list[Finding]) -> str:
    """The tone of the lot; 'rise' when all is well."""
    if any(f.tone == 'fault' for f in findings):
        return 'fault'
    if findings:
        return 'warn'
    return 'rise'
