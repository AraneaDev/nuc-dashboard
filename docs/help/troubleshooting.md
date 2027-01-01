# Troubleshooting

Start with these three. They say most of what there is to know:

```bash
cd ~/nuc-dashboard
scripts/nucdash checkup
systemctl --user status dashboard.service
tail -n 50 ~/.nuc-dashboard/dashboard.log
```

Nothing here helps? [Make a report](report.md) and open an issue with it.

## The dashboard

**It doesn't start.** Run `./run.sh` in a terminal on the machine itself and read what it says.

**"could not connect to display".** There is no desktop session. Log in on the screen first, also when you start it over SSH.

**It closed and came back.** systemd starts it again whenever it stops. `systemctl --user stop dashboard.service` keeps it closed.

**The Containers page is empty.** Docker isn't installed, or your user [may not use it](permissions.md#on-the-screen).

**No TVs or speakers.** They have to be on the same network, and the firewall has to let UDP port 5353 in.

**The database is large.** Stop the dashboard, run `venv/bin/python scripts/compact-db.py`, and start it again. It makes a backup first.

## The phone

**The connection is refused.** Check that the dashboard runs, and that the firewall lets the phone in: `sudo ufw allow 8081/tcp`. If the log says "No phone app", run `scripts/make-certs.sh` and restart the dashboard.

**The warning about the certificate stays.** On an iPhone, check the [last step](../use/phone.md#trust-the-certificate): the certificate also has to be trusted. If the machine got another address, [renew the certificate](../use/phone.md#renew-the-certificate).

**"Can't reach the dashboard…" stays.** The phone is probably on another network, such as the one for guests.

**It has an old look.** Close the app completely and open it again.

## The assistant

**"No agent here yet".** Settings, **Assistant**, **AI agents** says what is missing. **Look again** checks at once.

**A block on a view says "It took too long" or "It failed".** The command behind it didn't work. Tap the block to read the command, and ask the assistant to change it. "The sandbox didn't start" or "can't be limited here" means that [commands](../customize/views.md#commands) can't run on this machine.

## Report a problem

Open an [issue](https://github.com/AraneaDev/nuc-dashboard/issues) with what `scripts/nucdash checkup` says and the lines around it from the log. Take out names and addresses first. Something that could harm others goes through the [security policy](../../SECURITY.md) instead.
