# Allow it more

The dashboard runs as your own user and works without any of this. A part that isn't allowed says so on the screen. `scripts/nucdash checkup` shows what is missing.

## On the screen

Open Settings, Lock and tap **Choose** under "What it may do". A button on Controls or the power sheet that isn't allowed yet opens the same sheet.

![Five switches for what the dashboard may do, and a field for the password](../images/permissions.webp)

| Switch | What it allows |
|--------|----------------|
| Reboot and shut down | `reboot` and `shutdown now` |
| Install updates | `apt-get update` and `apt-get upgrade -y` |
| Restart services | `systemctl restart` for the services the dashboard watches, Docker and the network, each by name |
| Health of the drives | `smartctl -H -A -j` for each drive in this machine, for [views](../customize/views.md) |
| Containers | Puts your user in the group `docker`. Counts after a reboot |

Choose, type the password you log in with and tap **Change**. To take something back, switch it off and do the same. Your user has to be allowed to use `sudo`.

- The password goes to `sudo` and nowhere else. The dashboard doesn't keep it or write it in its log.
- What you allow goes in `/etc/sudoers.d/nuc-dashboard`, as whole commands. `visudo` checks it first, and when something is wrong everything stays as it was.
- It counts for every program of your user, not only for the dashboard.
- Anyone who may use Docker can become root on that machine. Decide whether you want that for this user.
- The sheet names every service and drive. When you add a service to watch, it says that this one isn't allowed yet.
- It only changes its own file. What `/etc/sudoers` or another file allows stays allowed, and the sheet says so.
- When your user can do everything with `sudo` without a password already, there is nothing to choose.

## With commands

For containers, run this and reboot:

```bash
sudo usermod -aG docker $USER
```

For the rest, run `sudo visudo -f /etc/sudoers.d/nuc-dashboard` and put in the lines you want, with your own user name in place of `you`. Use one line for each service and drive:

```text
you ALL=(root) NOPASSWD: /usr/sbin/reboot "", /usr/sbin/shutdown now
you ALL=(root) NOPASSWD: /usr/bin/apt-get update, /usr/bin/apt-get upgrade -y
you ALL=(root) NOPASSWD: /usr/bin/systemctl restart docker
you ALL=(root) NOPASSWD: /usr/sbin/smartctl -H -A -j /dev/sda
```

The sheet leaves a file that you made yourself alone until you tell it to replace it.

## Away from home

[Away from home](../use/away.md) sets up a VPN and firewall rules, which the sheet doesn't cover. It needs full `sudo` without a password. Every program of your user can then become root, so only do this on a machine that you use for nothing else.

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
