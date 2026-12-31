"""The box that approved commands run in. These really run in it, and only read what the test made."""

import os
import socket
import subprocess
import time

import pytest

import sandbox

REAL_RUN, REAL_MISSING = sandbox.run, sandbox.missing          # conftest.py puts others in their place


@pytest.fixture(scope='module')
def there():
    why = REAL_MISSING()
    if why:
        pytest.skip(why)


@pytest.fixture
def box(there, monkeypatch):
    monkeypatch.setattr(sandbox, 'run', REAL_RUN)
    return REAL_RUN


@pytest.fixture
def share(tmp_path):
    folder = tmp_path / 'share'
    folder.mkdir()
    (folder / 'a.txt').write_text("hello\n")
    here = os.getcwd()
    os.chdir(folder)              # The whole path may be too long for a socket
    try:
        server = socket.socket(socket.AF_UNIX)
        server.bind('s.sock')
    finally:
        os.chdir(here)
    server.listen()
    yield str(folder)
    server.close()


def test_no_socket_not_even_a_file_in_its_folder(box, share):
    code = f"import os, socket; os.chdir('{share}'); socket.socket(socket.AF_UNIX).connect('s.sock')"
    said = box(f'python3 -c "{code}"', [share])
    assert "not permitted" in said.error and said.code
    assert "not permitted" in box('python3 -c "import socket; socket.create_connection((\'127.0.0.1\', 22))"').error


def test_what_it_can_see(box, share, monkeypatch):
    monkeypatch.setenv("SECRET_OF_OURS", "x")
    seen = box("cat /proc/*/environ | tr '\\0' ' '").text
    assert "PATH" in seen and "SECRET" not in seen and "XDG" not in seen
    assert box("ls /home /run /var /root").text == ""
    assert set(box("ls /etc").text.split()) <= {"alternatives", "ld.so.cache", "localtime"}
    assert box("ls /proc/self/fd | wc -l").text.strip() == "4"        # In, out, error, and the one of ls itself
    assert box(f"cat {share}/a.txt; echo x > {share}/b", [share]).text == "hello\n"
    assert sorted(os.listdir(share)) == ["a.txt", "s.sock"]
    assert not box("touch /usr/x /x && echo made; mount -t tmpfs x /usr && echo made; sudo -n true && echo made").text


def test_one_limit_for_all_it_starts(box):
    hog = "for i in 1 2 3 4; do python3 -c 'x=bytearray(300<<20); import time; time.sleep(1); print(1)' & done; wait"
    assert box(hog).text.count("1") < 4
    many = "i=0; while [ $i -lt 100 ]; do sleep 1 >/dev/null 2>&1 & i=$((i+1)); done; echo all"
    assert "all" not in box(many).text
    assert int(box("head -c 99000000 /dev/zero > /tmp/x; stat -c %s /tmp/x").text) <= sandbox.ROOM


def test_too_much_and_too_long(box, monkeypatch):
    began = time.monotonic()
    assert len(box("yes").text) == sandbox.MOST_OUTPUT and time.monotonic() - began < 5
    monkeypatch.setattr(sandbox, 'LONGEST_S', 1)
    for busy in ("sleep 61.7 & sleep 61.7", "exec >/dev/null 2>&1; sleep 61.7"):
        with pytest.raises(sandbox.TooLong):
            box(busy)
    time.sleep(0.3)
    assert subprocess.run(['pgrep', '-xf', 'sleep 61.7'], capture_output=True).stdout == b""


def test_ordinary_things_work(box):
    assert box("uptime -p").text.startswith("up")
    assert box("printf '1\\n2\\n' | awk '{n += $1} END {print n}'").text == "3\n"
    assert box("echo x; exit 3") == sandbox.Said("x\n", "", 3)


def test_what_not_even_a_kill_ends(monkeypatch):
    """A program that waits for a drive that is gone."""
    class Stuck:
        returncode = None

        def __init__(self, *_args, **_kinds):
            self.stdout, self.stderr = (os.fdopen(os.dup(end), 'rb') for end in (pipe[0], pipe[0]))
            self.killed = False

        def poll(self):
            return None

        def kill(self):
            self.killed = True

        def wait(self, timeout=None):
            raise subprocess.TimeoutExpired("x", timeout)
    pipe = os.pipe()
    monkeypatch.setattr(sandbox, 'LONGEST_S', 0.2)
    monkeypatch.setattr(sandbox.subprocess, 'Popen', Stuck)
    monkeypatch.setattr(sandbox.platform, 'machine', lambda: 'x86_64')
    with pytest.raises(sandbox.TooLong) as e:
        REAL_RUN("ls /mnt/nas", ["/mnt/nas"])
    assert e.value.left.killed


def test_what_is_missing(monkeypatch):
    assert sandbox.socket_filter('riscv64') is None
    assert len(sandbox.socket_filter('x86_64')) == 13 * 8 and len(sandbox.socket_filter('aarch64')) == 11 * 8
    monkeypatch.setattr(sandbox.platform, 'machine', lambda: 'riscv64')
    assert "processor" in REAL_MISSING()
    with pytest.raises(sandbox.NoBox):
        REAL_RUN("true")
    monkeypatch.setattr(sandbox.platform, 'machine', lambda: 'x86_64')
    monkeypatch.setattr(sandbox.shutil, 'which', lambda name: None)
    assert "apt install bubblewrap" in REAL_MISSING()
    monkeypatch.setattr(sandbox.shutil, 'which', lambda name: name)
    monkeypatch.setattr(sandbox.subprocess, 'run', lambda command, **_: subprocess.CompletedProcess(command, 1))
    assert "memory" in REAL_MISSING()
