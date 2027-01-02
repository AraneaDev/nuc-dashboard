"""Which figures give an alert, and how often."""
import pytest

from services import AlertService


@pytest.fixture
def alerts(reset_config):
    """The service, what it said, and a clock to move."""
    said, now = [], [1000.0]
    service = AlertService(lambda alert: said.append(alert.message), clock=lambda: now[0])
    return service, said, now


def test_only_above_the_limit(alerts):
    service, said, _now = alerts
    service.check(cpu=90, ram=95, disk=90, temp=85)
    assert said == []
    service.check(cpu=91, ram=96, disk=91, temp=86)
    assert said == ["HIGH CPU LOAD: 91.0%", "HIGH MEMORY: 96.0%", "DISK FULL: 91.0%", "HIGH CPU TEMP: 86.0C"]


def test_the_same_alert_waits(alerts):
    """Each on its own: a full disk doesn't keep a busy processor quiet."""
    service, said, now = alerts
    service.check(cpu=99)
    now[0] += 299
    service.check(cpu=99, disk=99)
    assert said == ["HIGH CPU LOAD: 99.0%", "DISK FULL: 99.0%"]
    now[0] += 1
    service.check(cpu=98, disk=99)
    assert said[2:] == ["HIGH CPU LOAD: 98.0%"]


def test_a_service_that_stays_down_is_not_repeated_every_minute(alerts):
    service, said, now = alerts
    for _minute in range(5):
        service.check_service('ssh', False)
        service.check_service('docker', True)
        now[0] += 60
    assert said == ["SERVICE DOWN: SSH"]
    service.check_service('ssh', False)
    assert len(said) == 2


def test_limits_follow_the_settings_at_once(alerts):
    from config import ConfigManager
    service, said, _now = alerts
    ConfigManager().set_nested('alerts', 'cpu_threshold', value=50)
    service.check(cpu=60)
    assert said == ["HIGH CPU LOAD: 60.0%"]


def test_a_zero_typed_into_the_config_means_the_usual(alerts):
    from config import ConfigManager
    service, said, _now = alerts
    ConfigManager().set_nested('alerts', 'cpu_threshold', value=0)
    ConfigManager().set_nested('alerts', 'cooldown_seconds', value=0)
    service.check(cpu=60)
    assert said == []
    service.check(cpu=99)
    service.check(cpu=99)
    assert said == ["HIGH CPU LOAD: 99.0%"]
