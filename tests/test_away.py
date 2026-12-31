"""The phone app away from home: keys, the firewall, who gets in, and what asks for the PIN there."""
import asyncio
import json
import os
import stat

import pytest
from PyQt6.QtWidgets import QApplication

import theme
from api_server import CONTAINER_ACTIONS, COOKIE, SYSTEM_ACTIONS, ApiServerThread, RemoteBridge
from away import CLOSED_S, FILTER, LINK, QUIET_S, TRIES, UNLOCKED_S, Away, AwayError
from lock import PinStore
from pagebook import Refused
from pairing import PairingManager
from tests.app import make_app
from ui.dialogs import AwayCodeDialog, AwayDialog

IP = "203.0.113.7"


class System:
    """Stands in for the commands that need root."""
    def __init__(self):
        self.asked, self.given, self.fails = [], [], ""

    def __call__(self, command, text=None):
        words = " ".join(command)
        self.asked.append(words)
        self.given.append(text or "")
        if self.fails and self.fails in words:
            raise AwayError("The system refused that.")
        return "running\n" if words == 'firewall-cmd --state' else ""

    def did(self, words):
        return any(words in a for a in self.asked)


class Clock:
    now = 1_000_000.0

    def __call__(self):
        return self.now


@pytest.fixture(autouse=True)
def both_firewalls(monkeypatch):
    monkeypatch.setattr('away.shutil.which', lambda name: f"/usr/sbin/{name}")


@pytest.fixture
def system():
    return System()


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def away(tmp_path, system, clock):
    return Away(str(tmp_path / "a.json"), system, clock, lambda: "192.168.1.50")


@pytest.fixture
def app(qapp, tmp_path):
    """Cleared away without closing it: that ends the program, and with it the wait of the next test."""
    window = make_app(tmp_path)
    yield window


@pytest.fixture
def pin(tmp_path):
    store = PinStore(str(tmp_path / "p.json"))
    store.set("1234")
    return store


def value(settings, name):
    return next(row.split(" = ", 1)[1] for row in settings.splitlines() if row.startswith(name))


class TestTurning:
    def test_on_opens_one_port_in_both_firewalls_and_off_closes_it(self, away, system):
        away.turn(True)
        assert away.on and system.did(f"systemctl restart wg-quick@{LINK}")
        first = next(i for i, text in enumerate(system.given) if "ExecStartPre" in text and "nft -f" in text)
        assert first < system.asked.index(f"systemctl restart wg-quick@{LINK}")       # No tunnel without its filter
        for words in ("ufw allow 51820/udp", "firewall-cmd --add-port=51820/udp", "firewall-cmd --permanent --add-port=51820/udp"):
            assert system.did(words)
        assert not any("8081" in a for a in system.asked)       # The app itself is never opened to the internet
        away.turn(False)
        assert not away.on
        for words in ("systemctl disable --now", "ufw delete allow 51820/udp", "firewall-cmd --permanent --remove-port=51820/udp"):
            assert system.did(words)

    def test_a_failure_closes_everything_again(self, away, system):
        system.fails = "firewall-cmd --permanent"
        with pytest.raises(AwayError):
            away.turn(True)
        assert not away.on and system.did("systemctl disable --now") and system.did("ufw delete allow 51820/udp")

    def test_off_refuses_phones_even_when_the_system_fails(self, away, system):
        away.turn(True)
        away.invite('a', IP)
        system.fails = "systemctl disable"
        with pytest.raises(AwayError):
            away.turn(False)
        assert not away.lets_in("10.86.53.2", 'a') and system.did("ufw delete allow")

    def test_the_filter_comes_before_docker_and_only_lets_the_app_through(self):
        assert "hook prerouting priority -300" in FILTER
        rules = FILTER[FILTER.index("chain phones"):].split("}")[0].splitlines()[1:]
        assert [r.strip() for r in rules if r.strip()] == ["fib daddr type local tcp dport 8081 accept", "drop"]

    def test_another_port_closes_the_old_one_and_outdates_the_codes(self, away, system):
        away.turn(True)
        away.invite('a', IP)
        away.choose("", 51900)
        assert away.on and system.did("ufw delete allow 51820/udp") and system.did("ufw allow 51900/udp")
        assert away.outdated(IP) == ['a']

    @pytest.mark.parametrize("address, port", [("not a name", 51820), ("a.b\nPostUp = reboot", 51820), ("localhost", 51820), ("", 80), ("", 70000), ("999.1.1.1", 51820)])
    def test_wrong_addresses_and_ports(self, away, address, port):
        with pytest.raises(Refused):
            away.choose(address, port)


class TestPhones:
    def test_a_code_opens_only_this_machine_and_its_key_is_not_kept(self, away, system, tmp_path):
        away.turn(True)
        settings = away.invite('a', IP)
        assert value(settings, "AllowedIPs") == "192.168.1.50/32" and value(settings, "Endpoint") == f"{IP}:51820"
        path = tmp_path / "a.json"
        assert value(settings, "PrivateKey") not in path.read_text() + "".join(system.given)
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
        assert not any(json.loads(path.read_text())['key'] in a for a in system.asked)      # Never where a list of processes shows it

    def test_each_phone_has_its_own_address_and_a_new_code_replaces_the_old(self, away, system):
        away.turn(True)
        first, other, again = (away.invite(d, IP) for d in ('a', 'b', 'a'))
        assert value(first, "Address") == value(again, "Address") != value(other, "Address")
        assert value(first, "PrivateKey") != value(again, "PrivateKey")
        assert system.given[-2].count("[Peer]") == 2 and "reload" in system.asked[-1]        # The others stay connected

    def test_removing_a_phone_takes_its_key(self, away, system):
        away.turn(True)
        away.invite('a', IP)
        away.invite('b', IP)
        away.keep_only({'b'})
        assert not away.has('a') and away.has('b') and system.given[-2].count("[Peer]") == 1

    def test_a_code_needs_it_on_and_an_address(self, away):
        with pytest.raises(Refused):
            away.invite('a', IP)
        away.turn(True)
        with pytest.raises(Refused):
            away.invite('a', "N/A")
        away.choose("home.example.com", 51820)
        assert value(away.invite('a', None), "Endpoint") == "home.example.com:51820"

    def test_without_a_network(self, away, monkeypatch):
        import away as module
        monkeypatch.setattr(module.socket, 'socket', lambda *_: (_ for _ in ()).throw(OSError("unreachable")))
        assert module.home_address() == ""
        away.turn(True)
        away._home = module.home_address
        with pytest.raises(Refused):
            away.invite('a', IP)

    def test_says_once_that_the_address_changed(self, away):
        away.turn(True)
        away.invite('a', IP)
        assert not away.moved(IP) and not away.moved("N/A") and not away.moved(None)
        assert away.moved("198.51.100.1") and not away.moved("198.51.100.1")

    def test_survives_a_restart(self, away, tmp_path, system):
        away.turn(True)
        away.invite('a', IP)
        again = Away(str(tmp_path / "a.json"), system)
        assert again.on and again.lets_in("10.86.53.2", 'a')

    def test_when_each_key_was_used(self, away, system):
        away.turn(True)
        away.invite('a', IP)
        public = away._kept['phones']['a']['public']
        away._run = lambda command, text=None: f"{public}\t1700000000\n"
        assert away.handshakes() == {'a': 1700000000.0}


class TestPin:
    def test_counts_for_ten_minutes_and_only_for_that_phone(self, away, clock, pin):
        assert away.unlock('a', "1234", pin) == ""
        assert away.unlocked('a') and not away.unlocked('b')
        clock.now += UNLOCKED_S
        assert not away.unlocked('a')

    def test_wrong_ones_close_it_also_after_a_restart_but_not_the_lock_screen(self, away, clock, pin, tmp_path, system):
        for _ in range(TRIES):
            assert away.unlock('a', "0000", pin)
        again = Away(str(tmp_path / "a.json"), system, clock)
        assert "Too many" in again.unlock('b', "1234", pin) and not again.unlocked('b')
        assert pin.check("1234") and not pin.wait_s()
        clock.now += CLOSED_S
        assert again.unlock('b', "1234", pin) == ""

    def test_without_a_pin_nothing_is_unlocked(self, away, tmp_path):
        assert "Set a PIN" in away.unlock('a', "1234", PinStore(str(tmp_path / "none.json"))) and not away.unlocked('a')


def call(app, host, method, path, body=None, cookie=None):
    """One request that comes from host."""
    sent = body if isinstance(body, bytes) else json.dumps(body).encode() if body is not None else b""
    waiting, out = [{'type': 'http.request', 'body': sent, 'more_body': False}], []

    async def receive():
        return waiting.pop() if waiting else {'type': 'http.disconnect'}

    async def send(message):
        out.append(message)
    headers = [(b"host", b"x"), (b"content-type", b"application/json"), (b"x-forwarded-for", b"192.168.0.9")]
    if cookie:
        headers.append((b"cookie", f"{COOKIE}={cookie}".encode()))
    asyncio.run(app({'type': 'http', 'http_version': '1.1', 'method': method, 'path': path, 'raw_path': path.encode(), 'query_string': b"",
                     'headers': headers, 'client': (host, 5000), 'server': ("x", 8081), 'scheme': 'https', 'root_path': ""}, receive, send))
    answer = b"".join(m.get('body', b"") for m in out if m['type'] == 'http.response.body')
    return out[0]['status'], json.loads(answer) if answer[:1] in (b"{", b"[") else answer


class TestApi:
    OUT, HOME = "10.86.53.2", "192.168.0.20"

    @pytest.fixture
    def phone(self, qapp, tmp_path, away, pin):
        bridge = RemoteBridge(PairingManager(str(tmp_path / "devices.json")))
        cookie = bridge.pairing.confirm(*bridge.pairing.start('Pixel'))
        other = bridge.pairing.confirm(*bridge.pairing.start('Other'))
        bridge.away, bridge.pin = away, pin
        device = bridge.pairing.who(cookie)
        away.turn(True)
        away.invite(device, IP)
        server = ApiServerThread(bridge)

        def ask(path, body=None, host=self.OUT, cookie=cookie):
            return call(server.app, host, "GET" if body is None else "POST", path, body, cookie)
        ask.bridge, ask.other, ask.device = bridge, other, device
        return ask

    def test_a_phone_with_its_own_key_gets_in(self, phone):
        assert phone("/api/state")[0] == 200

    def test_others_do_not(self, phone, away):
        assert phone("/api/state", cookie=None)[0] == 401
        assert phone("/api/state", cookie=phone.other)[0] == 401            # Paired, but through somebody else's tunnel
        assert phone("/api/state", host="10.86.53.9")[0] == 401
        away.turn(False)
        assert phone("/api/state")[0] == 401 and phone("/api/state", host=self.HOME)[0] == 200

    def test_no_pairing_from_outside(self, phone):
        for step in ("start", "confirm", "cancel"):
            assert phone(f"/api/pair/{step}", {'name': "x"})[0] == 403
        assert phone("/api/pair/start", {'name': "x"}, host=self.HOME)[0] == 200

    INTERRUPTS = [*(f"/api/system/{a}" for a in sorted(SYSTEM_ACTIONS)), "/api/docker/stop/a1", "/api/docker/restart/a1",
                  "/api/control/quit", "/api/control/restart", "/api/screen/tap", "/api/chat/answer"]

    @pytest.mark.parametrize("path", INTERRUPTS)
    def test_what_interrupts_the_server_needs_the_pin(self, phone, path):
        body = {'id': 1, 'yes': True}
        status, answer = phone(path, body)
        assert status == 403 and answer['detail']['pin'] is True
        assert phone(path, body, host=self.HOME)[0] == 200                  # At home it is as it was
        assert phone("/api/away/unlock", {'pin': "0000"})[0] == 422 and phone(path, body)[0] == 403
        assert phone("/api/away/unlock", {'pin': "1234"})[0] == 200 and phone(path, body)[0] == 200

    def test_the_rest_does_not(self, phone):
        assert set(CONTAINER_ACTIONS) == {'start', 'stop', 'restart'}
        for path, body in (("/api/control/next", {}), ("/api/docker/start/a1", {}), ("/api/screen/dark", {'value': True}),
                           ("/api/chat/answer", {'id': 1, 'yes': False})):
            assert phone(path, body)[0] == 200

    def test_without_a_pin_it_is_refused(self, phone, pin):
        pin.clear()
        status, answer = phone("/api/system/reboot", {})
        assert status == 403 and answer['detail']['pin'] is False and "Set one" in answer['detail']['text']

    def test_the_dashboard_says_who_comes_in(self, phone, clock):
        came = []
        phone.bridge.sig_away.connect(came.append)
        phone("/api/state")
        phone("/api/state")
        assert came == ["Pixel"]
        clock.now += QUIET_S + 1
        phone("/api/state")
        assert came == ["Pixel"] * 2

    def test_the_screen_says_so_and_a_removed_phone_loses_its_key(self, phone, qtbot, app):
        app.bridge.sig_away.emit("Pixel")
        assert any("Pixel" in str(n) for n in app.notices.all())
        app.away, app.bridge.pairing = phone.bridge.away, phone.bridge.pairing
        phone.bridge.pairing.removed = app._phone_removed
        phone.bridge.pairing.remove(phone.device)
        assert phone("/api/state")[0] == 401
        qtbot.waitUntil(lambda: not app.away.has(phone.device))


def test_no_agent_can_get_at_it(app):
    from options import OPTIONS
    names = " ".join([*OPTIONS, *app.commands.table, *(c.usage for c in app.commands.table.values())])
    assert not any(word in names for word in ("away", "wireguard", "vpn"))
    assert AwayDialog.private and AwayCodeDialog.private


def at_once(fetch, then=None, failed=None):
    """Stands in for DashboardApp._load."""
    found = fetch()
    if then:
        then(found)


class TestSheet:
    @pytest.fixture
    def phones(self):
        return [{'id': i, 'name': f"Phone {i}"} for i in 'abcd']

    def test_on_a_code_and_off(self, qtbot, away, phones, monkeypatch):
        shown = []
        monkeypatch.setattr(AwayCodeDialog, 'exec', lambda self: shown.append(self))
        monkeypatch.setattr('ui.dialogs.away.ask', lambda *a, **k: True)
        sheet = AwayDialog(away, lambda: phones, lambda: IP, at_once)
        qtbot.addWidget(sheet)
        sheet.show()
        assert not sheet._states['a'][1].isEnabled()
        sheet.switch.click()
        assert away.on and sheet.state.text() == "On" and "192.168" in sheet.hint.text() or sheet.hint.text()
        sheet._states['a'][1].click()
        assert away.has('a') and len(shown) == 1 and sheet._states['a'][1].text() == "New code"
        sheet.switch.click()
        assert not away.on and not sheet.switch.isChecked()

    def test_says_what_is_wrong(self, qtbot, away, system, phones):
        sheet = AwayDialog(away, lambda: phones, lambda: IP, at_once)
        qtbot.addWidget(sheet)
        sheet.port.setText("80")
        sheet.use.click()
        assert "between" in sheet.problem.text()
        system.fails = "systemctl enable"
        sheet.switch.click()
        assert "refused" in sheet.problem.text() and not sheet.switch.isChecked()

    @pytest.mark.parametrize("size", ["normal", "large"])
    def test_fits(self, qapp, away, phones, size):
        from styles import board_theme
        away.turn(True)
        settings = away.invite('a', IP)
        theme.set_text_size(size)
        qapp.setStyleSheet(board_theme())
        try:
            for sheet in (AwayDialog(away, lambda: phones, lambda: IP, at_once), AwayCodeDialog("Phone", settings)):
                sheet.show()
                QApplication.processEvents()
                assert sheet.turner.isHidden() and sheet.body.width() <= sheet.scroll_area.viewport().width()
                sheet.grab()
                sheet.close()
        finally:
            theme.set_text_size("normal")
            qapp.setStyleSheet("")
