"""Doing something to the server from the window, and what the screen and the phones say about it."""
import pytest

from tests.test_touch import app, until  # noqa: F401


def wait_for(app, state):
    assert until(lambda: app.bridge.action['state'] == state)


def test_a_container_restarts(app):
    app._last_data['containers'] = [{'id': 'abc', 'name': "grafana"}]
    app.docker_mgr.restart_container.return_value = True
    app.phone._container('restart', 'abc')
    assert app.bridge.action['message'] == app.alert_overlay.message == "Restarting grafana…"
    wait_for(app, 'done')
    app.docker_mgr.restart_container.assert_called_once_with('abc')
    assert app.bridge.action['message'] == app.alert_overlay.message == "grafana restarted"


@pytest.mark.parametrize("answer,said", [(False, "the dashboard's log says why."), ((False, "Sudo not available"), "Sudo not available")])
def test_what_does_not_work_is_said(app, answer, said):
    app.net_mon.restart_service.return_value = answer
    app.actions.restart_docker()
    wait_for(app, 'failed')
    assert app.bridge.action['message'] == f"That didn't work: {said}"


def test_updates_run_once_at_a_time(app):
    app.sys_control.update_system.return_value = (True, "Updates installed")
    app.actions.install_updates()
    app.actions.install_updates()
    wait_for(app, 'done')
    app.sys_control.update_system.assert_called_once()
    assert not app.actions._updating


def test_a_speed_test(app, monkeypatch):
    import measures
    monkeypatch.setattr(measures, 'run_speedtest', lambda: {'download': 9e7, 'upload': 2e7, 'ping': 12})
    app.measures.run_speedtest()
    assert app.bridge.speedtest['running']
    assert until(lambda: not app.bridge.speedtest['running'])
    app.db.save_speedtest.assert_called_once_with(90, 20, 12)
    monkeypatch.setattr(measures, 'run_speedtest', lambda: None)
    app.measures.run_speedtest()
    assert until(lambda: app.bridge.speedtest['failed'])


def test_logs_of_a_container(app, monkeypatch):
    import sheets
    shown = []

    class Dialog:
        def __init__(self, title, text, _parent):
            shown.append((title, text))

        def exec(self):
            pass
    monkeypatch.setattr(sheets, 'LogDialog', Dialog)
    app.docker_mgr.get_container_logs.return_value = "a line"
    app.sheets.logs('0123456789abcdef')
    assert until(lambda: bool(shown))
    assert shown == [("Logs for 0123456789ab", "a line")]


def test_a_phone_turns_the_page_and_holds_it(app):
    before = app.stack.currentIndex()
    app.bridge.sig_turn.emit(1)
    assert until(lambda: app.stack.currentIndex() != before)
    assert app.rotation.held
