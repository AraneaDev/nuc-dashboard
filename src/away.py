"""
The phone app away from home, through a WireGuard tunnel of our own.

Only one UDP port faces the internet, and it answers nobody without a key. Every paired phone gets its own key and its
own address in the tunnel; a filter in front of Docker's rules lets those addresses reach the phone app and nothing
else on this machine or the network. What interrupts the server asks for the PIN there.

Neither an agent nor the command line can change any of this, so none of it is in options.py or commands.py. The file
holds this machine's key. A phone's own key is only in the code it scans and is not kept.
"""

import base64
import json
import logging
import re
import secrets
import shutil
import socket
import subprocess
import threading
import time

from files import kept, write_private
from pagebook import Refused

logger = logging.getLogger(__name__)

AWAY_FILE = kept("away.json")
LINK = "nucdash0"           # The name of the tunnel's network interface
UNIT = f"wg-quick@{LINK}"
NETWORK = "10.86.53."       # This machine is .1, phones come after it
MOST_PHONES = 20
PORT, APP_PORT = 51820, 8081
MTU = 1280                  # Small enough for every mobile network
UNLOCKED_S = 600            # How long the PIN counts for a phone
TRIES, CLOSED_S = 5, 3600   # Wrong PINs before nobody away gets another try, and for how long
QUIET_S = 1800              # After this long without a word a phone counts as newly connected

# In front of everything Docker does with a packet (raw, -300), so a published container can't be reached either
FILTER = f"""table inet nucdash_away {{}}
delete table inet nucdash_away
table inet nucdash_away {{
    chain arriving {{
        type filter hook prerouting priority -300; policy accept;
        iifname "{LINK}" jump phones
    }}
    chain phones {{
        fib daddr type local tcp dport {APP_PORT} accept
        drop
    }}
    chain passing {{
        type filter hook forward priority -300; policy accept;
        oifname "{LINK}" drop
    }}
}}
"""

# systemd loads the filter first, and without it the tunnel doesn't start. wg-quick may not do that: AppArmor keeps it from the file
FIRST = f"""[Service]
ExecStartPre=/usr/sbin/nft -f /etc/wireguard/{LINK}.nft
ExecStopPost=-/usr/sbin/nft delete table inet nucdash_away
"""


class AwayError(Exception):
    """The system refused; the message is safe to show."""


def _sudo(command: list[str], text: str | None = None) -> str:
    """Run one command as root and give what it says. text goes in at its other end, so keys never show in a list of
    processes or in the log."""
    try:
        done = subprocess.run(['sudo', '-n', *command], input=text, capture_output=True, text=True, timeout=30)
    except (subprocess.SubprocessError, OSError) as e:
        raise AwayError(f"{command[0]} didn't work: {type(e).__name__}") from None
    if done.returncode:
        logger.error(f"{' '.join(command[:4])} failed: {done.stderr.strip()[-300:]}")
        raise AwayError("The system refused that. The dashboard's log says why.")
    return done.stdout


def _pair_of_keys() -> tuple[str, str]:
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey  # Only for phones away from home
    key = X25519PrivateKey.generate()
    return tuple(base64.b64encode(k).decode() for k in (key.private_bytes_raw(), key.public_key().public_bytes_raw()))


def home_address() -> str:
    """This machine's address at home: the one phones use, also from outside. Empty without a network."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("1.1.1.1", 53))      # Sends nothing; it only looks up the way there
            return s.getsockname()[0]
    except OSError:
        return ""


def is_ip(text: str | None) -> bool:
    """Whether this is an IPv4 address."""
    return bool(re.fullmatch(r"(25[0-5]|2[0-4]\d|1?\d?\d)(\.(25[0-5]|2[0-4]\d|1?\d?\d)){3}", text or ""))


def _is_name(text: str) -> bool:
    return len(text) <= 253 and bool(re.fullmatch(r"([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]*[a-z0-9]", text))


class Away:
    """Who may come in from outside. Everything that calls the system takes a moment: use it on a side thread."""

    def __init__(self, path: str = AWAY_FILE, run=_sudo, clock=time.time, home=home_address):
        self._path, self._run, self._clock, self._home = path, run, clock, home
        self._lock = threading.RLock()          # For what is kept
        self._system = threading.RLock()        # One change of the system at a time
        self._unlocked: dict[str, float] = {}   # Device id -> until when its PIN counts
        self._seen: dict[str, float] = {}       # Device id -> when it last asked something through the tunnel
        self._kept = self._load()

    def _load(self) -> dict:
        kept_now = {'on': False, 'address': "", 'port': PORT, 'opened': 0, 'key': "", 'phones': {}, 'wrong': 0, 'closed_until': 0, 'told': ""}
        try:
            with open(self._path) as f:
                found = json.load(f)
            return {**kept_now, **{k: v for k, v in found.items() if k in kept_now}}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError) as e:
            logger.error(f"Could not read who may come in from outside: {type(e).__name__}")
        return kept_now

    def _keep(self, **changes):
        with self._lock:
            self._kept = {**self._kept, **changes}
            write_private(self._path, self._kept)

    # -- how it stands ---------------------------------------------------------------
    @property
    def on(self) -> bool:
        """Whether phones can come in."""
        return self._kept['on']

    @property
    def address(self) -> str:
        """The name or address people chose; empty for whatever the internet sees."""
        return self._kept['address']

    @property
    def port(self) -> int:
        """The UDP port that the router has to pass on."""
        return self._kept['port']

    def has(self, device: str) -> bool:
        """Whether this phone got a code."""
        return device in self._kept['phones']

    def seen(self, device: str) -> float:
        """When it last used the app through the tunnel, since the dashboard started; 0 for never."""
        return self._seen.get(device, 0.0)

    def handshakes(self) -> dict[str, float]:
        """When each phone's key was last used, straight from WireGuard. Tells whether the router passes it on."""
        if not self.on:
            return {}
        times = dict(row.split("\t") for row in self._run(['wg', 'show', LINK, 'latest-handshakes']).splitlines() if row.count("\t") == 1)
        return {device: float(times.get(p['public']) or 0) for device, p in self._kept['phones'].items()}

    def outdated(self, public_ip: str | None) -> list[str]:
        """Phones whose code has an address that is no longer ours."""
        now = self.address or public_ip
        return [d for d, p in self._kept['phones'].items() if p['address'] != now] if self.address or is_ip(public_ip) else []

    def moved(self, public_ip: str | None) -> bool:
        """True once for every new address that leaves phones behind."""
        if not self.on or self.address or not is_ip(public_ip) or public_ip == self._kept['told'] or not self.outdated(public_ip):
            return False
        self._keep(told=public_ip)
        return True

    # -- changing it -----------------------------------------------------------------
    def _settings(self) -> str:
        """What wg-quick reads."""
        k = self._kept
        parts = [f"[Interface]\nAddress = {NETWORK}1/24\nListenPort = {k['port']}\nPrivateKey = {k['key']}\nMTU = {MTU}\n"]
        parts += [f"[Peer]\nPublicKey = {p['public']}\nPresharedKey = {p['shared']}\nAllowedIPs = {p['ip']}/32\n" for p in k['phones'].values()]
        return "\n".join(parts)

    def _write(self):
        for name, text in ((f"{LINK}.nft", FILTER), (f"{LINK}.conf", self._settings())):
            path = f"/etc/wireguard/{name}"
            self._run(['sh', '-c', f"umask 077; cat > {path}.new && mv {path}.new {path}"], text)

    def _door(self, port: int, is_open: bool):
        """Both firewalls have to agree, where they run."""
        rule = f"{port}/udp"
        if shutil.which('ufw'):
            self._run(['ufw', *([] if is_open else ['delete']), 'allow', rule])
        if shutil.which('firewall-cmd') and self._firewalld():
            for more in ([], ['--permanent']):
                self._run(['firewall-cmd', *more, f"--{'add' if is_open else 'remove'}-port={rule}"])

    def _firewalld(self) -> bool:
        try:
            return self._run(['firewall-cmd', '--state']).strip() == 'running'
        except AwayError:
            return False

    def _shut(self):
        """Everything closed. Each step is tried, whatever the ones before it did."""
        trouble = None
        for step in (lambda: self._run(['systemctl', 'disable', '--now', UNIT]),
                     lambda: self._kept['opened'] and self._door(self._kept['opened'], False)):
            try:
                step()
            except AwayError as e:
                trouble = e
        if trouble:
            raise trouble
        self._keep(opened=0)

    def turn(self, on: bool):
        """Open it, or close it and disconnect everyone."""
        with self._system:
            if not on:
                self._keep(on=False)        # First: from here on the app refuses them, whatever the system does
                self._unlocked.clear()
                self._shut()
                logger.info("Phones can't come in from outside any more")
                return
            if not self._kept['key']:
                self._keep(key=_pair_of_keys()[0])
            try:
                self._write()
                folder = f"/etc/systemd/system/{UNIT}.service.d"
                self._run(['sh', '-c', f"mkdir -p {folder} && cat > {folder}/nucdash.conf"], FIRST)
                self._run(['systemctl', 'daemon-reload'])
                self._run(['systemctl', 'enable', UNIT])
                self._run(['systemctl', 'restart', UNIT])
                self._keep(opened=self.port)
                self._door(self.port, True)
            except AwayError:
                try:
                    self._shut()
                except AwayError:
                    logger.error("Could not close everything again")
                raise
            self._keep(on=True)
            logger.info("Phones can come in from outside")

    def choose(self, address: str, port: int):
        """Another address (empty: the one the internet sees) or port. Phones need a new code after it."""
        address = address.strip().lower().rstrip(".")
        if address and not (is_ip(address) or _is_name(address)):
            raise Refused("That is not a name or an address, like home.example.com or 203.0.113.7.")
        if not 1024 <= port <= 65535:
            raise Refused("The port has to be between 1024 and 65535.")
        with self._system:
            was_on, other = self.on, port != self.port
            if was_on and other:
                self.turn(False)
            phones = {d: {**p, 'address': "" if other else p['address']} for d, p in self._kept['phones'].items()}
            self._keep(address=address, port=port, phones=phones, told="")
            if was_on and other:
                self.turn(True)

    def _tell_wireguard(self):
        """New or removed phones, without disturbing the others."""
        self._write()
        if self.on:
            self._run(['systemctl', 'reload', UNIT])

    def invite(self, device: str, public_ip: str | None) -> str:
        """Settings with a new key for this phone, to show as a code once. A key it had before stops working."""
        address, home = self.address or public_ip, self._home()
        if not self.on:
            raise Refused("Turn it on first.")
        if not home:
            raise Refused("The dashboard has no network right now.")
        if not (is_ip(address) or _is_name(address or "")):
            raise Refused("The address of your connection isn't known yet. Try again in a minute, or type it in.")
        with self._system:
            before = self._kept['phones']
            taken = {p['ip'] for d, p in before.items() if d != device}
            ip = next((f"{NETWORK}{n}" for n in range(2, 2 + MOST_PHONES) if f"{NETWORK}{n}" not in taken), None)
            if not ip:
                raise Refused("There is no room for another phone. Remove one first.")
            private, public = _pair_of_keys()
            shared = base64.b64encode(secrets.token_bytes(32)).decode()
            self._unlocked.pop(device, None)
            self._keep(phones={**before, device: {'ip': ip, 'public': public, 'shared': shared, 'address': address}})
            try:
                self._tell_wireguard()
            except AwayError:
                self._keep(phones=before)
                raise
            from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
            ours = base64.b64encode(X25519PrivateKey.from_private_bytes(base64.b64decode(self._kept['key'])).public_key().public_bytes_raw())
            return (f"[Interface]\nPrivateKey = {private}\nAddress = {ip}/32\nMTU = {MTU}\n\n[Peer]\nPublicKey = {ours.decode()}\n"
                    f"PresharedKey = {shared}\nEndpoint = {address}:{self.port}\nAllowedIPs = {home}/32\n")

    def keep_only(self, devices: set[str]):
        """Take the keys of phones that are no longer paired. The app refuses those already."""
        with self._system:
            left = {d: p for d, p in self._kept['phones'].items() if d in devices}
            if len(left) != len(self._kept['phones']):
                self._keep(phones=left)
                self._tell_wireguard()

    # -- the phone app asks -------------------------------------------------------------
    @staticmethod
    def covers(host: str | None) -> bool:
        """Whether this address is one in the tunnel."""
        return (host or "").startswith(NETWORK)

    def lets_in(self, host: str, device: str | None) -> bool:
        """A phone only gets in with its own key: one phone's pairing doesn't work with another one's tunnel."""
        phone = self._kept['phones'].get(device or "")
        return bool(self.on and phone and phone['ip'] == host)

    def arrives(self, device: str) -> bool:
        """Note that it is there. True when it wasn't for a while."""
        now = self._clock()
        before, self._seen[device] = self._seen.get(device, 0.0), now
        return now - before > QUIET_S

    def unlocked(self, device: str) -> bool:
        """Whether its PIN still counts."""
        return self._clock() < self._unlocked.get(device, 0.0)

    def unlock(self, device: str, pin: str, store) -> str:
        """Take a PIN from a phone that is away. Gives "" when it was right, else what to say.

        Wrong ones are counted here and kept over a restart. The lock screen at home has its own count, so nobody
        outside can close that one."""
        with self._lock:
            now = self._clock()
            if not store.is_set:
                return "Set a PIN on the dashboard first."
            if now < self._kept['closed_until']:
                return f"Too many wrong PINs. Try again in {max(1, round((self._kept['closed_until'] - now) / 60))} minutes, or do it at home."
            if store.matches(pin):
                self._unlocked[device] = now + UNLOCKED_S
                if self._kept['wrong']:
                    self._keep(wrong=0)
                return ""
            wrong = self._kept['wrong'] + 1
            if wrong >= TRIES:
                self._keep(wrong=0, closed_until=now + CLOSED_S)
                logger.warning("Too many wrong PINs from a phone away from home")
                return "Too many wrong PINs. Try again in an hour, or do it at home."
            self._keep(wrong=wrong)
            return "That's not the PIN."
