"""
What this machine's own programs know: services, temperature sensors, drives and logins.

Everything is asked with fixed arguments and never through a shell. A name goes along only when it was found on this machine.
"""

import json
import re
import subprocess

import permissions

from .network import ON_DEMAND

COLDEST = -50        # Degrees; a sensor that says less isn't connected
LOGINS = 8


ASK_DRIVE = ('-H', '-A', '-j')


class Failed(Exception):
    """A program that isn't there, may not run, or takes too long."""


def run(command: list[str], timeout: float = 10, strict: bool = True) -> str:
    """What a program says. strict: one that ends with an error has failed."""
    try:
        done = subprocess.run(command, capture_output=True, text=True, errors='replace', timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as e:
        raise Failed(f"{command[0]}: {type(e).__name__}") from e
    if strict and done.returncode:
        raise Failed(f"{command[0]}: {done.returncode}")
    return done.stdout


def _parsed(text: str) -> dict:
    try:
        found = json.loads(text)
    except ValueError as e:
        raise Failed("no JSON") from e
    return found if isinstance(found, dict) else {}


def _units(text: str) -> list[str]:
    """The services in a list of systemctl, without templates."""
    names = [line.split()[0] for line in text.splitlines() if line.strip()]
    return [n.removesuffix('.service') for n in names if n.endswith('.service') and not n.endswith('@.service')]


def services() -> list[str]:
    """Those that run or failed, and those that start with the machine."""
    listed = run(['systemctl', 'list-units', '--type=service', '--state=active,failed', '--plain', '--no-legend'])
    enabled = run(['systemctl', 'list-unit-files', '--type=service', '--state=enabled', '--plain', '--no-legend'])
    return sorted({*_units(listed), *_units(enabled)})


def known_service(name: str) -> bool:
    """Whether systemd knows it, running or not."""
    return bool(re.fullmatch(r"[\w@.:\\][\w@.:\\-]*", name)) and \
        run(['systemctl', 'show', '--property=LoadState', '--value', '--', name], strict=False).strip() in ('loaded', 'masked')


def service(name: str) -> str:
    """What systemd says: active, inactive, failed. One that waits for its socket counts as active."""
    state = run(['systemctl', 'is-active', name], strict=False).strip()
    if state == 'inactive' and name in ON_DEMAND:
        state = run(['systemctl', 'is-active', ON_DEMAND[name]], strict=False).strip().replace('failed', 'inactive')
    if not state:
        raise Failed("systemctl")
    return state


def failed_services() -> list[str]:
    """By name."""
    return _units(run(['systemctl', 'list-units', '--type=service', '--failed', '--plain', '--no-legend']))


def sensors() -> dict[str, float]:
    """Degrees Celsius by chip and sensor: "coretemp-isa-0000 Core 0"."""
    found = {}
    for chip, parts in _parsed(run(['sensors', '-j'])).items():
        for name, values in parts.items() if isinstance(parts, dict) else ():
            for key, degrees in values.items() if isinstance(values, dict) else ():
                if key.startswith('temp') and key.endswith('_input') and isinstance(degrees, int | float) and degrees > COLDEST:
                    found[f"{chip} {name}"] = float(degrees)
    return found


def disks() -> list[str]:
    """The disks in this machine."""
    listed = _parsed(run(['lsblk', '-d', '-J', '-o', 'NAME,TYPE'])).get('blockdevices') or []
    return sorted(d['name'] for d in listed if d.get('type') == 'disk')


def drives() -> list[str]:
    """The ones it may ask how they are."""
    found = [name for name in disks() if permissions.allowed(['smartctl', *ASK_DRIVE, f'/dev/{name}'])]
    if not found:
        raise Failed("smartctl")
    return found


def drive(name: str) -> tuple[bool, int | None]:
    """Whether a drive calls itself healthy, and how much of it is worn, if it says so."""
    # It ends with an error for the smallest remark, so only its answer counts
    found = _parsed(run(['sudo', '-n', 'smartctl', *ASK_DRIVE, f'/dev/{name}'], strict=False))
    passed = (found.get('smart_status') or {}).get('passed')
    if passed is None:
        raise Failed("smartctl")
    return bool(passed), (found.get('nvme_smart_health_information_log') or {}).get('percentage_used')


def logins() -> list[str]:
    """The last ones, newest first."""
    lines = run(['last', '-w', '-n', str(LOGINS)]).splitlines()
    return [line.rstrip() for line in lines if line.strip() and not line.startswith('wtmp')]
