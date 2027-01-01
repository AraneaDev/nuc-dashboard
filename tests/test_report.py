"""A report for when something goes wrong: nothing private in it, and made whatever else is broken."""
import json
import logging
import os
import re
import shutil
import subprocess
import sys
from unittest.mock import MagicMock

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QLabel

import report
from report import log_lines, make, messages, save
from ui.dialogs import ReportDialog

PRIVATE = ["tim-somebody", "secret-host", "my-vaultwarden", "Zoetermeer", "MyWifiName", "192.168.77.12", "2001:db8::77", "https://calendar.example/PRIVATELINK.ics",
           "sk-ant-KEY1234567890", "me:hunter2@", "/home/tim-somebody/Photos", "AA:BB:CC:DD:EE:77", "dentist at three"]


def line(message, level="ERROR", at="2027-01-03 04:10:11,123"):
    return f"{at} - {level} - {message}\n"


@pytest.fixture
def home(tmp_path):
    """Made-up private words in every place a report looks at."""
    home = tmp_path / "home"
    home.mkdir()
    text = line("Starting the dashboard", "INFO")
    for words, private in zip([words for _, words in messages()] * 2, PRIVATE * 40, strict=False):
        text += line(private.join(words))
    for private in PRIVATE:
        text += line(private) + line(f"Error: {private} went away") + line(f"Something went wrong; the dashboard goes on with {private}", "CRITICAL")
        text += line("Something went wrong; the dashboard goes on", "CRITICAL")
        function = re.sub("[^a-z]", "", private.lower())
        text += f'Traceback (most recent call last):\n  File "/home/{private}/x/{private}.py", line 3, in {function}\n    open("{private}")\n'
        text += f'  File "{report.SRC}/main.py", line 12, in update_ui\n    self.x("{private}")\n    ~~~^^^\nValueError: {private}\n'
        text += f"{private}\n{private}Error: x\nkeys.{re.sub('[^A-Za-z]', '', private)}: {private}\n"
    (home / "dashboard.log").write_text(text)
    (home / "config.json").write_text(json.dumps({
        'location': {'name': "Zoetermeer", 'latitude': 52.06, 'longitude': 4.49}, 'services': {'check_list': ["my-vaultwarden"]}, 'night': {'enabled': False},
        'sites': {'list': ["Mine https://calendar.example/PRIVATELINK.ics"]}, 'radio': {'stations': ["X https://me:hunter2@radio.example"]},
        'voice': {'name': "tim-somebody", 'server': "https://secret-host"}, 'my-vaultwarden': {'MyWifiName': True}, 'music': {'folders': ["A /home/tim-somebody/Photos"]},
        'ui': {'own': [{'id': "x", 'name': "MyWifiName"}], 'containers': ["my-vaultwarden"]}, 'assistant': {'orders': [{'name': "dentist at three"}]}}))
    (home / "desk.json").write_text('{"note": "dentist at three"}')
    return home


class TestPrivate:
    def test_nothing_private_from_anywhere_gets_in(self, home, monkeypatch):
        for name in ('USER', 'LOGNAME', 'HOSTNAME', 'XDG_CURRENT_DESKTOP', 'XDG_SESSION_TYPE'):
            monkeypatch.setenv(name, "secret-host")
        monkeypatch.setattr(report.platform, 'release', lambda: "7.1.0-secret-host")
        monkeypatch.setattr(report.platform, 'machine', lambda: "secret-host")
        monkeypatch.setattr(report.platform, 'freedesktop_os_release', lambda: {'ID': "secret-host", 'VERSION_ID': "24.04-secret-host", 'PRETTY_NAME': "MyWifiName"})
        monkeypatch.setattr(report.subprocess, 'run', lambda *_a, **_k: subprocess.CompletedProcess([], 0, "LoadState=loaded\nResult=secret host\nMyWifiName=x\n"))
        text = make((1280, 720, 1.0), None, str(home))
        for private in [*PRIVATE, "hunter2", "PRIVATELINK", "52.06", "secret", "dentist", os.path.expanduser("~"), str(home)]:
            assert private.lower() not in text.lower(), private
        assert "‹1›" in text and "main.py:12 update_ui" in text and "ValueError" in text and "kernel 7.1.0" in text and "24.04" in text

    def test_this_machine_itself_is_not_named(self, home):
        import getpass
        import socket
        text = make(None, None, str(home))
        for private in (socket.gethostname(), getpass.getuser()):
            assert not re.search(rf"(?i)(?<![a-z]){re.escape(private)}(?![a-z])", text), "the name of this machine or user"

    def test_settings_only_say_on_off_or_changed(self, home):
        lines = report.settings(str(home))
        assert "night.enabled: off" in lines and "services.check_list: changed" in lines and "own pages: 1" in lines and "orders: 1" in lines
        assert all(re.fullmatch(r"[a-z_. ]+: (on|off|changed|\d+)", words) for words in lines)


class TestUseful:
    def log(self, tmp_path, text):
        (tmp_path / "dashboard.log").write_text(text)
        return log_lines(str(tmp_path))

    def test_every_message_in_the_source_is_known(self):
        """So that a message someone adds tomorrow is in a report too."""
        found = 0
        for folder, _, names in os.walk(report.SRC):
            for name in names:
                if name.endswith(".py"):
                    with open(os.path.join(folder, name)) as f:
                        found += len(re.findall(r"logger\.(?:warning|error|critical)\(", f.read()))
        assert found > 60 and len(messages()) > found * 0.8

    def test_our_words_stay_and_values_get_a_number(self, tmp_path):
        said = []

        class Keep(logging.Handler):
            def emit(self, record):
                said.append(record.getMessage())
        handler = Keep()
        import files
        logging.getLogger('config').addHandler(handler)
        broken = tmp_path / "broken"
        broken.mkdir()
        (broken / "config.json").write_text("{")
        try:
            from config import ConfigManager
            ConfigManager(str(broken / "config.json"))
        finally:
            logging.getLogger('config').removeHandler(handler)
        assert said and files
        rows = self.log(tmp_path, "".join(line(s) for s in said))
        assert "didn't write itself" not in "".join(rows) and str(tmp_path) not in "".join(rows)

    def test_the_same_value_gets_the_same_number(self, tmp_path):
        words = next(w for _, w in messages() if len(w) == 2 and len(w[0]) > 15)
        rows = self.log(tmp_path, line("aa".join(words)) + line("bb".join(words)) + line("aa".join(words)))
        assert [re.search(r"‹\d›", row)[0] for row in rows] == ["‹2›", "‹1›"] and "(2 times)" in rows[1]

    def test_what_the_system_says_stays(self, tmp_path):
        words = next(w for _, w in messages() if len(w) == 2 and not w[1] and len(w[0]) > 15)
        rows = self.log(tmp_path, line(words[0] + "[Errno 13] Permission denied: '/home/tim-somebody/x'") + line(words[0] + "ConnectionError") + line(words[0] + "42"))
        assert "Permission denied" in rows[0] and "tim" not in rows[0] and "ConnectionError" in rows[1] and rows[2].endswith("42")

    def test_only_the_last_ones_and_not_the_ordinary_ones(self, tmp_path):
        words = next(w for _, w in messages() if len(w) == 2 and len(w[0]) > 15)
        rows = self.log(tmp_path, "".join(line(f"v{i}".join(words), "WARNING" if i % 2 else "INFO") for i in range(900)))
        assert len(rows) == report.MOST_LINES

    @pytest.mark.parametrize("data", [b"", b"\x00\xff" * 5000, b"x" * 3_000_000, b"2027", b"  File \"\n" * 2000, line("a" * 200_000).encode() * 8], ids=len)
    def test_a_log_that_is_broken(self, tmp_path, data):
        (tmp_path / "dashboard.log").write_bytes(data)
        assert log_lines(str(tmp_path)) and len(make(None, [], str(tmp_path))) < 60_000


class TestBroken:
    @pytest.mark.parametrize("name", ["config.json", "dashboard.log", "certs"])
    def test_one_part_that_fails_leaves_the_rest(self, home, name):
        (home / name).unlink(missing_ok=True)
        (home / name).mkdir()
        text = make(None, None, str(home))
        assert "System:" in text and (name == "certs" or "couldn't be read (IsADirectoryError)" in text)

    @pytest.mark.parametrize("config", ["[]", "{", '{"ui": 3, "night": []}', '{"ui": {"own": "x"}}'])
    def test_settings_that_make_no_sense(self, home, config):
        (home / "config.json").write_text(config)
        assert "Last warnings and errors" in make(None, None, str(home))

    def test_what_is_saved_is_what_was_shown(self, home):
        text = make(None, None, str(home))
        path = save(text, str(home))
        assert open(path, encoding='utf-8').read() == text and os.stat(path).st_mode & 0o777 == 0o600

    def run(self, home, program, **env):
        return subprocess.run([sys.executable, str(program), 'report'], capture_output=True, text=True, timeout=60,
                              env={'PATH': os.environ['PATH'], 'HOME': str(home), 'NUCDASH_HOME': str(home), 'NUCDASH_SOCKET': str(home / 'none.sock'), **env})

    def test_from_a_terminal_while_nothing_runs(self, home):
        done = self.run(home, os.path.join(report.SRC, "..", "scripts", "nucdash"))
        assert done.returncode == 0 and done.stdout == (home / "report.md").read_text() and "NUC Dashboard" in done.stdout
        assert "Nothing was sent" in done.stderr and "tim-somebody" not in done.stdout

    def test_without_the_packages(self, home, tmp_path):
        """An installation that failed halfway: no venv, and a Python without our packages."""
        copy = tmp_path / "copy"
        shutil.copytree(report.SRC, copy / "src", ignore=shutil.ignore_patterns("assets", "__pycache__", "templates"))
        shutil.copytree(os.path.join(report.SRC, "..", "scripts"), copy / "scripts")
        done = subprocess.run([sys.executable, '-S', str(copy / "scripts" / "nucdash"), 'report'], capture_output=True, text=True, timeout=60,
                              env={'PATH': os.environ['PATH'], 'HOME': str(home), 'NUCDASH_HOME': str(home), 'PYTHONNOUSERSITE': "1"})
        assert done.returncode == 0 and "PyQt missing" in done.stdout and "Last warnings" in done.stdout, done.stderr


class TestScreen:
    @pytest.fixture
    def app(self, qapp, tmp_path, monkeypatch):
        import main
        from tests.app import make_app
        app = make_app(tmp_path)
        monkeypatch.setattr(app, '_load', lambda work, then, failed=None: then(work()))
        monkeypatch.setattr(main.report, 'make', lambda *_args: "## The report\n")
        return app

    def test_what_shows_is_what_is_saved_and_copied(self, app, qapp, tmp_path, monkeypatch):
        sheets = []
        monkeypatch.setattr(ReportDialog, 'exec', lambda self: sheets.append(self))
        monkeypatch.setattr(report, 'FOLDER', str(tmp_path))
        app.show_report()
        sheet, = sheets
        assert sheet.shown.text() == "## The report\n" == app.bridge.report
        sheet.keep.click()
        assert (tmp_path / "report.md").read_text() == "## The report\n" and "Saved as" in sheet.state.text()
        monkeypatch.setattr(sheet, '_save', MagicMock(side_effect=OSError(28, "No space left on device")))
        sheet.keep.click()
        assert "No space left" in sheet.state.text()

    def test_one_that_can_not_be_made_points_to_the_terminal(self, qapp):
        sheet = ReportDialog(lambda then: then(None), None, False)
        assert "scripts/nucdash report" in sheet.shown.text() and not sheet.keep.isEnabled()

    @pytest.mark.parametrize("size", ['normal', 'large'])
    def test_beside_a_long_report_everything_fits(self, app, qapp, size):
        import theme
        from styles import board_theme
        theme.set_text_size(size)
        try:
            app.setStyleSheet(board_theme())
            app.show()
            sheet = ReportDialog(lambda then: then("- a line of the report\n" * 200), lambda _: "/home/" + "x/" * 30 + "report.md", True, app)
            sheet.show()
            sheet.keep.click()
            QTest.qWait(400)
            assert not sheet.turner.isHidden() and app.rect().contains(sheet.rest) and sheet.scroll.height() > 500
            low = max(w.mapTo(sheet.panel, w.rect().bottomLeft()).y() for w in sheet.panel.findChildren(QLabel) if w.isVisible() and w is not sheet.shown)
            assert low < sheet.panel.height() - 10 and sheet.state.height() >= sheet.state.heightForWidth(sheet.state.width())
            sheet.reject()
        finally:
            theme.set_text_size('normal')

    def test_an_answer_after_closing_does_no_harm(self, qapp):
        from PyQt6 import sip
        got = []
        sheet = ReportDialog(got.append, None, False)
        sip.delete(sheet)
        got[0]("late")

    def test_settings_lead_to_it(self, app):
        from ui.dialogs import SettingsDialog
        sheet, opened = SettingsDialog(app.config), []
        sheet.report_wanted.connect(lambda: opened.append(1))
        sheet.report.click()
        assert opened == [1]

    def test_a_mistake_gives_one_message_that_opens_it(self, app, qapp, monkeypatch):
        import main
        opened = []
        monkeypatch.setattr(app, 'show_report', lambda: opened.append(1))
        monkeypatch.setattr(main, 'WHO_TELLS', [app.went_wrong.emit])
        for _ in range(3):
            main.stay_up(ValueError, ValueError("x"), None)
        said = [n.text for n in app.notices.all() if "went wrong here" in n.text]
        assert len(said) == 1 and "Tap" in app.alert_overlay.message and not opened
        app.show()
        QTest.mouseClick(app.alert_overlay, Qt.MouseButton.LeftButton)
        assert opened == [1]

    def test_a_mistake_while_telling_goes_no_further(self, monkeypatch):
        import main
        monkeypatch.setattr(main, 'WHO_TELLS', [MagicMock(side_effect=RuntimeError("gone"))])
        main.stay_up(ValueError, ValueError("x"), None)

    def test_not_over_the_lock_screen(self, app, monkeypatch):
        monkeypatch.setattr(app, 'show_report', MagicMock())
        monkeypatch.setattr(app, 'lock_screen', MagicMock(is_open=True))
        app._report_wrong()
        assert not app.show_report.called

    def test_an_agent_and_the_socket_know_no_such_command(self, app):
        assert 'report' not in app.commands.table and not app.commands.run(['report'])['ok']
