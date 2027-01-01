"""What may explain a problem: folders that grow, the file an agent gets, its answer, and where a cause shows."""
import sqlite3
import subprocess
import threading
from datetime import datetime
from unittest.mock import MagicMock

import pytest

import folders
import orders
from database import DatabaseManager
from folders import Measured

NIGHT = datetime(2027, 1, 2, 3, 0)


def disk(mount="/mnt/nas", percent=81, **more) -> dict:
    """A disk as the worker gives it."""
    return {'mountpoint': mount, 'percent': percent, 'total': 1e12, 'free': 1e10, 'fstype': "cifs", **more}


@pytest.fixture
def db(tmp_path):
    made = DatabaseManager(str(tmp_path / 'd.db'))
    yield made
    made.close()


class TestFolders:
    def test_what_du_says(self):
        found = folders.read_du(b"100\t/m/a\x00200\t/m/two\nlines\x0050\t/m/\xff\x00x\t/m/b\x00300\t/m\x00", "/m")
        assert found == {"/m/a": 100, "/m/two\nlines": 200, "/m/\ufffd": 50, "/m": 300}

    @pytest.mark.parametrize("code, error, kept", [
        (0, b"", Measured({"/m/a": 5, "/m": 9})), (1, b"du: cannot read directory '/m/b': Permission denied\n", Measured({"/m/a": 5, "/m": 9}, partly=True)),
        (1, b"du: cannot access '/m/x': No such file or directory\n", Measured({"/m/a": 5, "/m": 9})),
        (1, b"du: cannot read directory '/m/b': Permission denied\ndu: cannot access '/m/c': Host is down\n", None), (124, b"", None), (137, b"", None)])
    def test_half_a_measurement_is_none(self, monkeypatch, code, error, kept):
        asked = []
        monkeypatch.setattr(folders, 'run', lambda command: asked.append(command) or subprocess.CompletedProcess(command, code, b"5\t/m/a\x009\t/m\x00", error))
        assert folders.measure("/m") == kept
        assert asked[0][-2:] == ["--", "/m"]

    def test_no_du(self):
        assert folders.measure("/m") is None        # The stand-in of conftest.py

    def test_only_the_largest_stay(self, monkeypatch):
        lines = b"".join(b"%d\t/m/%d\x00" % (n, n) for n in range(1, 300)) + b"9999\t/m\x00"
        monkeypatch.setattr(folders, 'run', lambda command: subprocess.CompletedProcess(command, 0, lines, b""))
        found = folders.measure("/m")
        assert len(found.sizes) == folders.MOST and found.cut and "/m/299" in found.sizes and "/m/1" not in found.sizes

    def test_which_disks(self):
        room = orders.read([{'id': 1, 'name': "x", 'read': "disk-free /data", 'when': "under 5 GB", 'for': "5m"},
                            {'id': 2, 'name': "y", 'read': "disk /idle", 'when': "over 5", 'for': "5m", 'paused': True}])
        disks = [disk(), disk("/half", 79), disk("/data", 10), disk("/idle", 10), disk("/", 95), disk("/cd", 100, fstype="iso9660")]
        assert folders.due(disks, room, {}, NIGHT) == ["/mnt/nas", "/data", "/"]
        assert folders.due(disks, room, {"/mnt/nas": "2027-01-02", "/": "2027-01-01"}, NIGHT) == ["/data", "/"]
        assert folders.due(disks, room, {}, NIGHT.replace(hour=13)) == [] == folders.due(disks, room, {}, NIGHT.replace(hour=6))

    def test_what_grew(self):
        before = Measured({"/m": 1000, "/m/a": 500, "/m/a/b": 100, "/m/a/c": 400, "/m/d": 300, "/m/e": 90, "/m/e/f": 50, "/m/e/g": 40})
        now = Measured({"/m": 1330, "/m/a": 800, "/m/a/b": 400, "/m/a/c": 400, "/m/d": 300, "/m/e": 120, "/m/e/f": 65, "/m/e/g": 55, "/m/new": 7})
        assert folders.grown("/m", before, now) == [("/m/a/b", 300), ("/m/e", 30), ("/m/new", 7)]

    def test_one_grew_as_much_as_another_shrank(self):
        before, now = Measured({"/m/a": 500, "/m/a/b": 100, "/m/a/c": 400}), Measured({"/m/a": 510, "/m/a/b": 400, "/m/a/c": 110})
        assert folders.grown("/m", before, now) == [("/m/a/b", 300), ("/m/a/c", -290)]

    def test_left_out_when_the_list_was_cut(self):
        assert folders.grown("/m", Measured({"/m/a": 5}, cut=True), Measured({"/m/a": 9, "/m/b": 8})) == [("/m/a", 4)]
        assert folders.grown("/m", Measured({"/m/a": 5, "/m/b": 8}), Measured({"/m/a": 9}, cut=True)) == [("/m/a", 4)]

    def test_kept_a_while(self, db):
        db.save_folders("/m", Measured({"/m/a": 5}))
        db.save_folders("/m", Measured({"/m/a": 6}, partly=True))
        with sqlite3.connect(db.path) as raw:
            raw.execute("INSERT INTO folder_room VALUES (date('now', '-3 days'), '/m', '{\"/m/a\": 1}', 0, 1), (date('now', '-31 days'), '/m', '{}', 0, 0), "
                        "(date('now', '-2 days'), '/m', 'nonsense', 0, 0)")
        found = db.get_folders("/m")
        assert [m for _, m in found] == [Measured({"/m/a": 1}, cut=True), Measured({"/m/a": 6}, partly=True)]
        db.cleanup_old_data()
        with sqlite3.connect(db.path) as raw:
            assert raw.execute("SELECT COUNT(*) FROM folder_room").fetchone() == (3,)

    def test_one_walk_at_a_time(self, monkeypatch):
        from services.data_worker import DataWorker
        worker = DataWorker(*(MagicMock() for _ in range(4)), db_manager=MagicMock())
        worker.db.get_folders.return_value = []
        worker._latest['disk_detailed'] = [disk()]
        busy, walked = threading.Event(), []
        monkeypatch.setattr(folders, 'measure', lambda mount: walked.append(mount) or busy.wait(5) and None)
        for _ in range(3):
            worker._measure_folders(NIGHT)
        busy.set()
        worker._threads['folders'].join(5)
        worker._measure_folders(NIGHT)      # It failed: not again tonight
        worker._threads['folders'].join(5)
        assert walked == ["/mnt/nas"] and not worker.db.save_folders.called
        monkeypatch.setattr(folders, 'measure', lambda mount: Measured({mount: 1}))
        worker._measure_folders(NIGHT.replace(day=3))
        worker._threads['folders'].join(5)
        worker.db.save_folders.assert_called_once_with("/mnt/nas", Measured({"/mnt/nas": 1}))
