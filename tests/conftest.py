"""What every test gets: a screen that isn't there, the bundled fonts, and settings of its own."""
import json
import os
import shutil
import time

import pytest

# Tests draw off-screen, so they run over SSH and never open windows on the kiosk
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from config import ConfigManager


def no_program(command, *_args, **_more):
    """In place of probes.run."""
    from logic import probes
    raise probes.Failed(command[0])


def no_box(*_args):
    """In place of sandbox.run."""
    from sandbox import NoBox
    raise NoBox("Not in tests.")


@pytest.fixture(scope='session', autouse=True)
def fonts(qapp):
    """Sizes and wrapping depend on them, so every test sees what the dashboard shows."""
    from main import load_fonts
    load_fonts()


@pytest.fixture(autouse=True)
def reset_config(tmp_path, monkeypatch):
    """Every test starts on a copy of tests/config.json. The real one holds what people chose on the screen."""
    copy = tmp_path / 'config.json'
    shutil.copy(os.path.join(os.path.dirname(__file__), 'config.json'), copy)
    monkeypatch.setattr(ConfigManager.__new__, '__defaults__', (str(copy),))
    ConfigManager.reset_instance()
    monkeypatch.setenv('NUCDASH_SOCKET', str(tmp_path / 'control.sock'))   # Never the running dashboard's
    import agents
    monkeypatch.setattr(agents, 'installed', list)      # Nor the real agents
    monkeypatch.setattr(agents, 'which', lambda _name: None)
    monkeypatch.setattr(agents, 'sandbox_works', lambda: False)
    import speaker  # Nor the speaker
    monkeypatch.setattr(speaker, 'Player', lambda *_: (_ for _ in ()).throw(ImportError("no sound in tests")))
    monkeypatch.setattr(speaker, 'SPEAKER_FILE', str(tmp_path / 'speaker.json'))
    import music  # Nor an index of somebody's music
    monkeypatch.setattr(music, 'INDEX', str(tmp_path / 'music.db'))
    monkeypatch.setattr(music, 'COVERS', str(tmp_path / 'covers'))
    import voices  # Nor a voice that was downloaded
    monkeypatch.setattr(voices, 'FOLDER', str(tmp_path / 'voice'))
    import hearing
    monkeypatch.setattr(hearing, 'FOLDER', str(tmp_path / 'hearing'))
    import away  # Nor the firewall, the tunnel or the keys of this machine
    monkeypatch.setattr(away.Away.__init__, '__defaults__', (str(tmp_path / 'away.json'), lambda command, text=None: "", time.time, lambda: "192.168.1.50"))
    from logic import probes  # Nor what is on this machine
    monkeypatch.setattr(probes, 'run', no_program)
    import approved  # Nor what a person approved here
    monkeypatch.setattr(approved, 'FILE', str(tmp_path / 'approved.json'))
    import orders  # Nor what they went off for
    monkeypatch.setattr(orders, 'FILE', str(tmp_path / 'orders.json'))
    monkeypatch.setattr('logic.system.HWMON', '/nowhere')     # Tests bring sensors of their own
    monkeypatch.setattr('attention.SETTLE_S', 0)        # A container that stops counts at once
    import folders  # Nor walk through its disks
    monkeypatch.setattr(folders, 'run', lambda command: (_ for _ in ()).throw(FileNotFoundError(command[0])))
    import permissions  # Nor ask sudo, or change what it allows
    full = permissions.State(everything=True)
    monkeypatch.setattr(permissions, '_ask_sudo', lambda: "    (ALL : ALL) NOPASSWD: ALL\n")
    monkeypatch.setattr(permissions, 'look', lambda *_, **_more: full)
    monkeypatch.setattr(permissions, '_sudo', lambda *_: (_ for _ in ()).throw(FileNotFoundError('sudo')))
    import sandbox  # Nor run anything in the box, which test_sandbox.py does
    monkeypatch.setattr(sandbox, 'run', no_box)
    monkeypatch.setattr(sandbox, 'missing', lambda: "Not in tests.")
    yield
    from tests.app import OPEN, put_away
    while OPEN:
        put_away(OPEN.pop())
    ConfigManager.reset_instance()


@pytest.fixture
def home(tmp_path):
    """A folder of its own, and a way to put look.json in it."""
    import look

    def put(**what):
        (tmp_path / 'look.json').write_text(json.dumps(what))
        return look.read(str(tmp_path / 'look.json'))
    put.folder = tmp_path
    return put


@pytest.fixture
def app(qapp, tmp_path):
    """The whole window, without an agent to ask."""
    from tests.app import make_app
    window = make_app(tmp_path)
    window.assistant.errands._agent = lambda: None
    yield window
