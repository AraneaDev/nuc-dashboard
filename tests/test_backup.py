"""One file to bring a dashboard back: what goes in, what stays out, files nobody should trust, and restoring."""
import json
import os
import subprocess
import time
import zipfile

import pytest

import backup
from backup import Locked, bring_back, key_of, make, put_ready, read, settings, there, words
from pagebook import Refused

PASSWORD = "a long pässword"
JPEG = b"\xff\xd8\xff" + b"x" * 500
NOW = time.mktime((2027, 1, 3, 4, 10, 0, 0, 0, -1))
SECRETS = {'calendar link': "https://calendar.example/private-SECRETLINK/basic.ics", 'token': "HASHOFTOKEN", 'salt': "ab" * 16, 'pin': "cd" * 32,
           'login': "me:SECRETPW@", 'query': "SECRETTOKEN", 'tunnel': "TUNNELKEY", 'approved': "APPROVEDMARK"}


@pytest.fixture(scope='module')
def certificate(tmp_path_factory):
    folder = tmp_path_factory.mktemp("tls")
    for name in ('one', 'two'):
        subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-keyout', folder / f'{name}.key', '-out', folder / f'{name}.crt',
                        '-days', '9', '-subj', '/CN=x'], check=True, capture_output=True)
    return folder


@pytest.fixture
def home(tmp_path, certificate):
    home = tmp_path / "home"
    for folder in ('photos', 'certs', 'ca'):
        (home / folder).mkdir(parents=True)
    config = {'location': {'name': "Oslo", 'latitude': 59.9, 'longitude': 10.7, 'units': 'metric'}, 'night': {'start': 22},
              'ui': {'pages': ['home', 'system', 'news'], 'hidden': ['markets'], 'own': [{'id': 'desk', 'name': "Desk", 'layout': 'one', 'widgets': ['note']}],
                     'times': {'news': 60}, 'welcomed': True, 'setup': 3},
              'assistant': {'orders': [{'name': "Backup is late", 'read': 'cpu', 'when': {'over': 90}}]}, 'database': {'metrics': 30},
              'radio': {'stations': [f"Mine https://{SECRETS['login']}radio.example/live", f"Other https://radio.example/x?token={SECRETS['query']}"]}}
    for name, value in {'config.json': config, 'reminders.json': {'reminders': [{'id': 1, 'text': "Bins"}], 'seen': {}, 'last': 1},
                        'desk.json': {'note': "Milk", 'timer': {'state': 'running', 'length': 60, 'ends': 9e9}},
                        'memory.json': {'lines': ["The NAS is called box"]}, 'attention.json': {'muted': ['updates'], 'away': {'x': 1}},
                        'calendars.json': {'calendars': [{'id': "a", 'name': "Work", 'color': "#fff", 'url': SECRETS['calendar link']}], 'agents': []},
                        'devices.json': [{'id': "p", 'name': "Phone", 'token_hash': SECRETS['token']}],
                        'pin.json': {'salt': SECRETS['salt'], 'hash': SECRETS['pin']}, 'away.json': {'key': SECRETS['tunnel']},
                        'approved.json': {'mark': SECRETS['approved']}, 'orders.json': {}}.items():
        (home / name).write_text(json.dumps(value))
    for name, source in (('certs/cert.pem', 'one.crt'), ('certs/key.pem', 'one.key'), ('ca/ca.crt', 'two.crt'), ('ca/ca.key', 'two.key'),
                         ('tv-cert.pem', 'one.crt'), ('tv-key.pem', 'one.key')):
        (home / name).write_bytes((certificate / source).read_bytes())
    (home / 'ca/ca.srl').write_text("0A1B\n")
    (home / 'photos/phone-20270101-101010-abcdef.jpg').write_bytes(JPEG)
    (home / 'photos/holiday.jpg').write_bytes(JPEG)
    return home


@pytest.fixture
def made(home, tmp_path):
    def make_one(password=None, **more):
        return make(str(tmp_path / "out"), "1.2.1", key_of(password) if password else None, str(home), more.pop('now', NOW))
    return make_one


def crafted(tmp_path, parts, about=None):
    path = tmp_path / "bad.zip"
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('about.json', json.dumps({'format': 1, 'version': "1", 'made': 1, 'left_out': [], **(about or {})}))
        for name, data in parts.items():
            z.writestr(name, data if isinstance(data, bytes) else json.dumps(data))
    return str(path)


class TestMaking:
    def test_without_a_password_no_secret_is_in_it(self, made, certificate):
        path, left_out = made()
        with zipfile.ZipFile(path) as z:
            everything = b"\n".join([*map(z.read, z.namelist()), *(n.encode() for n in z.namelist())])
        for what, secret in SECRETS.items():
            assert secret.encode() not in everything, what
        for key in ('one.key', 'two.key'):
            assert (certificate / key).read_bytes().splitlines()[3] not in everything
        assert left_out == ["calendars", "paired phones", "the PIN", "the phone app's certificate", "the pairing with TVs", backup.LOGINS]
        assert read(path).left_out == left_out and not read(path).locked

    def test_with_one_they_are_sealed(self, made):
        path, left_out = made(PASSWORD)
        raw = open(path, 'rb').read()
        with zipfile.ZipFile(path) as z:
            opened = b"\n".join(map(z.read, z.namelist()))
        assert left_out == [] and not any(s.encode() in raw + opened for s in SECRETS.values())
        assert read(path).locked and 'calendars.json' not in read(path).contents
        found = read(path, PASSWORD)
        assert SECRETS['calendar link'].encode() in found.contents['calendars.json'] and not found.locked
        assert SECRETS['login'] in found.contents['config.json'].decode()

    def test_what_never_goes_along(self, made, home):
        everything = b"".join(read(made(PASSWORD)[0], PASSWORD).contents.values()).decode('latin-1')
        assert SECRETS['tunnel'] not in everything and SECRETS['approved'] not in everything
        found = read(made(PASSWORD, now=NOW + 1)[0], PASSWORD).contents
        assert not {'away.json', 'approved.json', 'orders.json', 'photos/holiday.jpg'} & found.keys()
        assert json.loads(found['desk.json']) == {'note': "Milk", 'timer': {}} and 'setup' not in json.loads(found['config.json'])['ui']

    def test_only_this_user_can_read_it(self, made):
        path, _ = made()
        assert os.stat(path).st_mode & 0o777 == 0o600 and not [n for n in os.listdir(os.path.dirname(path)) if n.endswith(".part")]

    def test_the_last_five_stay_and_nothing_else_is_touched(self, made, tmp_path):
        out = tmp_path / "out"
        out.mkdir()
        others = ["nucdash-other-20200101-000000.zip", "nucdash.zip", "mine.zip", "nucdash-here-1.zip"]
        for name in others:
            (out / name).touch()
        paths = [made(now=NOW + i)[0] for i in range(7)]
        assert sorted(os.listdir(out)) == sorted([*others, *map(os.path.basename, paths[-5:])])
        assert there(str(out))[0] == os.path.basename(paths[-1]) and others[0] in there(str(out)) and "mine.zip" not in there(str(out))

    def test_one_that_fails_leaves_nothing_and_removes_nothing(self, made, tmp_path, monkeypatch):
        paths = [made(now=NOW + i)[0] for i in range(5)]
        monkeypatch.setattr(backup.os, 'fsync', lambda _f: (_ for _ in ()).throw(OSError("full")))
        with pytest.raises(OSError):
            made(now=NOW + 9)
        assert sorted(os.listdir(tmp_path / "out")) == sorted(map(os.path.basename, paths))

    def test_a_file_that_is_broken_here_is_left_out(self, made, home):
        (home / 'reminders.json').write_text("{")
        assert 'reminders.json' not in read(made()[0]).contents


class TestReading:
    def test_a_wrong_password(self, made):
        with pytest.raises(Locked):
            read(made(PASSWORD)[0], "nope")

    def test_damaged_anywhere(self, made, tmp_path):
        raw = bytearray(open(made(PASSWORD)[0], 'rb').read())
        for at in range(0, len(raw), max(1, len(raw) // 25)):
            bad = bytearray(raw)
            bad[at] ^= 0xFF
            (tmp_path / "bad.zip").write_bytes(bad)
            try:
                found = read(str(tmp_path / "bad.zip"), PASSWORD)
            except Refused:
                continue
            assert json.loads(found.contents['config.json'])['location']['name'] == "Oslo"     # A byte that doesn't matter
        (tmp_path / "bad.zip").write_bytes(raw[:len(raw) // 2])
        with pytest.raises(Refused):
            read(str(tmp_path / "bad.zip"))

    def test_of_a_newer_version(self, tmp_path):
        with pytest.raises(Refused, match="newer version"):
            read(crafted(tmp_path, {}, {'format': 2}))

    @pytest.mark.parametrize("name", ["../evil", "/etc/evil", "photos/../../evil.jpg", "photos/phone-../x.jpg", "approved.json", "away.json", "orders.json",
                                      "calendars.json", "pin.json", "devices.json", "certs/key.pem", "assistant/x", "photos/phone-x.jpg/y"])
    def test_a_name_that_does_not_belong_is_not_taken(self, tmp_path, name):
        assert read(crafted(tmp_path, {name: JPEG})).contents == {}

    @pytest.mark.parametrize("parts", [
        {'config.json': []}, {'config.json': b"{"}, {'config.json': b"[" * 100_000}, {'reminders.json': {'reminders': "x"}}, {'memory.json': {'lines': [1]}},
        {'desk.json': []}, {'photos/phone-a.jpg': b"GIF89a"}, {'config.json': b" " * 3_000_000}, {'photos/phone-a.jpg': JPEG + b"\0" * 9_000_000}, {'secret': b"x"}])
    def test_what_is_not_what_it_says(self, tmp_path, parts):
        with pytest.raises(Refused):
            read(crafted(tmp_path, parts), "x")

    def test_sealed_parts_are_looked_at_too(self, tmp_path, certificate):
        one, two = (certificate / 'one.crt').read_bytes(), (certificate / 'two.key').read_bytes()
        for bad in ({'certs/cert.pem': one}, {'certs/cert.pem': one, 'certs/key.pem': two}, {'certs/cert.pem': b"x", 'certs/key.pem': two},
                    {'pin.json': b'{"salt": "zz", "hash": "1"}'}, {'devices.json': b'{}'}):
            with pytest.raises(Refused):
                read(crafted(tmp_path, {'secret': backup._seal(bad, key_of(PASSWORD))}), PASSWORD)
        sneaky = {'../evil': b"x", 'approved.json': b"{}", 'away.json': b"{}"}
        assert read(crafted(tmp_path, {'secret': backup._seal(sneaky, key_of(PASSWORD))}), PASSWORD).contents == {}

    def test_the_same_name_twice(self, tmp_path):
        path = crafted(tmp_path, {'desk.json': {'note': "a"}})
        with pytest.warns(UserWarning), zipfile.ZipFile(path, 'a') as z:
            z.writestr('desk.json', '{"note": "b"}')
        with pytest.raises(Refused):
            read(path)

    def test_something_else_entirely(self, tmp_path):
        (tmp_path / "x.zip").write_bytes(b"hello")
        for path in (tmp_path / "x.zip", tmp_path / "gone.zip", tmp_path):
            with pytest.raises(Refused):
                read(str(path))

    def test_settings_that_make_no_sense_are_left_out_by_name(self):
        good = {'night': {'start': 22, 'enabled': False}, 'location': {'latitude': 59, 'name': ""}, 'sites': {'list': []},
                'ui': {'figures': ['cpu', 'ram', 'disk', 'heat']}}
        assert settings(good) == (good, [])
        bad = {'night': {'start': 99, 'end': "x", 'enabled': 1}, 'ui': {'own': [{'widgets': [["x"]]}], 'hidden': "news", 'nonsense': 1, 'setup': 2},
               'assistant': {'orders': {}},
               'services': {'check_list': ["ssh; reboot"]}, 'x': 3, 'voice': {'server': "file:///etc/passwd"}, 'alerts': {'cpu_threshold': True}}
        kept, wrong = settings(bad)
        assert kept == {} and set(wrong) == {'night.start', 'night.end', 'night.enabled', 'ui.own', 'ui.hidden', 'ui.nonsense', 'assistant.orders',
                                             'services.check_list', 'x', 'voice.server', 'alerts.cpu_threshold'}

    def test_every_usual_value_is_allowed(self):
        from options import OPTIONS
        config = {}
        for key, option in OPTIONS.items():
            section, name = key.split(".")
            config.setdefault(section, {})[name] = option.usual
        assert settings(config)[1] == []

    def test_words(self, made):
        assert words(read(made()[0])) == ["Settings and the order of the pages", "1 page of your own", "1 standing order", "1 reminder", "The note",
                                          "1 thing the assistant remembers", "1 photo from phones"]
        assert words(read(made(PASSWORD, now=NOW + 1)[0], PASSWORD))[-5:] == [
            "1 calendar", "1 paired phone", "The PIN", "The phone app's certificate", "The pairing with TVs"]


class TestRestoring:
    def files(self, folder):
        return {os.path.relpath(os.path.join(at, n), folder): open(os.path.join(at, n), 'rb').read() for at, _, names in os.walk(folder) for n in names}

    def test_in_an_empty_folder(self, made, home, tmp_path):
        new = tmp_path / "new"
        new.mkdir()
        put_ready(read(made(PASSWORD)[0], PASSWORD), str(new))
        assert bring_back(str(new)) and not (new / 'restore').exists()
        for name in ('reminders.json', 'memory.json', 'calendars.json', 'devices.json', 'pin.json'):
            assert json.loads((new / name).read_text()) == json.loads((home / name).read_text())
        then, now = json.loads((home / 'config.json').read_text()), json.loads((new / 'config.json').read_text())
        del then['ui']['setup']
        assert then == now and (new / 'certs/key.pem').read_bytes() == (home / 'certs/key.pem').read_bytes()
        assert all(os.stat(new / n).st_mode & 0o77 == 0 for n in self.files(new)) and not bring_back(str(new))

    def test_what_was_there_is_kept_and_the_rest_stays(self, made, tmp_path):
        new = tmp_path / "new"
        (new / 'photos').mkdir(parents=True)
        for name, text in {'config.json': '{"old": 1}', 'pin.json': "{}", 'away.json': "mine", 'photos/phone-old.jpg': "p"}.items():
            (new / name).write_text(text)
        put_ready(read(made()[0]), str(new))
        assert (new / 'config.json').read_text() == '{"old": 1}'        # Not before the next start
        bring_back(str(new))
        assert (new / 'before-restore/config.json').read_text() == '{"old": 1}' and (new / 'pin.json').read_text() == "{}"
        assert (new / 'away.json').read_text() == "mine" and (new / 'photos/phone-old.jpg').exists()

    def test_cut_off_anywhere_it_goes_on(self, made, tmp_path, monkeypatch):
        """Losing power before every single rename."""
        found, real = read(made(PASSWORD)[0], PASSWORD), os.replace
        for stop in range(1, 40):
            new = tmp_path / f"new{stop}"
            new.mkdir()
            (new / 'config.json').write_text('{"old": 1}')
            put_ready(found, str(new))
            count = iter(range(1, 1000))

            def replace(a, b, count=count, stop=stop):
                if next(count) == stop:
                    raise KeyboardInterrupt
                real(a, b)
            monkeypatch.setattr(backup.os, 'replace', replace)
            try:
                bring_back(str(new))
                done = True
            except KeyboardInterrupt:
                done = False
            monkeypatch.setattr(backup.os, 'replace', real)
            json.loads((new / 'config.json').read_text())
            bring_back(str(new))
            assert json.loads((new / 'config.json').read_text())['location']['name'] == "Oslo"
            assert (new / 'before-restore/config.json').read_text() == '{"old": 1}' and not (new / 'restore').exists()
            if done:
                return
        raise AssertionError("It never finished")

    def test_cut_off_while_it_was_put_ready(self, made, tmp_path):
        new = tmp_path / "new"
        put_ready(read(made()[0]), str(new))
        os.remove(new / 'restore/ready')
        assert not bring_back(str(new)) and not (new / 'restore').exists() and not (new / 'config.json').exists()

    def test_a_list_with_other_names_moves_nothing_else(self, tmp_path):
        (tmp_path / 'restore').mkdir()
        (tmp_path / 'restore/approved.json').write_text("{}")
        (tmp_path / 'restore/ready').write_text('["approved.json", "../x", 3]'.replace(", 3", ""))
        bring_back(str(tmp_path))
        assert not (tmp_path / 'approved.json').exists()


def test_a_bomb_is_not_unpacked(tmp_path):
    path = tmp_path / "bomb.zip"
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('about.json', b" " * 200_000_000)
    began = time.monotonic()
    with pytest.raises(Refused):
        read(str(path))
    assert time.monotonic() - began < 1
