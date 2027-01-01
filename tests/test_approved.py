"""What a person approved: for exactly which command, with which folders, and how that is kept."""

import json
import os
from dataclasses import replace

import pytest

import approved
from approved import Approvals, Ask, about, folder_problem, leads_elsewhere, mark
from pagebook import Refused

COUNT = Ask("ls /mnt/nas | wc -l", ("/mnt/nas", "/srv"), 600)
DAY = 86400


@pytest.mark.parametrize("path", ["/", "/home", "/home/someone", "/home/someone/.ssh", "/home/someone/a/.git/b", "/etc", "/etc/ssl", "/var/lib/docker",
                                  "/run", "/tmp/x", "/proc/1", "/dev/shm", "/boot", "/root", "mnt/nas", "/mnt/../etc", "/mnt//nas", "//mnt", "/mnt/nas/", "",
                                  "/mnt/\n", "/mnt/\u202ex", "/mnt/\ud800", "/" + "a" * 100, None, 3])
def test_never_a_folder(path):
    assert folder_problem(path)


@pytest.mark.parametrize("path", ["/mnt/nas", "/mnt/nas/Back ups", "/mnt/nas/#recycle", "/srv", "/media/disk", "/home/someone/Backups", "/opt/app", "/etcetera"])
def test_fine_folders(path):
    assert folder_problem(path) is None


def test_our_own_folder_and_a_home_elsewhere(monkeypatch):
    monkeypatch.setattr(approved, 'FOLDER', "/srv/dash/data")
    monkeypatch.setattr(approved, 'HOME', "/data/people/me")
    for path in ("/srv", "/srv/dash", "/srv/dash/data", "/srv/dash/data/photos", "/data", "/data/people", "/data/people/me"):
        assert folder_problem(path), path
    for path in ("/srv/dash/other", "/srv/dashing", "/data/people/me/Music"):
        assert folder_problem(path) is None, path


def test_a_link_is_not_followed(tmp_path, monkeypatch):
    base = tmp_path.resolve()
    (base / 'real' / 'in').mkdir(parents=True)
    (base / 'link').symlink_to(base / 'real')
    (base / 'file').write_text("")
    assert leads_elsewhere(str(base / 'real')) is None
    assert str(base / 'real') in leads_elsewhere(str(base / 'link'))
    assert str(base / 'real' / 'in') in leads_elsewhere(str(base / 'link' / 'in'))
    assert "isn't there" in leads_elsewhere(str(base / 'gone')) and "isn't there" in leads_elsewhere(str(base / 'file'))
    monkeypatch.setattr(approved, 'FOLDER', str(base / 'link' / 'in'))          # Ours is a link itself
    assert leads_elsewhere(str(base / 'real')) and leads_elsewhere(str(base / 'real' / 'in'))


def test_a_yes_is_for_exactly_that(tmp_path):
    path = tmp_path / 'approved.json'
    kept = Approvals(str(path))
    kept.allow(COUNT)
    assert kept.allowed(replace(COUNT, folders=("/srv", "/mnt/nas"))) and not kept.readable(COUNT)
    for other in (replace(COUNT, command=COUNT.command + " "), replace(COUNT, folders=("/srv",)), replace(COUNT, every=60)):
        assert not kept.allowed(other)
    assert Approvals(str(path)).allowed(COUNT) and os.stat(path).st_mode & 0o077 == 0
    kept.allow(COUNT, readable=True)
    assert Approvals(str(path)).readable(COUNT)
    kept.forbid(COUNT)
    assert not kept.allowed(COUNT) and not kept.readable(COUNT) and not Approvals(str(path)).allowed(COUNT)


def test_sharing_gives_no_yes(tmp_path):
    kept = Approvals(str(tmp_path / 'approved.json'))
    with pytest.raises(Refused):
        kept.share(COUNT, True)
    assert not kept.allowed(COUNT)
    kept.allow(COUNT)
    kept.share(COUNT, True)
    assert kept.readable(COUNT)


def test_names_that_look_like_others():
    assert "twice" in about(Ask("ls", ("/mnt/n\u0430s",))) and "twice" in about(Ask("ls", ("/mnt/nas ",))) and "twice" not in about(COUNT)


@pytest.mark.parametrize("text", ["", "[]", "{", "3", '{"approved": 3}', '{"approved": {"%s": 1}}', '{"approved": {"%s": {"readable": "yes", "used": "x"}}}',
                                  '{"approved": {"%s": {"readable": true, "used": NaN}}, "refused": 7}', "\udcff"])
def test_a_broken_file_allows_nothing(tmp_path, text):
    path = tmp_path / 'approved.json'
    path.write_bytes(text.replace("%s", COUNT.print).encode(errors='surrogateescape'))
    kept = Approvals(str(path))
    assert not kept.allowed(COUNT) and not kept.readable(COUNT)
    kept.allow(COUNT)
    assert Approvals(str(path)).allowed(COUNT)


def test_what_cannot_be_kept_is_not_approved(tmp_path, monkeypatch):
    kept = Approvals(str(tmp_path / 'approved.json'))

    def full(*_):
        raise OSError("disk full")
    monkeypatch.setattr(approved, 'write_private', full)
    with pytest.raises(Refused):
        kept.allow(COUNT)
    assert not kept.allowed(COUNT)


def test_unused_for_a_month(tmp_path, monkeypatch):
    clock, path = [1_000_000.0], str(tmp_path / 'approved.json')
    kept, other = Approvals(path, lambda: clock[0]), Ask("uptime -p")
    kept.allow(COUNT)
    kept.allow(other)
    writes, real = [], approved.write_private
    monkeypatch.setattr(approved, 'write_private', lambda *a: writes.append(1) or real(*a))
    for _ in range(31 * 24):
        clock[0] += 3600
        kept.used([COUNT])
    assert kept.allowed(COUNT) and not kept.allowed(other) and len(writes) <= 32
    assert list(json.load(open(path))['approved']) == [COUNT.print]


def test_a_no_holds_until_a_yes(tmp_path):
    path, other = str(tmp_path / 'approved.json'), Ask("uptime -p")
    kept, both = Approvals(path), mark([COUNT, other])
    assert mark([other, COUNT]) == both != mark([COUNT]) and len(both) == 32
    kept.refuse([COUNT, other])
    assert Approvals(path).refused([other, COUNT]) and not kept.refused([COUNT])
    kept.allow(other)
    assert not kept.refused([COUNT, other])
    kept.refuse([other])
    assert kept.refused([other]) and kept.refused([COUNT, other]) and not kept.refused([COUNT])
