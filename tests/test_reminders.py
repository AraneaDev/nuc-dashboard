"""Reminders: reading times, repeating, being due, appointments, and everywhere they show."""
from datetime import datetime

import pytest

from moments import following, read_when, when_words
from pagebook import Refused
from reminders import Reminders

NOW = datetime(2026, 12, 29, 14, 0).timestamp()        # A Tuesday


def at(*when):
    return datetime(*when).timestamp()


class TestWhen:
    @pytest.mark.parametrize("said, when, every, text", [
        ("in 20m Tea", at(2026, 12, 29, 14, 20), "", "Tea"),
        ("20m Tea", at(2026, 12, 29, 14, 20), "", "Tea"),
        ("in 2 hours call mum", at(2026, 12, 29, 16), "", "call mum"),
        ("in an hour x", at(2026, 12, 29, 15), "", "x"),
        ("1h30m Oven", at(2026, 12, 29, 15, 30), "", "Oven"),
        ("20:00 Bins out", at(2026, 12, 29, 20), "", "Bins out"),
        ("8:00 Bins", at(2026, 12, 30, 8), "", "Bins"),
        ("at 8pm Bins", at(2026, 12, 29, 20), "", "Bins"),
        ("tomorrow 8:00 Bins", at(2026, 12, 30, 8), "", "Bins"),
        ("tomorrow at 8 Bins", at(2026, 12, 30, 8), "", "Bins"),
        ("tomorrow Bins", at(2026, 12, 30, 9), "", "Bins"),
        ("tonight Film", at(2026, 12, 29, 20), "", "Film"),
        ("tonight 21:30 Film", at(2026, 12, 29, 21, 30), "", "Film"),
        ("on thursday 19:00 Bins", at(2026, 12, 31, 19), "", "Bins"),
        ("tuesday 9:00 Later than now", at(2027, 1, 5, 9), "", "Later than now"),
        ("every thursday 19:00 Bins", at(2026, 12, 31, 19), "week", "Bins"),
        ("every day 7:30 Pills", at(2026, 12, 30, 7, 30), "day", "Pills"),
        ("every weekday at 9 Stand up", at(2026, 12, 30, 9), "weekday", "Stand up"),
        ("2027-01-03 10:00 Party", at(2027, 1, 3, 10), "", "Party"),
        ("3 january 10:00 Party", at(2027, 1, 3, 10), "", "Party"),
        ("20:00 3 eggs for the cake", at(2026, 12, 29, 20), "", "3 eggs for the cake"),
        ("tomorrow Monday report", at(2026, 12, 30, 9), "", "Monday report"),
    ])
    def test_reads(self, said, when, every, text):
        assert read_when(said.split(), NOW) == (when, every, text.split())

    @pytest.mark.parametrize("said", ["", "Buy milk", "in a while", "30 february x", "every so often x"])
    def test_refuses(self, said):
        with pytest.raises(Refused):
            read_when(said.split(), NOW)

    def test_coming_round(self):
        assert following(at(2026, 1, 31, 8), 'month', at(2026, 2, 1)) == at(2026, 2, 28, 8)
        assert following(at(2026, 1, 31, 8), 'month', at(2026, 3, 1)) == at(2026, 3, 31, 8)
        assert following(at(2026, 12, 25, 9), 'weekday', at(2026, 12, 25, 9)) == at(2026, 12, 28, 9)
        assert following(at(2026, 3, 22, 8), 'week', at(2026, 3, 22, 9)) == at(2026, 3, 29, 8)     # Summer time began
        assert following(at(2026, 1, 1, 8), 'day', at(2026, 6, 1, 9)) == at(2026, 6, 2, 8)
        assert following(at(2026, 1, 1, 8), 'day', at(2026, 1, 1, 8)) == at(2026, 1, 2, 8)

    def test_words(self):
        assert when_words(at(2026, 12, 29, 20), NOW) == "20:00"
        assert when_words(at(2026, 12, 30, 8), NOW, 'day') == "Tomorrow 08:00, every day"
        assert when_words(at(2026, 12, 31, 19), NOW, 'week') == "Thu 31 Dec 19:00, every Thursday"


@pytest.fixture
def box(qapp, tmp_path):
    clock = [NOW]
    made = Reminders(str(tmp_path / "r.json"), clock=lambda: clock[0])
    made.now, made.heard = clock, []
    made.came.connect(lambda r: made.heard.append(r['text']))
    return made


class TestKeeping:
    def test_due_until_done_and_kept(self, box, tmp_path):
        box.add("Tea", NOW + 60)
        box.look()
        assert box.due() == [] and box.heard == []
        box.now[0] += 61
        box.look()
        box.look()
        assert [r['text'] for r in box.due()] == ["Tea"] and box.heard == ["Tea"]
        again = Reminders(str(tmp_path / "r.json"), clock=lambda: box.now[0])
        assert [r['text'] for r in again.due()] == ["Tea"]
        box.done(1)
        assert box.all() == []

    def test_later_keeps_the_rhythm(self, box):
        box.add("Bins", at(2026, 12, 31, 19), 'week')
        box.now[0] = at(2026, 12, 31, 19, 1)
        box.look()
        box.later(1, 600)
        assert box.due() == [] and box.all()[0]['at'] == at(2026, 12, 31, 19, 11)
        box.now[0] = at(2026, 12, 31, 19, 12)
        box.look()
        box.done(1)
        assert box.all()[0]['at'] == at(2027, 1, 7, 19)

    def test_missed_while_off(self, box):
        box.add("Pills", NOW + 60)
        box.now[0] += 86400
        box.look()
        assert box.heard == ["Pills"]

    def test_refuses(self, box):
        for wrong in (("", NOW + 60), ("x" * 201, NOW + 60), ("x", NOW - 1), ("x", NOW + 9e9)):
            with pytest.raises(Refused):
                box.add(*wrong)
        with pytest.raises(Refused):
            box.done(9)

    def test_the_31st_and_the_clock_time_stay(self, box):
        box.now[0] = at(2026, 1, 30, 12)
        month, day = box.add("Rent", at(2026, 1, 31, 8), 'month'), box.add("Pills", at(2026, 3, 27, 2, 30), 'day')
        seen = {month['id']: [], day['id']: []}
        for _ in range(4):
            for key, times in seen.items():
                r = next(r for r in box.all() if r['id'] == key)
                times.append(datetime.fromtimestamp(r['at']))
                box.done(key)
        assert [(d.month, d.day) for d in seen[month['id']]] == [(1, 31), (2, 28), (3, 31), (4, 30)]
        assert (seen[day['id']][-1].hour, seen[day['id']][-1].minute) == (2, 30)

    def test_a_number_is_never_used_again(self, box, tmp_path):
        tea = box.add("Tea", at(2026, 12, 29, 15))
        box.done(tea['id'])
        assert box.add("Medicine", at(2026, 12, 29, 16))['id'] != tea['id']
        for r in box.all():
            box.remove(r['id'])
        assert Reminders(str(tmp_path / "r.json"), clock=lambda: NOW).add("New", NOW + 99)['id'] == 3
        box.put_back(tea)
        assert [r['text'] for r in box.all()] == ["Tea"]

    def test_appointments(self, box, tmp_path):
        event = {'calendar': "a", 'start': NOW + 3600, 'end': NOW + 7200, 'whole': False, 'title': "Dentist", 'place': "Utrecht"}
        box.read_events([event, {**event, 'title': "Holiday", 'whole': True}])
        assert box.due() == []
        box.now[0] += 1801
        box.look()
        assert box.heard == ["Dentist"] and box.due()[0]['place'] == "Utrecht" and box.all() == []
        box.done(box.due()[0]['id'])
        assert box.due() == [] and "Dentist" not in str(box.all())
        again = Reminders(str(tmp_path / "r.json"), clock=lambda: box.now[0])
        again.read_events([event])
        assert again.due() == []

    def test_an_appointment_goes_by_itself(self, box):
        box.read_events([{'calendar': "a", 'start': NOW + 60, 'end': NOW + 7200, 'whole': False, 'title': "Call", 'place': ""}])
        assert box.heard == ["Call"]
        box.now[0] += 3600
        box.look()
        assert box.due() == []
