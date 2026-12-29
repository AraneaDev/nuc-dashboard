# Update and remove

## Update

Run the line you installed it with again:

```bash
wget -qO- https://raw.githubusercontent.com/AraneaDev/nuc-dashboard/master/install.sh | bash
```

It downloads what changed and restarts the dashboard. Your settings, history and paired phones stay. The [changelog](../../CHANGELOG.md) says what is new.

If you changed files in `~/nuc-dashboard` yourself, the update stops and leaves them alone.

## Stop it for a while

```bash
systemctl --user stop dashboard.service
systemctl --user start dashboard.service
```

## Remove it

1. Did you use it [away from home](../use/away.md)? Turn that off first in Settings, **Phones**, so that the VPN and its firewall rules go too.
2. Keep it from starting: `~/nuc-dashboard/install.sh --remove`
3. Delete `~/nuc-dashboard`, the program, and `~/.nuc-dashboard`, your settings and history.

The system packages stay, because other programs may use them.
