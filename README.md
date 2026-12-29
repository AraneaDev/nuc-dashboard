# NUC Dashboard

A calm, full-screen dashboard for a small home server with a touch screen. It shows how the server is doing, runs your containers, and has the
weather, your calendar, the news, your TVs and speakers, and an AI assistant if you want one. Your phone becomes its remote control.

![Home: a large clock, the weather, and one sentence about the server](docs/home.png)

| | |
|---|---|
| ![System](docs/system.png) | ![Containers](docs/containers.png) |
| ![Calendar](docs/calendar.png) | ![Markets](docs/markets.png) |

It was made for an Intel NUC with an 8 inch screen of 1280x720, and runs on any Linux PC with a screen. Everything is drawn larger or smaller
to fit other screens; wide ones (16:9) are filled completely.

## Install

You need Ubuntu 24.04 or newer, or Debian 12 or newer, with a desktop that logs in by itself. Others work too, but there you install the system
packages yourself.

```bash
wget -qO- https://raw.githubusercontent.com/AraneaDev/nuc-dashboard/main/install.sh | bash
```

That puts the program in `~/nuc-dashboard`, installs what it needs, makes a certificate for the phone app, and starts the dashboard on the screen, now and after every login. The first
start asks where the weather is for and shows what your machine offers. `scripts/nucdash checkup` in that folder shows this again.

**Only trying it out?** End that line with `| bash -s -- --no-start`. Then `~/nuc-dashboard/run.sh --window` opens it in a window on your desktop.

**Rather look first?** Clone this repository, read `install.sh`, and run it from there. It does the same.

**A screen that is always on:** turn on automatic login, and turn off the screen lock and the blank screen in your desktop's settings. The
dashboard goes dark at night by itself.

### Update and remove

To update, run the same line again; your settings and history stay. `~/nuc-dashboard/install.sh --remove` keeps it from starting by itself.

To remove everything, also delete `~/nuc-dashboard` and `~/.nuc-dashboard`. Did you use it away from home? Turn that off first in Settings, Phones.

### Containers

They show when your user may use Docker: `sudo usermod -aG docker $USER`, then restart the machine. Who may use Docker can become root on that
machine, so decide whether you want that for this user.

### Rebooting and updates

Buttons for rebooting, shutting down, installing updates and restarting services need `sudo` without a password. Everything else works
without it. To allow only these, run `sudo visudo -f /etc/sudoers.d/nuc-dashboard` and put this in it, with your own user name:

```
you ALL=(root) NOPASSWD: /usr/bin/true, /usr/sbin/reboot, /usr/sbin/shutdown now, /usr/bin/apt-get update, /usr/bin/apt-get upgrade -y, /usr/bin/systemctl restart *
```

Then restart the dashboard. Use away from home sets up a VPN and a firewall and needs more than this: full `sudo` without a password.

## What it does

**The pages.** Swipe between them, or let them turn by themselves.

| Page | Shows |
|------|-------|
| Home | Clock, weather, and one sentence that says whether anything needs you |
| Remote | TVs, Chromecasts and speakers on your network: what plays, volume, radio, and a remote for Android TV |
| System | Processor, memory, temperature and disks over 10 minutes, a day or a week, and the busiest programs |
| Containers | Every Docker container, with start, stop, restart and logs |
| Network | Traffic, addresses, open ports and a speed test |
| Markets | Up to three coins you choose, in euros, and the euro in dollars |
| News | One story at a time over its photo: world, tech and AI |
| Logs | The system journal, with lines that say the same together, and the controls |
| AI | What is left of your limits at Claude, Codex and Antigravity |
| Calendar | Today and what is coming, from Google, Outlook or any other calendar with a private iCal link |

Add up to four pages of your own from widgets such as a timer, a note, photos, or websites to watch.

**It speaks up.** An alert when something is too hot, too full or stopped. A few times a day at most, a remark: a disk that fills up, a container that
leaks memory, rain around an appointment. In the morning, a short briefing.

**It remembers.** Reminders on the screen, from your phone, the chat or the command line.

**It goes dark at night,** and lights up only for something urgent.

**On your phone.** An app you pair once: swipe the page on the screen, type into it, control the music, share a photo or a link to it.
See the [guide to the phone app](MOBILE.md), also for using it away from home.

**An assistant.** Tap anywhere with two fingers and ask. It answers about what you see, and changes the dashboard for you. Anything that acts on the
server waits for your yes.

## Getting around

- **Swipe left or right:** another page.
- **Pull down from the top:** dark, volume, large text, reminders, settings, power and past alerts.
- **Tap** a figure, a list or a story: the details. Push a sheet down, or tap beside it, to close it.
- **Hold and carry** pages, containers, stations, quotes and the figures on Home to another place.
- **Tap with two fingers:** the assistant.

A page you touch stays for an hour; change that in Settings. With a keyboard: P for settings, S for power, Q to quit, Esc to close a sheet.

## Make it yours

Most of it is on the Settings sheet:

- **Data:** the place for the weather, Celsius or Fahrenheit, the coins, and the news feeds.
- **Radio:** the stations. Search a public list by name or kind of music, or give the address of a stream.
- **Assistant:** what it points out by itself, and which agents it found.
- **Display, Alerts, Refresh, Phones, Lock:** page times, large text, night hours, limits, paired phones and a PIN.

Everything can also be done with a command while it runs, and taken back:

```bash
scripts/nucdash help
scripts/nucdash set crypto.coins BTC ETH SOL
scripts/nucdash set services.check_list nginx docker
scripts/nucdash page time news 5m
scripts/nucdash undo
```

`scripts/nucdash get` lists every setting with its limits. They are kept in `~/.nuc-dashboard/config.json`. The dashboard writes to that
file, so stop it before you edit it by hand. Photos for the photo widget go in `~/.nuc-dashboard/photos`.

## The assistant

It uses a program you already have, with your own subscription: [Claude Code](https://code.claude.com), Codex or Antigravity. Install one,
run it once in a terminal to log in, and the dashboard finds it within a few minutes. **Settings, Assistant, AI agents** shows for each whether it
is ready and what it misses.

- They get one tool: the dashboard's own commands. No shell, no files.
- Codex and Antigravity run in a sandbox and need `sudo apt install bubblewrap`. Ubuntu 23.10 and newer can refuse such sandboxes; the
  dashboard then says so. This allows it for bubblewrap alone:
  ```bash
  sudo apt install apparmor-profiles
  sudo cp /usr/share/apparmor/extra-profiles/bwrap-userns-restrict /etc/apparmor.d/
  sudo systemctl reload apparmor
  ```
- What you ask, and the page you ask about, go to the company behind that agent. "Let the agent help" also sends the end of a log, without
  passwords, when something stops; turn it off on the same sheet. Your calendar stays out of it unless you allow it.

## What goes over the internet

No account, no tracking, and nothing is sent to the makers of this dashboard. It asks these for data:

| For | From |
|-----|------|
| Weather, finding a place | open-meteo.com (your place) |
| Prices | coingecko.com, frankfurter.app, exchangerate-api.com, cointelegraph.com |
| News and its photos | The feeds in Settings |
| Your public address, and whether the internet answers | ipify.org, and a ping to 8.8.8.8 |
| Radio: stations, logos, search | The stations themselves, radio-browser.info when you search |
| Calendars, websites to watch, the speed test, the assistant | Only when you set them up or start them |

## When something is wrong

- **It doesn't start:** `systemctl --user status dashboard.service`, or `./run.sh` to see what it says. The log is `~/.nuc-dashboard/dashboard.log`.
- **"could not connect to display":** it needs a desktop session on the machine itself, also when you start it over SSH.
- **No phone app:** run `scripts/make-certs.sh` and restart the dashboard. More in the [guide](MOBILE.md#troubleshooting).
- **No TVs or speakers:** they have to be on the same network, and the firewall has to let their announcements in (UDP port 5353).
- **It closed and came back:** systemd starts it again whenever it stops. `systemctl --user stop dashboard.service` keeps it closed.
- **The database is large:** stop the service, run `venv/bin/python scripts/compact-db.py`, and start it again.

## Join in

Reports, ideas and fixes are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md). How the code is put together is in [CLAUDE.md](CLAUDE.md), what changed in
[CHANGELOG.md](CHANGELOG.md), and how it is kept safe in [SECURITY.md](SECURITY.md).

[MIT licence](LICENSE). Fonts, libraries and services have their own terms: [THIRD-PARTY.md](THIRD-PARTY.md).
