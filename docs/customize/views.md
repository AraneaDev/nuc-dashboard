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
- Temperature sensors, and how healthy your drives are. Sensors need `lm-sensors`, drives need `smartmontools` and [sudo without a password](../help/permissions.md)
- Prices of the coins you follow, the limits of your AI agents, and the websites you watch

A chart over a day or a week begins empty for most readings: the dashboard starts to keep them when you put them on a chart. The processor, memory, temperature and network are there from the start.

When something is gone, such as a container you removed, its block says so and the others go on.

## Buttons

A button can open a page, start music, a timer, the briefing or a speed test, control a TV or speaker, and darken the screen. It can also start, stop or restart a container, restart a service you watch, and clean up Docker. Those ask you first, and the question says what will really happen, whatever the name of the button is.

A button can't change settings, install updates or reboot.
