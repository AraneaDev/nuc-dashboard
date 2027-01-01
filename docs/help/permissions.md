# Allow it more

The dashboard runs as your own user and works without any of this. A part that isn't allowed says so on the screen. `scripts/nucdash checkup` shows what is missing.

## Containers

Let your user talk to Docker, then restart the machine:

```bash
sudo usermod -aG docker $USER
```

Anyone who may use Docker can become root on that machine. Decide whether you want that for this user.

## Rebooting and updates

The buttons to reboot, shut down, install updates and restart services use `sudo` without a password. So do [views](../customize/views.md) that show how healthy a drive is. To allow exactly those, run `sudo visudo -f /etc/sudoers.d/nuc-dashboard` and put this line in it, with your own user name in place of `you`:

```text
you ALL=(root) NOPASSWD: /usr/bin/true, /usr/sbin/reboot, /usr/sbin/shutdown now, /usr/bin/apt-get update, /usr/bin/apt-get upgrade -y, /usr/bin/systemctl restart *, /usr/sbin/smartctl --version, /usr/sbin/smartctl -H -A -j /dev/*
```

Restart the dashboard to let it notice.

## Away from home

[Away from home](../use/away.md) sets up a VPN and firewall rules, which the line above doesn't cover. It needs full `sudo` without a password. Every program of your user can then become root, so only do this on a machine that you use for nothing else.

## The sandbox

Codex and Antigravity only run inside a sandbox, so that they can't reach your files:

```bash
sudo apt install bubblewrap
```

Ubuntu 23.10 and newer can refuse such a sandbox. **AI agents** in Settings then says "This system refuses its sandbox". This allows it for bubblewrap alone:

```bash
sudo apt install apparmor-profiles
sudo cp /usr/share/apparmor/extra-profiles/bwrap-userns-restrict /etc/apparmor.d/
sudo systemctl reload apparmor
```

Claude needs no sandbox: the dashboard starts it without any tools of its own.

[Commands on a view](../customize/views.md#commands) run in such a sandbox too, whichever agent wrote them. They also need systemd to limit their memory.
