"""What scripts/try-permissions.sh runs in each container: the real sudo, as an ordinary user with a password."""
import subprocess
import sys

sys.path.insert(0, '/work')
import permissions as p

PASSWORD = "a pass: wörd"
FILE = '/etc/sudoers.d/nuc-dashboard'
NEEDS = p.Needs(services=['ssh', 'getty@tty1', 'bad name', 'x, ALL', 'docker'], drives=['sda', 'nvme0n1', '../etc'])
bad = 0


def root(command, password=PASSWORD):
    """Something as root with the password, as a person would on a keyboard."""
    return subprocess.run(['sudo', '-k', '-S', '-p', '', 'sh', '-c', command], input=f"{password}\n", text=True, capture_output=True)


def may(*command):
    """Whether sudo runs this without a password. The programs are stand-ins. `sudo -l` with a command won't do: it says yes to
    what still asks for a password."""
    return subprocess.run(['sudo', '-n', *command], capture_output=True).returncode == 0


def check(what, good):
    """One line per thing that has to hold."""
    global bad
    bad += not good
    print("ok     " if good else "FAILED ", what)


def refuses(error, *args, **more):
    """Whether allow() refuses with this kind of exception."""
    try:
        p.allow(*args, **more)
    except p.NotAllowed as e:
        return type(e) is error and PASSWORD not in str(e)
    return False


version = subprocess.run(['sudo', '--version'], capture_output=True, text=True)
print((version.stdout + version.stderr).splitlines()[0])
nothing = p.look(NEEDS)
check("nothing at first", nothing == p.State())
check("a wrong password is refused", refuses(p.NotAllowed, ['power'], NEEDS, "wrong", nothing))
check("and leaves no file", root(f"test -e {FILE}").returncode != 0)

p.allow(['power', 'updates', 'services', 'drives'], NEEDS, PASSWORD, nothing)
state = p.look(NEEDS)
check(f"four kinds allowed: {sorted(state.kinds)}", state.kinds == {'power', 'updates', 'services', 'drives'} and not state.everything)
print(root(f"cat {FILE}").stdout.strip())
check("the file is root's and read-only", root(f"stat -c '%U %a' {FILE}").stdout.strip() == "root 440")
check("no leftovers", root("ls -A /etc/sudoers.d | grep -c '^.nuc'").stdout.strip() == "0")
for command in (['reboot'], ['shutdown', 'now'], ['apt-get', 'update'], ['apt-get', 'upgrade', '-y'], ['systemctl', 'restart', 'ssh'],
                ['systemctl', 'restart', 'getty@tty1'], ['smartctl', '-H', '-A', '-j', '/dev/sda']):
    check("may " + " ".join(command), may(*command))
for command in (['reboot', '-f'], ['shutdown', '-r', 'now'], ['apt-get', 'install', 'x'], ['apt-get', 'upgrade', '-y', '-o', 'x=y'],
                ['systemctl', 'restart', 'cron'], ['systemctl', 'restart', 'ssh', 'cron'], ['systemctl', 'stop', 'ssh'], ['systemctl', 'restart', 'x,'],
                ['smartctl', '-H', '-A', '-j', '/dev/sdb'], ['cat', '/etc/shadow'], ['sh']):
    check("not " + " ".join(command), not may(*command))

more = p.Needs([*NEEDS.services, 'nginx'], NEEDS.drives)
check("a new service shows as partly", p.look(more).partly == {'services'})
p.allow(['updates'], NEEDS, PASSWORD, state)
check("taken back one by one", p.look(NEEDS).kinds == {'updates'})
p.allow(['updates', 'docker'], NEEDS, PASSWORD, p.look(NEEDS))
check("docker waits for a restart", p.look(NEEDS).waiting and p.look(NEEDS).kinds == {'updates'})
p.allow(['updates'], NEEDS, PASSWORD, p.look(NEEDS))
check("and can be taken back", not p.look(NEEDS).waiting)
p.allow([], NEEDS, PASSWORD, p.look(NEEDS))
check("nothing left: no file", p.look(NEEDS) == p.State() and root(f"test -e {FILE}").returncode != 0)

root(f"echo '# mine' > {FILE}; chmod 440 {FILE}")
check("somebody's own file stays", refuses(p.SomebodysOwn, ['power'], NEEDS, PASSWORD, nothing) and "# mine" in root(f"cat {FILE}").stdout)
p.allow(['power'], NEEDS, PASSWORD, nothing, replace=True)
check("until they agree", p.look(NEEDS).kinds == {'power'})

root("echo 'someone ALL=(ALL:ALL) NOPASSWD: ALL' > /etc/sudoers.d/zz; chmod 440 /etc/sudoers.d/zz")
full = p.look(NEEDS)
check("full sudo is seen", full.everything and refuses(p.NotAllowed, ['power'], NEEDS, PASSWORD, full))
p.allow(['updates'], NEEDS, "typed by mistake", p.State())      # sudo doesn't ask, so the password is never read
check("a password nobody read is nowhere", root("grep -rc 'typed by' /etc/sudoers.d | grep -v ':0'").stdout == "")
root("rm -f /etc/sudoers.d/zz")
p.allow([], NEEDS, PASSWORD, p.look(NEEDS))
root("echo '# loose' > /etc/sudoers.d/loose; chmod 644 /etc/sudoers.d/loose")
p.allow(['power'], NEEDS, PASSWORD, p.look(NEEDS))
check("another file with a loose mode is no reason to refuse", may('reboot'))
root("echo 'someone ALL=(ALL:ALL) ALL' > /etc/sudoers.d/zz; chmod 440 /etc/sudoers.d/zz")
check("a later rule that asks is seen", not may('reboot') and p.look(NEEDS).kinds == frozenset())
root("rm /etc/sudoers.d/zz; mv /usr/sbin/usermod /usr/sbin/away; printf '#!/bin/sh\nexit 10\n' > /usr/sbin/usermod; chmod 755 /usr/sbin/usermod")
check("a group that can't be changed changes nothing", refuses(p.NotAllowed, ['docker', 'updates'], NEEDS, PASSWORD, p.look(NEEDS))
      and p.look(NEEDS).kinds == {'power'} and may('reboot') and not may('apt-get', 'update'))
root("mv /usr/sbin/away /usr/sbin/usermod; mv /usr/bin/mv /usr/bin/mv.away")
check("nor does one that can't be written", refuses(p.NotAllowed, ['docker', 'updates'], NEEDS, PASSWORD, p.look(NEEDS))
      and p.look(NEEDS).kinds == {'power'} and not p.look(NEEDS).waiting)
root("/usr/bin/mv.away /usr/bin/mv.away /usr/bin/mv")
check("and nothing is left behind", root("ls -A /etc/sudoers.d | grep -c '^.nuc'").stdout.strip() == "0")
print("all good" if not bad else f"{bad} failed")
