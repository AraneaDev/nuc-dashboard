"""What may be done as root. The real sudo is only tried in containers: scripts/try-permissions.sh."""
import subprocess

import pytest

import permissions
from permissions import Needs, NotAllowed, SomebodysOwn, State, allow, commands, listed, look, text_of
from permissions import _sudo as real_sudo

NEEDS = Needs(["ssh", "docker"], ["sda"])
PASSWORD = "correct horse"


def find(program):
    return f"/usr/sbin/{program}"


def said(*rules):
    return "User you may run the following commands on box:\n" + "".join(f"    {rule}\n" for rule in rules)


def state(*rules, needs=NEEDS, groups=(False, False)):
    return look(needs, lambda: said(*rules), lambda: groups, find)


class TestFile:
    def test_every_line_is_one_whole_command(self):
        lines = text_of(permissions.KINDS, NEEDS, 1000, find).splitlines()
        assert lines[0].startswith("# Written by NUC Dashboard") and len(lines) == 8
        assert all(line.startswith("#1000 ALL=(root) NOPASSWD: /usr/sbin/") and "*" not in line and "," not in line for line in lines[1:])

    def test_only_what_was_chosen(self):
        assert "reboot" not in text_of(['updates'], NEEDS, 1000, find)
        assert text_of([], NEEDS, 1000, find) == "" == text_of(['docker'], NEEDS, 1000, find)

    @pytest.mark.parametrize("name", ["a b", "a,ALL", "a\nALL ALL=(ALL) NOPASSWD: ALL", "*", "", "-x", "../x", "a\\", "a:b", "a=b", "!a", "#1", "a\n"])
    def test_a_name_can_not_bring_anything_along(self, name):
        assert commands('services', Needs([name]), find) == [] == commands('drives', Needs([], [name]), find)

    def test_a_program_of_the_user_is_never_used(self):
        assert permissions.where('reboot', lambda path: path.startswith("/home")) is None
        assert commands('power', NEEDS, lambda program: None) == []


class TestReading:
    def test_nothing(self):
        assert state() == State() and look(NEEDS, lambda: "", lambda: (False, False), find) == State()

    def test_ours(self):
        rules = [f"(root) NOPASSWD: {c}" for kind in ('power', 'services') for c in commands(kind, NEEDS, find)]
        assert state(*rules).kinds == {'power', 'services'}

    def test_only_with_a_password_is_not_allowed(self):
        assert state("(ALL : ALL) ALL") == State()
        assert not listed(said("(root) NOPASSWD: /a, PASSWD: /b"))[1] - {"/a"}

    def test_everything(self):
        full = state("(ALL : ALL) ALL", "(ALL : ALL) NOPASSWD: ALL")
        assert full.everything and all(full.may(kind) for kind in ('power', 'updates', 'services', 'drives'))

    def test_root_without_a_password_says_nothing_about_docker(self):
        assert not state("(ALL) NOPASSWD: ALL").may('docker')

    def test_the_line_of_the_older_instructions_still_counts(self):
        old = ("(root) NOPASSWD: /usr/bin/true, /usr/sbin/reboot, /usr/sbin/shutdown now, /usr/sbin/apt-get update, "
               "/usr/sbin/apt-get upgrade -y, /usr/sbin/systemctl restart *, /usr/sbin/smartctl -H -A -j /dev/*")
        assert state(old).kinds == {'power', 'updates', 'services', 'drives'}

    def test_something_forbidden_is_not_allowed(self):
        assert 'services' not in state("(root) NOPASSWD: /usr/sbin/systemctl restart *, !/usr/sbin/systemctl restart ssh").kinds

    def test_only_as_another_user(self):
        assert state("(backup) NOPASSWD: ALL") == State()

    def test_a_service_added_later(self):
        assert state("(root) NOPASSWD: /usr/sbin/systemctl restart ssh").partly == {'services'}

    def test_docker_counts_after_a_restart(self):
        assert state(groups=(True, False)).waiting and not state(groups=(True, False)).may('docker')
        assert state(groups=(True, True)).may('docker')

    def test_and_so_does_taking_it_back(self):
        assert state(groups=(False, True)) == State(leaving=True)


class TestAsking:
    def ask(self, code=0, **more):
        sent = []
        allow(['power'], NEEDS, PASSWORD, more.pop('before', State()), run=lambda a, p: sent.append((a, p)) or code, find=find, **more)
        return sent[0]

    def test_the_password_goes_apart_from_the_rest(self):
        arguments, password = self.ask()
        assert password == PASSWORD and not any(PASSWORD in a for a in arguments)

    def test_it_only_goes_to_the_input_of_sudo(self, monkeypatch):
        seen = {}
        monkeypatch.setattr(permissions.subprocess, 'run', lambda command, **more: seen.update(more, command=command) or subprocess.CompletedProcess(command, 0))
        assert real_sudo(["text", "", "", "you"], PASSWORD) == 0
        assert seen['input'] == f"{PASSWORD}\n".encode() and seen['stdout'] == seen['stderr'] == subprocess.DEVNULL
        assert PASSWORD not in str(seen['command']) + str(seen['env']) and seen['command'][:2] == ['sudo', '-k']

    @pytest.mark.parametrize("code, kind", [(1, NotAllowed), (43, SomebodysOwn), (44, NotAllowed), (45, NotAllowed)])
    def test_what_goes_wrong_is_told(self, code, kind):
        with pytest.raises(kind) as caught:
            self.ask(code)
        assert type(caught.value) is kind and PASSWORD not in str(caught.value)

    def test_a_password_is_in_no_exception(self):
        def slow(arguments, password):
            raise subprocess.TimeoutExpired(['sudo'], 60, output=password)
        with pytest.raises(NotAllowed) as caught:
            allow(['power'], NEEDS, PASSWORD, State(), run=slow, find=find)
        assert caught.value.__suppress_context__ and PASSWORD not in str(caught.value)

    @pytest.mark.parametrize("password", ["", "a\nb", "a\0b"])
    def test_what_can_not_be_a_password_is_not_sent(self, password):
        with pytest.raises(NotAllowed):
            allow(['power'], NEEDS, password, State(), run=lambda *_: pytest.fail("sent"), find=find)

    def test_who_may_everything_changes_nothing(self):
        with pytest.raises(NotAllowed):
            self.ask(before=State(everything=True))

    @pytest.mark.parametrize("kinds, before, group", [
        (['docker'], State(), 'add'), (['docker'], State(waiting=True), ""), ([], State(waiting=True), 'drop'),
        ([], State(kinds=frozenset({'docker'})), 'drop'), (['power'], State(), "")])
    def test_the_group_for_docker(self, kinds, before, group):
        sent = []
        allow(kinds, NEEDS, PASSWORD, before, run=lambda a, p: sent.append(a) or 0, find=find)
        assert sent[0][2] == group
