"""Every figure by its name: what it is worth in a snapshot, and what is offered on this machine."""

import json
import threading
import time

import pytest

from logic import probes
from logic.probes import run as real_run
from readings import KINDS, NUMBERS, Probes, Value, charted, label, live, offered, problem, split, value, wanted
from views import read

from .app import snapshot


@pytest.mark.parametrize("reading, number, text", [
    ("cpu", 23, "23%"), ("ram", 44, "44%"), ("temp", 52, "52°"), ("disk /", 61, "61%"), ("disk-free /", 3.9e11, "390 GB"),
    ("updates", 3, "3"), ("price bitcoin", 81234, "€81,234"), ("container-memory redis", 2e8, "200 MB"), ("container-cpu redis", 1.2, "1.2%"),
    ("down", 2.4e6, "2.4 MB/s"), ("up", 3.1e5, "310 KB/s"), ("load", 1.5, "1.50"), ("ping", 12.4, "12 ms")])
def test_numbers(reading, number, text):
    assert value(reading, snapshot(load_avg=(1.5, 1, 1), ping_latency=12.4)) == Value(number, text)
    assert split(reading)[0] in NUMBERS


def test_lines_and_words():
    data = snapshot(sites=[{'name': "Blog", 'up': False, 'ms': 0}, {'name': "New", 'up': None, 'ms': 0}], ping=False,
                    usage=[{'id': 'claude', 'name': "Claude", 'limits': [{'name': "5 h", 'left': 80.0}, {'name': "Week", 'left': 31.5}]}])
    assert value("containers", data).lines[0] == "paperless: stopped"            # Stopped ones first, as on their page
    assert value("container redis", data).text == "running" and value("container paperless", data) == Value(text="stopped", tone='fault')
    assert value("processes", data).lines[0] == "postgres: 9%"
    assert value("site Blog", data) == Value(text="down", tone='fault') and value("site New", data).state == 'waiting'
    assert value("usage claude", data) == Value(31.5, "32% left")                # The limit that is reached first
    assert value("ping", data) == Value(text="no connection", tone='fault')
    assert value("uptime", data).text == "10 days, 10 h" and value("public-ip", data).text == "203.0.113.7"


def test_what_went_or_never_was():
    assert value("container gone", snapshot()) == Value(state='gone', text="There is no container “gone” now")
    for reading in ("cpu", "container redis", "disk /", "price bitcoin", "containers", "updates"):
        assert value(reading, {}).state == 'waiting', reading
    assert value("nonsense", snapshot()).state == 'gone'
    assert value("public-ip", snapshot(public_ip="N/A")).state == 'waiting'
    assert problem("disk /", snapshot()) is None
    for wrong in ("disk /etc", "disk", "cpu now", "price dogecoin", "rm -rf /", "", 3, None, "container " + "x" * 500, "CPU", " cpu"):
        said = problem(wrong, snapshot())
        assert said and len(said) < 600, wrong
    assert "bitcoin" in problem("price dogecoin", snapshot())            # It says what there is


def test_what_is_offered_works():
    data = snapshot()
    there = offered(data)
    assert there['disk'][1] == ['/'] and there['cpu'][1] == [] and 'site' not in there         # No websites here
    for kind, (about, names) in there.items():
        assert about
        for reading in [f"{kind} {n}" for n in names] or [kind]:
            assert problem(reading, data) is None and value(reading, data).state != 'gone' and label(reading), reading


def test_one_that_stumbles_over_a_snapshot_has_failed():
    assert value("ram", snapshot(ram=3)).state == 'failed'
    assert all(kind.about for kind in KINDS.values())


# -- the ones that need a program -------------------------------------------------------------
SENSORS = json.dumps({"coretemp-isa-0000": {"Adapter": "ISA adapter", "Core 0": {"temp2_input": 55.0, "temp2_max": 100.0}},
                      "acpitz-acpi-0": {"Adapter": "ACPI interface", "temp1": {"temp1_input": -263.2}},
                      "fan-isa-1": {"Adapter": "ISA adapter", "fan1": {"fan1_input": 900.0}}})
DRIVES = json.dumps({'blockdevices': [{'name': "loop0", 'type': "loop"}, {'name': "nvme0n1", 'type': "disk"}]})


class Machine:
    """Answers as the programs do, and remembers what was asked."""

    def __init__(self):
        self.asked, self.passed, self.missing = [], True, set()

    def __call__(self, command, timeout=10, strict=True):
        self.asked.append(command)
        words = command[2:] if command[:2] == ['sudo', '-n'] else command
        if words[0] in self.missing or command[0] in self.missing:
            raise probes.Failed(words[0])
        if words[0] == 'sensors':
            return SENSORS
        if words[0] == 'lsblk':
            return DRIVES
        if words[0] == 'smartctl':
            return json.dumps({'smart_status': {'passed': self.passed}, 'nvme_smart_health_information_log': {'percentage_used': 60}})
        if words[0] == 'last':
            return "ada      pts/0        192.0.2.7     Thu Dec 31 12:00   still logged in\n\nwtmp begins Mon Dec  1 00:00:00 2026\n"
        if words[:2] == ['systemctl', 'is-active']:
            return {'ssh': "active\n", 'db': "failed\n"}.get(words[2], "inactive\n")
        if '--failed' in words:
            return "db.service loaded failed failed Example database\n"
        return "ssh.service loaded active running Secure shell\ndb.service loaded failed failed Database\n" if words[1] == 'list-units' \
            else "ssh.service enabled enabled\nbackup.service enabled enabled\ngetty@.service enabled enabled\n" if words[1] == 'list-unit-files' else ""


@pytest.fixture
def machine(monkeypatch):
    machine = Machine()
    monkeypatch.setattr(probes, 'run', machine)
    monkeypatch.setattr('permissions.where', lambda name: f"/usr/sbin/{name}")         # Also on a machine that has none of them
    monkeypatch.setattr('permissions._ask_sudo', lambda: "" if 'sudo' in machine.missing else "    (ALL) NOPASSWD: ALL\n")
    return machine


def wait_for(done):
    for _ in range(300):
        if done():
            return
        time.sleep(0.01)
    raise AssertionError("It never came")


def asked(wanted, **more):
    found = Probes(**more)
    found.refresh(set())
    wait_for(lambda: found.there)
    def all_there():
        found.refresh(set(wanted))          # Six at a time, so it takes a few turns, as in the worker
        return all(v.state != 'waiting' for v in found.snapshot().values()) and len(found.snapshot()) == len(wanted)
    wait_for(all_there)
    return snapshot(readings=found.snapshot(), readable=found.there)


def test_services_sensors_and_drives(machine):
    wanted = ["service ssh", "service db", "service backup", "failed-services", "sensor coretemp-isa-0000 Core 0", "drive nvme0n1", "logins"]
    data = asked(wanted)
    assert [value(r, data) for r in wanted[:3]] == [Value(text="running"), Value(text="failed", tone='fault'), Value(text="stopped", tone='fault')]
    assert value("failed-services", data) == Value(lines=("db",), tone='fault')
    assert value("sensor coretemp-isa-0000 Core 0", data) == Value(55.0, "55°")
    assert value("drive nvme0n1", data) == Value(text="healthy, 60% worn")
    assert value("logins", data).lines == ("ada      pts/0        192.0.2.7     Thu Dec 31 12:00   still logged in",)
    assert ['sudo', '-n', 'smartctl', '-H', '-A', '-j', '/dev/nvme0n1'] in machine.asked
    there = offered(data)
    assert there['service'][1] == ['backup', 'db', 'ssh'] and there['sensor'][1] == ["coretemp-isa-0000 Core 0"]
    assert there['drive'][1] == ['nvme0n1'] and problem("logins", data) is None and problem("logins ada", data)


def test_something_allowed_later_is_found(machine):
    machine.missing = {'sudo'}
    found = Probes(now=lambda: clock[0])
    clock = [0.0]
    for at in range(0, 2000, 100):
        clock[0] = at
        found.refresh(set())
        time.sleep(0.005)
    wait_for(lambda: found.there is not None and not found._began)
    assert 'drive' not in found.there and 'drive' not in found._kinds
    machine.missing = set()
    found.look_again()
    found.refresh(set())
    wait_for(lambda: 'drive' in found.there)


def test_a_drive_that_fails(machine):
    machine.passed = False
    assert value("drive nvme0n1", asked(["drive nvme0n1"])) == Value(text="failing, 60% worn", tone='fault')


def test_only_names_that_are_there_reach_a_program(machine):
    found = Probes()
    found.refresh(set())
    wait_for(lambda: found.there)
    before = len(machine.asked)
    wrong = {"service x; reboot", "service --help", "drive ../sda", "sensor x", "drive", "logins now", "nonsense", "cpu"}
    found.refresh(wrong)
    time.sleep(0.05)
    assert len(machine.asked) == before and found.snapshot() == {}


def test_what_this_machine_cant_do_is_not_offered(machine):
    machine.missing = {'sudo', 'last', 'sensors'}
    there = offered(asked([]))
    assert 'service' in there and not {'drive', 'logins', 'sensor'} & there.keys()
    assert 'service' not in offered(snapshot())                 # Not looked yet
    assert value("service ssh", snapshot()).state == 'waiting'


def test_one_that_hangs_holds_up_nobody(monkeypatch):
    stuck, asked = threading.Event(), []

    def slow(name):
        asked.append(name)
        if name == 'nas':
            stuck.wait(20)
        return "active"
    monkeypatch.setattr(probes, 'service', slow)
    clock = [100.0]
    found = Probes(now=lambda: clock[0], there={'service': ['nas', 'ssh']})
    wanted = {"service nas", "service ssh"}
    found.refresh(wanted)
    wait_for(lambda: found.snapshot()["service ssh"].state == 'ok')
    assert found.snapshot()["service ssh"].text == "running" and found.snapshot()["service nas"].state == 'waiting'
    clock[0] += 11
    assert found.snapshot()["service nas"].state == 'failed'
    clock[0] += 60
    found.refresh(wanted)
    wait_for(lambda: asked.count('ssh') == 2)
    assert asked.count('nas') == 1                       # Not again while the old one hangs
    stuck.set()
    found.refresh(set())
    assert found.snapshot() == {}                        # Nobody wants them any more


def test_a_program_that_fails(monkeypatch):
    def broken(_name):
        raise probes.Failed("no bus")
    monkeypatch.setattr(probes, 'service', broken)
    found = Probes(there={'service': ['ssh']})
    found.refresh({"service ssh"})
    wait_for(lambda: found.snapshot()["service ssh"].state == 'failed')


def test_running_a_real_program():
    assert real_run(['echo', 'hello']) == "hello\n"
    for wrong in (['false'], ['no-such-program'], ['sleep', '5']):
        with pytest.raises(probes.Failed):
            real_run(wrong, timeout=0.2)
    assert real_run(['false'], strict=False) == ""


def test_what_the_blocks_of_a_page_need():
    blocks = read(json.dumps([{"type": "chart", "read": ["cpu", "ram"], "at": [1, 1, 3, 2]}, {"type": "text", "read": "service ssh", "at": [4, 1, 2, 1]},
                              {"type": "chart", "read": "sensor a b", "at": [1, 3, 3, 2]}, {"type": "figure", "read": "load", "at": [4, 2, 2, 1]},
                              {"type": "chart", "read": "ping", "at": [4, 3, 3, 2]}]))
    assert wanted(blocks) == {"service ssh", "sensor a b"}
    assert charted(blocks) == {"ping", "sensor a b"}                # The processor has a history already
    assert live("cpu", snapshot())[-1] is not None and live("ping", snapshot()) == []
    assert live("ping", snapshot(reading_history={'ping': [None, 12.0]})) == [None, 12.0]


def test_a_service_that_stops_stays_known(machine, monkeypatch):
    """It isn't enabled, so once it stops systemd no longer lists it."""
    clock = [100.0]
    found = Probes(now=lambda: clock[0])
    real = machine.__call__

    def run(command, *a, **k):
        if command[:2] == ['systemctl', 'show']:
            return "loaded\n" if command[-1] == 'db' else "not-found\n"
        text = real(command, *a, **k)
        return text if clock[0] < 1000 or 'list-units' not in command else "ssh.service loaded active running Secure shell\n"
    monkeypatch.setattr(probes, 'run', run)
    wanted = {"service db", "service gone", "service --help"}
    found.refresh(wanted)
    wait_for(lambda: found.there)
    clock[0] += 4000
    before = found.there
    found.refresh(wanted)
    wait_for(lambda: found.there is not before)
    assert 'db' in found.there['service'] and 'gone' not in found.there['service'] and '--help' not in found.there['service']


def test_what_fails_at_the_start_is_tried_again(machine):
    machine.missing = {'systemctl', 'sudo'}
    clock = [100.0]
    found = Probes(now=lambda: clock[0])

    def look():
        before = found.there
        found.refresh(set())
        wait_for(lambda: found.there is not before and '' not in found._began)
        clock[0] += 61
    look()
    assert 'service' not in found.there
    machine.missing = {'sudo'}
    look()
    assert 'service' in found.there
    look()
    machine.asked.clear()
    clock[0] += 3600
    look()
    assert not any(c[0] == 'sudo' for c in machine.asked) and machine.asked       # Refused often enough
