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

    @pytest.mark.parametrize("name", ["debug-shell", "debug-shell.service", "emergency", "rescue.target", "reboot.target", "multi-user.target", "systemd-poweroff",
                                      "systemd-kexec", "ssh.socket", "backup.timer", "nas.mount"])
    def test_what_opens_a_root_shell_or_stops_the_machine_never_goes_in(self, name):
        """An agent can suggest what is watched."""
        assert commands('services', Needs([name, "nginx.service"]), find) == ["/usr/sbin/systemctl restart nginx"]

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
        assert listed(said("(root) NOPASSWD: /a, PASSWD: /b")) == [(True, "/a"), (False, "/b")]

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

    def test_the_last_rule_that_fits_decides(self):
        """As in sudo itself: a file that is read later can ask for a password after all."""
        ours = [f"(root) NOPASSWD: {c}" for c in commands('power', NEEDS, find)]
        assert state(*ours, "(ALL : ALL) ALL") == State() and state("(ALL : ALL) ALL", *ours).kinds == {'power'}
        assert not state("(ALL) NOPASSWD: ALL", "(ALL : ALL) ALL").everything
        assert not state("(ALL) NOPASSWD: ALL, !/usr/sbin/reboot").everything and 'power' not in state("(ALL) NOPASSWD: ALL, !/usr/sbin/reboot").kinds
        assert state("(ALL) NOPASSWD: ALL, !/usr/sbin/reboot").may('updates')

    def test_sudo_that_never_asks(self):
        text = "Matching Defaults entries for you on box:\n    env_reset, !authenticate\n\n" + said("(ALL : ALL) ALL")
        assert look(NEEDS, lambda: text, lambda: (False, False), find).everything

    def test_one_command_of_a_kind_is_enough_for_its_button(self):
        some = state("(root) NOPASSWD: /usr/sbin/systemctl restart docker", "(root) NOPASSWD: /usr/sbin/reboot")
        assert some.may('services', "systemctl restart docker") and some.may('power', "reboot")
        assert not some.may('services') and not some.may('power', "shutdown now") and some.new['services'] == ("ssh",) and some.names['services'] == ("ssh", "docker")

    def test_a_program_that_is_not_there_is_not_allowed(self, monkeypatch):
        monkeypatch.setattr(permissions, 'where', lambda _: None)
        monkeypatch.setattr(permissions.shutil, 'which', lambda _: None)
        assert not permissions.allowed(['smartctl', '-H'])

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

        class Sudo:
            returncode = 0

            def __init__(self, command, **more):
                seen.update(more, command=command)

            def communicate(self, data, timeout):
                seen['input'] = data
        monkeypatch.setattr(permissions.subprocess, 'Popen', Sudo)
        assert real_sudo(["text", "", "", "you"], PASSWORD) == 0
        assert seen['input'] == f"{PASSWORD}\n".encode() and seen['stdout'] == seen['stderr'] == subprocess.DEVNULL
        assert PASSWORD not in str(seen['command']) + str(seen['env']) and seen['command'][:2] == ['sudo', '-k']

    @pytest.mark.parametrize("code, kind", [(1, NotAllowed), (43, SomebodysOwn), (44, NotAllowed), (45, NotAllowed), (47, NotAllowed), (48, NotAllowed)])
    def test_what_goes_wrong_is_told(self, code, kind):
        with pytest.raises(kind) as caught:
            self.ask(code)
        assert type(caught.value) is kind and PASSWORD not in str(caught.value) and ("password" in str(caught.value)) == (code == 1)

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
