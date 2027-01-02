# Command line

`~/nuc-dashboard/scripts/nucdash` talks to the dashboard while it runs. A change shows on the screen at once.

```bash
cd ~/nuc-dashboard
scripts/nucdash status             # How the server is doing
scripts/nucdash help               # Every command
scripts/nucdash undo               # Take back the last change
```

## Look

`show` tells what the dashboard knows, which makes it handy in scripts:

```bash
scripts/nucdash show containers
scripts/nucdash show weather
scripts/nucdash page list
```

`why facts cpu` tells what the dashboard knows about a busy processor. [Why something went wrong](../use/causes.md) has the rest.

`scripts/nucdash look` shows your [background, colours and corners](look.md), and also works when the dashboard is stopped.

## Change a setting

`get` lists all settings with their limits. `reset` brings back the standard value.

```bash
scripts/nucdash get
scripts/nucdash set crypto.coins BTC ETH SOL
scripts/nucdash set services.check_list nginx docker
scripts/nucdash set location.units imperial
scripts/nucdash reset display.hold_minutes
```

`services.check_list` has the systemd services that give an alert when they stop. Without a list of your own it watches Docker and SSH, when they are installed.

## Make a page

`view` makes a page from a description with figures, charts and buttons. A `-` at the end reads the description from a file:

```bash
scripts/nucdash view blocks
scripts/nucdash view make - < page.json
```

[Pages the assistant designs](views.md) explains the description.

## Do something

```bash
scripts/nucdash page open news
scripts/nucdash timer 10m
scripts/nucdash note "Milk and bread"
scripts/nucdash remote Kitchen volume 30
scripts/nucdash music play moby
scripts/nucdash music shuffle
scripts/nucdash container restart grafana
scripts/nucdash backup                         # One file with your settings, in the folder chosen for it
scripts/nucdash dark
```

`scripts/nucdash report` makes a [report](../help/report.md) for when something goes wrong. It also works when the dashboard doesn't run.

These act at once, without asking. Rebooting, the PIN and pairing phones are only possible on the screen.

Only your own user can use this command: it goes through `~/.nuc-dashboard/control.sock`, which nobody else can open.
