"""Phone pairing and the API's default-deny rule."""
import asyncio
import json
import os
import stat

import pytest

from api_server import COOKIE, ApiServerThread, RemoteBridge
from pairing import CODE_TTL, LOCKOUT, MAX_ATTEMPTS, PairingError, PairingManager


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def pairing(tmp_path, clock):
    return PairingManager(str(tmp_path / "devices.json"), clock)


def wrong(code):
    return "000000" if code != "000000" else "111111"


class TestPairingManager:
    def test_pairs_with_the_right_code_and_survives_a_restart(self, pairing, tmp_path):
        request, code = pairing.start("  My   phone ")
        token = pairing.confirm(request, code)
        path = str(tmp_path / "devices.json")
        again = PairingManager(path)
        assert again.check(token)
        assert again.devices()[0]['name'] == "My phone"
        assert token not in open(path).read()
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600

    def test_unknown_and_missing_tokens_are_refused(self, pairing):
        assert not pairing.check(None)
        assert not pairing.check("")
        assert not pairing.check("nope")

    def test_code_works_once(self, pairing):
        request, code = pairing.start("a")
        pairing.confirm(request, code)
        with pytest.raises(PairingError):
            pairing.confirm(request, code)

    def test_code_expires(self, pairing, clock):
        request, code = pairing.start("a")
        clock.now += CODE_TTL
        with pytest.raises(PairingError, match="expired"):
            pairing.confirm(request, code)

    def test_guessing_locks_pairing_for_a_while(self, pairing, clock):
        request, code = pairing.start("a")
        for _ in range(MAX_ATTEMPTS):
            with pytest.raises(PairingError):
                pairing.confirm(request, wrong(code))
        with pytest.raises(PairingError):
            pairing.confirm(request, code)
        with pytest.raises(PairingError, match="Too many"):
            pairing.start("a")
        clock.now += LOCKOUT
        pairing.start("a")

    def test_the_code_only_works_for_the_phone_that_asked(self, pairing):
        _, code = pairing.start("a")
        with pytest.raises(PairingError):
            pairing.confirm("someone-else", code)

    def test_one_request_at_a_time_until_cancelled(self, pairing):
        request, _ = pairing.start("a")
        with pytest.raises(PairingError, match="Another phone"):
            pairing.start("b")
        pairing.cancel("not-mine")
        with pytest.raises(PairingError):
            pairing.start("b")
        pairing.cancel(request)
        pairing.start("b")

    def test_removed_phones_lose_access(self, pairing):
        token = pairing.confirm(*pairing.start("a"))
        assert pairing.remove(pairing.devices()[0]['id'])
        assert not pairing.check(token)

    def test_damaged_file_means_nobody_is_paired(self, tmp_path):
        path = tmp_path / "devices.json"
        path.write_text("{broken")
        assert PairingManager(str(path)).devices() == []


def call(app, method, path, body=None, cookie=None):
    """One request straight into the ASGI app; returns (status, headers, body)."""
    path, _, query = path.partition("?")
    sent = []
    headers = [(b"host", b"nuc")] + ([(b"cookie", f"{COOKIE}={cookie}".encode())] if cookie else [])
    payload = json.dumps(body).encode() if body is not None else b""
    messages = [{'type': 'http.request', 'body': payload, 'more_body': False}]

    async def receive():
        return messages.pop(0) if messages else {'type': 'http.disconnect'}

    async def send(message):
        sent.append(message)

    asyncio.run(app({'type': 'http', 'asgi': {'version': '3.0'}, 'http_version': '1.1', 'method': method,
                     'scheme': 'https', 'path': path, 'raw_path': path.encode(), 'query_string': query.encode(),
                     'root_path': '', 'headers': headers, 'client': ('10.0.0.2', 1), 'server': ('nuc', 8081)},
                    receive, send))
    start = next(m for m in sent if m['type'] == 'http.response.start')
    data = b"".join(m.get('body', b'') for m in sent if m['type'] == 'http.response.body')
    return start['status'], {k.decode().lower(): v.decode() for k, v in start['headers']}, data


@pytest.fixture
def server(qapp, pairing):
    bridge = RemoteBridge(pairing)
    return bridge, ApiServerThread(bridge).app


class TestApiAccess:
    def test_every_api_route_but_pairing_needs_a_paired_phone(self, server):
        bridge, app = server
        fired = []
        for sig in (bridge.sig_system_action, bridge.sig_quit_app, bridge.sig_speedtest,
                    bridge.sig_show_page, bridge.sig_turn, bridge.sig_container_action):
            sig.connect(lambda *a: fired.append(a))
        checked = 0
        for route in app.routes:
            if route.path.startswith("/api/") and not route.path.startswith("/api/pair/"):
                path = route.path.replace("{index}", "1").replace("{action}", "restart").replace("{container_id}", "x")
                for method in route.methods - {'HEAD'}:
                    assert call(app, method, path)[0] == 401, path
                    assert call(app, method, path, cookie="wrong")[0] == 401, path
                    checked += 1
        assert checked >= 8
        assert fired == []

    def test_the_page_stays_public_and_docs_are_off(self, server):
        _, app = server
        assert call(app, "GET", "/")[0] == 200
        assert call(app, "GET", "/openapi.json")[0] == 404
        assert call(app, "GET", "/docs")[0] == 404

    def test_pairing_a_phone_opens_the_api(self, server):
        bridge, app = server
        shown = []
        bridge.sig_pair_code.connect(lambda name, code: shown.append((name, code)))
        status, _, body = call(app, "POST", "/api/pair/start", {'name': "Test phone"})
        assert status == 200
        request = json.loads(body)['request']
        name, code = shown[0]
        assert name == "Test phone" and code not in body.decode()

        assert call(app, "POST", "/api/pair/confirm", {'request': request, 'code': wrong(code)})[0] == 403
        status, headers, _ = call(app, "POST", "/api/pair/confirm", {'request': request, 'code': code})
        assert status == 200
        cookie = headers['set-cookie']
        for flag in ("HttpOnly", "Secure", "SameSite=strict"):
            assert flag in cookie
        token = cookie.split("=", 1)[1].split(";")[0]
        assert call(app, "GET", "/api/state", cookie=token)[0] == 200

    def test_malformed_pairing_requests_are_refused_cleanly(self, server):
        _, app = server
        assert call(app, "POST", "/api/pair/confirm")[0] == 403
        assert call(app, "POST", "/api/pair/confirm", ["x"])[0] == 403
        assert call(app, "POST", "/api/pair/confirm", {'request': "é", 'code': "é"})[0] == 403
