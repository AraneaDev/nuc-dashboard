# Pages the assistant designs

Say what you want to see, and the assistant makes a page of it. Such a page is called a view.

![A view with the disk, the network over a day, three containers and a button](../images/view.webp)

## Ask for one

Tap with two fingers and ask, for example:

- "Make a page with my disk, the network of the last day and whether redis runs"
- "Put a button on it that restarts redis"
- "Make the chart larger"

The page opens as soon as it is there. **Undo** in the chat takes the change back. In **Arrange** you can move a view, put it in a group, give it another name or delete it, as with [your own pages](own-pages.md). You can have eight pages of your own, views included.

## Write one yourself

A view is a name and a list of blocks, as JSON:

```json
{
  "name": "My server",
  "group": "Home lab",
  "blocks": [
    {"type": "figure", "title": "Disk", "read": "disk /", "warn": 85},
    {"type": "chart", "title": "Network", "read": ["down", "up"], "range": "24h"},
    {"type": "list", "title": "Now", "read": ["uptime", "updates"]},
    {"type": "button", "title": "News", "do": ["page", "open", "news"]}
  ]
}
```

Keep it in a file, and give it to the [command line](command-line.md):

```bash
scripts/nucdash view blocks               # Everything a view can show on your machine
scripts/nucdash view check - < page.json  # Does it fit, and how will it look?
scripts/nucdash view make - < page.json
scripts/nucdash view show my-server       # The description, to change it
scripts/nucdash view change my-server - < page.json
```

When something is wrong, `view check` lists all of it at once.

## Blocks

| Block | What it shows | Columns and rows it needs |
| --- | --- | --- |
| `figure` | One number. With `warn` it turns amber above that number, or below it with `"<20"` | 2 by 1 |
| `chart` | One or two numbers over `10m`, `24h` or `7d` | 3 by 2 |
| `list` | Up to eight readings with their names, or all lines of one | 2 by 2 |
| `text` | A reading, or your own `text` of up to 300 characters | 2 by 1, longer text more |
| `button` | Does something when you tap it | 2 by 1 |
| `widget` | One of the [widgets](own-pages.md) | 2 by 2 |

A page has 6 columns and 4 rows, with room for 12 blocks. The blocks fill the page in order. To choose a place yourself, add `"at": [column, row, columns, rows]`, counted from 1. The dashboard decides about colors and sizes.

## Readings

A reading is the name of something to show, such as `cpu`, `disk /` or `container redis`. `view blocks` lists the ones your machine has:

- The processor, memory, temperature, network, updates and disks
- Containers, busy programs and system services
- Temperature sensors, and how healthy your drives are. Sensors need `lm-sensors`, drives need `smartmontools` and [your permission](../help/permissions.md#on-the-screen)
- Prices of the coins you follow, the limits of your AI agents, and the websites you watch

A chart over a day or a week begins empty for most readings: the dashboard starts to keep them when you put them on a chart. The processor, memory, temperature and network are there from the start.

When something is gone, such as a container you removed, its block says so and the others go on.

## Commands

For something no reading covers, a `figure`, `list` or `text` can show what a command says. Ask for it:

- "Show how many files there are in /mnt/nas/Backups"
- "Put the newest file in that folder on a page"

The assistant writes the command, and it only runs once you say yes to it. Until then its block says **Waiting for your yes**.

![The question before a command runs, with the whole command and the folder it may read](../images/command.webp)

Before you say yes, look at three things:

- **The command itself.** You see all of it, here and in the chat. Ask the assistant what it does if it isn't clear.
- **The folders.** It can read everything in them, hidden files too. Without folders it can't read your files at all. A script kept in such a folder can change after your yes, so be careful with a command that runs one.
- **The assistant may read the result.** This is off, and a yes in the chat leaves it off. The assistant's model runs elsewhere, so with it on the result leaves your machine. With it off the assistant doesn't even hear whether the command worked, so tell it when a block says it failed.

Your yes is for exactly this command, with these folders, this often. A changed command asks again. Tap the block later to take your yes back or to change the switch. What no view has shown for 30 days needs a new yes.

A command runs in a closed box: no network, no Docker, no way to change a file, and at most 10 seconds, 512 MB of memory and one processor core. There is one exception to know: when a program of yours listens to a named pipe in a folder you chose, the command can write to it. All your views together can have eight commands. This takes `bubblewrap` and systemd; `view blocks` says what is missing.

Yourself you write it like this:

```bash
scripts/nucdash view make '{"name": "Backups", "blocks": [{"type": "figure", "title": "Backups",
  "command": "ls /mnt/nas/Backups | wc -l", "folders": ["/mnt/nas/Backups"], "every": "1h", "unit": "files"}]}'
scripts/nucdash view allow backups <mark>      # The answer of view make has this line, with its mark
scripts/nucdash view forbid backups            # No longer run the commands on this page
```

`every` goes from `1m` to `24h`, and is 10 minutes when you leave it out. A command can't read system folders, hidden folders, a whole home folder or a folder behind a link.

## Buttons

A button can open a page, start music, a timer, the briefing or a speed test, control a TV or speaker, and darken the screen. It can also start, stop or restart a container, restart a service you watch, and clean up Docker. Those ask you first, and the question says what will really happen, whatever the name of the button is.

A button can't change settings, install updates or reboot.
