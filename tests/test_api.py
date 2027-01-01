"""Remote API: the /api/state snapshot and the routes the phone app calls."""

import time
from datetime import datetime

import pytest

from api_server import PhoneApp, RemoteBridge
from phone_state import build_phone, build_state


@pytest.fixture
def bridge(qapp):
    b = RemoteBridge()
    b.thresholds = lambda: {'cpu_threshold': 90, 'ram_threshold': 90, 'temp_threshold': 85}
    return b


def sample_data():
    return {
        'cpu': 95.0,
        'cpu_history': [10.0] * 400,
        'ram': {'total': 32e9, 'available': 16e9, 'percent': 50.0},
        'ram_history': [50.0] * 10,
        'temp': [60.0, 62.0],
        'temp_history': [[60.0, 61.0], [62.0, 63.0]],
        'load_avg': [1.0, 0.5, 0.25],
        'uptime': 90000,
        'disk_detailed': [
            {'device': '/dev/sda1', 'mountpoint': '/', 'fstype': 'ext4', 'total': 1e12, 'free': 1e11, 'percent': 92.0},
            {'device': '//nas/share', 'mountpoint': '/mnt/nas', 'fstype': 'cifs', 'total': 4e12, 'free': 1e11, 'percent': 97.0},
        ],
        'containers': [
            {'id': 'a1', 'name': 'web-app', 'image': 'nginx', 'status': 'running', 'cpu_perc': 1.25, 'mem_usage': 50e6},
            {'id': 'b2', 'name': 'web-db', 'image': 'postgres', 'status': 'exited', 'cpu_perc': 0, 'mem_usage': 0},
        ],
        'ping': True,
        'news': [
            {'title': 'Older', 'link': 'https://x/1', 'published': time.time() - 7200, 'summary': 'a ' * 200},
            {'title': 'Newer', 'link': 'https://x/2', 'published': time.time() - 60, 'summary': 'Short', 'image_url': 'https://x/i.jpg'},
        ],
        'system_logs': [
            {'timestamp': datetime(2026, 9, 26, 10, 0, 0), 'level': 'info', 'source': 'cron', 'message': 'ran  job'},
            {'timestamp': datetime(2026, 9, 26, 11, 0, 0), 'level': 'ERROR', 'source': 'kernel', 'message': 'bad'},
        ],
        'crypto': {'bitcoin': {'eur': 70000, 'eur_24h_change': -1.5, 'eur_24h_vol': 2e10}},
        'coins': ('bitcoin', 'nexo'), 'coin_histories': {'bitcoin': list(range(300))},
        'fx': {'usd': 1.1},
        'fx_history_api': [{'date': '2026-01-01', 'rate': 1.0}, {'date': '2026-06-01', 'rate': 1.1}],
    }


class TestBuildState:
    def test_empty_data_is_not_ready(self, bridge):
        state = build_state({}, bridge)
        assert state['ready'] is False
        assert state['containers'] == []
        assert state['weather'] is None

    def test_findings_and_tone(self, bridge):
        state = build_state(sample_data(), bridge)
        sys = state['system']
        assert sys['tone'] == 'fault'
        assert sys['findings'][0]['text'] == "System disk is 92% full"
        assert sys['cpu_warn'] is True
        assert sys['uptime'] == "1 day, 1 h"

    def test_remote_disk_meter_is_toned_but_not_flagged(self, bridge):
        disks = {d['name']: d for d in build_state(sample_data(), bridge)['system']['disks']}
        assert disks['NAS']['tone'] is None
        assert disks['NAS']['meter_tone'] == 'fault'
        assert disks['System disk']['tone'] == 'fault'

    def test_histories_are_trimmed(self, bridge):
        state = build_state(sample_data(), bridge)
        assert len(state['system']['cpu_history']) == 300
        assert state['system']['temp_history'] == [61.0, 63.0]
        bitcoin = state['markets'][0]
        assert len(bitcoin['history']) == 90
        assert bitcoin['history'][-1] == 299

    def test_containers_are_preformatted(self, bridge):
        web, db = build_state(sample_data(), bridge)['containers']
        assert web == {'id': 'a1', 'name': 'web-app', 'image': 'nginx', 'status': 'running',
                       'running': True, 'cpu': "1.2%", 'mem': "50 MB"}
        assert db['running'] is False and db['mem'] == "–"

    def test_news_keeps_the_kiosks_order(self, bridge):
        news = build_state(sample_data(), bridge)['news']
        assert [a['title'] for a in news] == [a['title'] for a in sample_data()['news']]
        newer = next(a for a in news if a['title'] == 'Newer')
        assert newer['summary'] == 'Short' and newer['image_url'] == 'https://x/i.jpg'

    def test_logs_newest_first_and_normalised(self, bridge):
        logs = build_state(sample_data(), bridge)['logs']
        assert logs[0] == {'time': '11:00:00', 'level': 'ERROR', 'source': 'kernel', 'message': 'bad'}
        assert logs[1]['level'] == 'INFO' and logs[1]['message'] == 'ran job'

    def test_markets(self, bridge):
        rows = {r['key']: r for r in build_state(sample_data(), bridge)['markets']}
        assert rows['bitcoin']['price'] == "€70,000"
        assert rows['bitcoin']['change'] == -1.5
        assert rows['eurusd']['price'] == "$1.1000"
        assert rows['eurusd']['change'] == pytest.approx(10.0)
        assert rows['nexo']['price'] == "–"

    def test_bridge_state_is_included(self, bridge):
        bridge.kiosk_page = 3
        bridge.set_speedtest(down=400, up=40, ping=10, when=time.time())
        bridge.set_action("Restarting web-app…", 'busy')
        bridge.set_action("Done", 'done')
        state = build_state(sample_data(), bridge)
        assert state['kiosk_page'] == 3
        assert state['network']['speedtest']['when_text'] == "Tested just now"
        assert state['action']['id'] == 2 and state['action']['state'] == 'done'


class TestRoutes:
    def test_remote_routes_exist(self, bridge):
        app = PhoneApp(bridge).app
        routes = {(m, r.path) for r in app.routes for m in getattr(r, 'methods', None) or ()}
        for expected in [
            ('GET', '/api/state'), ('GET', '/api/stats'),
            ('POST', '/api/control/page/{page}'), ('POST', '/api/speedtest'),
            ('POST', '/api/system/{action}'), ('POST', '/api/docker/{action}/{container_id}'),
            ('GET', '/api/docker/logs/{container_id}'),
        ]:
            assert expected in routes
        assert any(r.path == '/assets' for r in app.routes)

    def test_install_routes_exist(self, bridge):
        app = PhoneApp(bridge).app
        paths = {r.path for r in app.routes}
        assert {'/ca.crt', '/{name}.png', '/manifest.json', '/sw.js'} <= paths


class TestRemoteDevices:
    @pytest.fixture
    def api(self, bridge, tmp_path):
        import json

        from api_server import PhoneApp
        from cast import Device
        from pairing import PairingManager
        from tests.test_pairing import call
        bridge.pairing = PairingManager(str(tmp_path / "devices.json"))
        cookie = bridge.pairing.confirm(*bridge.pairing.start('Phone'))
        bridge.devices = lambda: [Device('tv', "Living room", host="10.0.0.5", online=True, volume=30, tv_remote=True)]
        bridge.stations = lambda: [("NPO Radio 2", "https://radio.example/2"), ("My own", "https://radio.example/own")]
        bridge.asked = []
        bridge.sig_remote.connect(lambda *a: bridge.asked.append(a))
        app = PhoneApp(bridge).app

        def ask(method, path, paired=True):
            status, _, body = call(app, method, path, cookie=cookie if paired else None)
            return status, json.loads(body)
        return ask

    def test_state_lists_devices_and_stations(self, api):
        remote = api("GET", "/api/state")[1]['remote']
        assert remote['devices'][0]['name'] == "Living room" and remote['devices'][0]['volume'] == 30
        assert remote['stations'][0]['logo'].startswith("https://")
        assert remote['stations'][1]['letters'] == "MO"
        assert "radio.example" not in str(remote)

    def test_actions_reach_the_dashboard(self, api, bridge):
        assert api("POST", "/api/remote/tv/stop", paired=False)[0] == 401
        asked = [('tv', "play-pause", ""), ('tv', "volume", "40"), ('tv', "station", "KINK"), ('tv', "key", "HOME")]
        for device, action, value in asked:
            assert api("POST", f"/api/remote/{device}/{action}?value={value}")[0] == 200
        assert bridge.asked == asked

    def test_refuses_what_it_does_not_know(self, api, bridge):
        for path in ("tv/explode", "tv/volume?value=loud", "tv/key?value=DELETE", "gone/stop"):
            assert api("POST", "/api/remote/" + path)[0] == 404
        assert bridge.asked == []


class TestServer:
    """Whatever happens to the phone app, the dashboard goes on: an exception that leaves a QThread ends the program."""

    @pytest.fixture
    def thread(self, bridge, monkeypatch, tmp_path):
        import api_server
        monkeypatch.setattr(api_server, 'kept', lambda *names: str(tmp_path.joinpath(*names)))
        return PhoneApp(bridge)

    def test_without_a_certificate(self, thread, monkeypatch, caplog):
        import api_server
        monkeypatch.setattr(api_server.uvicorn, 'run', lambda *a, **k: pytest.fail("It should not start"))
        thread.run()
        assert "make-certs.sh" in caplog.text

    def test_with_its_port_taken(self, thread, monkeypatch, tmp_path, caplog):
        import api_server
        (tmp_path / "certs").mkdir()
        for name in ("cert.pem", "key.pem"):
            (tmp_path / "certs" / name).write_text("")

        def taken(*_args, **_options):
            raise SystemExit(1)      # What uvicorn does then
        monkeypatch.setattr(api_server.uvicorn, 'run', taken)
        thread.run()
        assert "The phone app stopped" in caplog.text

    def test_an_unknown_control_is_refused(self, bridge, tmp_path):
        from pairing import PairingManager
        from tests.test_pairing import call
        bridge.pairing = PairingManager(str(tmp_path / "devices.json"))
        cookie = bridge.pairing.confirm(*bridge.pairing.start('Phone'))
        app, turned = PhoneApp(bridge).app, []
        bridge.sig_turn.connect(turned.append)
        assert [call(app, "POST", f"/api/control/{a}", cookie=cookie)[0] for a in ("next", "prev", "explode")] == [200, 200, 404]
        assert turned == [1, -1]

    def test_a_report_only_goes_to_a_paired_phone_and_once_there_is_one(self, bridge, tmp_path):
        from pairing import PairingManager
        from tests.test_pairing import call
        bridge.pairing = PairingManager(str(tmp_path / "devices.json"))
        cookie, app = bridge.pairing.confirm(*bridge.pairing.start('Phone')), PhoneApp(bridge).app
        assert call(app, "GET", "/api/report", cookie=cookie)[0] == 404 and not build_phone({}, bridge)['report']
        bridge.report = "## The report"
        assert call(app, "GET", "/api/report")[0] == 401 and build_phone({}, bridge)['report'] is True
        assert call(app, "GET", "/api/report", cookie=cookie)[2] in (b"## The report", "## The report")
